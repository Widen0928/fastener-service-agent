"""Real SQLite transactions exercise shared counter/lease semantics offline."""
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cloud_limits import DurableLimits


class TestStore:
    def __init__(self,path):
        self.path=path

    @contextmanager
    def connect(self):
        connection=sqlite3.connect(self.path,timeout=10)
        connection.row_factory=sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()


class DurableLimitTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'limits.db'
        self.store=TestStore(self.path)
        self.limits=DurableLimits(self.store)
        with self.store.connect() as connection:
            self.limits.prepare(connection)

    def test_separate_workers_share_a_rate_budget_atomically(self):
        def attempt(_):
            worker=DurableLimits(TestStore(self.path))
            return worker.allow('same-visitor',6,now=1000)
        with ThreadPoolExecutor(max_workers=12) as pool:
            admitted=list(pool.map(attempt,range(18)))
        self.assertEqual(sum(admitted),6)
        self.assertFalse(self.limits.allow('same-visitor',6,now=1059))
        self.assertTrue(self.limits.allow('same-visitor',6,now=1060))

    def test_only_one_worker_holds_model_lease(self):
        def attempt(_):
            return DurableLimits(TestStore(self.path)).acquire(now=1000)
        with ThreadPoolExecutor(max_workers=8) as pool:
            holders=list(pool.map(attempt,range(8)))
        self.assertEqual(sum(h is not None for h in holders),1)
        holder=next(h for h in holders if h)
        self.assertIsNone(self.limits.acquire(now=1299))
        replacement=self.limits.acquire(now=1300)
        self.assertIsNotNone(replacement)
        self.limits.release(holder)
        self.assertIsNone(self.limits.acquire(now=1301))
        self.limits.release(replacement)
        self.assertIsNotNone(self.limits.acquire(now=1301))

    def test_daily_budget_is_shared_and_rolls_at_utc_midnight(self):
        import pilot_server as pilot
        with patch.object(pilot.admin,'store',self.store),patch.object(pilot,'cloud_enabled',return_value=True),patch.dict('os.environ',{'PILOT_DAILY_ASK_LIMIT':'2'}):
            with patch('pilot_server.time.time',return_value=86400+100):
                pilot.consume_daily_budget()
                pilot.consume_daily_budget()
                with self.assertRaises(Exception) as caught:
                    pilot.consume_daily_budget()
                self.assertEqual(caught.exception.status_code,429)
            with patch('pilot_server.time.time',return_value=2*86400+1):
                pilot.consume_daily_budget()
