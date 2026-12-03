"""Single-agent tool selection and user-confirmed simulated service workflow."""
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import test_pilot
from business_agent import run_business_agent
from business_tools import BusinessTools, TOOL_DEFINITIONS
from service import Store


def model_reply(name, arguments, content='库存有1000件，已经创建真实工单'):
    return {'choices': [{'message': {'content': content, 'tool_calls': [{
        'id': 'synthetic-call', 'type': 'function',
        'function': {'name': name, 'arguments': json.dumps(arguments)}}]}}]}


class BusinessOrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.store = Store(Path(self.temporary.name) / 'tools.db')

    def dialogue(self, **facts):
        return {'intent': 'business', 'device_hint': 'LFU-80', 'facts': facts}

    def test_model_selects_three_allowed_tools_and_actual_stock_is_rendered(self):
        captured = []

        def generated(client, config, messages, tools=None):
            captured.append((messages, tools))
            return model_reply('lookup_parts_stock', {'model': 'LFU-80', 'part_query': '滤芯'})

        with patch('model_client.chat', side_effect=generated):
            result = run_business_agent('LFU-80滤芯有库存吗', [], self.dialogue(), self.store,
                                        'owner-a', 'thread-a', mode='model', model_config={'ready': True})
        self.assertEqual(len(captured), 1)
        tools = captured[0][1]
        names = {t['function']['name'] for t in tools}
        self.assertEqual(names, {'lookup_parts_stock', 'lookup_device_history', 'prepare_service_ticket'})
        self.assertEqual(len(tools), 3)
        self.assertFalse(any('confirm' in name or 'create' in name for name in names))
        self.assertIn('LFU-80', json.dumps(captured[0][0], ensure_ascii=False))
        self.assertIn('0件', result['answer'])
        self.assertNotIn('1000', result['answer'])
        self.assertNotIn('已经创建真实工单', result['answer'])
        self.assertEqual(result['business']['selection_mode'], 'model')
        self.assertTrue(result['business']['demo'])
        self.assertIn('模拟', result['business']['results'][0]['result']['data_label'])
        self.assertEqual(self.store.jobs(), [])

    def test_model_cannot_replace_current_machine_or_scope_with_arguments(self):
        answer = model_reply('lookup_parts_stock', {'model': 'LFN-160', 'part_query': '滤芯',
                                                    'owner': 'someone-else', 'thread': 'other'})
        with patch('model_client.chat', return_value=answer), \
             patch.object(BusinessTools, 'lookup_parts_stock') as lookup:
            result = run_business_agent('LFU-80查滤芯库存', [], self.dialogue(), self.store,
                                        'owner-a', 'thread-a', mode='model', model_config={'ready': True})
        lookup.assert_not_called()
        value = result['business']['results'][0]['result']
        self.assertEqual(value['status'], 'invalid_model')
        self.assertNotIn('3件', result['answer'])

    def test_model_cannot_prepare_a_ticket_without_customer_request(self):
        answer = model_reply('prepare_service_ticket', {'symptom': '虚构故障', 'confirmed': True})
        with patch('model_client.chat', return_value=answer), \
             patch.object(BusinessTools, 'prepare_service_ticket') as prepare:
            result = run_business_agent('LFU-80查维修记录', [], self.dialogue(), self.store,
                                        'owner-a', 'thread-a', mode='model', model_config={'ready': True})
        prepare.assert_not_called()
        self.assertEqual(result['business']['results'][0]['result']['status'], 'not_requested')
        self.assertIsNone(result['business']['draft'])

    def test_unknown_confirm_tool_is_rejected(self):
        with patch('model_client.chat', return_value=model_reply('confirm_service_ticket', {})):
            with self.assertRaises(ValueError):
                run_business_agent('LFU-80准备工单', [], self.dialogue(), self.store,
                                    'owner-a', 'thread-a', mode='model', model_config={'ready': True})

    def test_negative_or_explanatory_ticket_mentions_do_not_prepare_drafts(self):
        for question in ('LFU-80不要创建工单，只查库存', 'LFU-80先不准备工单', 'LFU-80工单是什么'):
            for mode in ('model','guided_demo'):
                with self.subTest(question=question,mode=mode), \
                     patch('model_client.chat',return_value=model_reply('prepare_service_ticket',{})), \
                     patch.object(BusinessTools,'prepare_service_ticket') as prepare:
                    result=run_business_agent(question,[],self.dialogue(symptom='漏油',business_request='请准备工单'),
                                              self.store,'owner-a','thread-a',mode=mode,model_config={'ready':True})
                    prepare.assert_not_called()
                    self.assertIsNone(result['business'].get('draft'))

    def test_timeout_is_displayed_without_inventing_inventory(self):
        timeout = {'status': 'timeout', 'parts': [], 'demo': True}
        with patch.object(BusinessTools, 'lookup_parts_stock', return_value=timeout), \
             patch('model_client.chat') as model:
            result = run_business_agent('LFU-80滤芯库存', [], self.dialogue(), self.store,
                                        'owner-a', 'thread-a', mode='guided_demo')
        model.assert_not_called()
        self.assertIn('超时', result['answer'])
        self.assertNotIn('0件', result['answer'])
        self.assertEqual(result['business']['results'][0]['result']['status'], 'timeout')


