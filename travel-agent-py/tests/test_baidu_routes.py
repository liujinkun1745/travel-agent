import asyncio
import logging
import unittest

import httpx

from tools.baidu_routes import BaiduRouteError, BaiduRoutes


def point(lat, lng):
    return {'coordType': 'bd09ll', 'lat': lat, 'lng': lng}


POINTS = [point(39.1234567, 116.7), point(39.93, 116.8), point(39.94, 116.9)]


class BaiduRoutesTests(unittest.IsolatedAsyncioTestCase):
    def provider(self, handler):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(client.aclose)
        return BaiduRoutes(client, 'test-only-ak')

    async def test_region_is_strict_and_unverified_places_are_dropped(self):
        def handle(request):
            self.assertEqual(request.url.host, 'api.map.baidu.com')
            self.assertEqual(request.url.path, '/place/v3/region')
            params = request.url.params
            self.assertEqual(params['ak'], 'test-only-ak')
            self.assertEqual(params['region_limit'], 'true')
            self.assertEqual(params['region'], '西双版纳傣族自治州')
            self.assertEqual(params['query'], '曼听公园')
            park = dict(name='曼听御花园', address='曼听路', city='西双版纳傣族自治州',
                        area='景洪市', location={'lat': 21.9, 'lng': 100.8})
            return httpx.Response(200, json={'status': 0, 'result_type': 'poi_type', 'results': [
                dict(park, city='南京市'), dict(park, city=''), dict(park, location=None),
                dict(park, location={'lat': 115, 'lng': 39}), dict(park, status='已关闭'), park]})

        provider = self.provider(handle)
        actual = await provider.resolve('西双版纳', '曼听公园')
        self.assertEqual(actual, [dict(point(21.9, 100.8), city='西双版纳傣族自治州',
                                       name='曼听御花园', address='曼听路')])

    async def test_city_list_is_not_a_place_and_beijing_suffix_is_optional(self):
        place = dict(city='北京市', name='北京', location={'lat': 39.9, 'lng': 116.1})
        responses = iter(['city_type', 'poi_type'])
        provider = self.provider(lambda _: httpx.Response(200, json={
            'status': 0, 'result_type': next(responses), 'results': [place]}))
        self.assertEqual(await provider.resolve('北京', '北京'), [])
        self.assertEqual((await provider.resolve('北京', '北京'))[0]['city'], '北京市')

    async def test_matrix_preserves_direction_and_unreachable_pairs(self):
        def handle(request):
            params = request.url.params
            self.assertEqual(request.url.path, '/routematrix/v2/driving')
            self.assertEqual(params['coord_type'], 'bd09ll')
            self.assertEqual(params['tactics'], '11')
            self.assertEqual(params['origins'], params['destinations'])
            self.assertEqual(params['origins'].split('|')[0], '39.123457,116.700000')
            entries = [{'duration': {'value': i}, 'distance': {'value': 10 * i}}
                       for i in [0, 100, 0, 200, 0, 500, 700, 800, 0]]
            return httpx.Response(200, json={'status': 0, 'result': entries})

        rows = await self.provider(handle).matrix(POINTS, 'driving')
        self.assertEqual(rows[0][0], {'seconds': 0, 'meters': 0})
        self.assertEqual(rows[0][1], {'seconds': 100, 'meters': 1000})
        self.assertEqual(rows[1][0], {'seconds': 200, 'meters': 2000})
        self.assertIsNone(rows[0][2])
        self.assertEqual(rows[2][0], {'seconds': 700, 'meters': 7000})

    async def test_walking_corrupt_matrix_must_not_shift_destinations(self):
        def handle(request):
            self.assertEqual(request.url.path, '/routematrix/v2/walking')
            self.assertNotIn('tactics', request.url.params)
            return httpx.Response(200, json={'status': 0, 'result': [{}]})

        with self.assertRaisesRegex(RuntimeError, '矩阵'):
            await self.provider(handle).matrix(POINTS, 'walking')

    async def test_hotel_at_first_stop_reuses_the_point_and_zero_length_leg(self):
        def handle(request):
            self.assertEqual(len(request.url.params['origins'].split('|')), 2)
            return httpx.Response(200, json={'status': 0, 'result': [
                {'duration': {'value': t}, 'distance': {'value': 2 * t}} for t in (0, 180, 190, 0)]})

        rows = await self.provider(handle).matrix([POINTS[0], POINTS[1], POINTS[0]], 'walking')
        self.assertEqual(rows[2][0], {'seconds': 0, 'meters': 0})
        self.assertEqual(rows[1][2], {'seconds': 190, 'meters': 380})
        self.assertEqual(rows[0], rows[2])

    async def test_transit_uses_fastest_valid_bus_not_taxi_and_bounds_concurrency(self):
        calls, active = set(), 0

        async def handle(request):
            nonlocal active
            self.assertEqual(request.url.path, '/directionlite/v1/transit')
            pair = request.url.params['origin'], request.url.params['destination']
            self.assertNotEqual(*pair)
            calls.add(pair)
            active += 1
            self.assertLessEqual(active, 2)
            await asyncio.sleep(0)
            active -= 1
            if pair[0] > pair[1]:
                return httpx.Response(200, json={'status': 1001, 'result': None})
            return httpx.Response(200, json={'status': 0, 'result': {
                'taxi': {'duration': 50, 'distance': 600},
                'routes': [{'duration': 900, 'distance': 1500}, {'duration': 600, 'distance': 1700}]}})

        rows = await self.provider(handle).matrix(POINTS, 'transit')
        self.assertEqual(len(calls), 6)
        self.assertEqual(rows[0][1], {'seconds': 600, 'meters': 1700})
        self.assertIsNone(rows[1][0])
        self.assertEqual(rows[2][2], {'seconds': 0, 'meters': 0})

    async def test_quota_errors_and_http_logs_never_emit_the_key_or_search_text(self):
        provider = self.provider(lambda request: httpx.Response(200, json={
            'status': 401, 'message': str(request.url)}))
        with self.assertNoLogs('httpx', logging.INFO):
            with self.assertRaisesRegex(BaiduRouteError, '并发') as error:
                await provider.matrix(POINTS, 'walking')
            self.assertNotIn('test-only-ak', str(error.exception))

    async def test_network_failure_does_not_expose_the_request(self):
        def timeout(request):
            raise httpx.ReadTimeout(str(request.url))

        with self.assertRaises(BaiduRouteError) as error:
            await self.provider(timeout).resolve('北京', '景山公园')
        self.assertNotIn('test-only-ak', str(error.exception))
