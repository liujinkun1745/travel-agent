import os
import unittest
from pathlib import Path

import start_deepseek


class DeepSeekStartupTests(unittest.TestCase):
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
