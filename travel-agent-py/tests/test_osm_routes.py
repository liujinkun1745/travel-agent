import asyncio
import os
import time
import unittest
from unittest.mock import patch

import httpx

from tools import osm_routes
from tools.osm_routes import OsmRoutes


def feature(name, city='北京市', kind='park', **props):
    return {'properties': {'city': city, 'name': name, 'osm_value': kind, **props},
            'geometry': {'type': 'Point', 'coordinates': [116.39, 39.92]}}


POINTS = [{'lng': 116.39, 'lat': 39.92}, {'lng': 116.41, 'lat': 39.90}]


class OsmTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.calls = []
        self.enterContext(patch.dict(os.environ, PHOTON_URL='https://search.test',
                                     OSRM_CAR_URL='https://route.test/routed-car/',
                                     OSRM_FOOT_URL='https://route.test/routed-foot'))
        for data in (osm_routes._cache, osm_routes._locks, osm_routes._next_request):
            self.enterContext(patch.dict(data, clear=True))

    def adapter(self, payload, status=200):
        def handler(req):
            self.calls.append((time.monotonic(), req))
            return httpx.Response(status, json=payload)

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(client.aclose)
        return OsmRoutes(client)

    async def test_city_and_point_must_match_and_transit_stops_are_not_attractions(self):
        routes = self.adapter({'features': [
            feature('什刹海', kind='station'), feature('什刹海', kind='subway_entrance'),
            feature('什刹海', kind='stop'), feature('什刹海', '南京市', street='北京市'),
            feature('什刹海', kind='neighbourhood', district='西城区')
        ]})
        result = await routes.resolve('北京', '什刹海')
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0]['lat'], result[0]['lng'], result[0]['coordType']), (39.92, 116.39, 'wgs84'))
        self.assertIn('西城区', result[0]['address'])
        self.assertEqual(self.calls[0][1].url.params['q'], '北京 什刹海')
        self.assertIn('TravelAssistant', self.calls[0][1].headers['user-agent'])

    async def test_prefecture_and_dai_names_and_explicit_station(self):
        routes = self.adapter({'features': [feature('景洪客运站', '景洪市 ᦵᦋᧂᦣᦳᧂᧈ', 'bus_station', county='西双版纳州')]})
        result = await routes.resolve('云南省西双版纳傣族自治州', '景洪客运站')
        self.assertEqual(result[0]['name'], '景洪客运站')
        self.assertEqual(self.calls[0][1].url.params['q'], '西双版纳 景洪客运站')

    async def test_gaozhuang_market_requires_the_attraction_in_the_matching_neighbourhood(self):
        routes = self.adapter({'features': [
            feature('星光夜市', '景洪市', 'marketplace', locality='告庄西双景'),
            feature('星光夜市', '景洪市', 'attraction', locality='曼斗'),
            feature('星光夜市', '景洪市', 'attraction', locality='告庄西双景 ᦂᧁᧉ ᦈᦸᧄ')
        ]})
        found = await routes.resolve('西双版纳', '告庄星光夜市')
        self.assertEqual(self.calls[0][1].url.params['q'], '西双版纳 星光夜市')
        self.assertEqual([p['name'] for p in found], ['告庄星光夜市'])

    async def test_city_alias_and_invalid_geometry(self):
        bad = feature('告庄西双景', '景洪市')
        bad['geometry']['coordinates'] = [39.0, 105.0]
        routes = self.adapter({'features': [bad, feature('告庄西双景', '景洪市 ᦵᦋᧂᦣᦳᧂᧈ'), feature('告庄西双景', '勐海县')]})
        found = await routes.resolve('景洪', '告庄西双景')
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['city'], '景洪市')

    async def test_matrix_is_directional_and_preserves_unreachable(self):
        routes = self.adapter({'code': 'Ok', 'durations': [[0, 92.8], [None, 0]], 'distances': [[0, 92], [None, 0]]})
        rows = await routes.matrix(POINTS, 'walking')
        self.assertEqual(rows[0][1], {'seconds': 93, 'meters': 92})
        self.assertIsNone(rows[1][0])
        self.assertEqual(rows[0][0], {'seconds': 0, 'meters': 0})
        url = self.calls[0][1].url
        self.assertTrue(url.path.startswith('/routed-foot/table/v1/foot/116.39,39.92;116.41,39.9'))
        self.assertEqual(url.params['annotations'], 'duration,distance')

    async def test_matrix_rejects_incomplete_data_and_never_guesses_transit(self):
        routes = self.adapter({'code': 'Ok', 'durations': [[0, 8], [10, 0]], 'distances': [[0]]})
        with self.assertRaises(RuntimeError):
            await routes.matrix(POINTS, 'transit')
        self.assertEqual(len(self.calls), 0)
        with self.assertRaises(RuntimeError):
            await routes.matrix(POINTS, 'driving')
        self.assertIn('/routed-car/table/v1/driving/', self.calls[0][1].url.path)

    async def test_throttle_and_cache_across_requests(self):
        data = {'features': [feature('景山公园')]}
        a = self.adapter(data)
        b = self.adapter(data)
        await asyncio.gather(a.resolve('北京', '景山公园'), b.resolve('北京', '景山公园'), a.resolve('北京', '故宫'))
        self.assertEqual(len(self.calls), 2)
        self.assertGreaterEqual(self.calls[1][0] - self.calls[0][0], 1)

    async def test_failure_does_not_return_location_or_cache_it(self):
        routes = self.adapter({'message': 'private address'}, 429)
        with self.assertRaises(RuntimeError) as error:
            await routes.resolve('北京', 'private address')
        self.assertNotIn('private address', str(error.exception))
        self.assertFalse(osm_routes._cache)
