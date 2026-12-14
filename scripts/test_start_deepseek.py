import os
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

import start_deepseek


class DeepSeekStartupTests(unittest.TestCase):
    def test_amap_secrets_are_only_sent_to_the_expected_process(self):
        with patch.object(Path, 'is_file', return_value=True), patch.object(Path, 'read_text',
                return_value='{"webServiceKey":"serverkey","jsKey":"browserkey","securityJsCode":"privatecode"}'):
            config = start_deepseek.amap_settings(Path.cwd())
        env = dict(config, AGENT_INTERNAL_TOKEN='agent', JWT_SECRET='jwt', DEEPSEEK_API_KEY='model')
        node = start_deepseek.child_environment(env, 'frontend')
        self.assertEqual(node, {'AMAP_JS_KEY': 'browserkey', 'AMAP_SECURITY_JS_CODE': 'privatecode',
                                'TRAVEL_AMAP_ENABLED': '1'})
        java = start_deepseek.child_environment(env, 'java')
        self.assertEqual(java, {'JWT_SECRET':'jwt','AGENT_INTERNAL_TOKEN':'agent'})
        agent = start_deepseek.child_environment(env, 'agent')
        self.assertEqual(agent['AMAP_WEB_SERVICE_KEY'], 'serverkey')
        self.assertNotIn('AMAP_SECURITY_JS_CODE', agent)
        self.assertNotIn('AMAP_JS_KEY', agent)
        self.assertEqual(start_deepseek.child_environment({**env,'TRAVEL_MAP_PROVIDER':'off'}, 'frontend')['TRAVEL_AMAP_ENABLED'], '0')

    def test_amap_validation_does_not_echo_keys_and_allows_web_service_only(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(Path, 'is_file', return_value=True), \
                patch.object(Path, 'read_text') as read:
            read.return_value = '{"webServiceKey":"private"}'
            self.assertEqual(start_deepseek.amap_settings(Path.cwd())['AMAP_JS_KEY'], '')
            for invalid in ['{"webServiceKey":"private"', '{"webServiceKey":"private","jsKey":"client"}',
                            '{"webServiceKey":"private","jsKey":"private","securityJsCode":"security"}']:
                read.return_value = invalid
                with self.assertRaises(ValueError) as result:
                    start_deepseek.amap_settings(Path.cwd())
                self.assertNotIn('private', str(result.exception))

    def test_persistent_preview_uses_separate_file_and_never_drops_saved_plans(self):
        options = start_deepseek.preview_database(persist=True)
        self.assertIn('--spring.datasource.url=jdbc:h2:file:./travel-server-java/data/preview/traveldb;MODE=MySQL', options)
        self.assertIn('--spring.jpa.hibernate.ddl-auto=update', options)
        self.assertTrue(any('jdbc:h2:mem:' in value for value in start_deepseek.preview_database(persist=False)))

    def test_preview_uses_interpreter_packages_instead_of_old_test_dependencies(self):
        with patch.dict(os.environ, {'PYTHONPATH': 'stale-packages'}):
            environment = start_deepseek.build_environment(Path.cwd(), {'apiKey': 'fake', 'model': 'fake'})
        self.assertIsNone(environment.get('PYTHONPATH'))
        self.assertEqual(environment['PYTHONNOUSERSITE'], '1')

    def test_missing_dependencies_stop_startup_before_child_services_launch(self):
        self.assertFalse(start_deepseek.agent_ready(sys.executable, Path(__file__).parent,
                                                  dict(os.environ, PYTHONPATH='')))

    def test_missing_or_mock_key_is_rejected_without_echoing_it(self):
        for key in ['', 'local-mock-only', 'YOUR_API_KEY']:
            with self.subTest(key=bool(key)), self.assertRaisesRegex(ValueError, 'apiKey'):
                start_deepseek.validate_settings({'apiKey': key})

    def test_real_mode_uses_separate_official_model_and_agent_addresses(self):
        settings = start_deepseek.validate_settings({'apiKey': 'private-test-fixture', 'model': 'deepseek-flash'})
        root = Path(__file__).resolve().parents[1]
        environment = start_deepseek.build_environment(root, settings)
        self.assertEqual(environment['AGENT_BASE_URL'], 'https://api.deepseek.com/v1')
        self.assertEqual(environment['AGENT_SERVICE_URL'], 'http://127.0.0.1:15000')
        self.assertEqual(environment['DEEPSEEK_API_KEY'], 'private-test-fixture')
        self.assertEqual(environment['AGENT_MODEL'], 'deepseek-flash')
        self.assertEqual(environment['SSLKEYLOGFILE'], '')
        self.assertEqual(environment['TEMP'], str(root / '.cache' / 'deepseek-preview' / 'tmp'))
        self.assertNotEqual(environment['AGENT_INTERNAL_TOKEN'], 'browser-test-internal-token')

    def test_child_environment_does_not_mutate_parent_or_preserve_other_provider_key(self):
        before = dict(os.environ)
        environment = start_deepseek.build_environment(Path(__file__).resolve().parents[1], {'apiKey': 'private-test-fixture', 'model': 'deepseek-flash'})
        self.assertEqual(dict(os.environ), before)
        self.assertNotIn('SILICONFLOW_API_KEY', environment)


if __name__ == '__main__':
    unittest.main()
