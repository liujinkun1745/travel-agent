import logging
import os
import unittest
from unittest.mock import patch

import httpx

from tools import amap_routes as amap


def poi(name, loc, **fields):
    return dict(name=name, location=loc, cityname='北京市', citycode='010', id='P' + loc[:5], **fields)


def road(seconds, distance, via):
    return dict(cost=dict(duration=str(seconds), tolls='7'), distance=str(distance),
                steps=[dict(road_name=via, instruction='经过' + via, polyline='116.4,39.9;116.5,39.8')])


def bus(seconds, walk=330):
    line = dict(name='地铁1号线(始发--终点)', departure_stop={'name': '东'}, arrival_stop={'name': '西'},
                via_num='2', polyline='116.4,39.9;116.5,39.8')
    return dict(cost=dict(duration=str(seconds), transit_fee='3'), distance='3800',
                segments=[dict(walking=dict(distance=str(walk), cost=dict(duration='200'),
                                            steps=[dict(polyline='116.1,39.9;116.4,39.9')]),
                               entrance={'name': 'A口'}, bus={'buslines': [line]}, exit={'name': 'B口'}),
                          dict(walking=dict(distance='70', duration='60',
                                            steps=[dict(polyline='116.5,39.8;116.6,39.9')]), bus=[])])


class AmapTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.requests = []
        self.pois = {'故宫博物院': [poi('故宫博物院', '116.1,39.9')], '景山公园': [poi('景山公园', '116.6,39.9')]}
        self.routes = {'integrated': {'transits': [bus(1200)]},
                       'walking': {'paths': [road(2000, 2500, '步道')]},
                       'driving': {'paths': [road(600, 3000, '北街'), road(650, 3500, '南街')], 'taxi_cost': '15.5'}}
        self.enterContext(patch.dict(os.environ, AMAP_WEB_SERVICE_KEY='fake-local-secret'))
        self.enterContext(patch.object(amap, '_INTERVAL', 0))
        client_class = httpx.AsyncClient
        self.enterContext(patch.object(httpx, 'AsyncClient', side_effect=lambda **kw:
            client_class(transport=httpx.MockTransport(self.respond), **kw)))

    def respond(self, request):
        url = request.url
        self.assertEqual(url.host, 'restapi.amap.com')
        self.assertEqual(url.params['key'], 'fake-local-secret')
        self.requests.append(url)
        if url.path == '/v5/place/text':
            self.assertEqual(url.params['city_limit'], 'true')
            data = {'pois': self.pois[url.params['keywords']]}
        else:
            mode = url.path.split('/')[-1]
            if mode == 'integrated':
                self.assertEqual(url.path, '/v5/direction/transit/integrated')
                self.assertEqual(url.params['city1'], '010')
                self.assertEqual(url.params['city2'], '010')
            self.assertIn('cost', url.params['show_fields'])
            self.assertIn('polyline', url.params['show_fields'])
            data = {'route': self.routes[mode]}
        return httpx.Response(200, json={'status': '1', **data})

    async def query(self):
        return await amap.segment('北京', '故宫', '景山公园')

    async def test_choices_keep_direction_fares_walks_and_steps(self):
        self.routes['integrated']['transits'].append(bus(1340, walk=260))
        with self.assertNoLogs('httpx', logging.INFO):
            result = await self.query()
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(len(self.requests), 5)
        self.assertNotIn('fake-local-secret', str(result))
        self.assertEqual(result['points'][0]['coordType'], 'gcj02')
        self.assertEqual(result['points'][0]['name'], '故宫博物院')
        options = result['options']
        self.assertEqual(len([o for o in options if o['mode'] == 'driving']), 2)
        self.assertEqual(len([o for o in options if o['mode'] == 'transit']), 2)
        best = options[result['recommended']]
        self.assertEqual((best['mode'], best['seconds'], best['cost']), ('transit', 1200, 3))
        self.assertEqual((best['walkMeters'], best['walkSeconds'], best['transfers']), (400, 260, 0))
        for text in ('A口', 'B口', '东', '西', '地铁1号线'):
            self.assertIn(text, ''.join(best['steps']))
        self.assertEqual(best['polyline'][0], [116.1, 39.9])
        self.assertEqual(best['polyline'][-1], [116.6, 39.9])
        self.assertEqual(next(o for o in options if o['mode'] == 'taxi')['cost'], 15.5)
        self.assertNotIn('cost', next(o for o in options if o['mode'] == 'driving'))

    async def test_prefer_short_walk(self):
        self.routes['walking']['paths'].insert(0, road(300, 400, '近道'))
        result = await self.query()
        self.assertEqual(result['options'][result['recommended']]['mode'], 'walking')

    async def test_taxi_if_bus_much_slower_no_made_up_fare(self):
        self.routes['integrated']['transits'] = [bus(3000)]
        del self.routes['driving']['taxi_cost']
        result = await self.query()
        best = result['options'][result['recommended']]
        self.assertEqual(best['mode'], 'taxi')
        self.assertNotIn('cost', best)
        self.assertIn('40', result['reason'])

    async def test_consider_all_transits_before_suggesting_taxi(self):
        self.routes['integrated']['transits'] = [bus(3200), bus(1050, walk=1800), bus(1190, walk=200)]
        result = await self.query()
        best = result['options'][result['recommended']]
        self.assertEqual((best['mode'], best['seconds']), ('transit', 1190))

    async def test_transit_segment_fare_and_route_taxi_estimate_are_distinct(self):
        del self.routes['driving']['taxi_cost']
        self.routes['integrated']['cost'] = dict(taxi_fee='21.6')
        path = self.routes['integrated']['transits'][0]
        del path['cost']['transit_fee']
        path['segments'][0]['cost'] = dict(transit_fee='4')
        result = await self.query()
        fees = {o['mode']: o.get('cost') for o in result['options']}
        self.assertEqual(fees, {'transit': 4, 'walking': None, 'taxi': 21.6, 'driving': None})

    async def test_taxi_field_on_walking_path_never_becomes_a_walking_charge(self):
        del self.routes['driving']['taxi_cost']
        self.routes['walking']['paths'][0]['cost']['taxi'] = '18'
        result = await self.query()
        self.assertEqual(next(o for o in result['options'] if o['mode'] == 'taxi')['cost'], 18)
        self.assertNotIn('cost', next(o for o in result['options'] if o['mode'] == 'walking'))

    async def test_missing_routes_do_not_turn_into_zero_cost_trips(self):
        self.routes['integrated']['transits'] = [{'cost': [], 'segments': []}, bus(0)]
        self.routes['walking']['paths'] = [road('NaN', 300, '路')]
        result = await self.query()
        self.assertEqual(result['status'], 'partial')
        self.assertEqual({o['mode'] for o in result['options']}, {'taxi', 'driving'})
        self.assertTrue(result['issues'])

    async def test_partial_transfers_are_not_advertised_as_a_direct_bus(self):
        for incomplete in [None, {}, {'bus': {'buslines': []}}, {'bus': {'unexpected': True}}]:
            path = bus(900)
            path['segments'].insert(1, incomplete)
            self.assertIsNone(amap._transit(path))

    async def test_generic_area_label_does_not_hide_the_same_named_sight(self):
        name = '什刹海'
        self.pois[name] = [poi(name, '116.4,39.9', typecode='190700'), poi(name, '116.5,39.9', typecode='110202')]
        result = await amap.segment('北京', '故宫', name)
        self.assertEqual(result['points'][1]['lng'], 116.5)
        self.pois[name].append(poi(name, '116.6,39.9', typecode='110202'))
        self.assertEqual((await amap.segment('北京', '故宫', name))['status'], 'unavailable')

    async def test_museum_branches_require_a_choice_and_filter_out_parking(self):
        names = ['深圳博物馆金田路馆', '深圳博物馆同心路馆']
        self.pois['深圳博物馆'] = [dict(poi(name,'114.1,22.5'),cityname='深圳市',typecode=category)
                              for name,category in [(names[0],'140100'),(names[1],'140100'),
                                                    ('深圳博物馆停车场','150900')]]
        result = await amap.segment('深圳','深圳博物馆','深圳湾公园')
        self.assertEqual(result['placeChoices'], {'index':0,'names':names})
        self.assertFalse(result['options'])
        self.assertEqual(len(self.requests), 1)

    async def test_manting_uses_the_scenic_area_in_the_right_city(self):
        for name, coord in [('告庄西双景','100.8,22.0'), ('曼听御花园景区','100.77,22.0')]:
            self.pois[name] = [dict(poi(name,coord),cityname='西双版纳傣族自治州')]
        result = await amap.segment('西双版纳','告庄西双景','曼听公园')
        self.assertEqual(result['points'][1]['name'], '曼听御花园景区')
        self.assertEqual(result['stops'][1], '曼听公园')

    async def test_city_and_ambiguous_place_checks_stop_lookup(self):
        other = dict(self.pois['景山公园'][0], cityname='南京市')
        self.pois['景山公园'] = [other, dict(other, cityname='北京市', name='景山公园酒店'),
                             dict(other, cityname='北京市', type='交通设施服务;公交车站;公交车站相关')]
        result = await self.query()
        self.assertFalse(result['options'])
        self.assertIn('景山公园', str(result['issues']))
        self.assertTrue(all(r.path == '/v5/place/text' for r in self.requests))

    async def test_invalid_intent_and_missing_key_never_call_map(self):
        result = await amap.segment('西双版纳', '曼听公园', '返回市区休整')
        self.assertEqual(result['status'], 'unavailable')
        os.environ.pop('AMAP_WEB_SERVICE_KEY')
        self.assertEqual((await self.query())['status'], 'unavailable')
        self.assertFalse(self.requests)

    async def test_rate_limit_response_and_logs_never_echo_private_urls(self):
        self.respond = lambda r: httpx.Response(200, json={'status': '0', 'infocode': '10014', 'info': str(r.url)})
        with self.assertNoLogs('httpx', logging.INFO):
            result = await self.query()
        self.assertEqual(result['status'], 'unavailable')
        self.assertNotIn('fake-local-secret', str(result))
        self.assertIn('频繁', str(result['issues']))
