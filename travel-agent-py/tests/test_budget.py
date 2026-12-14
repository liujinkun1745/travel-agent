import json
import unittest
from decimal import Decimal

from tools.travel_tools import execute_calc_budget, execute_search_web, execute_check_ticket, execute_search_spot


class BudgetTests(unittest.TestCase):
    def test_one_day_has_no_hotel_and_keeps_cents(self):
        result = json.loads(execute_calc_budget(100.01, 1, '北京'), parse_float=Decimal)
        self.assertEqual(result['breakdown']['accommodation'], 0)
        self.assertEqual(result['total_budget'], Decimal('100.01'))
        self.assertEqual(result['breakdown']['tickets'], 0)
        self.assertEqual(result['breakdown']['transportation'], 0)
        self.assertEqual(result['breakdown'], json.loads(execute_calc_budget(5000, 1, '北京'))['breakdown'])
        self.assertTrue(result['estimated'])

    def test_rejects_insufficient_negative_and_fractional_budget(self):
        for budget, days in [('299.99', 2), ('-1', 1), ('1.001', 1)]:
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                execute_calc_budget(float(budget), days, '北京')

    def test_city_suffix_does_not_change_two_night_estimate(self):
        for city, expected in [('北京', 600), ('北京市', 600), ('杭州市', 600), ('成都市', 400)]:
            with self.subTest(city=city):
                result = json.loads(execute_calc_budget(700, 3, city))
                self.assertEqual(result['breakdown']['accommodation'], expected)

    def test_static_tools_disclose_reference_source(self):
        for payload in [execute_search_web('天气'), execute_check_ticket('故宫'), execute_search_spot('故宫'), execute_search_spot('虚构景点')]:
            self.assertFalse(json.loads(payload)['realtime'])

    def test_ticket_booking_is_explicit_not_inferred_from_travel_tips(self):
        for name in ['天安门广场', '故宫']:
            with self.subTest(name=name):
                ticket = json.loads(execute_check_ticket(name))
                self.assertEqual(ticket['status'], '需要预约')
                self.assertIn('预约', ticket['booking'])
        self.assertEqual(json.loads(execute_check_ticket('外滩'))['status'], '未知')

    def test_spot_aliases_match_without_reusing_another_attractions_ticket(self):
        spot = json.loads(execute_search_spot('故宫博物院', '北京市'))
        self.assertEqual(spot['city'], '北京')
        self.assertEqual(spot['ticket'], json.loads(execute_check_ticket('故宫'))['ticket'])
        for name in ['沈阳故宫', '故', '']:
            with self.subTest(name=name):
                self.assertEqual(json.loads(execute_check_ticket(name))['status'], '未知')

    def test_unknown_spot_does_not_invent_duration_or_booking(self):
        for name, city in [('虚构景点', '北京'), ('西湖', '惠州')]:
            with self.subTest(name=name):
                spot = json.loads(execute_search_spot(name, city))
                self.assertEqual(spot['duration'], '未知')
                self.assertIn('官方', spot['tips'])
                self.assertIn('无匹配', spot['source'])

    def test_ticket_tool_does_not_reuse_a_different_citys_prices(self):
        from agents.base_agent import BaseAgent, RequestControl
        agent = BaseAgent('test')
        parameters = next(t['function']['parameters'] for t in agent.tools if t['function']['name'] == 'check_ticket')
        self.assertIn('city', parameters['properties'])
        call = {'function': {'name': 'check_ticket', 'arguments': '{"spot_name":"西湖","city":"惠州"}'}}
        result = json.loads(agent._execute_tool(call, RequestControl()))
        self.assertIn('无匹配', result['source'])
        self.assertNotIn('免费', result['ticket'])

    def test_visa_questions_are_referred_to_official_sources_even_with_other_keywords(self):
        for query in ['日本签证', '欧洲签证和住宿', '过境免签']:
            with self.subTest(query=query):
                data = json.loads(execute_search_web(query))
                self.assertFalse(data['realtime'])
                self.assertNotIn('无需签证', data['result'])
                self.assertIn('官方', data['result'])

    def test_generic_query_does_not_return_unrelated_local_food(self):
        data = json.loads(execute_search_web('美食'))
        self.assertNotIn('北京', data['result'])
        self.assertIn('无匹配', data['source'])


