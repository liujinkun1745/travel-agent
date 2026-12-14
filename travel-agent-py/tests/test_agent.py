import asyncio
import copy
import json
import os
import unittest
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import patch

os.environ.setdefault('DEEPSEEK_API_KEY', 'test-not-real')

from agents.base_agent import BaseAgent


def chunk(text=None, finish=None, calls=None):
    return NS(choices=[NS(delta=NS(content=text, tool_calls=calls), finish_reason=finish)])


def fragment(index, id=None, name=None, arguments=None):
    return NS(index=index, id=id, type='function', function=NS(name=name, arguments=arguments))


class Stream:
    def __init__(self, items, delay=0):
        self.items = iter(items)
        self.closed = False
        self.delay = delay

    def __aiter__(self):
        return self

    async def __anext__(self):
        await asyncio.sleep(self.delay)
        try:
            item = next(self.items)
        except StopIteration:
            raise StopAsyncIteration
        if isinstance(item, Exception):
            raise item
        return item

    async def close(self):
        self.closed = True


class Client:
    def __init__(self, streams):
        self.streams = iter(streams)
        self.requests = []
        self.chat = NS(completions=self)

    async def create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        return next(self.streams)


class AgentTests(unittest.IsolatedAsyncioTestCase):
    def make_agent(self, streams, tools=None):
        agent = BaseAgent('system', tools=tools)
        agent.client = Client(streams)
        return agent

    async def test_simple_text_is_streamed_once_and_history_is_request_local(self):
        stream = Stream([chunk('你好'), chunk(finish='stop')])
        agent = self.make_agent([stream, Stream([chunk('第二次'), chunk(finish='stop')])])
        history = [{'role': 'user', 'content': '旧问'}, {'role': 'assistant', 'content': '旧答'}]
        text = ''.join([s async for s in agent.run_tool_loop_stream('same', '当前', history=history)])
        self.assertEqual(text, '你好')
        self.assertEqual(len(agent.client.requests), 1)
        self.assertEqual(agent.client.requests[0]['messages'], [
            {'role': 'system', 'content': 'system'}, *history, {'role': 'user', 'content': '当前'}])
        await self.collect(agent.run_tool_loop_stream('same', '新请求'))
        self.assertEqual(agent.client.requests[1]['messages'][-1], {'role': 'user', 'content': '新请求'})
        self.assertEqual(len(agent.client.requests[1]['messages']), 2)
        self.assertTrue(stream.closed)

    async def collect(self, generator):
        return [part async for part in generator]

    async def test_current_deepseek_models_explicitly_disable_thinking_for_tool_history(self):
        agent = self.make_agent([Stream([chunk('你好'), chunk(finish='stop')])])
        agent.model = 'deepseek-flash'
        await self.collect(agent.run_tool_loop_stream('x', 'hello'))
        self.assertEqual(agent.client.requests[0].get('extra_body'), {'thinking': {'type': 'disabled'}})
        self.assertNotIn('response_format', agent.client.requests[0])

    async def test_fragmented_tool_call_is_assembled_before_execution(self):
        from tools.travel_tools import CALC_BUDGET_TOOL
        first = Stream([
            chunk(calls=[fragment(0, 'call_', 'calc_', '{"total_budget":100.01,')]),
            chunk(calls=[fragment(0, '123', 'budget', '"days":1,"city":"北京"}')]),
            chunk(finish='tool_calls')])
        agent = self.make_agent([first, Stream([chunk('完成'), chunk(finish='stop')])], [CALC_BUDGET_TOOL])
        self.assertEqual(await self.collect(agent.run_tool_loop_stream('x', '预算')), ['完成'])
        tool = agent.client.requests[1]['messages'][-1]
        self.assertEqual(tool['tool_call_id'], 'call_123')
        data = json.loads(tool['content'], parse_float=Decimal)
        self.assertEqual(data['breakdown']['accommodation'], 0)
        self.assertEqual(data['total_budget'], Decimal('100.01'))

    async def test_collected_plan_uses_only_final_round_text(self):
        from tools.travel_tools import CALC_BUDGET_TOOL
        first = Stream([chunk('我先核算预算'), chunk(calls=[fragment(0, 'calc1', 'calc_budget', '{"total_budget":100,"days":1,"city":"北京"}')]), chunk(finish='tool_calls')])
        agent = self.make_agent([first, Stream([chunk('{"success":true}'), chunk(finish='stop')])], [CALC_BUDGET_TOOL])
        self.assertEqual(await agent.run_tool_loop('x', 'plan'), '{"success":true}')

    async def test_empty_truncated_unknown_malformed_and_provider_error_fail(self):
        cases = [[], [chunk(finish='stop')], [chunk('partial'), chunk(finish='length')],
                 [chunk('partial')], [RuntimeError('upstream')],
                 [chunk(calls=[fragment(0, 'x', 'unknown', '{}')]), chunk(finish='tool_calls')],
                 [chunk(calls=[fragment(0, 'x', 'search_spot', '{')]), chunk(finish='tool_calls')]]
        for items in cases:
            with self.subTest(items=items):
                stream = Stream(items)
                with self.assertRaises(Exception):
                    await self.collect(self.make_agent([stream]).run_tool_loop_stream('x', 'hello'))
                self.assertTrue(stream.closed)

    async def test_generator_close_closes_upstream(self):
        from agents.base_agent import RequestControl
        stream = Stream([chunk('first'), chunk('second'), chunk(finish='stop')])
        control = RequestControl()
        gen = self.make_agent([stream]).run_tool_loop_stream('x', 'hello', control=control)
        self.assertEqual(await anext(gen), 'first')
        await gen.aclose()
        self.assertTrue(stream.closed)
        self.assertTrue(control.cancelled)

    async def test_total_deadline_closes_slow_upstream(self):
        from agents.base_agent import AgentError, RequestControl
        stream = Stream([chunk('late')], delay=.05)
        with self.assertRaises(AgentError) as error:
            await self.collect(self.make_agent([stream]).run_tool_loop_stream('x', 'hello', control=RequestControl(timeout=.01)))
        self.assertEqual(error.exception.code, 'deadline_exceeded')
        self.assertTrue(stream.closed)

    async def test_task_cancellation_closes_pending_upstream_and_sets_flag(self):
        from agents.base_agent import RequestControl
        stream = Stream([chunk('late')], delay=30)
        control = RequestControl()
        task = asyncio.create_task(self.collect(self.make_agent([stream]).run_tool_loop_stream('x', 'hello', control=control)))
        await asyncio.sleep(.01)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(stream.closed)
        self.assertTrue(control.cancelled)

    async def test_asgi_cancellation_scope_allows_async_upstream_cleanup(self):
        import anyio
        class ClosingStream(Stream):
            async def close(self):
                await asyncio.sleep(.001)
                self.closed = True
        stream = ClosingStream([chunk('late')], delay=30)
        agent = self.make_agent([stream])
        with anyio.move_on_after(.02):
            await self.collect(agent.run_tool_loop_stream('x', 'hello'))
        self.assertTrue(stream.closed)


