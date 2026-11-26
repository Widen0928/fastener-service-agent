import sqlite3
import tempfile
import unittest
from pathlib import Path
from service import Store, Engine
import test_api


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'test.db'
        self.store = Store(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_cached_index_sees_other_store_replacement(self):
        self.store.ingest('own.md', 'CUSTOM', [(1, 'CUSTOM E07 风扇堵转，停止运行。')])
        self.assertTrue(self.store.retrieve('E07', 'CUSTOM'))
        other = Store(self.path)
        other.ingest('own.md', 'CUSTOM', [(1, 'CUSTOM E08 电源故障，停止运行。')])
        self.assertEqual(self.store.retrieve('E07', 'CUSTOM'), [])
        self.assertIn('电源', self.store.retrieve('E08', 'CUSTOM')[0]['text'])

    def test_industrial_followup_preserves_source(self):
        first = Engine(self.store).ask('冷镦头部开裂，换料后出现', 'COLD-HEADING')
        result = Engine(self.store).ask('它还是不行', 'COLD-HEADING', history=[
            {'question': '冷镦头部开裂，换料后出现', 'answer': first['answer']}])
        self.assertTrue(result['citations'])
        self.assertTrue(any(t.get('step') == 'context_rewrite' for t in result['trace']))
        self.assertEqual(first['citations'][0]['source'], result['citations'][0]['source'])

    def test_old_database_migrates_without_losing_history(self):
        path = Path(self.tmp.name) / 'legacy.db'
        with sqlite3.connect(path) as c:
            c.execute('CREATE TABLE conversations(seq INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT, model TEXT, device TEXT, question TEXT, answer TEXT)')
            c.execute("INSERT INTO conversations(session,model,device,question,answer) VALUES ('s','P100','','E03','old answer')")
        migrated = Store(path)
        self.assertEqual(migrated.history('s', 'P100', '')[0]['answer'], 'old answer')
        migrated.remember('s', 'P100', '', 'new', 'new answer', {'citations': [{'page': 1}]})
        self.assertEqual(migrated.history('s', 'P100', '')[-1]['result']['citations'][0]['page'], 1)


class HistoryApiTests(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    tearDown = test_api.ApiTests.tearDown

    def test_refresh_restores_evidence_feedback_identity_and_draft(self):
        q = {'question': 'E03 帮我报修', 'model': 'P100', 'device_id': 'DEV-001', 'session_id': 'persist'}
        result = self.client.post('/api/ask', json=q).json()
        restored = self.client.get('/api/history', params={'session': 'persist', 'model': 'P100', 'device': 'DEV-001'}).json()[0]['result']
        self.assertEqual(restored, result)
        self.assertTrue(restored['citations'])
        self.assertTrue(restored['run_id'])
        self.assertEqual(self.store.history('other', 'P100', 'DEV-001'), [])
        self.assertEqual(self.store.jobs(), [])

    def test_retrieval_test_is_scoped_and_has_no_side_effects(self):
        r = self.client.post('/api/retrieval/test', json={'question': 'E03 报修', 'model': 'P100'}).json()
        self.assertTrue(r['hits'])
        self.assertTrue(all(x['model'] == 'P100' for x in r['hits']))
        self.assertEqual(self.store.jobs(), [])
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM proposals').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM conversations').fetchone()[0], 0)
        missing = self.client.post('/api/retrieval/test', json={'question': 'E99', 'model': 'P100'}).json()
        self.assertEqual(missing['count'], 0)
        self.assertIn('未找到', missing['message'])
        self.assertEqual(self.client.post('/api/retrieval/test', json={'question': 'test', 'model': 'P100', 'top_k': 100}).status_code, 422)
