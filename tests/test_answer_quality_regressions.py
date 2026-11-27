import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from service import Store, Engine


class AnswerRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / 'test.db')

    def tearDown(self):
        self.tmp.cleanup()

    def test_lfu_standard_configuration_retrieves_actual_configuration(self):
        for question in ['LFU 的标准配置有哪些？', 'LFU-80标配有哪些？']:
            hits = self.store.retrieve(question, 'LAIFU-CATALOG')
            self.assertTrue(hits)
            self.assertTrue(all(h['source'] == '徕富LFU标准配置（人工核对）' for h in hits))
            self.assertIn('触摸屏', hits[0]['text'])
            self.assertIn('LFU-45及以下', hits[0]['text'])
            self.assertIn('特殊配件', hits[0]['text'])
            self.assertEqual(hits[0]['page'], 7)
        other = self.store.retrieve('LFU-N 的标准配置有哪些？', 'LAIFU-CATALOG')
        self.assertFalse(any(h['source'] == '徕富LFU标准配置（人工核对）' for h in other))

    def test_current_question_does_not_receive_old_wrong_answer(self):
        def post(client, url, **kwargs):
            payload = kwargs['json']
            combined = json.dumps(payload['messages'], ensure_ascii=False)
            self.assertNotIn('OLD_WRONG_SERIES_REPLY', combined)
            self.assertIn('触摸屏', combined)
            self.assertIn('标准配置', combined)
            return httpx.Response(200, json={'choices': [{'message': {'content': 'LFU标准配置包括触摸屏[1]。'}}]}, request=httpx.Request('POST', url))
        with patch.dict('os.environ', {'LLM_PROVIDER': 'compatible', 'LLM_API_KEY': 'mock'}), patch('httpx.Client.post', post):
            reply = Engine(self.store).ask('LFU 的标准配置有哪些？', 'LAIFU-CATALOG', mode='rag', history=[
                {'question': '有哪些系列', 'answer': 'OLD_WRONG_SERIES_REPLY'}])
        self.assertIn('触摸屏', reply['answer'])

    def test_fault_prompt_has_relevant_diagnostic_context(self):
        def post(client, url, **kwargs):
            payload = json.dumps(kwargs['json']['messages'], ensure_ascii=False)
            self.assertIn('丝锥型号', payload)
            self.assertIn('切削攻丝还是挤压攻丝', payload)
            self.assertNotIn('只输出给客户看的简短答复', payload)
            return httpx.Response(200, json={'choices': [{'message': {'content': '先区分工艺，再综合核对排屑、刀具、负载与加工条件[1]。'}}]}, request=httpx.Request('POST', url))
        with patch.dict('os.environ', {'LLM_PROVIDER': 'compatible', 'LLM_API_KEY': 'mock'}), patch('httpx.Client.post', post):
            Engine(self.store).ask('断丝锥，先检查什么？', 'NUT-TAPPING', mode='rag')

    def test_short_fact_reply_keeps_fault_context(self):
        from service import contextual_query
        history=[{'question':'断丝锥，先检查什么？','answer':'请提供规格和材料。'},
                 {'question':'M10，碳钢，切削攻丝','answer':'底孔和断裂阶段呢？'}]
        query=contextual_query('底孔实测8.5mm，刚切入就断',history)
        self.assertIn('断丝锥',query)
        self.assertIn('M10',query)
        self.assertIn('8.5mm',query)
        self.assertEqual(contextual_query('LFU 的标准配置有哪些？',history),'LFU 的标准配置有哪些？')

    def test_video_index_never_pretends_to_be_body(self):
        hits=self.store.retrieve('黄油','PRESS')
        self.assertTrue(any(h.get('knowledge_kind')=='official_article_index_only' for h in hits))
        index=next(h for h in hits if h.get('knowledge_kind')=='official_article_index_only')
        self.assertIn('正文尚未取得',index['text'])
        self.assertTrue(index['source_url'].startswith('https://mp.weixin.qq.com/'))

    def test_series_list_is_counted_from_verified_data(self):
        with patch.dict('os.environ',{'LLM_PROVIDER':'compatible','LLM_API_KEY':'mock'}),patch('httpx.Client.post') as post:
            reply=Engine(self.store).ask('徕富有哪些冲床系列？','LAIFU-CATALOG',mode='rag')
        self.assertIn('14个',reply['answer'])
        self.assertIn('14. LSF',reply['answer'])
        post.assert_not_called()

    def test_chinese_alarm_text_does_not_evade_exact_code_filter(self):
        self.assertEqual(self.store.retrieve('显示E99报警','P100'),[])

    def test_parameter_page_lookup_does_not_dump_ocr_or_call_model(self):
        for mode in ['demo', 'rag', 'llm']:
            with patch('httpx.Client.post') as post:
                reply=Engine(self.store).ask('LFU-80 参数表在哪一页？','LAIFU-CATALOG',mode=mode)
            self.assertIn('PDF 第9页',reply['answer'])
            self.assertIn('15–16',reply['answer'])
            self.assertNotIn('Working Height',reply['answer'])
            self.assertEqual(reply['citations'][0]['source_url'],'/api/laifu/original#page=9')
            post.assert_not_called()

    def test_page_lookup_does_not_match_other_series_variant(self):
        reply=Engine(self.store).ask('LFU-80N 参数表在哪一页？','LAIFU-CATALOG',mode='demo')
        self.assertFalse(any(t.get('step')=='verified_catalogue_page_lookup' for t in reply['trace']))

    def test_tool_model_without_calls_falls_back_to_grounded_rag(self):
        replies=[{'choices':[{'message':{'content':'未经检索的答案'}}]},
                 {'choices':[{'message':{'content':'依据检索资料，先补充报警阶段[1]。'}}]}]
        with patch.dict('os.environ',{'LLM_PROVIDER':'compatible','LLM_API_KEY':'mock'}), patch('service.chat',side_effect=replies) as chat:
            reply=Engine(self.store).ask('LFU-80换模后过负载报警','LAIFU-CATALOG',mode='llm')
        self.assertEqual(reply['mode'],'rag')
        self.assertTrue(reply['citations'])
        self.assertEqual(reply['trace'][0]['step'],'tool_mode_fallback')
        self.assertNotIn('未经检索的答案',reply['answer'])
        self.assertEqual(chat.call_count,2)