class ProviderTests(unittest.TestCase):
    def test_provider_client_has_no_retries(self):
        asyncio.run(self.check_provider_retry())

    async def check_provider_retry(self):
        import httpx
        from openai import APIStatusError
        agent = BaseAgent('system')
        # The host exports SSLKEYLOGFILE pointing at C:. Disable that host-side write in tests.
        with patch.dict(os.environ, {'SSLKEYLOGFILE': ''}):
            client = agent._new_client()
        await client._client.aclose()
        attempts = []
        async def unavailable(request):
            attempts.append(request)
            return httpx.Response(503, json={'error': {'message': 'unavailable'}})
        client._client = httpx.AsyncClient(transport=httpx.MockTransport(unavailable))
        try:
            with self.assertRaises(APIStatusError):
                await client.chat.completions.create(model='test', messages=[{'role': 'user', 'content': 'hello'}])
            self.assertEqual(len(attempts), 1)
        finally:
            await client.close()


class PlanningFlowTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def guangzhou(numbers, days=4):
        stops = ['沙面', '广东省博物馆', '白云山', '广州塔']
        day = PlanTests().plan()['dailyItinerary'][0]
        schedule = []
        for i in numbers:
            slot = {**day['morning'], 'spot': stops[i-1], 'description': '仅本次行程使用的长介绍'}
            schedule.append(dict(day=i, date=f'第{i}天', morning=slot, afternoon=slot, evening=slot))
        return dict(success=True, city='广州', days=days, dailyItinerary=schedule, tips=['广州塔请留意入场时段'])

    async def generate_guangzhou(self, *documents):
        from agents.travel_agent import TravelAgent
        from tools.budget import BudgetOptions
        agent = TravelAgent()
        agent.client = Client([Stream([chunk(json.dumps(doc)), chunk(finish='stop')]) for doc in documents])
        events = [e async for e in agent.plan_stream(session_id='test', city='广州', budget=3333, days=4,
            route_mode='auto', budget_options=BudgetOptions())]
        return events, agent.client.requests

    async def test_complete_guangzhou_days_are_sorted_and_counted_without_another_call(self):
        events, requests = await self.generate_guangzhou(self.guangzhou([2,1,4,3], days=1))
        self.assertEqual(len(requests), 1)
        self.assertIn('1、2、3、4', requests[0]['messages'][-1]['content'])
        self.assertEqual(events[-1]['type'], 'result')
        result = events[-1]['data']
        self.assertEqual(result['days'], 4)
        self.assertEqual([day['day'] for day in result['dailyItinerary']], [1,2,3,4])
        self.assertEqual(result['warnings'], [])
        self.assertEqual(result['tips'], ['广州塔请留意入场时段'])

    async def test_only_the_missing_day_is_requested_and_repriced(self):
        partial = self.guangzhou([1,2,4], days=3)
        completion = self.guangzhou([3])
        events, requests = await self.generate_guangzhou(partial, completion)
        self.assertEqual(len(requests), 2)
        self.assertNotIn('tools', requests[1])
        msg = requests[1]['messages'][-1]['content']
        self.assertIn('第3天', msg)
        self.assertIn('沙面', msg)
        self.assertNotIn('仅本次行程使用的长介绍', msg)
        self.assertIn('第3天', events[-2]['message'])
        self.assertEqual([e['type'] for e in events], ['progress','progress','result'])
        plan = events[-1]['data']
        self.assertEqual([d['morning']['spot'] for d in plan['dailyItinerary']],
                         ['沙面','广东省博物馆','白云山','广州塔'])
        self.assertEqual(plan['budgetLimit'], 3333)
        self.assertEqual(plan['budgetBreakdown']['accommodation'], 900)
        self.assertEqual(plan['budgetBreakdown']['tickets'], 240)
        self.assertEqual(plan['routeMode'], 'auto')
        self.assertEqual(len(plan['tips']), 1)

    async def test_no_invented_days_or_loops_for_invalid_completion(self):
        copied = self.guangzhou([3])
        copied['dailyItinerary'][0].update(day=4, date='第4天')
        for patch_day in [self.guangzhou([1]), {**self.guangzhou([4]), 'city':'北京'},
                          self.guangzhou([4,4]), self.guangzhou([4,2]), copied]:
            with self.subTest(patch_day=patch_day['city']):
                events, requests = await self.generate_guangzhou(self.guangzhou([1,2,3]), patch_day)
                self.assertEqual(len(requests), 2)
                self.assertEqual(events[-1]['type'], 'error')
                self.assertNotIn('data', events[-1])
                self.assertIn('第4天', events[-1]['error'])

    async def test_three_days_can_be_completed_together_but_not_a_larger_gap(self):
        from agents.travel_agent import TravelAgent
        events, requests = await self.generate_guangzhou(self.guangzhou([1]), self.guangzhou([4,3,2]))
        self.assertEqual(len(requests), 2)
        self.assertEqual([d['day'] for d in events[-1]['data']['dailyItinerary']], [1,2,3,4])
        agent = TravelAgent()
        agent.client = Client([Stream([chunk(json.dumps(self.guangzhou([1]))), chunk(finish='stop')])])
        result = await agent.plan('test', '广州', 3333, 5)
        self.assertFalse(result['success'])
        self.assertIn('分段规划', result['error'])
        self.assertEqual(len(agent.client.requests), 1)

    async def test_foreign_city_and_bad_day_numbers_never_trigger_generation(self):
        for bad in [{**self.guangzhou([1,2]), 'city':'杭州'}, self.guangzhou([1,2,2]), self.guangzhou([])]:
            events, requests = await self.generate_guangzhou(bad)
            self.assertEqual(len(requests), 1)
            self.assertEqual(events[-1]['type'], 'error')

    async def test_itinerary_only_response_uses_party_and_does_not_allocate_the_budget_limit(self):
        from agents.travel_agent import TravelAgent
        from tools.budget import BudgetOptions
        plan = PlanTests().plan()
        del plan['totalBudget'], plan['budgetBreakdown']
        day = plan['dailyItinerary'][0]
        day['afternoon'] = {**day['morning'], 'spot':'新景点', 'ticket':'待核实'}
        day['evening'] = {**day['morning'], 'spot':'湖畔', 'ticket':'免费'}
        agent = TravelAgent()
        agent.client = Client([Stream([chunk(json.dumps(plan)), chunk(finish='stop')])])
        result = await agent.plan('x', '北京', 3000, 1, budget_options=BudgetOptions(people=2, rooms=1))
        self.assertTrue(result['success'])
        self.assertEqual(result['budgetLimit'], 3000)
        self.assertEqual(result['budgetBreakdown']['tickets'], 120)
        self.assertEqual(result['budgetBreakdown']['food'], 200)
        self.assertEqual(result['totalBudget'], 360)
        self.assertEqual(result['budgetEstimate']['pending'], 3)
        self.assertIn('2人', agent.client.requests[0]['messages'][-1]['content'])

    async def test_beijing_four_day_plan_totals_valid_items_without_a_second_model_sum(self):
        from agents.travel_agent import TravelAgent
        plan = PlanTests().plan()
        day = plan['dailyItinerary'][0]
        plan['days'] = 4
        plan['dailyItinerary'] = [{**day, 'day': i, 'date': f'第{i}天'} for i in range(1, 5)]
        del plan['totalBudget']
        plan['budgetBreakdown'] = dict(accommodation=900, food=755.35, transportation=240, tickets=520, other=112.42)
        agent = TravelAgent()
        agent.client = Client([Stream([chunk(json.dumps(plan)), chunk(finish='stop')])])
        result = await agent.plan('x', '北京', 3000, 4, route_mode='auto')
        self.assertTrue(result['success'])
        self.assertEqual(result['totalBudget'], Decimal('2527.77'))
        self.assertEqual(len(result['dailyItinerary']), 4)
        self.assertEqual(result['routeMode'], 'auto')

    async def test_failure_reports_the_invalid_slot_without_returning_model_text_or_retrying(self):
        from agents.travel_agent import TravelAgent
        plan = PlanTests().plan()
        plan['dailyItinerary'][0]['evening'] = {'description': '私密备注'}
        agent = TravelAgent()
        agent.client = Client([Stream([chunk(json.dumps(plan)), chunk(finish='stop')])])
        events = [e async for e in agent.plan_stream(session_id='x', city='北京', budget=3000, days=1)]
        self.assertEqual([e['type'] for e in events], ['progress', 'error'])
        self.assertEqual(events[-1]['code'], 'plan_validation_failed')
        self.assertIn('第1天晚上', events[-1]['error'])
        self.assertNotIn('私密备注', events[-1]['error'])
        self.assertEqual(len(agent.client.requests), 1)

    async def test_auto_plan_prefers_transit_and_keeps_provider_results_out_of_plan(self):
        from unittest.mock import patch
        from agents.travel_agent import TravelAgent
        agent = TravelAgent()
        agent.client = Client([Stream([chunk(json.dumps(PlanTests().plan())), chunk(finish='stop')])])
        with patch('agents.travel_agent.review_route') as review:
            result = await agent.plan(session_id='x', city='北京', budget=200, days=1, route_mode='auto')
            review.assert_not_awaited()
        self.assertIn('地铁和公交优先', agent.client.requests[0]['messages'][-1]['content'])
        self.assertEqual(result['routeMode'], 'auto')
        self.assertNotIn('route', result['dailyItinerary'][0])

    async def test_map_mode_runs_after_validation_and_preserves_original_slots(self):
        from unittest.mock import patch
        from agents.travel_agent import TravelAgent
        plan = PlanTests().plan()
        day = plan['dailyItinerary'][0]
        day['afternoon'] = {**day['morning'], 'spot': '景山公园'}
        day['evening'] = {**day['morning'], 'spot': '王府井', 'description': '自由逛街'}
        agent = TravelAgent()
        agent.client = Client([Stream([chunk(json.dumps(plan)), chunk(finish='stop')])])
        route = {'status': 'ok', 'mode': 'walking', 'suggestion': {'order': [1, 0, 2]}}
        with patch('agents.travel_agent.review_route', return_value=route) as check:
            events = [e async for e in agent.plan_stream(session_id='x', city='北京', budget=200, days=1,
                                                        route_mode='walking')]
        self.assertEqual(check.await_args.args[:3], ('北京', ['故宫', '景山公园', '王府井'], 'walking'))
        self.assertEqual(check.await_args.kwargs['locked'], [2])
        self.assertIn('步行', agent.client.requests[0]['messages'][-1]['content'])
        self.assertEqual(events[-1]['type'], 'result')
        actual = events[-1]['data']['dailyItinerary'][0]
        self.assertEqual(actual['route'], route)
        self.assertEqual(actual['morning'], day['morning'])

    async def test_city_alias_cannot_bypass_precheck(self):
        from agents.base_agent import AgentError
        from agents.travel_agent import TravelAgent
        for city in ['北京', '北京市']:
            with self.subTest(city=city):
                agent = TravelAgent()
                agent.client = Client([])
                with self.assertRaises(AgentError) as error:
                    await agent.plan('x', city, Decimal('500'), 3)
                self.assertEqual(error.exception.code, 'budget_insufficient')
                self.assertEqual(len(agent.client.requests), 0)

    async def test_lodging_floor_and_preferences_reach_provider_without_tool_call(self):
        from agents.travel_agent import TravelAgent
        plan = PlanTests().plan()
        plan.update(days=2, totalBudget=400.01)
        plan['dailyItinerary'].append({**plan['dailyItinerary'][0], 'day': 2, 'date': '第2天'})
        plan['budgetBreakdown']['accommodation'] = 300
        agent = TravelAgent()
        agent.client = Client([Stream([chunk(json.dumps(plan)), chunk(finish='stop')])])
        result = await agent.plan('x', '北京市', Decimal('500'), 2, user_preferences='少走路')
        message = agent.client.requests[0]['messages'][-1]['content']
        self.assertIn('300元', message)
        self.assertIn('少走路', message)
        self.assertTrue(result['success'])
        self.assertEqual(result['city'], '北京市')

    async def test_insufficient_lodging_budget_fails_before_provider_even_with_valid_json(self):
        from agents.base_agent import AgentError
        from agents.travel_agent import TravelAgent
        plan = PlanTests().plan()
        plan.update(days=3, totalBudget=100,
                    budgetBreakdown=dict(accommodation=0, food=35, transportation=20, tickets=25, other=20))
        day = plan['dailyItinerary'][0]
        plan['dailyItinerary'] = [{**day, 'day': index, 'date': f'第{index}天'} for index in [1, 2, 3]]
        agent = TravelAgent()
        agent.client = Client([Stream([chunk(json.dumps(plan)), chunk(finish='stop')])])
        with self.assertRaises(AgentError) as error:
            await agent.plan('x', '北京', Decimal('100'), 3)
        self.assertEqual(error.exception.code, 'budget_insufficient')
        self.assertEqual(len(agent.client.requests), 0)

    async def test_plan_stream_reports_each_tool_before_terminal_result(self):
        from agents.travel_agent import TravelAgent
        first = Stream([chunk(calls=[fragment(0, 'ticket1', 'check_ticket', '{"spot_name":"故宫","city":"北京"}')]), chunk(finish='tool_calls')])
        agent = TravelAgent()
        agent.model = 'deepseek-flash'
        agent.client = Client([first, Stream([chunk(json.dumps(PlanTests().plan())), chunk(finish='stop')])])
        events = [event async for event in agent.plan_stream(session_id='x', city='北京', budget=Decimal('100.01'), days=1)]
        self.assertEqual([event['type'] for event in events], ['progress', 'progress', 'result'])
        self.assertTrue(events[-1]['data']['success'])
        self.assertEqual(len(agent.client.requests), 2)
        for request in agent.client.requests:
            self.assertEqual(request.get('response_format'), {'type': 'json_object'})

    async def test_empty_or_truncated_json_output_is_explained_without_another_call(self):
        from agents.base_agent import AgentError
        from agents.travel_agent import TravelAgent
        for text, finish, reason in [('   ', 'stop', '未返回'), ('{"city":', 'length', '截断')]:
            with self.subTest(finish=finish):
                agent = TravelAgent()
                agent.client = Client([Stream([chunk(text), chunk(finish=finish)])])
                with self.assertRaises(AgentError) as caught:
                    await agent.plan('x', '北京', 3000, 4)
                self.assertIn(reason, str(caught.exception))
                self.assertEqual(caught.exception.code, 'plan_validation_failed')
                self.assertEqual(len(agent.client.requests), 1)


