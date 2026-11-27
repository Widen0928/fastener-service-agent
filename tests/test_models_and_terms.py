import json,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import httpx
from service import Store,Engine
from model_config import config,options
class ModelTests(unittest.TestCase):
    def test_local_no_key(self):
        with patch.dict('os.environ',{'LLM_PROVIDER':'ollama','LLM_API_KEY':'','LLM_BASE_URL':'http://127.0.0.1:11434/v1'}):
            c=config();self.assertTrue(c['ready']);self.assertTrue(c['local'])
    def test_deepseek_needs_key(self):
        with patch.dict('os.environ',{'LLM_PROVIDER':'deepseek','LLM_API_KEY':'','LLM_BASE_URL':'https://api.deepseek.com'}):
            c=config();self.assertFalse(c['ready']);self.assertEqual(options(c)['thinking']['type'],'disabled')
    def test_rag_without_tool_call_support(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(Path(tmp)/'db')
            def post(client,url,**kwargs):
                self.assertNotIn('tools',kwargs['json'])
                return httpx.Response(200,json={'choices':[{'message':{'content':'先核对原始资料[1]。'}}],'usage':{'total_tokens':123}},request=httpx.Request('POST',url))
            with patch.dict('os.environ',{'LLM_PROVIDER':'compatible','LLM_API_KEY':'mock'}),patch('httpx.Client.post',post):
                result=Engine(s).ask('E03','P100',mode='rag')
            self.assertIn('[1]',result['answer']);self.assertTrue(result['citations'])
    def test_website_and_terminology(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(Path(tmp)/'db')
            hits=s.retrieve('离合器干式湿式区别','PRESS',top_k=10)
            self.assertTrue(any(h.get('knowledge_kind')=='official_website_summary' for h in hits))
            terms=s.retrieve('每分钟冲次是什么意思','PRESS',top_k=5)
            self.assertTrue(any(h.get('title')=='行程次数' for h in terms))

    def test_paid_pilot_requires_explicit_official_configuration(self):
        from model_config import pilot_allowed
        c={'provider':'deepseek','base':'https://api.deepseek.com','ready':True,'free_only':False,'local':False}
        with patch.dict('os.environ',{'PILOT_ALLOW_PAID_MODEL':'0'}):self.assertFalse(pilot_allowed(c))
        with patch.dict('os.environ',{'PILOT_ALLOW_PAID_MODEL':'1'}):
            self.assertTrue(pilot_allowed(c))
            self.assertFalse(pilot_allowed({**c,'base':'https://other.example'}))
            self.assertFalse(pilot_allowed({**c,'ready':False}))
