import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import pilot_server as pilot
from service import Store


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / 'pilot.db')
        self.env = patch.dict(os.environ, {'TEST_ACCESS_CODE': 'unit-test-invite', 'FREE_MODEL_ONLY': '1',
                             'LLM_PROVIDER': 'ollama', 'LLM_BASE_URL': 'http://127.0.0.1:11434/v1'})
        self.env.start()
        self.store_patch = patch.object(pilot.admin, 'store', self.store)
        self.store_patch.start()
        pilot.RATE_BUCKETS.clear()
        self.client = TestClient(pilot.app, base_url='https://testserver')
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.env.stop)
        self.addCleanup(self.store_patch.stop)
        self.addCleanup(self.client.close)

    def login(self, client=None):
        response = (client or self.client).post('/api/login', json={'code': 'unit-test-invite'})
        self.assertEqual(response.status_code, 200)
        return response

    def question(self, **changes):
        return dict({'question': 'LFU 的标准配置有哪些？', 'model': 'PRESS', 'thread': 'a' * 32}, **changes)

    def answer(self):
        with patch('server.Engine.ask', return_value={'answer': '核对裂纹位置和料批', 'mode': 'rag', 'elapsed_ms': 12,
                   'citations': [{'id': 'chunk', 'source': 'catalogue', 'page': 2, 'text': 'sample', 'source_url': '/api/laifu/original'}],
                   'trace': [{'secret_admin_data': 'do not expose'}], 'proposal': None}):
            response = self.client.post('/api/ask', json=self.question())
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_authentication_and_no_admin_routes(self):
        self.assertEqual(self.client.get('/api/catalog').status_code, 401)
        self.assertEqual(self.client.post('/api/login', json={'code': 'wrong'}).status_code, 401)
        cookie = self.login().headers['set-cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('Secure', cookie)
        self.assertIn('SameSite=strict', cookie)
        for path in ['/api/jobs', '/api/documents', '/api/feedback/export', '/api/laifu/original', '/docs', '/openapi.json']:
            self.assertEqual(self.client.get(path).status_code, 404, path)
        self.assertEqual(self.client.get('/api/me').status_code, 200)
        self.client.post('/api/logout', json={})
        self.assertEqual(self.client.get('/api/me').status_code, 401)

    def test_missing_password_fails_closed(self):
        with patch.dict(os.environ, {'TEST_ACCESS_CODE': ''}):
            self.assertEqual(self.client.get('/').status_code, 503)

    def test_model_scope_and_sanitized_replies(self):
        self.login()
        profiles = self.client.get('/api/catalog').json()
        self.assertNotIn('P100', [p['model'] for p in profiles])
        reply = self.answer()
        self.assertNotIn('trace', reply)
        self.assertNotIn('proposal', reply)
        self.assertEqual(reply['citations'][0]['url'], '')
        self.assertEqual(self.client.post('/api/ask', json=self.question(model='P100')).status_code, 400)
        self.assertEqual(self.client.post('/api/ask', json=self.question(question='  ')).status_code, 400)

    def test_histories_and_feedback_are_owned_by_cookie(self):
        self.login()
        reply = self.answer()
        params = {'model': 'PRESS', 'thread': 'a' * 32}
        own = self.client.get('/api/history', params=params).json()
        self.assertEqual(own[0]['reply']['run_id'], reply['run_id'])
        with TestClient(pilot.app, base_url='https://testserver') as other:
            self.login(other)
            self.assertEqual(other.get('/api/history', params=params).json(), [])
            self.assertEqual(other.post('/api/feedback', json={'run_id': reply['run_id'], 'rating': 'incorrect'}).status_code, 404)
        self.assertEqual(self.client.post('/api/feedback', json={'run_id': reply['run_id'], 'rating': 'helpful', 'note': '有帮助'}).status_code, 200)
        self.assertEqual(self.store.jobs(), [])

    def test_cross_site_and_request_size(self):
        response = self.client.post('/api/login', json={'code': 'unit-test-invite'}, headers={'Origin': 'https://other.example'})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.post('/api/login', content=b'x' * 17000).status_code, 413)
        self.assertIn("frame-ancestors 'none'", self.client.get('/').headers['content-security-policy'])

    def test_busy_model_rate_and_free_only_guard(self):
        self.login()
        pilot.MODEL_SLOT.acquire()
        try:
            self.assertEqual(self.client.post('/api/ask', json=self.question()).status_code, 429)
        finally:
            pilot.MODEL_SLOT.release()
        pilot.RATE_BUCKETS.clear()
        with patch.dict(os.environ, {'FREE_MODEL_ONLY': '0', 'LLM_PROVIDER': 'compatible', 'LLM_BASE_URL': 'https://api.openai.com/v1'}):
            self.assertEqual(self.client.post('/api/ask', json=self.question()).status_code, 503)
        for _ in range(6):
            pilot.rate('test-limit', 6)
        with self.assertRaises(Exception) as error:
            pilot.rate('test-limit', 6)
        self.assertEqual(error.exception.status_code, 429)

    def test_login_limits_and_expired_session(self):
        self.login()
        with self.store.connect() as c:
            c.execute('UPDATE pilot_sessions SET expires=0')
        self.assertEqual(self.client.get('/api/me').status_code, 401)
        pilot.RATE_BUCKETS.clear()
        for _ in range(20):
            pilot.rate('login-global', 20)
        self.assertEqual(self.client.post('/api/login', json={'code': 'unit-test-invite'}).status_code, 429)

    def test_admin_report_includes_unreviewed_but_never_sessions(self):
        self.login()
        reply = self.answer()
        with TestClient(pilot.admin.app) as admin_client:
            report = admin_client.get('/api/pilot/export').json()
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]['id'], reply['run_id'])
        self.assertIsNone(report[0]['rating'])
        self.assertTrue(report[0]['created'])
        self.assertNotIn('owner', report[0])
        self.assertNotIn('token_hash', report[0])
        self.assertEqual(self.client.get('/api/pilot/export').status_code, 404)

    def test_public_access_bootstraps_isolated_visitors_without_code(self):
        with patch.dict(os.environ,{'PILOT_PUBLIC_ACCESS':'1','TEST_ACCESS_CODE':''}):
            with TestClient(pilot.app,base_url='https://testserver') as other:
                self.assertEqual(self.client.get('/api/me').status_code,200)
                self.assertEqual(other.get('/api/me').status_code,200)
                self.assertNotEqual(self.client.cookies.get(pilot.COOKIE),other.cookies.get(pilot.COOKIE))
                self.assertEqual(self.client.get('/api/threads').json(),[])
                self.assertEqual(other.get('/api/threads').json(),[])

    def test_trial_deadline_and_password_upgrade_preserve_owner(self):
        with patch.dict(os.environ,{'PILOT_TRIAL_ACCESS':'1','PILOT_PUBLIC_ACCESS':'0'}):
            response=self.client.get('/api/me')
            self.assertEqual(response.json()['trial_remaining'],180)
            token=self.client.cookies.get(pilot.COOKIE)
            with self.store.connect() as c:
                owner=c.execute('SELECT owner FROM pilot_sessions WHERE token_hash=?',(pilot.digest(token),)).fetchone()['owner']
                c.execute('UPDATE pilot_trials SET deadline=0 WHERE token_hash=?',(pilot.digest(token),))
            self.assertEqual(self.client.get('/api/me').status_code,401)
            self.assertEqual(self.client.get('/api/threads').status_code,401)
            self.assertEqual(self.client.post('/api/login',json={'code':'wrong'}).status_code,401)
            self.assertEqual(self.login().status_code,200)
            self.assertIsNone(self.client.get('/api/me').json()['trial_remaining'])
            with self.store.connect() as c:
                new=c.execute('SELECT owner FROM pilot_sessions WHERE token_hash=?',(pilot.digest(self.client.cookies.get(pilot.COOKIE)),)).fetchone()['owner']
            self.assertEqual(new,owner)
