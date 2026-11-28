"""Repair advice boundaries and persistent observations, without model inference."""
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import test_pilot
from pilot_dialogue import plan
from repair_policy import REPAIR_PROMPT, wiring_reply, wiring_request
from service import Engine, Store


def append_turn(history, question, answer="下一项只需报告观察结果。"):
    dialogue = plan(question, history[-6:])
    history.append({"question": question, "answer": answer,
                    "result": {"dialogue": dialogue}})
    return dialogue


class WiringPolicyTests(unittest.TestCase):
    def test_wiring_actions_require_applicable_evidence(self):
        for question in ["LFU-80电机怎么接线", "三根线怎么接", "哪个端子接哪",
                         "短接安全联锁", "星三角怎么接", "能提供接线图吗？"]:
            with self.subTest(question=question):
                self.assertTrue(wiring_request(question))
                self.assertEqual(plan(question, [])['intent'], 'wiring')

    def test_motor_concepts_do_not_require_a_wiring_action(self):
        for question in ["星三角是什么意思", "电机功率怎么看", "你好", "新机报价"]:
            with self.subTest(question=question):
                self.assertFalse(wiring_request(question))

    def test_wiring_reply_does_not_invent_a_connection_or_contact(self):
        with patch.dict(os.environ, {'SERVICE_PHONE': ''}):
            result = wiring_reply(plan('LFU-80电机怎么接线', []))
        self.assertEqual(result['citations'], [])
        self.assertEqual(result['mode'], 'evidence_required')
        self.assertIsNone(result['proposal'])
        self.assertTrue(any(item.get('step') == 'wiring_evidence_required'
                            for item in result['trace']))
        self.assertIn('LFU-80', result['answer'])
        self.assertIn('接线图', result['answer'])
        self.assertIn('LFU-80电机怎么接线', result['handoff']['summary'])
        self.assertRegex(result['answer'], r'缺少|尚无|未取得|没有|未核实|未获')
        self.assertRegex(result['answer'], r'电工|有资质|专业人员|合格人员')
        self.assertIsNone(re.search(r'(?<!\d)1[3-9]\d{9}(?!\d)', result['answer']))
        self.assertNotRegex(result['answer'], r'U1\s*[接连]|V1\s*[接连]|W1\s*[接连]')
        self.assertTrue(result['handoff']['required'])
        self.assertEqual(result['handoff']['phone'], '')
        self.assertIn('接线图', result['handoff']['reason'])
        self.assertIn('LFU-80', result['handoff']['summary'])

    def test_model_followup_keeps_wiring_but_explicit_new_intents_can_leave(self):
        history = []
        append_turn(history, '这台冲床的电机怎么接线')
        self.assertEqual(append_turn(history, 'LFU-80')['intent'], 'wiring')
        self.assertIn('电机怎么接线', wiring_reply(history[-1]['result']['dialogue'])['handoff']['summary'])
        for question, expected in [('你好', 'general'), ('买新机报价', 'purchase'),
                                   ('LFU-80过载报警', 'fault')]:
            with self.subTest(question=question):
                self.assertEqual(plan(question, history[-6:])['intent'], expected)


class RepairObservationTests(unittest.TestCase):
    def test_observations_survive_more_than_six_turns(self):
        history = []
        append_turn(history, 'LFU-80开机没反应')
        append_turn(history, '屏幕亮着', answer='主电机有没有声音？')
        append_turn(history, '主电机没有声音', answer='外部报警灯是什么状态？')
        for number in range(7):
            dialogue = append_turn(history, f'已检查第{number + 1}项外部指示，观察结果没有变化')
        texts = [entry['text'] for entry in dialogue['facts']['observation_log']]
        self.assertIn('屏幕亮着', texts)
        self.assertIn('主电机没有声音', texts)
        self.assertLess(texts.index('屏幕亮着'), texts.index('主电机没有声音'))
        self.assertNotIn('主电机有没有声音？', texts)
        self.assertNotIn('外部报警灯是什么状态？', texts)

    def test_latest_correction_is_preserved_as_a_correction(self):
        history = []
        append_turn(history, 'LFU-80开机没反应')
        append_turn(history, '屏幕亮着')
        dialogue = append_turn(history, '刚才说错了，屏幕其实不亮')
        entry = dialogue['facts']['observation_log'][-1]
        self.assertEqual(entry['text'], '刚才说错了，屏幕其实不亮')
        self.assertEqual(entry['kind'], 'correction')

    def test_observation_log_is_bounded_and_device_scoped(self):
        history = []
        append_turn(history, 'LFU-80不启动')
        for number in range(16):
            dialogue = append_turn(history, f'已经检查第{number}项：' + '观察内容' * 100)
        entries = dialogue['facts']['observation_log']
        self.assertLessEqual(len(entries), 12)
        self.assertTrue(all(len(item['text']) <= 300 for item in entries))
        previous_text = json.dumps(entries, ensure_ascii=False)
        self.assertIn('第15项', previous_text)
        self.assertNotIn('第0项', previous_text)
        changed = append_turn(history, '换一台，LFN-160漏油')
        self.assertNotIn('第15项', json.dumps(changed['facts'], ensure_ascii=False))

    def test_small_talk_and_purchase_do_not_become_fault_observations(self):
        history = []
        append_turn(history, 'LFU-80不启动')
        append_turn(history, '屏幕亮着')
        before = list(history[-1]['result']['dialogue']['facts']['observation_log'])
        dialogue = append_turn(history, '你好')
        self.assertEqual(dialogue['facts']['observation_log'], before)
        dialogue = append_turn(history, '我想买新机多少钱')
        self.assertEqual(dialogue['facts']['observation_log'], before)

    def test_negated_and_conditional_resolution_do_not_mark_repaired(self):
        for followup in ['还没修好', '这个问题不是已经解决了，只是暂时不报警',
                         '如果修好了还用检查吗？', '没有修好了，刚才说错了']:
            with self.subTest(question=followup):
                history = []
                append_turn(history, 'LFU-80漏油')
                dialogue = append_turn(history, followup)
                self.assertNotEqual(dialogue['facts'].get('request_status'), 'resolved')

    def test_negative_feedback_reopens_a_previously_resolved_fault(self):
        history = []
        append_turn(history, 'LFU-80漏油')
        self.assertEqual(append_turn(history, '问题解决了')['facts']['request_status'], 'resolved')
        dialogue = append_turn(history, '还没修好，刚才判断错了')
        self.assertEqual(dialogue['facts']['request_status'], 'open')
        self.assertEqual(dialogue['intent'], 'fault')


