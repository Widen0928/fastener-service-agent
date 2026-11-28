"""Database-coordinated limits for stateless deployments.

All durable state uses Store.connect(), so PostgreSQL is shared by Vercel
instances while SQLite remains useful for isolated integration tests.
"""
import secrets
import time


class DurableLimits:
    def __init__(self, store):
        self.store = store

    def prepare(self, connection):
        connection.executescript('''
        CREATE TABLE IF NOT EXISTS cloud_rate_buckets (
            bucket_key TEXT PRIMARY KEY, window_end REAL NOT NULL,
            request_count INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cloud_model_leases (
            lease_key TEXT PRIMARY KEY, holder TEXT NOT NULL,
            expires REAL NOT NULL
        );
        ''')

    def allow(self, key, limit, seconds=60, now=None):
        """Atomically admit a request into a fixed window anchored at first use."""
        if limit < 1 or seconds <= 0:
            return False
        now = time.time() if now is None else now
        with self.store.connect() as connection:
            # Keep old visitor keys bounded without retaining IP addresses.
            connection.execute('DELETE FROM cloud_rate_buckets WHERE window_end<?', (now - 3600,))
            row = connection.execute('''
                INSERT INTO cloud_rate_buckets(bucket_key,window_end,request_count)
                VALUES (?,?,1)
                ON CONFLICT(bucket_key) DO UPDATE SET
                    window_end=CASE WHEN cloud_rate_buckets.window_end<=?
                        THEN excluded.window_end ELSE cloud_rate_buckets.window_end END,
                    request_count=CASE WHEN cloud_rate_buckets.window_end<=?
                        THEN 1 ELSE cloud_rate_buckets.request_count+1 END
                WHERE cloud_rate_buckets.window_end<=?
                   OR cloud_rate_buckets.request_count<?
                RETURNING request_count
                ''', (key, now + seconds, now, now, now, limit)).fetchone()
        return row is not None

    def acquire(self, key='model', seconds=300, now=None):
        """Return a holder token, or None; crashed workers expire automatically."""
        now = time.time() if now is None else now
        holder = secrets.token_hex(16)
        with self.store.connect() as connection:
            row = connection.execute('''
                INSERT INTO cloud_model_leases(lease_key,holder,expires) VALUES (?,?,?)
                ON CONFLICT(lease_key) DO UPDATE SET
                    holder=excluded.holder,expires=excluded.expires
                WHERE cloud_model_leases.expires<=?
                RETURNING holder
                ''', (key, holder, now + seconds, now)).fetchone()
        return holder if row is not None else None

    def release(self, holder, key='model'):
        # A late worker cannot release a replacement worker's lease.
        with self.store.connect() as connection:
            connection.execute('DELETE FROM cloud_model_leases WHERE lease_key=? AND holder=?', (key, holder))
