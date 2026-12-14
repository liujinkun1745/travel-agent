import json
import os
import asyncio
import sys
import subprocess
import unittest
from decimal import Decimal
from uuid import UUID
from unittest.mock import patch

os.environ.setdefault('DEEPSEEK_API_KEY', 'test-not-real')
from fastapi.testclient import TestClient


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'AGENT_INTERNAL_TOKEN': 'unit-secret'})
        self.env.start()
        import server
        self.server = server
        self.client = TestClient(server.app)
        self.headers = {'X-Agent-Token': 'unit-secret'}

    def tearDown(self):
        self.client.close()
        self.env.stop()

    def events(self, response):
        return [json.loads(line[6:], parse_float=Decimal) for line in response.text.splitlines() if line.startswith('data: ')]

    def test_all_agent_routes_require_internal_token(self):
        for path in ['/agent/chat', '/agent/plan', '/agent/plan/stream', '/agent/stats', '/agent/history/x', '/agent/routes', '/agent/budget']:
            method = self.client.get if path.endswith('/stats') or '/history/' in path else self.client.post
            for headers in [{}, {'X-Agent-Token': 'wrong'}]:
                with self.subTest(path=path, headers=headers):
                    self.assertEqual(method(path, headers=headers).status_code, 401)
        self.assertEqual(self.client.get('/health').status_code, 200)

    def test_reprice_leg_only_uses_local_math(self):
        day = dict(stops=[dict(spot=name, ticket='免费') for name in ['甲', '乙', '丙']],
                   legs=[dict(mode='transit', cost=2.50), dict(mode='walking', cost=None)])
        data = dict(city='都江堰', budget=3000, budgetOptions=dict(people=2, rooms=1, tier='comfort'), days=[day])
        with patch.object(self.server.travel_agent, '_new_client', side_effect=AssertionError), \
                patch.object(self.server, 'segment', side_effect=AssertionError):
            def estimate():
                response = self.client.post('/agent/budget', json=data, headers=self.headers)
                self.assertEqual(response.status_code, 200)
                return response.json()
            before = estimate()
            self.assertEqual(before['budgetBreakdown']['transportation'], 5)
            self.assertEqual(before['budgetLimit'], 3000)
            day['legs'][0] = dict(mode='taxi', cost=19.5)
            self.assertEqual(estimate()['totalBudget'] - before['totalBudget'], 14.5)
            day['legs'][0]['cost'] = -1
            self.assertEqual(self.client.post('/agent/budget', json=data, headers=self.headers).status_code, 422)

    def test_route_review_requires_three_stops_and_passes_optional_constraints(self):
        valid = {'city':'北京', 'stops':['故宫', '景山', '什刹海'], 'base':'北京饭店', 'mode':'driving', 'locked':[1]}
        with patch.object(self.server, 'review_route', return_value={'status':'partial','mode':'driving'}) as route:
            for changes in [dict(stops=['故宫']), dict(locked=[0,0]), dict(locked=[3]), dict(mode='fly')]:
                response = self.client.post('/agent/routes', json={**valid, **changes}, headers=self.headers)
                self.assertEqual(response.status_code, 422)
            response = self.client.post('/agent/routes', json=valid, headers=self.headers)
            self.assertEqual(response.json()['status'], 'partial')
            route.assert_awaited_once_with(**valid)

    def test_auto_route_accepts_one_distinct_pair_and_never_falls_back_to_another_provider(self):
        valid = dict(city='深圳', stops=['莲花山公园', '深圳博物馆'], mode='auto')
        with patch.dict(os.environ, {'TRAVEL_MAP_PROVIDER': ''}), \
                patch.object(self.server, 'segment', return_value={'provider': 'amap'}) as segment, \
                patch.object(self.server, 'review_route') as day:
            for change in [dict(mode='walking'), dict(locked=[0]), dict(base='酒店'),
                           dict(stops=['相同地点', ' 相同地点 ']), dict(stops=['甲','乙','丙'])]:
                response = self.client.post('/agent/routes', json={**valid, **change}, headers=self.headers)
                self.assertEqual(response.status_code, 422)
            response = self.client.post('/agent/routes', json=valid, headers=self.headers)
            self.assertEqual(response.json()['provider'], 'amap')
            with patch.dict(os.environ, {'TRAVEL_MAP_PROVIDER':'off'}):
                response = self.client.post('/agent/routes', json=valid, headers=self.headers)
                self.assertEqual(response.status_code, 503)
            segment.assert_awaited_once_with('深圳', '莲花山公园', '深圳博物馆')
            day.assert_not_awaited()

    def test_health_does_not_claim_model_connectivity(self):
        data = self.client.get('/health').json()
        self.assertEqual(data['status'], 'degraded')
        self.assertEqual(data['model']['status'], 'unverified')
        self.assertIn('index', data['rag'])

    def test_history_validation_and_empty_message(self):
        for body in [{'message': ' '}, {'message': 'x', 'history': [{'role': 'system', 'content': 'x'}]},
                     {'message': 'x', 'history': [{'role': 'user', 'content': 'x'}] * 21}]:
            self.assertEqual(self.client.post('/agent/chat', json=body, headers=self.headers).status_code, 422)
        self.assertEqual(self.client.get('/agent/history/x', headers=self.headers).status_code, 410)

    def test_chat_error_has_one_terminal_and_no_done(self):
        from agents.base_agent import AgentError
        async def failing(*args, **kwargs):
            yield 'partial'
            raise AgentError('failed', 'provider_error')
        with patch.object(self.server.chat_agent, 'chat_stream', failing):
            events = self.events(self.client.post('/agent/chat', json={'message': 'hello'}, headers=self.headers))
        self.assertEqual([e['type'] for e in events], ['chunk', 'error'])
        self.assertEqual(events[-1]['code'], 'provider_error')

    def test_plan_request_ids_are_uuids_and_money_is_numeric(self):
        ids = []
        async def plan(**kwargs):
            ids.append(kwargs['session_id'])
            return {'success': True, 'totalBudget': Decimal('100.01')}
        with patch.object(self.server.travel_agent, 'plan', plan):
            for _ in range(2):
                response = self.client.post('/agent/plan', headers=self.headers, json={'city': '北京', 'days': 1, 'budget': 100.01})
                self.assertEqual(response.status_code, 200)
                data = json.loads(response.text, parse_float=Decimal)
                self.assertEqual(data['totalBudget'], Decimal('100.01'))
                self.assertEqual(str(UUID(data['request_id'])), data['request_id'])
        self.assertNotEqual(ids[0], ids[1])

    def test_plan_stream_has_one_result_or_one_error_terminal(self):
        async def result(**kwargs):
            yield {'type': 'progress', 'message': 'working'}
            yield {'type': 'result', 'data': {'success': True, 'totalBudget': Decimal('100.01')}}
            raise RuntimeError('must not execute after terminal')
        async def invalid(**kwargs):
            yield {'type': 'progress', 'message': 'working'}
        for source, expected in [(result, ['progress', 'result']), (invalid, ['progress', 'error'])]:
            with patch.object(self.server.travel_agent, 'plan_stream', source):
                events = self.events(self.client.post('/agent/plan/stream', headers=self.headers,
                    json={'city': '北京', 'days': 1, 'budget': 100.01}))
            self.assertEqual([event['type'] for event in events], expected)
            if expected[-1] == 'error':
                self.assertEqual(events[-1]['code'], 'invalid_stream')

    def test_missing_internal_token_configuration_is_rejected(self):
        with patch.dict(os.environ, {'AGENT_INTERNAL_TOKEN': ''}):
            self.assertEqual(self.client.get('/agent/stats', headers=self.headers).status_code, 503)

    def test_insufficient_budget_is_stable_client_error_for_both_plan_routes(self):
        body = {'city': '北京', 'days': 3, 'budget': 100}
        response = self.client.post('/agent/plan', json=body, headers=self.headers)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()['code'], 'budget_insufficient')
        events = self.events(self.client.post('/agent/plan/stream', json=body, headers=self.headers))
        self.assertEqual([event['type'] for event in events], ['error'])
        self.assertEqual(events[0]['code'], 'budget_insufficient')