class PlanTests(unittest.TestCase):
    def test_one_broken_separator_can_be_fixed_but_data_and_truncation_cannot(self):
        from agents.travel_agent import travel_agent
        plan = self.plan()
        raw = json.dumps(plan, ensure_ascii=False, separators=(',', ':'))
        parse = lambda text: travel_agent._parse_and_validate(text, '北京', 101, 1)
        expected = parse(raw)
        for text in (raw.replace(',"duration":', '"duration":', 1),
                     raw.replace(',"afternoon":', '，"afternoon":', 1),
                     raw.replace('}}]', '}]', 1),
                     raw.replace('}}]', '}}}]', 1)):
            with self.subTest(text=text):
                self.assertNotEqual(text, raw)
                self.assertEqual(parse(text), expected)
        for text in (raw[:-1], raw + raw, raw.replace('35,', '3 5,', 1),
                     raw.replace(',"food":', ',"food":999 "food":', 1),
                     raw.replace(',"duration":', '"duration":', 2),
                     raw.replace(',"duration":', '"duration":', 1).replace('本地资料','',1)):
            self.assertFalse(parse(text)['success'])

    def test_malformed_json_diagnostics_do_not_expose_the_generated_content(self):
        from agents.travel_agent import travel_agent
        with self.assertLogs('agents.travel_agent', level='WARNING') as captured:
            result = travel_agent._parse_and_validate('{"city":"私密备注",}', '北京', 3000, 4)
        self.assertFalse(result['success'])
        self.assertIn('格式', result['error'])
        self.assertIn('position=', captured.output[0])
        self.assertNotIn('私密备注', captured.output[0] + result['error'])

    def plan(self):
        slot = dict(spot='故宫', duration='2小时', ticket='参考60元', transportation='地铁', description='本地资料')
        return dict(success=True, city='北京', days=1, totalBudget=100.01,
                    dailyItinerary=[dict(day=1, date='第1天', morning=slot, afternoon=slot, evening=slot)],
                    budgetBreakdown=dict(accommodation=0, food=35, transportation=20, tickets=25, other=20.01), tips=[], warnings=[])

    def test_budget_tool_field_names_and_a_single_json_fence_can_be_read(self):
        from agents.travel_agent import travel_agent
        plan = self.plan()
        plan['total_budget'] = plan.pop('totalBudget')
        plan['breakdown'] = plan.pop('budgetBreakdown')
        raw = '```json\n' + json.dumps(plan) + '\n```'
        result = travel_agent._parse_and_validate(raw, '北京', 105, 1)
        self.assertTrue(result['success'])
        self.assertEqual(result['totalBudget'], Decimal('100.01'))
        self.assertEqual(result['budgetBreakdown']['food'], 35)
        for text in [raw + raw, '说明文字' + raw, json.dumps({**plan, 'totalBudget': 50})]:
            self.assertFalse(travel_agent._parse_and_validate(text, '北京', 105, 1)['success'])

    def test_missing_total_does_not_bypass_item_validation_and_budget_errors_are_distinct(self):
        from agents.travel_agent import travel_agent
        plan = self.plan()
        del plan['totalBudget']
        for changes, reason in [({'food': -1}, '金额'), ({'food': 35.001}, '金额'), ({'food': 40}, '超出'),
                                ({'accommodation': 1, 'food': 30}, '住宿')]:
            with self.subTest(changes=changes):
                payload = {**plan, 'budgetBreakdown': {**plan['budgetBreakdown'], **changes}}
                result = travel_agent._parse_and_validate(json.dumps(payload), '北京', 101, 1)
                self.assertFalse(result['success'])
                self.assertIn(reason, result['error'])
        wrong_sum = travel_agent._parse_and_validate(json.dumps({**plan, 'totalBudget': 99}), '北京', 101, 1)
        self.assertIn('合计', wrong_sum['error'])

    def test_valid_money_is_decimal_and_wrong_plans_are_rejected(self):
        from agents.travel_agent import travel_agent
        result = travel_agent._parse_and_validate(json.dumps(self.plan()), '北京', Decimal('100.01'), 1)
        self.assertTrue(result['success'])
        self.assertEqual(result['totalBudget'], Decimal('100.01'))
        cases = [dict(city='上海'), dict(days=2), dict(totalBudget=100.02), dict(totalBudget=-1),
                 dict(dailyItinerary=[{'day': 2}]), dict(budgetBreakdown={'food': -1}),
                 dict(totalBudget=100.001)]
        for change in cases:
            with self.subTest(change=change):
                plan = self.plan()
                plan.update(change)
                self.assertFalse(travel_agent._parse_and_validate(json.dumps(plan), '北京', Decimal('100.01'), 1)['success'])

    def test_wrong_sum_and_blank_slot_are_rejected(self):
        from agents.travel_agent import travel_agent
        for blank in [False, True]:
            plan = self.plan()
            if blank:
                plan['dailyItinerary'][0]['morning']['description'] = '  '
            else:
                plan['budgetBreakdown']['food'] = 34.99
            self.assertFalse(travel_agent._parse_and_validate(json.dumps(plan), '北京', 100.01, 1)['success'])

    def test_impossible_day_is_rejected_even_when_budget_balances(self):
        from agents.travel_agent import travel_agent
        plan = self.plan()
        for key in ('morning','afternoon','evening'):
            plan['dailyItinerary'][0][key]['duration'] = '约18小时'
        self.assertFalse(travel_agent._parse_and_validate(json.dumps(plan), '北京', 100.01, 1)['success'])

    def test_balanced_budget_still_needs_lodging_for_every_night(self):
        from agents.travel_agent import travel_agent
        for city, lodging, total, valid in [('北京', 0, 100.01, False), ('北京市', 599.99, 700, False),
                                             ('北京', 600, 700.01, True), ('成都市', 450, 550.01, True)]:
            with self.subTest(city=city, lodging=lodging):
                plan = self.plan()
                plan.update(city=city, days=3, totalBudget=total)
                plan['budgetBreakdown']['accommodation'] = lodging
                day = plan['dailyItinerary'][0]
                plan['dailyItinerary'] = [{**day, 'day': i, 'date': f'第{i}天'} for i in [1, 2, 3]]
                result = travel_agent._parse_and_validate(json.dumps(plan), city, Decimal('800'), 3)
                self.assertEqual(result['success'], valid)

    def test_day_trip_rejects_hotel_charge_even_if_total_balances(self):
        from agents.travel_agent import travel_agent
        plan = self.plan()
        plan['totalBudget'] = 400.01
        plan['budgetBreakdown']['accommodation'] = 300
        result = travel_agent._parse_and_validate(json.dumps(plan), '北京', Decimal('500'), 1)
        self.assertFalse(result['success'])

    def test_continuous_visit_needs_no_generic_repeat_warning(self):
        from agents.travel_agent import travel_agent
        plan = self.plan()
        day = plan['dailyItinerary'][0]
        day['evening'] = {**day['evening'], 'spot': '王府井'}
        for afternoon in ['故宫', '景山公园']:
            with self.subTest(afternoon=afternoon):
                day['afternoon'] = {**day['afternoon'], 'spot': afternoon}
                result = travel_agent._parse_and_validate(json.dumps(plan), '北京', 100.01, 1)
                self.assertTrue(result['success'])
            self.assertEqual(result['warnings'], [])


if __name__ == '__main__':
    unittest.main()