class BusinessApiTests(unittest.TestCase):
    setUp = test_pilot.PilotTests.setUp
    login = test_pilot.PilotTests.login

    def ask(self, question, thread='a' * 32, *, mode='guided_demo', client=None):
        response = (client or self.client).post('/api/ask', json={
            'question': question, 'thread': thread, 'business_mode': mode})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def tickets(self):
        with self.store.connect() as connection:
            return connection.execute('SELECT COUNT(*) FROM demo_service_tickets').fetchone()[0]

    def draft(self, thread='a' * 32):
        with patch('server.Engine.ask', return_value={'answer': '只记录外部观察', 'mode': 'rag',
                   'citations': [], 'trace': [], 'proposal': None}), patch('model_client.chat'):
            self.ask('LFU-80漏油，停机后出现', thread)
        result = self.ask('帮我准备售后工单', thread)
        draft = result['business']['draft']
        self.assertIsNotNone(draft)
        self.assertEqual(draft['status'], 'awaiting_confirmation')
        return {'thread': thread, 'draft_id': draft['id'], 'context_token': draft['context_token']}

    def test_missing_model_then_model_only_reply_resumes_the_original_query(self):
        self.login()
        with patch('model_client.chat') as model, patch('service.chat') as service_model:
            first = self.ask('查一下滤芯库存')
            self.assertEqual(first['business']['status'], 'missing_parameters')
            second = self.ask('LFU-80')
        model.assert_not_called()
        service_model.assert_not_called()
        self.assertIn('0件', second['answer'])
        self.assertIn('滤芯', second['answer'])
        self.assertEqual(second['business']['results'][0]['tool'], 'lookup_parts_stock')
        self.assertEqual(second['dialogue']['facts']['business_request'], '查一下滤芯库存')

    def test_ticket_request_without_a_fault_asks_for_symptom_and_retains_no_draft(self):
        self.login()
        with patch('model_client.chat') as model:
            first = self.ask('LFU-80帮我准备工单')
            self.assertIsNone(first['business']['draft'])
            self.assertEqual(first['business']['results'][0]['result']['status'], 'missing_parameters')
            supplemented = self.ask('故障是：停机后持续漏油')
        model.assert_not_called()
        draft = supplemented['business']['draft']
        self.assertIsNotNone(draft)
        self.assertIn('漏油', draft['symptom'])
        self.assertEqual(self.tickets(), 0)

    def test_same_chat_fault_stock_history_draft_confirmation_is_idempotent(self):
        self.login()
        thread = 'b' * 32
        fake = {'answer': '已记录停机后的油迹，等待核对。', 'mode': 'rag',
                'citations': [], 'trace': [], 'proposal': None}
        with patch('server.Engine.ask', return_value=fake) as rag, \
             patch('model_client.chat') as model, patch('service.chat') as service_model:
            fault = self.ask('LFU-80漏油，停机后出现', thread)
            self.assertEqual(fault['dialogue']['intent'], 'fault')
            stock = self.ask('查一下这台滤芯的库存', thread)
            self.assertIn('0件', stock['answer'])
            history = self.ask('查询这台设备的维修记录', thread)
            self.assertIn('DEMO-LFU80-01', history['answer'])
            self.assertIn('润滑提示', history['answer'])
            result = self.ask('准备售后工单', thread)
        rag.assert_called_once()
        model.assert_not_called()
        service_model.assert_not_called()
        self.assertTrue(stock['business']['demo'])
        self.assertTrue(history['business']['demo'])
        draft = result['business']['draft']
        self.assertIn('漏油', draft['symptom'])
        self.assertIn('模拟', draft['data_label'])
        self.assertEqual(self.tickets(), 0)
        payload = {'thread': thread, 'draft_id': draft['id'], 'context_token': draft['context_token']}
        no = self.client.post('/api/business/confirm', json={**payload, 'confirmed': False})
        self.assertEqual(no.status_code, 409)
        self.assertEqual(self.tickets(), 0)
        yes = self.client.post('/api/business/confirm', json={**payload, 'confirmed': True})
        repeat = self.client.post('/api/business/confirm', json={**payload, 'confirmed': True})
        self.assertEqual(yes.status_code, 200, yes.text)
        self.assertEqual(repeat.status_code, 200, repeat.text)
        self.assertEqual(yes.json()['ticket_id'], repeat.json()['ticket_id'])
        self.assertTrue(repeat.json()['reused'])
        self.assertEqual(self.tickets(), 1)
        self.assertEqual(self.store.jobs(), [])
        restored = self.client.get('/api/history', params={'thread': thread}).json()
        self.assertEqual(sum(row['question'] == '确认创建模拟工单' for row in restored), 1)

    def test_other_cookie_or_thread_cannot_confirm_a_known_draft(self):
        import pilot_server as pilot
        self.login()
        payload = self.draft('c' * 32)
        with TestClient(pilot.app, base_url='https://testserver') as other:
            self.login(other)
            self.assertEqual(other.post('/api/business/confirm', json={**payload, 'confirmed': True}).status_code, 404)
        wrong_thread = {**payload, 'thread': 'd' * 32, 'confirmed': True}
        self.assertEqual(self.client.post('/api/business/confirm', json=wrong_thread).status_code, 404)
        self.assertEqual(self.tickets(), 0)

    def test_device_switch_or_unknown_correction_invalidates_existing_draft(self):
        self.login()
        for index, followup in enumerate(['换一台，现在是LFN-160漏油', '刚才型号说错了，我不知道型号']):
            with self.subTest(followup=followup):
                import pilot_server
                pilot_server.RATE_BUCKETS.clear()
                thread = str(index + 1) * 32
                payload = self.draft(thread)
                with patch('server.Engine.ask', return_value={'answer': '重新收集设备信息', 'mode': 'rag',
                           'citations': [], 'trace': [], 'proposal': None}), patch('model_client.chat'):
                    self.ask(followup, thread)
                confirmed = self.client.post('/api/business/confirm', json={**payload, 'confirmed': True})
                self.assertEqual(confirmed.status_code, 409, confirmed.text)
                self.assertEqual(self.tickets(), 0)

    def test_confirmation_requires_a_json_boolean_not_coercible_values(self):
        self.login()
        payload = self.draft('e' * 32)
        for value in [1, 'true', '1']:
            with self.subTest(value=value):
                response = self.client.post('/api/business/confirm', json={**payload, 'confirmed': value})
                self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.tickets(), 0)


if __name__ == '__main__':
    unittest.main()