class RAGTests(unittest.TestCase):
    def test_missing_model_cache_degrades_without_loading_or_creating_index(self):
        from rag.chroma_store import TravelRAGStore
        store = TravelRAGStore(persist_path='tests/nonexistent-index')
        stats = store.get_stats()
        self.assertEqual(stats['status'], 'degraded')
        self.assertNotEqual(stats['model'], 'ready')
        self.assertEqual(stats['index'], 'missing')
        self.assertEqual(store.search('北京'), [])
        self.assertFalse(os.path.exists('tests/nonexistent-index'))


class RAGCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_deadline_kills_and_reaps_optional_rag_process(self):
        from rag.chroma_store import TravelRAGStore
        from agents.base_agent import RequestControl, AgentError
        store = TravelRAGStore()
        real_spawn = subprocess.Popen
        processes = []
        def slow_worker(*args, **kwargs):
            process = real_spawn([sys.executable, '-B', '-c', 'import time; time.sleep(10)'], **kwargs)
            processes.append(process)
            return process
        with patch.object(store, 'get_stats', return_value={'status': 'unverified'}), patch('subprocess.Popen', slow_worker):
            with self.assertRaises(AgentError) as error:
                await store.retrieve('query', RequestControl(timeout=.2))
        self.assertEqual(error.exception.code, 'deadline_exceeded')
        self.assertEqual(len(processes), 1)
        self.assertIsNotNone(processes[0].returncode)

    async def test_cancellation_kills_and_reaps_optional_rag_process(self):
        from rag.chroma_store import TravelRAGStore
        from agents.base_agent import RequestControl
        store, ready, processes = TravelRAGStore(), asyncio.Event(), []
        real_spawn = subprocess.Popen
        def slow_worker(*args, **kwargs):
            process = real_spawn([sys.executable, '-B', '-c', 'import time; time.sleep(10)'], **kwargs)
            processes.append(process)
            ready.set()
            return process
        with patch.object(store, 'get_stats', return_value={'status': 'unverified'}), patch('subprocess.Popen', slow_worker):
            task = asyncio.create_task(store.retrieve('query', RequestControl()))
            await ready.wait()
            # Let communicate start after the spawn coroutine hands back the process.
            await asyncio.sleep(.01)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertIsNotNone(processes[0].returncode)


if __name__ == '__main__':
    unittest.main()
