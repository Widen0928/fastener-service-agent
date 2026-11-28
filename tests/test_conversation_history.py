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
    def test_purchase_question_and_model_only_reply_keep_original_request(self):
        known={'intent':'catalogue','device_hint':'LFU-80','facts':{'device_model':'LFU-80'}}
        history=[{'question':'介绍一下LFU-80','answer':'目录介绍','result':{'dialogue':known}}]
        q='我想买80的话，大概需要多少钱'
        d=plan(q,history)
        self.assertEqual(d['intent'],'purchase');self.assertEqual(d['device_hint'],'LFU-80')
        self.assertEqual(d['facts']['active_request'],q)
        history.append({'question':q,'answer':'请补充型号','result':{'dialogue':d}})
        supplemented=plan('LFU-80',history)
        self.assertNotIn('clarification',supplemented)
        self.assertEqual(supplemented['intent'],'purchase')
        self.assertEqual(supplemented['facts']['active_request'],q)
        history.append({'question':'LFU-80','answer':'要新机还是二手？','result':{'dialogue':supplemented}})
        self.assertEqual(plan('新机',history)['intent'],'purchase')
    def test_general_model_receives_persisted_state_beyond_history_window(self):
        import os,json
        from unittest.mock import patch
        from consultation import general_chat
        state={'intent':'purchase','device_hint':'LFU-80','facts':{'active_request':'买80需要多少钱','device_model':'LFU-80'}}
        def generated(client,config,messages,tools=None):
            content=json.dumps(messages,ensure_ascii=False)
            self.assertIn('LFU-80',content);self.assertIn('买80需要多少钱',content)
            self.assertIn('不能编造价格',content)
            return {'choices':[{'message':{'content':'你问的是LFU-80，新机还是二手？'}}]}
        with patch.dict(os.environ,{'LLM_PROVIDER':'compatible','LLM_API_KEY':'mock'}),patch('model_client.chat',side_effect=generated):
            reply=general_chat('LFU-80',[],state)
        self.assertIn('LFU-80',reply['answer'])
    def test_model_only_reply_resumes_fault_not_clarification_template(self):
        previous={'intent':'fault','device_hint':'','facts':{'symptom':'换模后过载报警'}}
        history=[{'question':'换模后过载报警','answer':'请提供型号','result':{'dialogue':previous}}]
        d=plan('LFU-80',history)
        self.assertEqual(d['intent'],'fault');self.assertNotIn('clarification',d)
    def test_old_purchase_does_not_override_current_fault(self):
        history=[{'question':'我想买80多少钱','answer':'要新机吗','result':{'dialogue':{'intent':'purchase','device_hint':'LFU-80','facts':{'active_request':'我想买80多少钱','topic':'purchase'}}}}]
        fault=plan('这台冲床现在过载报警',history)
        history.append({'question':'这台冲床现在过载报警','answer':'补充型号','result':{'dialogue':fault}})
        self.assertEqual(plan('LFU-80',history)['intent'],'fault')
    def test_device_switch_cuts_model_context_not_visible_transcript(self):
        from pilot_dialogue import active_history
        old=[{'question':'LFU-80想买新机','answer':'要配置吗'}]
        self.assertEqual(active_history('换台，是LFN-160漏油',old),[])
        changed=old+[{'question':'换台，是LFN-160漏油','answer':'漏在哪里？'}]
        self.assertEqual(active_history('在油箱附近',changed),changed[1:])
        self.assertEqual(len(changed),2)
    def test_purchase_configuration_statement_is_not_new_catalogue_request(self):
        history=[{'question':'LFU-160新机多少钱','answer':'要什么配置？','result':{'dialogue':{'intent':'purchase','device_hint':'LFU-160','facts':{'topic':'purchase'}}}}]
        d=plan('新机，先按标准配置',history)
        self.assertEqual(d['intent'],'purchase');self.assertEqual(d['facts']['purchase_condition'],'new')
        self.assertEqual(plan('标准配置有哪些？',history)['intent'],'catalogue')

    def test_switch_resets_state_for_direct_policy_call(self):
        old=plan('LFU-80想买新机多少钱',[])
        history=[{'question':'LFU-80想买新机多少钱','result':{'dialogue':old}}]
        d=plan('换一台，LFN-160漏油',history)
        self.assertEqual(d['device_hint'],'LFN-160')
        self.assertNotIn('active_request',d['facts'])
        self.assertNotIn('purchase_condition',d['facts'])

    def test_unknown_model_correction_removes_stale_model(self):
        old=plan('LFU-80过载报警',[])
        d=plan('刚才型号说错了，型号不知道',[{'question':'LFU-80过载报警','result':{'dialogue':old}}])
        self.assertEqual(d['device_hint'],'')
        self.assertEqual(d['facts']['model_status'],'unknown')
        self.assertNotIn('device_model',d['facts'])

    def test_purchase_resumes_after_small_talk(self):
        history=[]
        for question in ['LFU-80新机多少钱','1+1等于几','回到刚才买机器的问题']:
            d=plan(question,history)
            history.append({'question':question,'result':{'dialogue':d}})
        self.assertEqual(d['intent'],'purchase')
        self.assertEqual(d['facts']['purchase_condition'],'new')
        self.assertEqual(d['device_hint'],'LFU-80')

    def test_resolution_can_be_reopened(self):
        history=[]
        for question,status in [('LFU-80漏油','open'),('问题解决了','resolved'),('又出现漏油','open')]:
            d=plan(question,history)
            self.assertEqual(d['facts']['request_status'],status)
            history.append({'question':question,'result':{'dialogue':d}})

    def test_resolved_acknowledgement_avoids_diagnostic_retrieval(self):
        old=plan('LFU-80漏油',[])
        d=plan('问题解决了',[{'question':'LFU-80漏油','result':{'dialogue':old}}])
        self.assertEqual(d['intent'],'general')
        self.assertEqual(d['facts']['request_status'],'resolved')

    def test_purchase_shortcuts_do_not_repeat_known_condition(self):
        from pilot_dialogue import suggestions
        d=plan('LFU-80想买新机多少钱',[])
        labels=[s['label'] for s in suggestions(d,'none')]
        self.assertNotIn('买新机',labels)
        self.assertIn('联系商家报价',labels)
