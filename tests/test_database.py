"""Database contracts; live PostgreSQL tests require TEST_POSTGRES_URL explicitly."""
import os
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

from database import Row, bind_sql, split_statements, open_connection
from service import Store


class DatabaseOfflineTests(unittest.TestCase):
    def test_named_and_positional_rows_preserve_sqlite_contract(self):
        row = Row(['name', 'amount'], ['型号', 3])
        self.assertEqual(row[0], row['name'])
        self.assertEqual(dict(row), {'name': '型号', 'amount': 3})
        self.assertEqual(row[:], ('型号', 3))

    def test_bind_scanner_preserves_quoted_question_marks_and_comments(self):
        sql = "SELECT '?' AS label, ? AS value, '50%' AS percent -- ?\n/* ? */"
        rewritten = bind_sql(sql)
        self.assertIn("'?' AS label, %s AS value", rewritten)
        self.assertIn("'50%%'", rewritten)
        self.assertIn('-- ?', rewritten)
        self.assertIn('/* ? */', rewritten)
        self.assertEqual(len(split_statements("SELECT ';'; SELECT 'it''s; fine';")), 2)

    def test_explicit_sqlite_path_never_uses_cloud_credentials(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {'DATABASE_URL': 'postgresql://invalid/', 'VERCEL': '1'}):
            store = Store(Path(temporary) / 'test.db')
            self.assertEqual(store.backend, 'sqlite')
            self.assertTrue(store.chunks())

    def test_vercel_without_database_fails_before_local_database_creation(self):
        with patch.dict(os.environ, {'DATABASE_URL': '', 'VERCEL': '1'}):
            with self.assertRaisesRegex(RuntimeError, 'persistent DATABASE_URL'):
                Store()


@unittest.skipUnless(os.environ.get('TEST_POSTGRES_URL'), 'Set TEST_POSTGRES_URL for isolated live PostgreSQL contract tests')
class PostgresContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
        cls.schema = 'fastener_test_' + uuid.uuid4().hex
        cls.base_url = os.environ['TEST_POSTGRES_URL']
        with psycopg.connect(cls.base_url, autocommit=True) as c:
            c.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(cls.schema)))
        cls.url = make_conninfo(cls.base_url, options='-c search_path=' + cls.schema)
        # make_conninfo emits key/value syntax; derive a URL by passing options as
        # an encoded query parameter, as Store intentionally accepts URLs only.
        from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, quote
        url = urlsplit(cls.base_url)
        query = dict(parse_qsl(url.query));query['options'] = '-c search_path=' + cls.schema
        cls.url = urlunsplit((url.scheme, url.netloc, url.path, urlencode(query, quote_via=quote), url.fragment))
        cls.env = patch.dict(os.environ, {'DATABASE_URL': cls.url, 'VERCEL': '1'})
        cls.env.start()
        try:
            cls.store = Store()
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        import psycopg
        from psycopg import sql
        if hasattr(cls, 'env'):
            cls.env.stop()
        with psycopg.connect(cls.base_url, autocommit=True) as c:
            c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(cls.schema)))

    def test_seed_and_repeated_cold_start_are_idempotent(self):
        first = len(self.store.chunks())
        self.assertGreater(first, 100)
        other = Store()
        self.assertEqual(first, len(other.chunks()))
        with other.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM deployment_versions').fetchone()[0], 1)

    def test_conversation_persists_across_connections_and_stores(self):
        self.store.remember('test-thread', 'PRESS', '', 'LFU-80多少钱?', '待报价', {'dialogue': {'device_hint': 'LFU-80'}})
        other = Store()
        history = other.history('test-thread', 'PRESS', '')
        self.assertEqual(history[0]['result']['dialogue']['device_hint'], 'LFU-80')
        self.assertEqual(other.transcript('test-thread', 'PRESS')[0]['answer'], '待报价')
        self.assertEqual(other.conversation_list('test-', 'PRESS')[0]['id'], 'thread')

    def test_transactions_upserts_and_precision(self):
        with self.store.connect() as c:
            c.executescript('CREATE TABLE IF NOT EXISTS timestamp_test(id TEXT PRIMARY KEY, expires REAL); CREATE TABLE IF NOT EXISTS diagnostics(id TEXT PRIMARY KEY,state TEXT);')
            deadline = 1795900000.123456
            c.execute('INSERT INTO timestamp_test VALUES (?,?)', ('clock', deadline))
            self.assertAlmostEqual(c.execute('SELECT expires FROM timestamp_test WHERE id=?', ('clock',)).fetchone()[0], deadline)
            c.execute('INSERT OR REPLACE INTO diagnostics VALUES (?,?)', ('test', 'first'))
            c.execute('INSERT OR REPLACE INTO diagnostics VALUES (?,?)', ('test', 'second'))
            self.assertEqual(c.execute('SELECT state FROM diagnostics WHERE id=?', ('test',)).fetchone()['state'], 'second')
            c.execute("SELECT '?' AS question, ? AS value, '50%' AS percent", ('bound?',))
            self.assertIn('name', dict(c.execute('PRAGMA table_info(timestamp_test)').fetchone()))
            self.assertTrue(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='timestamp_test'").fetchone())
        with self.assertRaises(ValueError):
            with self.store.connect() as c:
                c.execute('INSERT INTO timestamp_test VALUES (?,?)', ('rolled-back', 1))
                raise ValueError('rollback')
        with self.store.connect() as c:
            self.assertIsNone(c.execute('SELECT * FROM timestamp_test WHERE id=?', ('rolled-back',)).fetchone())

    def test_distributed_limiters_are_shared_across_store_instances(self):
        from cloud_limits import DurableLimits
        first = DurableLimits(self.store)
        second = DurableLimits(Store())
        with self.store.connect() as c:
            first.prepare(c)
        now = 1795901000.125
        self.assertTrue(first.allow('test-rate', 1, now=now))
        self.assertFalse(second.allow('test-rate', 1, now=now + 1))
        self.assertTrue(second.allow('test-rate', 1, now=now + 61))
        holder = first.acquire(key='test-model', now=now)
        self.assertIsNotNone(holder)
        self.assertIsNone(second.acquire(key='test-model', now=now + 1))
        replacement = second.acquire(key='test-model', now=now + 301)
        self.assertIsNotNone(replacement)
        first.release(holder, key='test-model')
        self.assertIsNone(first.acquire(key='test-model', now=now + 302))
        second.release(replacement, key='test-model')
