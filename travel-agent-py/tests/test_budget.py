import json
import unittest
from decimal import Decimal

from tools.travel_tools import execute_calc_budget, execute_search_web, execute_check_ticket, execute_search_spot


class BudgetTests(unittest.TestCase):
    def test_one_day_has_no_hotel_and_keeps_cents(self):
        result = json.loads(execute_calc_budget(100.01, 1, '北京'), parse_float=Decimal)
        self.assertEqual(result['breakdown']['accommodation'], 0)
        self.assertEqual(result['total_budget'], Decimal('100.01'))
        self.assertEqual(sum(result['breakdown'].values()), Decimal('100.01'))
        self.assertTrue(result['estimated'])

    def test_rejects_insufficient_negative_and_fractional_budget(self):
        for budget, days in [('299.99', 2), ('-1', 1), ('1.001', 1)]:
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                execute_calc_budget(float(budget), days, '北京')

    def test_static_tools_disclose_reference_source(self):
        for payload in [execute_search_web('天气'), execute_check_ticket('故宫'), execute_search_spot('故宫'), execute_search_spot('虚构景点')]:
            self.assertFalse(json.loads(payload)['realtime'])


if __name__ == '__main__':
    unittest.main()