class ItineraryBudgetTests(unittest.TestCase):
    @staticmethod
    def day(tickets=('免费（需预约）', '按 60 元预留', '旺季30元，淡季20元'), legs=(None, None)):
        return {'stops': [{'spot': name, 'ticket': price} for name, price in zip(('甲', '乙', '丙'), tickets)],
                'legs': list(legs)}

    def estimate(self, days, limit=3000, city='都江堰', **options):
        from tools.budget import BudgetRequest, estimate_budget
        return estimate_budget(BudgetRequest(city=city, budget=limit, budgetOptions=options, days=days))

    def test_limit_does_not_determine_expenses_or_hide_an_overrun(self):
        days = [self.day() for _ in range(3)]
        results = [self.estimate(days, limit) for limit in (3000, 5000, 300)]
        for result in results:
            self.assertEqual(result['budgetBreakdown'], dict(accommodation=400, food=300, tickets=270,
                                                             transportation=0, other=60))
            self.assertEqual(result['totalBudget'], 1030)
            self.assertEqual(result['budgetEstimate']['pending'], 6)
        self.assertEqual(results[0]['budgetEstimate']['suggestions'], [])
        self.assertEqual(results[2]['budgetLimit'], 300)
        self.assertIn('240元', ''.join(results[2]['budgetEstimate']['suggestions']))

    def test_rooms_are_per_night_meals_are_per_person_and_tiers_are_distinct(self):
        for tier, room, food in [('economy', 210, 60), ('comfort', 300, 100), ('premium', 480, 160)]:
            with self.subTest(tier=tier):
                plan = self.estimate([self.day(), self.day()], city='北京市', people=3, rooms=2, tier=tier)
                self.assertEqual(plan['budgetBreakdown']['accommodation'], room * 2)
                self.assertEqual(plan['budgetBreakdown']['food'], food * 6)
                self.assertEqual(plan['budgetBreakdown']['tickets'], 540)

    def test_returns_per_leg_costs_without_multiplying_cab_fares_by_people(self):
        day = self.day(legs=({'mode': 'transit', 'cost': 2.1}, {'mode': 'taxi', 'cost': 14.37}))
        plan = self.estimate([day], people=5)
        self.assertEqual(plan['budgetBreakdown']['accommodation'], 0)
        self.assertEqual(plan['budgetBreakdown']['transportation'], Decimal('39.24'))
        self.assertEqual(plan['budgetEstimate']['pending'], 0)
        day['legs'][1] = {'mode': 'walking'}
        self.assertEqual(self.estimate([day], people=5)['budgetBreakdown']['transportation'], Decimal('10.50'))
        day['legs'] = [{'mode': 'transit', 'cost': None}, {'mode': 'driving'}]
        result = self.estimate([day])
        self.assertEqual([item['amount'] for item in result['budgetEstimate']['items']['transportation']], [None, None])

    def test_same_site_once_per_day_unknown_and_free_are_distinct(self):
        day = self.day(('约40～60元/人', '同一景区内', '门票待核实'), (None, {'mode': 'walking'}))
        day['stops'][1]['spot'] = '甲'
        plan = self.estimate([day, day], people=2)
        self.assertEqual(plan['budgetBreakdown']['tickets'], 240)
        self.assertEqual(plan['budgetEstimate']['pending'], 2)
        entries = plan['budgetEstimate']['items']['tickets']
        self.assertEqual([row['amount'] for row in entries], [120, None, 120, None])
        self.assertIn('上限', entries[0]['label'])

    def test_ambiguous_prices_are_never_counted_as_explicit_charges(self):
        for ticket in ['成人80元，儿童40元', '约80元（待核实）', '60元起', '未满18岁免费', '停车10元', '80 40元',
                       '双人票120元', '门票30元，索道另付50元', '0.001元', '门票价格未收录']:
            with self.subTest(ticket=ticket):
                plan = self.estimate([self.day((ticket, '免费', '¥10.25'))])
                self.assertEqual([item['amount'] for item in plan['budgetEstimate']['items']['tickets']],
                                 [None, 0, Decimal('10.25')])

    def test_ticket_flags_allow_clear_booking_notes_and_detect_same_day_conflicts(self):
        day = self.day(('门票参考价：约 80 元/人（需预约）', '免费，需提前预约', '80元'))
        self.assertEqual(self.estimate([day])['budgetBreakdown']['tickets'], 160)
        day['stops'][1]['spot'] = '丙'
        details = self.estimate([day])['budgetEstimate']['items']['tickets']
        self.assertEqual([item['amount'] for item in details], [80, None])

    def test_request_rejects_invalid_shape_and_prices(self):
        from tools.budget import BudgetRequest
        for bad in [dict(budgetOptions={'people': 2, 'rooms': 3}), dict(budgetOptions={'people': True}),
                    dict(budgetOptions={'tier': 'unknown'}), dict(budget=3000.001), dict(budget=99), dict(budget=1000001),
                    dict(days=[self.day(legs=(None,))]), dict(days=[self.day(legs=(None, {'mode': 'taxi', 'cost': -1}))]),
                    dict(days=[self.day(legs=(None, {'mode': 'transit', 'cost': 1.001}))]),
                    dict(days=[]), dict(days=[self.day()] * 31), dict(extra=True)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                BudgetRequest.model_validate(dict(city='成都', budget=3000, budgetOptions={}, days=[self.day()]) | bad)


if __name__ == '__main__':
    unittest.main()
