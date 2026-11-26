import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from service import Store, Engine

class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.s=Store(Path(self.tmp.name)/"test.db")
    def tearDown(self): self.tmp.cleanup()
    def test_models(self):
        for model,word in [("P100","滤网"),("P200","传感器")]:
            hits=self.s.retrieve("E03",model)
            self.assertTrue(hits)
            self.assertTrue(all(h["model"]==model for h in hits))
            self.assertIn(word,hits[0]["text"])
    def test_no_answer(self): self.assertEqual(self.s.retrieve("E99", "P100"),[])
    def test_update_document(self):
        self.s.ingest("custom.md","P300",[(1,"P300 E07 风扇异常，需要停机检查。")])
        self.s.ingest("custom.md","P300",[(1,"P300 E08 电源异常，需要停机检查。")])
        self.assertEqual(len(self.s.chunks("P300")),1)
        self.assertEqual(self.s.retrieve("E07","P300"),[])
        self.assertTrue(self.s.retrieve("E08","P300"))
    def test_model_mismatch(self):
        with self.assertRaises(ValueError): Engine(self.s).ask("E03","P200","DEV-001")
    def test_confirmation_idempotency(self):
        d=Engine(self.s).ask("E03 帮我报修","P100","DEV-001")
        self.assertEqual(self.s.jobs(),[])
        a=self.s.confirm(d["proposal"]["id"])
        self.assertEqual(a,self.s.confirm(d["proposal"]["id"]))
        self.assertEqual(len(self.s.jobs()),1)
    def test_persistence(self):
        p=self.s.propose("DEV-001","报修")
        self.s.confirm(p["id"])
        self.assertEqual(len(Store(self.s.path).jobs()),1)
    def test_invalid_device(self):
        d=Engine(self.s).ask("报修","P100","BAD")
        self.assertIsNone(d["proposal"])
    def test_mock_llm_tool_loop(self):
        replies=[{"choices":[{"message":{"role":"assistant","content":None,"tool_calls":[
          {"id":"c1","type":"function","function":{"name":"search_manual","arguments":json.dumps({"query":"E03"})}},
          {"id":"c2","type":"function","function":{"name":"prepare_ticket","arguments":"{}"}}]}}]},
          {"choices":[{"message":{"role":"assistant","content":"滤网堵塞，已准备待确认工单。"}}]}]
        def fake_post(client,url,**kwargs):
            return httpx.Response(200,json=replies.pop(0),request=httpx.Request("POST",url))
        with patch.dict("os.environ",{"LLM_API_KEY":"test-not-real"}),patch("httpx.Client.post",fake_post):
            d=Engine(self.s).ask("E03 帮我报修","P100","DEV-001","llm")
        self.assertTrue(d["citations"])
        self.assertTrue(d["proposal"])
        self.assertEqual(self.s.jobs(),[])

    def test_diagnostic_tool_retains_citation(self):
        replies=[{"choices":[{"message":{"content":None,"tool_calls":[
            {"id":"guide1","type":"function","function":{"name":"get_diagnostic_guide","arguments":json.dumps({"issue_id":"cold-heading-1"})}}]}}]},
            {"choices":[{"message":{"content":"先核对料批与裂纹位置。"}}]}]
        def post(client,url,**kwargs):
            return httpx.Response(200,json=replies.pop(0),request=httpx.Request("POST",url))
        with patch.dict("os.environ",{"LLM_PROVIDER":"compatible","LLM_API_KEY":"mock"}),patch("httpx.Client.post",post):
            reply=Engine(self.s).ask("头部开裂","COLD-HEADING",mode="llm")
        self.assertTrue(reply["citations"])
        self.assertEqual(reply["citations"][0]["issue_id"],"cold-heading-1")
        self.assertEqual(reply["citations"][0]["retrieval_method"],"direct_diagnostic_guide")

    def test_fault_agent_recovers_when_it_only_looks_up_asset(self):
        replies=[{'choices':[{'message':{'content':None,'tool_calls':[
            {'id':'asset','function':{'name':'lookup_device','arguments':'{}'}}]}}]},
            {'choices':[{'message':{'content':'请提供编号'}}]},
            {'choices':[{'message':{'content':'先核对裂纹位置和料批。'}}]}]
        def post(client,url,**kwargs):
            return httpx.Response(200,json=replies.pop(0),request=httpx.Request('POST',url))
        with patch.dict('os.environ',{'LLM_PROVIDER':'compatible','LLM_API_KEY':'mock'}),patch('httpx.Client.post',post):
            reply=Engine(self.s).ask('冷镦头部开裂','COLD-HEADING',mode='llm')
        self.assertTrue(reply['citations'])
        self.assertIn('料批',reply['answer'])
        self.assertTrue(any(t.get('reason') for t in reply['trace']))
