import asyncio
import unittest
from unittest.mock import patch

from tools.route_planner import review_route


class RoadMap:
    def __init__(self):
        self.names = []
        self.costs = [[0, 900, 180, 60], [300, 0, 480, 900], [300, 180, 0, 60], [60, 600, 600, 0]]

    async def resolve(self, city, name):
        self.names.append(name)
        index = len(self.names)
        point = dict(city=city, name=name, address='公园路', lng=116 + index / 100, lat=39., coordType='wgs84')
        if name == '同名':
            return [point, {**point, 'lat': 39.5}]
        if name == '未知':
            return [{**point, 'name': '未知酒店'}]
        return [point]

    async def matrix(self, points, mode):
        return [[None if s is None else dict(seconds=s, meters=s * 3) for s in row[:len(points)]]
                for row in self.costs[:len(points)]]


class RoutePlannerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.api = RoadMap()
        self.provider = patch('tools.route_planner.provider_for', return_value=('osm', self.api))
        self.provider.start()
        self.addCleanup(self.provider.stop)

    async def test_directed_roads_compare_all_six_orders_and_original_stays_unchanged(self):
        stops = ['甲馆', '乙馆', '丙馆']
        result = await review_route('北京', stops, 'driving')
        self.assertEqual(result['original']['seconds'], 1380)
        self.assertEqual(result['compared'], 6)
        self.assertEqual(result['suggestion']['order'], [0, 2, 1])
        self.assertEqual(result['suggestion']['seconds'], 360)
        self.assertEqual(result['suggestion']['meters'], 1080)
        self.assertEqual(result['stops'], stops)

    async def test_hotel_round_trip_and_night_market_keep_their_positions(self):
        result = await review_route('北京', ['甲馆', '乙馆', '夜市'], 'walking', base='北京饭店')
        self.assertEqual(result['compared'], 2)
        self.assertEqual(result['locked'], [2])
        self.assertEqual(result['original']['seconds'], 1500)
        self.assertEqual(result['suggestion']['order'], [1, 0, 2])
        self.assertEqual(result['suggestion']['seconds'], 1140)
        self.assertEqual(len(result['suggestion']['legs']), 4)
        locked = await review_route('北京', ['甲馆', '乙馆', '夜市'], 'walking', locked=[0])
        self.assertNotIn('suggestion', locked)
        self.assertEqual(locked['compared'], 1)

    async def test_unknown_or_activity_never_yields_an_optimistic_total(self):
        for name in ['未知', '同名', '返回市区休整']:
            result = await review_route('北京', ['甲馆', '乙馆', name], 'driving')
            self.assertEqual(result['status'], 'partial')
            self.assertIsNone(result['original']['seconds'])
            self.assertIsNone(result['points'][2])
            self.assertNotIn('suggestion', result)
            self.assertIn(name, ' '.join(result['issues']))
        self.assertNotIn('返回市区休整', self.api.names)

    async def test_unreachable_road_cannot_win_and_ties_preserve_original(self):
        self.api.costs[0][2] = None
        result = await review_route('北京', ['甲馆', '乙馆', '丙馆'], 'walking')
        self.assertEqual(result['suggestion']['order'], [2, 1, 0])
        self.api.costs = [[0, 180, 180], [180, 0, 180], [180, 180, 0]]
        tied = await review_route('北京', ['甲馆', '乙馆', '丙馆'], 'walking')
        self.assertNotIn('suggestion', tied)
        self.api.costs[0][2] = 171
        tiny = await review_route('北京', ['甲馆', '乙馆', '丙馆'], 'driving')
        self.assertNotIn('suggestion', tiny)
        self.assertEqual(tiny['minorSaving'], 9)

    async def test_no_counterfeit_transit_and_timeout_keeps_plan_available(self):
        result = await review_route('北京', ['甲', '乙', '丙'], 'transit')
        self.assertEqual(result['status'], 'unavailable')
        self.assertFalse(self.api.names)
        with patch.object(self.api, 'resolve', side_effect=asyncio.TimeoutError):
            unavailable = await review_route('北京', ['甲', '乙', '丙'], 'walking')
        self.assertEqual(unavailable['status'], 'unavailable')
        self.assertNotIn('suggestion', unavailable)

    async def test_alternative_can_be_reachable_without_claiming_savings(self):
        self.api.costs[0][1] = None
        result = await review_route('北京', ['甲馆', '乙馆', '丙馆'], 'walking', locked=[2])
        self.assertEqual(result['status'], 'partial')
        self.assertIsNone(result['original']['seconds'])
        self.assertEqual(result['suggestion']['order'], [1, 0, 2])
        self.assertEqual(result['suggestion']['seconds'], 480)
