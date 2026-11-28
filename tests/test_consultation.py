import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from consultation import handoff,notify_feedback
from service import Store
class ConsultationTests(unittest.TestCase):
    def test_warranty_never_invents_eligibility_or_phone(self):
        with patch.dict(os.environ,{'SERVICE_PHONE':''}):
            answer=handoff('保修多久？')
        self.assertIn('合同',answer);self.assertIn('尚未配置',answer);self.assertNotIn('一年',answer)
        self.assertIsNone(handoff('LFU参数在哪页'))
    def test_unconfigured_email_does_not_claim_delivery(self):
        with patch.dict(os.environ,{'FEEDBACK_SMTP_HOST':''}):
            self.assertEqual(notify_feedback('a','问题','备注'),'not_configured')
    def test_shared_upload_is_retrievable_across_internal_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'test.db')
            store.ingest('用户维修记录.txt','SHARED',[(1,'独特测试症状 紫色指示灯闪烁仅为测试记录')])
            for scope in ['PRESS','LAIFU-CATALOG']:
                hits=store.retrieve('独特测试症状 紫色指示灯闪烁',scope)
                self.assertTrue(any(h['source']=='用户维修记录.txt' for h in hits))
    def test_arithmetic_and_open_questions_are_model_conversations(self):
        from pilot_dialogue import plan
        for q in ['1+1是多少','一加一等于多少','你叫什么名字？']:
            d=plan(q,[]);self.assertEqual(d['intent'],'general');self.assertNotIn('clarification',d)
        history=[{'question':'冲床报警','answer':'型号呢？','result':{'dialogue':{'intent':'fault'}}}]
        self.assertEqual(plan('1+1是多少',history)['intent'],'general')
    def test_general_chat_calls_configured_model_without_fake_sources(self):
        from consultation import general_chat
        with patch.dict(os.environ,{'LLM_PROVIDER':'compatible','LLM_API_KEY':'mock'}),patch('model_client.chat',return_value={'choices':[{'message':{'content':'1+1=2。'}}]}) as call:
            reply=general_chat('1+1是多少',[])
        call.assert_called_once();self.assertIn('2',reply['answer']);self.assertEqual(reply['citations'],[])
    def test_title_only_retrieval_falls_back_to_model(self):
        from service import Store,Engine
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'db')
            index={'id':'index','source':'wechat-index:test','page':1,'text':'仅有标题','title':'黄油教程','knowledge_kind':'official_article_index_only','source_url':'https://example.com/article'}
            with patch.dict(os.environ,{'LLM_PROVIDER':'compatible','LLM_API_KEY':'mock'}),patch.object(store,'retrieve',return_value=[index]),patch('service.chat',return_value={'choices':[{'message':{'content':'黄油通常指润滑脂，具体牌号需要对应手册。'}}]}) as call:
                result=Engine(store).ask('黄油是什么','PRESS',mode='rag')
            call.assert_called_once();self.assertIn('润滑脂',result['answer'])
            self.assertEqual(result['citations'][0]['knowledge_kind'],'official_article_index_only')

    def test_insufficient_fault_offers_configured_human_contact(self):
        from consultation import offer_handoff
        with patch.dict(os.environ,{'SERVICE_PHONE':'test-contact'}):
            result=offer_handoff({'answer':'需要核对','trace':[]},{'intent':'fault'},True)
        self.assertIn('test-contact',result['answer'])
        self.assertIn('未自动接通',result['answer'])
        result=offer_handoff({'answer':'你好'},{'intent':'general'},True)
        self.assertEqual(result['answer'],'你好')
