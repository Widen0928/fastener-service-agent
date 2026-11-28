"""History imports preserve raw records and claim into one visitor atomically."""
from contextlib import closing, contextmanager
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from database import open_connection
from history_migration import (INVALID_RECOVERY, TABLE_KEYS, archive_snapshot,
                               canonical, claim_archive, fingerprint, read_snapshot)


class MinimalStore:
    backend = 'sqlite'

    def __init__(self, path):
        self.path = path

    @contextmanager
    def connect(self):
        connection = open_connection(self.path)
        try:
            with connection:
                yield connection
        finally:
            connection.close()


class HistoryMigrationTests(unittest.TestCase):
    token = 'A' * 43

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / 'source.db'
        self.target = self.root / 'cloud.db'
        self.store = MinimalStore(self.target)
        with closing(sqlite3.connect(self.source)) as connection, connection:
            connection.executescript('''
                CREATE TABLE conversations(seq INTEGER PRIMARY KEY AUTOINCREMENT,session TEXT,model TEXT,device TEXT,question TEXT,answer TEXT,result_json TEXT);
                CREATE TABLE query_runs(id TEXT PRIMARY KEY,question TEXT,model TEXT,result TEXT);
                CREATE TABLE feedback(run_id TEXT PRIMARY KEY,rating TEXT,note TEXT,created TEXT);
                CREATE TABLE feedback_delivery(run_id TEXT PRIMARY KEY,status TEXT);
                CREATE TABLE pilot_runs(run_id TEXT PRIMARY KEY,owner TEXT,created TEXT);
                CREATE TABLE pilot_images(id TEXT PRIMARY KEY,owner TEXT,observation TEXT,created TEXT);
                CREATE TABLE pilot_sessions(token_hash TEXT PRIMARY KEY,owner TEXT,expires REAL);
                CREATE TABLE pilot_trials(token_hash TEXT PRIMARY KEY,deadline REAL);
            ''')
            for index, session, model, device in [
                (1, 'pilot:old-owner:old-thread', 'PRESS', ''),
                (2, 'pilot:old-owner:old-thread', 'PRESS', ''),
                (3, 'desktop-owner:desktop-thread', 'CONSULTATION', ''),
            ]:
                result = {'run_id': 'old-' + str(index), 'answer': 'old answer',
                          'dialogue': {'intent': 'purchase', 'resolved_model': 'PRESS', 'device_hint': 'LFU-80',
                                       'facts': {'active_request': 'purchase'}},
                          'citations': [{'title': 'Legacy source', 'text': '50% fixture evidence'}],
                          'elapsed_ms': None}
                encoded = json.dumps(result)
                connection.execute('INSERT INTO conversations VALUES (?,?,?,?,?,?,?)',
                                   (index, session, model, device, 'question ' + str(index), 'saved answer ' + str(index), encoded))
                connection.execute('INSERT INTO query_runs VALUES (?,?,?,?)',
                                   ('old-' + str(index), 'question ' + str(index), model, encoded))
            for index in range(4, 8):
                connection.execute('INSERT INTO conversations VALUES (?,?,?,?,?,?,?)',
                                   (index, 'legacy', 'P100', 'DEV-001', 'legacy question', 'legacy answer', None))
            connection.execute('INSERT INTO conversations VALUES (?,?,?,?,?,?,?)',
                               (8, 'legacy', 'P100', 'DEV-002', 'other device', 'other answer', None))
            connection.execute('INSERT INTO query_runs VALUES (?,?,?,?)', ('extra', 'extra run without transcript', 'PRESS', '{}'))
            connection.executemany('INSERT INTO feedback VALUES (?,?,?,?)',
                                   [('old-1', 'helpful', 'first note', '2026-01-01'), ('old-3', 'repair', 'second note', '2026-01-02')])
            connection.execute('INSERT INTO feedback_delivery VALUES (?,?)', ('old-3', 'sent'))
            connection.executemany('INSERT INTO pilot_runs VALUES (?,?,?)',
                                   [('old-1', 'old-owner', '2026-01-01'), ('old-2', 'old-owner', '2026-01-02')])
            connection.execute('INSERT INTO pilot_images VALUES (?,?,?,?)', ('image-1', 'old-owner', '{"visible_text":"fixture"}', '2026-01-01'))
            connection.execute('INSERT INTO pilot_sessions VALUES (?,?,?)', ('NEVER-COPY-AUTH-HASH', 'old-owner', 9999999999))
            connection.execute('INSERT INTO pilot_trials VALUES (?,?)', ('NEVER-COPY-TRIAL', 9999999999))
        with self.store.connect() as connection:
            connection.execute('CREATE TABLE conversations(seq INTEGER PRIMARY KEY AUTOINCREMENT,session TEXT,model TEXT,device TEXT,question TEXT,answer TEXT,result_json TEXT)')
            connection.execute('INSERT INTO conversations(session,model,device,question,answer) VALUES (?,?,?,?,?)',
                               ('pilot:unrelated:existing', 'LAIFU-PILOT', '', 'unrelated cloud question', 'untouched cloud answer'))
        self.snapshot = read_snapshot(self.source)

    def archive(self, **changes):
        return archive_snapshot(self.target, self.snapshot, token=self.token, now=1000, **changes)

    def claim(self, token=None, owner='my-cloud-owner', now=1001):
        with patch('history_migration.time.time', return_value=now):
            return claim_archive(self.store, token or self.token, owner)

    def count(self, table):
        with self.store.connect() as connection:
            return connection.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]

    def test_read_only_snapshot_and_backup_preserve_source_and_exclude_authentication(self):
        before = hashlib.sha256(self.source.read_bytes()).hexdigest()
        stamp = self.source.stat().st_mtime_ns
        backup = self.root / 'protected' / 'backup.sqlite'
        copied = read_snapshot(self.source, backup_path=backup)
        self.assertEqual(copied, self.snapshot)
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), before)
        self.assertEqual(self.source.stat().st_mtime_ns, stamp)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertEqual(set(copied['rows']), set(TABLE_KEYS))
        self.assertNotIn('NEVER-COPY', canonical(copied))
        with self.assertRaises(FileExistsError):
            read_snapshot(self.source, backup_path=backup)

    def test_archive_repetition_preserves_raw_records_and_does_not_duplicate(self):
        first = self.archive()
        self.assertEqual(first['inserted_records'], sum(self.snapshot['counts'].values()))
        second = self.archive()
        self.assertEqual(second['inserted_records'], 0)
        self.assertEqual(second['existing_records'], first['inserted_records'])
        self.assertEqual(second['recovery_token'], self.token)
        self.assertEqual(second['claim_expires'], first['claim_expires'])
        self.assertEqual(self.count('conversations'), 1)
        with self.store.connect() as connection:
            archive = connection.execute("SELECT payload_json FROM local_history_records WHERE source_table='conversations' AND source_key='1'").fetchone()
            self.assertEqual(json.loads(archive[0]), self.snapshot['rows']['conversations'][0])
            source = connection.execute('SELECT claim_hash FROM local_history_sources').fetchone()[0]
            self.assertEqual(source, fingerprint(self.token))
            self.assertNotIn(self.token, canonical([dict(row) for row in connection.execute('SELECT * FROM local_history_sources')]))

    def test_changed_source_and_tampered_archive_abort_without_overwriting(self):
        self.archive()
        altered = json.loads(canonical(self.snapshot))
        altered['rows']['conversations'][0]['answer'] = 'changed'
        altered['digest'] = fingerprint(canonical(altered['rows']))
        with self.assertRaisesRegex(ValueError, 'changed since'):
            archive_snapshot(self.target, altered, token=self.token, now=1001)
        self.assertEqual(self.count('local_history_records'), sum(self.snapshot['counts'].values()))
        with self.store.connect() as connection:
            connection.execute("UPDATE local_history_records SET payload_json='{}' WHERE source_table='conversations' AND source_key='1'")
        with self.assertRaisesRegex(ValueError, 'content differs'):
            self.archive()
        with self.assertRaisesRegex(ValueError, 'integrity check'):
            self.claim()
        self.assertEqual(self.count('conversations'), 1)

    def test_claim_preserves_all_turns_grouping_context_feedback_and_existing_cloud_history(self):
        self.archive()
        claimed = self.claim()
        self.assertEqual(claimed, {'threads': 4, 'turns': 8})
        self.assertEqual(self.count('conversations'), 9)
        self.assertEqual(self.count('query_runs'), 8)
        self.assertEqual(self.count('feedback'), 2)
        self.assertEqual(self.count('feedback_delivery'), 1)
        with self.store.connect() as connection:
            rows = connection.execute("SELECT * FROM conversations WHERE session LIKE 'pilot:my-cloud-owner:%' ORDER BY seq").fetchall()
            self.assertEqual(len(rows), 8)
            self.assertEqual({row['model'] for row in rows}, {'LAIFU-PILOT'})
            self.assertTrue(all(len(row['session'].rsplit(':', 1)[-1]) == 32 for row in rows))
            self.assertEqual(connection.execute("SELECT answer FROM conversations WHERE session='pilot:unrelated:existing'").fetchone()[0], 'untouched cloud answer')
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM conversations WHERE session LIKE 'pilot:someone-else:%'").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM pilot_runs WHERE owner='my-cloud-owner'").fetchone()[0], 8)
            legacy_count = 0
            for row in rows:
                result = json.loads(row['result_json'])
                self.assertEqual(result['answer'], row['answer'])
                self.assertIsInstance(result['elapsed_ms'], (int, float))
                legacy_count += result['history_migration']['legacy_without_result']
                for citation in result['citations']:
                    self.assertTrue({'source', 'page', 'text'}.issubset(citation))
                self.assertTrue(connection.execute('SELECT 1 FROM query_runs WHERE id=?', (result['run_id'],)).fetchone())
            self.assertEqual(legacy_count, 5)
            first = json.loads(rows[0]['result_json'])
            self.assertEqual(first['dialogue']['device_hint'], 'LFU-80')
            self.assertEqual(first['dialogue']['facts']['active_request'], 'purchase')
            review = connection.execute('SELECT rating,note,created FROM feedback WHERE run_id=?', (first['run_id'],)).fetchone()
            self.assertEqual(tuple(review), ('helpful', 'first note', '2026-01-01'))
            self.assertFalse(connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pilot_sessions'").fetchone())
        with self.assertRaisesRegex(ValueError, INVALID_RECOVERY):
            self.claim(owner='another-owner')
        self.assertEqual(self.count('conversations'), 9)
        repeated = self.archive()
        self.assertTrue(repeated['claimed'])
        self.assertIsNone(repeated['recovery_token'])

    def test_invalid_expired_and_missing_archive_claims_do_not_create_tables_or_turns(self):
        with self.assertRaisesRegex(ValueError, INVALID_RECOVERY):
            self.claim()
        with self.store.connect() as connection:
            self.assertFalse(connection.execute("SELECT 1 FROM sqlite_master WHERE name='local_history_sources'").fetchone())
        self.archive()
        for token, now in [('B' * 43, 1001), (self.token, 87400), ('bad token', 1001)]:
            with self.assertRaisesRegex(ValueError, INVALID_RECOVERY):
                self.claim(token=token, now=now)
        self.assertEqual(self.count('conversations'), 1)

    def test_unclaimed_rotation_invalidates_old_token(self):
        self.archive()
        replacement = archive_snapshot(self.target, self.snapshot, token='B' * 43, now=1002)
        with self.assertRaisesRegex(ValueError, INVALID_RECOVERY):
            self.claim()
        self.assertEqual(self.claim(token=replacement['recovery_token']), {'threads': 4, 'turns': 8})

    def test_expired_recovery_renews_with_new_secret_and_source_is_never_a_target(self):
        self.archive()
        renewed = archive_snapshot(self.target, self.snapshot, token=self.token, now=90000)
        self.assertNotEqual(renewed['recovery_token'], self.token)
        with self.assertRaisesRegex(ValueError, INVALID_RECOVERY):
            self.claim(now=90001)
        self.assertEqual(self.claim(token=renewed['recovery_token'], now=90001), {'threads': 4, 'turns': 8})
        with self.assertRaisesRegex(ValueError, 'must be different'):
            archive_snapshot(self.source, self.snapshot, token=self.token, now=1001)

    def test_concurrent_claims_can_bind_only_one_visitor(self):
        self.archive()

        def attempt(owner):
            try:
                return claim_archive(self.store, self.token, owner)
            except ValueError:
                return None

        with patch('history_migration.time.time', return_value=1001), ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ['first-owner', 'second-owner']))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(self.count('conversations'), 9)
        with self.store.connect() as connection:
            self.assertEqual(connection.execute('SELECT COUNT(DISTINCT owner) FROM pilot_runs').fetchone()[0], 1)

    def test_duplicate_source_keys_are_rejected_before_any_write(self):
        duplicate = json.loads(canonical(self.snapshot))
        duplicate['rows']['conversations'].append(duplicate['rows']['conversations'][0])
        duplicate['counts']['conversations'] += 1
        duplicate['digest'] = fingerprint(canonical(duplicate['rows']))
        with self.assertRaisesRegex(ValueError, 'duplicate primary keys'):
            archive_snapshot(self.target, duplicate, token=self.token, now=1001)
        with self.store.connect() as connection:
            self.assertFalse(connection.execute("SELECT 1 FROM sqlite_master WHERE name='local_history_sources'").fetchone())

    def test_failed_import_rolls_back_archive_rows_and_schema(self):
        real_open = open_connection

        class FailingConnection:
            def __init__(self, connection):
                self.connection = connection

            def __getattr__(self, name):
                return getattr(self.connection, name)

            def __enter__(self):
                self.connection.__enter__()
                return self

            def __exit__(self, *args):
                return self.connection.__exit__(*args)

            def executemany(self, sql, parameters):
                self.connection.execute(sql, parameters[0])
                raise RuntimeError('Injected write failure')

        with patch('history_migration.open_connection', side_effect=lambda target: FailingConnection(real_open(target))):
            with self.assertRaisesRegex(RuntimeError, 'Injected'):
                self.archive()
        self.assertEqual(self.count('conversations'), 1)
        with self.store.connect() as connection:
            self.assertFalse(connection.execute("SELECT 1 FROM sqlite_master WHERE name='local_history_sources'").fetchone())

    def test_failed_claim_rolls_back_copies_and_keeps_token_usable(self):
        self.archive()
        with self.store.connect() as connection:
            connection.execute('CREATE TABLE feedback(run_id TEXT PRIMARY KEY,rating TEXT,note TEXT,created TEXT)')
            collision = fingerprint(self.snapshot['source_id'] + ':turn:1')[:32]
            connection.execute('INSERT INTO feedback VALUES (?,?,?,?)', (collision, 'helpful', 'preexisting unrelated row', '2026-01-01'))
        with self.assertRaises(sqlite3.IntegrityError):
            self.claim()
        self.assertEqual(self.count('conversations'), 1)
        with self.store.connect() as connection:
            self.assertIsNone(connection.execute('SELECT claimed_owner FROM local_history_sources').fetchone()[0])
            connection.execute('DELETE FROM feedback WHERE run_id=?', (collision,))
        self.assertEqual(self.claim(), {'threads': 4, 'turns': 8})


if __name__ == '__main__':
    unittest.main()
