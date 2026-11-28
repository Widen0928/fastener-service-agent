"""Private, repeat-safe archive of local history and one-time visitor recovery.

Authentication sessions, trial allowances and model quotas are deliberately not
part of an archive. Raw source rows remain unchanged; recovery creates separate
display copies owned by the visitor who possesses the private recovery token.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

from database import open_connection

TABLE_KEYS = {
    'conversations': 'seq',
    'query_runs': 'id',
    'feedback': 'run_id',
    'feedback_delivery': 'run_id',
    'pilot_runs': 'run_id',
    'pilot_images': 'id',
}
INVALID_RECOVERY = '旧对话恢复链接无效、已使用或已过期'
LOCK_ID = 613495099


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def source_identifier(path):
    # Stable across subsequent snapshots, without placing a local path in cloud.
    return fingerprint('fastener-local-history-v1:' + str(Path(path).resolve()))


def _private_file(path):
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    return path


def read_snapshot(source_path, backup_path=None):
    """Read only; optional SQLite backup is consistent even when WAL is active."""
    source_path = Path(source_path).resolve()
    if not source_path.is_file():
        raise ValueError('Local history database does not exist')
    source = sqlite3.connect(source_path.as_uri() + '?mode=ro', uri=True)
    source.row_factory = sqlite3.Row
    snapshot = source
    try:
        source.execute('PRAGMA query_only=ON')
        if backup_path is not None:
            backup_path = _private_file(backup_path)
            destination = sqlite3.connect(backup_path)
            try:
                source.backup(destination)
            finally:
                destination.close()
            snapshot = sqlite3.connect(backup_path.as_uri() + '?mode=ro', uri=True)
            snapshot.row_factory = sqlite3.Row
            snapshot.execute('PRAGMA query_only=ON')
        snapshot.execute('BEGIN')
        tables = {r[0] for r in snapshot.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        rows = {}
        for table, key in TABLE_KEYS.items():
            rows[table] = [dict(row) for row in snapshot.execute(
                f'SELECT * FROM {table} ORDER BY {key}')] if table in tables else []
        payload = {'source_id': source_identifier(source_path), 'rows': rows}
        payload['counts'] = {table: len(records) for table, records in rows.items()}
        payload['digest'] = fingerprint(canonical(rows))
        return payload
    finally:
        if snapshot is not source:
            snapshot.close()
        source.close()


@contextmanager
def _connection(target):
    connection = open_connection(str(target))
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _lock(connection, postgres):
    if postgres:
        connection.execute('SELECT pg_advisory_xact_lock(?)', (LOCK_ID,))
    else:
        connection.execute('BEGIN IMMEDIATE')


def _prepare_archive(connection):
    # execute(), rather than sqlite executescript(), preserves this transaction.
    connection.execute('''CREATE TABLE IF NOT EXISTS local_history_sources(
        id TEXT PRIMARY KEY, manifest_json TEXT NOT NULL, snapshot_digest TEXT NOT NULL,
        created REAL NOT NULL, claim_hash TEXT UNIQUE NOT NULL,
        claim_expires REAL NOT NULL, claimed_owner TEXT, claimed_at REAL)''')
    connection.execute('''CREATE TABLE IF NOT EXISTS local_history_records(
        source_id TEXT NOT NULL, source_table TEXT NOT NULL, source_key TEXT NOT NULL,
        checksum TEXT NOT NULL, payload_json TEXT NOT NULL,
        PRIMARY KEY(source_id,source_table,source_key))''')


def _archive_rows(snapshot):
    records = []
    seen = set()
    for table, key in TABLE_KEYS.items():
        for row in snapshot['rows'].get(table, []):
            if key not in row or row[key] is None:
                raise ValueError('Source history contains a row without its primary key')
            identity = (table, str(row[key]))
            if identity in seen:
                raise ValueError('Source history contains duplicate primary keys')
            seen.add(identity)
            payload = canonical(row)
            records.append((snapshot['source_id'], table, str(row[key]), fingerprint(payload), payload))
    return records


def archive_snapshot(target, snapshot, token=None, now=None):
    """Archive atomically. Returns aggregate statistics and a token to keep private.

    Same-source snapshots must be byte-equivalent in canonical row content. A
    changed source aborts instead of silently overwriting a previous archive.
    Repeating an unchanged import reuses its token when supplied; an unclaimed
    archive can receive a replacement token if the protected local file was lost.
    """
    now = time.time() if now is None else now
    token = token or secrets.token_urlsafe(32)
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', token):
        raise ValueError('Invalid private recovery token')
    if (snapshot.get('digest') != fingerprint(canonical(snapshot['rows']))
            or snapshot.get('counts') != {table: len(snapshot['rows'].get(table, [])) for table in TABLE_KEYS}):
        raise ValueError('Source snapshot failed its integrity check')
    records = _archive_rows(snapshot)
    source_id = snapshot['source_id']
    manifest = canonical(snapshot['counts'])
    result = {'source_id': source_id, 'counts': snapshot['counts'],
              'inserted_records': 0, 'existing_records': 0, 'claimed': False,
              'recovery_token': None, 'claim_expires': None}
    postgres = str(target).startswith(('postgres://', 'postgresql://'))
    if not postgres and source_identifier(target) == source_id:
        raise ValueError('Source and target databases must be different')
    with _connection(target) as connection:
        _lock(connection, postgres)
        _prepare_archive(connection)
        existing = connection.execute('SELECT * FROM local_history_sources WHERE id=?', (source_id,)).fetchone()
        if existing:
            if existing['snapshot_digest'] != snapshot['digest'] or existing['manifest_json'] != manifest:
                raise ValueError('Local history changed since its archive; existing cloud archive was not overwritten')
            stored = connection.execute('SELECT source_table,source_key,checksum,payload_json FROM local_history_records WHERE source_id=?', (source_id,)).fetchall()
            expected = {(r[1], r[2]): (r[3], r[4]) for r in records}
            actual = {(r['source_table'], r['source_key']): (r['checksum'], r['payload_json']) for r in stored}
            if actual != expected:
                raise ValueError('Existing cloud archive content differs; no records were overwritten')
            result['existing_records'] = len(stored)
            result['claimed'] = existing['claimed_owner'] is not None
            if not result['claimed']:
                if existing['claim_expires'] <= now and fingerprint(token) == existing['claim_hash']:
                    token = secrets.token_urlsafe(32)
                if fingerprint(token) != existing['claim_hash'] or existing['claim_expires'] <= now:
                    # Rotation is limited to this unchanged, still-unclaimed archive.
                    connection.execute('UPDATE local_history_sources SET claim_hash=?,claim_expires=? WHERE id=? AND claimed_owner IS NULL',
                                       (fingerprint(token), now + 86400, source_id))
                    result['claim_expires'] = now + 86400
                else:
                    result['claim_expires'] = existing['claim_expires']
                result['recovery_token'] = token
            return result
        expires = now + 86400
        connection.execute('''INSERT INTO local_history_sources
            (id,manifest_json,snapshot_digest,created,claim_hash,claim_expires)
            VALUES (?,?,?,?,?,?)''', (source_id, manifest, snapshot['digest'], now, fingerprint(token), expires))
        connection.executemany('INSERT INTO local_history_records(source_id,source_table,source_key,checksum,payload_json) VALUES (?,?,?,?,?)', records)
        result.update(inserted_records=len(records), recovery_token=token, claim_expires=expires)
    return result


def _display_result(row, source_id, run_id):
    try:
        result = json.loads(row.get('result_json') or 'null')
    except (ValueError, TypeError):
        result = None
    legacy = not isinstance(result, dict)
    result = dict(result) if not legacy else {}
    result['answer'] = str(row.get('answer') or '')
    result['run_id'] = run_id
    elapsed = result.get('elapsed_ms', 0)
    result['elapsed_ms'] = elapsed if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool) else 0
    if not isinstance(result.get('dialogue'), dict):
        result['dialogue'] = {'intent': 'general', 'resolved_model': 'PRESS', 'device_hint': '', 'facts': {}}
    if not isinstance(result.get('suggestions'), list):
        result['suggestions'] = []
    # Historical text remains evidence of the old conversation, not new verification.
    result.setdefault('evidence_level', 'historical')
    citations = []
    for hit in result.get('citations', []) if isinstance(result.get('citations'), list) else []:
        if not isinstance(hit, dict):
            continue
        copied = dict(hit)
        copied['source'] = str(hit.get('source') or hit.get('title') or '本地历史引用')
        copied['title'] = str(hit.get('title') or copied['source'])
        copied['page'] = hit.get('page') if isinstance(hit.get('page'), (str, int)) else ''
        copied['text'] = str(hit.get('text') or '')
        copied['source_url'] = hit.get('source_url') if isinstance(hit.get('source_url'), str) else ''
        copied.setdefault('evidence_status', '本地历史引用，迁移时未重新核验')
        copied.setdefault('knowledge_kind', 'historical_reference')
        citations.append(copied)
    result['citations'] = citations
    result['history_migration'] = {'source_id': source_id, 'source_seq': row['seq'],
                                  'original_model': row.get('model'), 'legacy_without_result': legacy}
    return result


def _prepare_display(connection):
    connection.execute('CREATE TABLE IF NOT EXISTS query_runs(id TEXT PRIMARY KEY,question TEXT,model TEXT,result TEXT)')
    connection.execute('CREATE TABLE IF NOT EXISTS pilot_runs(run_id TEXT PRIMARY KEY,owner TEXT,created TEXT)')
    connection.execute('CREATE TABLE IF NOT EXISTS feedback(run_id TEXT PRIMARY KEY,rating TEXT,note TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP)')
    connection.execute('CREATE TABLE IF NOT EXISTS feedback_delivery(run_id TEXT PRIMARY KEY,status TEXT)')


def claim_archive(store, token, owner):
    """Consume a private token once, within the authenticated visitor's identity."""
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', token) or not owner:
        raise ValueError(INVALID_RECOVERY)
    now = time.time()
    with store.connect() as connection:
        _lock(connection, getattr(store, 'backend', 'sqlite') == 'postgres')
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", ('local_history_sources',)).fetchone():
            raise ValueError(INVALID_RECOVERY)
        source = connection.execute('SELECT * FROM local_history_sources WHERE claim_hash=?', (fingerprint(token),)).fetchone()
        if not source or source['claimed_owner'] is not None or source['claim_expires'] <= now:
            raise ValueError(INVALID_RECOVERY)
        source_id = source['id']
        rows = {table: [] for table in TABLE_KEYS}
        archived = connection.execute('SELECT source_table,source_key,checksum,payload_json FROM local_history_records WHERE source_id=?', (source_id,)).fetchall()
        for record in archived:
            if record['source_table'] not in TABLE_KEYS or fingerprint(record['payload_json']) != record['checksum']:
                raise ValueError('Archived history failed its integrity check')
            rows[record['source_table']].append(json.loads(record['payload_json']))
        if {table: len(records) for table, records in rows.items()} != json.loads(source['manifest_json']):
            raise ValueError('Archived history failed its count check')
        rows['conversations'].sort(key=lambda row: row['seq'])
        _prepare_display(connection)
        threads, run_map = set(), {}
        created = datetime.fromtimestamp(now, timezone.utc).isoformat()
        pilot_dates = {row['run_id']: row.get('created') for row in rows['pilot_runs']}
        for row in rows['conversations']:
            group = canonical([row.get('session'), row.get('model'), row.get('device')])
            thread = fingerprint(source_id + ':thread:' + group)[:32]
            threads.add(thread)
            run_id = fingerprint(source_id + ':turn:' + str(row['seq']))[:32]
            result = _display_result(row, source_id, run_id)
            try:
                old_result = json.loads(row.get('result_json') or 'null')
            except (ValueError, TypeError):
                old_result = None
            old_run = old_result.get('run_id') if isinstance(old_result, dict) else None
            if old_run:
                run_map.setdefault(old_run, []).append(run_id)
            encoded = canonical(result)
            connection.execute('INSERT INTO conversations(session,model,device,question,answer,result_json) VALUES (?,?,?,?,?,?)',
                               ('pilot:' + owner + ':' + thread, 'LAIFU-PILOT', '', row.get('question'), row.get('answer'), encoded))
            connection.execute('INSERT INTO query_runs(id,question,model,result) VALUES (?,?,?,?)',
                               (run_id, row.get('question'), result['dialogue'].get('resolved_model', 'PRESS'), encoded))
            connection.execute('INSERT INTO pilot_runs(run_id,owner,created) VALUES (?,?,?)',
                               (run_id, owner, pilot_dates.get(old_run) or created))
        for row in rows['feedback']:
            for run_id in run_map.get(row['run_id'], []):
                connection.execute('INSERT INTO feedback(run_id,rating,note,created) VALUES (?,?,?,?)',
                                   (run_id, row.get('rating'), row.get('note'), row.get('created') or created))
        for row in rows['feedback_delivery']:
            for run_id in run_map.get(row['run_id'], []):
                connection.execute('INSERT INTO feedback_delivery(run_id,status) VALUES (?,?)', (run_id, row.get('status')))
        claimed = connection.execute('UPDATE local_history_sources SET claimed_owner=?,claimed_at=? WHERE id=? AND claimed_owner IS NULL',
                                     (owner, now, source_id))
        if claimed.rowcount != 1:
            raise ValueError(INVALID_RECOVERY)
    return {'threads': len(threads), 'turns': len(rows['conversations'])}
