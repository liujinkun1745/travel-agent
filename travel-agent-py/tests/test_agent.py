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
        first = Stream([chunk(calls=[fragment(0, 'budget1', 'calc_budget', '{"total_budget":100.01,"days":1,"city":"北京"}')]), chunk(finish='tool_calls')])
        agent = TravelAgent()
        agent.client = Client([first, Stream([chunk(json.dumps(PlanTests().plan())), chunk(finish='stop')])])
        events = [event async for event in agent.plan_stream(session_id='x', city='北京', budget=Decimal('100.01'), days=1)]
        self.assertEqual([event['type'] for event in events], ['progress', 'progress', 'result'])
        self.assertTrue(events[-1]['data']['success'])


class PlanTests(unittest.TestCase):
    def plan(self):
        slot = dict(spot='故宫', duration='2小时', ticket='参考60元', transportation='地铁', description='本地资料')
        return dict(success=True, city='北京', days=1, totalBudget=100.01,
                    dailyItinerary=[dict(day=1, date='第1天', morning=slot, afternoon=slot, evening=slot)],
                    budgetBreakdown=dict(accommodation=0, food=35, transportation=20, tickets=25, other=20.01), tips=[], warnings=[])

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


if __name__ == '__main__':
    unittest.main()