class RepairModelContextTests(unittest.TestCase):
    def test_latest_dialogue_and_repair_policy_reach_all_generation_paths(self):
        observation = '最新外部观察：屏幕实际不亮，先前说亮是错误的'
        current = {'intent': 'fault', 'device_hint': 'LFU-80', 'facts': {
            'symptom': 'LFU-80不启动', 'request_status': 'open',
            'observation_log': [{'text': observation, 'kind': 'correction'}]}}
        previous = [{'question': '屏幕亮着', 'answer': '仍需核对',
                     'result': {'dialogue': {'intent': 'fault', 'facts': {'last_observation': '屏幕亮着'}}}}]
        hit = {'id': 'scoped-reference', 'source': '已核验资料摘要', 'page': 1,
               'text': '仅供外部状态核对，具体故障仍需适用手册。',
               'knowledge_kind': 'public_source_summary', 'source_url': 'https://example.com/manual'}
        reply = {'choices': [{'message': {'content': '收到最新纠正。'}}]}
        for mode, hits in [('rag', []), ('rag', [hit]), ('llm', [hit])]:
            with self.subTest(mode=mode, hits=bool(hits)), tempfile.TemporaryDirectory() as temporary:
                store = Store(Path(temporary) / 'test.db')
                captured = []

                def generated(client, config, messages, tools=None):
                    captured.append(json.loads(json.dumps(messages)))
                    if mode == 'llm' and len(captured) == 1:
                        return {'choices': [{'message': {'content': None, 'tool_calls': [{
                            'id': 'lookup', 'type': 'function', 'function': {
                                'name': 'search_manual', 'arguments': '{"query":"LFU-80不启动"}'}}]}}]}
                    return reply

                with patch.dict(os.environ, {'LLM_PROVIDER': 'compatible', 'LLM_API_KEY': 'mock'}), \
                     patch.object(store, 'retrieve', return_value=hits), \
                     patch('service.chat', side_effect=generated):
                    Engine(store).ask('当前观察已纠正，下一项是什么？', 'PRESS',
                                      mode=mode, history=previous, dialogue=current)
                self.assertTrue(captured)
                first_prompt = json.dumps(captured[0], ensure_ascii=False)
                self.assertIn(observation, first_prompt)
                self.assertTrue(any(REPAIR_PROMPT in item.get('content', '')
                                    for item in captured[0] if item['role'] == 'system'))


class RepairApiTests(unittest.TestCase):
    setUp = test_pilot.PilotTests.setUp
    login = test_pilot.PilotTests.login

    def test_pilot_wiring_uses_no_model_and_preserves_visitor_ownership(self):
        import pilot_server as pilot
        self.login()
        thread = 'e' * 32
        with patch('server.Engine.ask') as engine, patch('model_client.chat') as model, \
             patch('service.chat') as service_model:
            response = self.client.post('/api/ask', json={
                'question': 'LFU-80电机怎么接线', 'thread': thread})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['dialogue']['intent'], 'wiring')
        self.assertEqual(response.json()['citations'], [])
        self.assertTrue(response.json()['handoff']['required'])
        self.assertIn('LFU-80', response.json()['handoff']['summary'])
        engine.assert_not_called()
        model.assert_not_called()
        service_model.assert_not_called()
        own = self.client.get('/api/history', params={'thread': thread}).json()
        self.assertEqual(len(own), 1)
        self.assertEqual(own[0]['reply']['run_id'], response.json()['run_id'])
        with TestClient(pilot.app, base_url='https://testserver') as other:
            self.login(other)
            self.assertEqual(other.get('/api/history', params={'thread': thread}).json(), [])

    def test_local_consult_wiring_uses_no_model_and_retains_history(self):
        import server
        with TestClient(server.app) as local, patch('server.Engine.ask') as engine, \
             patch('model_client.chat') as model, patch('service.chat') as service_model:
            response = local.post('/api/consult', json={
                'question': 'LFU-80电机怎么接线', 'session_id': 'repair-policy-test'})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result['dialogue']['intent'], 'wiring')
        self.assertEqual(result['mode'], 'evidence_required')
        self.assertEqual(result['citations'], [])
        self.assertTrue(result['handoff']['required'])
        self.assertIn('LFU-80', result['handoff']['summary'])
        engine.assert_not_called()
        model.assert_not_called()
        service_model.assert_not_called()
        history = self.store.history('repair-policy-test', 'CONSULTATION', '')
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]['result']['dialogue']['intent'], 'wiring')
