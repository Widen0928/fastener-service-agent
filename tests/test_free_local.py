import unittest
from unittest.mock import patch
from model_config import config,options
class FreeLocalTests(unittest.TestCase):
    def test_refuses_paid_endpoint(self):
        with patch.dict('os.environ',{'FREE_MODEL_ONLY':'1','LLM_PROVIDER':'deepseek','LLM_BASE_URL':'https://api.deepseek.com'}):
            with self.assertRaises(ValueError):config()
    def test_local_and_docker_are_accepted(self):
        for base in ['http://127.0.0.1:11434/v1','http://ollama:11434/v1']:
            with patch.dict('os.environ',{'FREE_MODEL_ONLY':'1','LLM_PROVIDER':'ollama','LLM_BASE_URL':base,'LLM_API_KEY':'do-not-forward-cloud-key'}):
                c=config();self.assertTrue(c['ready']);self.assertEqual(c['key'],'local-no-key')
                self.assertEqual(options(c)['reasoning_effort'],'none')
