import tempfile,unittest
from pathlib import Path
from service import Store,contextual_query
from pilot_dialogue import plan
class ConversationTests(unittest.TestCase):
    def test_unknown_model_never_blocks_startup_fault(self):
        q='我想知道为什么开机没反应，是不是气压的问题，还是水压'
        d=plan(q,[]);self.assertEqual(d['intent'],'fault');self.assertNotIn('clarification',d)
        history=[{'question':q,'answer':'屏幕亮不亮？','result':{'dialogue':d}}]
        unknown='我也不清楚什么型号，你给我大概说明一下'
        next_d=plan(unknown,history)
        self.assertEqual(next_d['facts']['model_status'],'unknown')
        self.assertEqual(next_d['intent'],'fault');self.assertNotIn('clarification',next_d)
        history.append({'question':unknown,'answer':'不知道型号也可以','result':{'dialogue':next_d}})
        next_d=plan('屏幕是亮的',history)
        self.assertEqual(next_d['facts']['model_status'],'unknown')
        self.assertIn('开机没反应',contextual_query('屏幕是亮的',history))
        self.assertNotIn('model_status',plan('换台，是另一台设备',history)['facts'])
    def test_full_transcript_and_user_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(Path(tmp)/'test.db')
            for i in range(9):s.remember('owner-a:thread','CONSULTATION','',str(i),'answer',{'answer':'answer'})
            s.remember('owner-b:thread','CONSULTATION','','private','answer')
            self.assertEqual(len(s.history('owner-a:thread','CONSULTATION','')),6)
            self.assertEqual(len(s.transcript('owner-a:thread','CONSULTATION')),9)
            rows=s.conversation_list('owner-a:','CONSULTATION')
            self.assertEqual(rows,[{'id':'thread','title':'0','turns':9}])
    def test_cross_brand_reference_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=Store(Path(tmp)/'test.db')
            hits=s.retrieve('过载保护油泵一直工作不停','PRESS',8)
            ref=next(h for h in hits if h.get('brand')=='AIDA')
            self.assertIn('其他品牌',ref['scope'])
            self.assertIn('aida',ref['source_url'])
    def test_empty_retrieval_still_uses_model_and_carries_unknown_state(self):
        from unittest.mock import patch
        import os
        from service import Engine
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'test.db')
            history=[{'question':'开机没反应','answer':'屏幕亮吗？','result':{'dialogue':{'intent':'fault','facts':{'model_status':'unknown','symptom':'开机没反应'}}}}]
            def generated(client,config,messages,tools=None):
                import json
                content=json.dumps(messages,ensure_ascii=False)
                self.assertIn('unknown',content);self.assertIn('开机没反应',content)
                self.assertIn('屏幕亮着',content);self.assertIn('不反复索要型号',content)
                return {'choices':[{'message':{'content':'屏幕亮说明并非整机完全没电。主电机有没有声音？'}}]}
            with patch.dict(os.environ,{'LLM_PROVIDER':'compatible','LLM_API_KEY':'mock'}),patch.object(store,'retrieve',return_value=[]),patch('service.chat',side_effect=generated) as call:
                reply=Engine(store).ask('屏幕亮着','PRESS',mode='rag',history=history)
            call.assert_called_once();self.assertIn('主电机',reply['answer']);self.assertEqual(reply['citations'],[])
