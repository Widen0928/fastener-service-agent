"""Archive local history in configured PostgreSQL; default is a read-only preview.

Never print row contents, database URLs or the private recovery token. Recovery
credentials and SQLite backups remain in ignored, owner-readable runtime files.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import secrets
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from history_migration import archive_snapshot, read_snapshot, source_identifier


def write_private(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
    os.replace(temporary, path)
    os.chmod(path, 0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT / 'runtime/service.db')
    parser.add_argument('--database-env', type=Path, help='Ignored environment file containing DATABASE_URL')
    parser.add_argument('--output-directory', type=Path, default=ROOT / 'runtime/history-migration')
    parser.add_argument('--apply', action='store_true', help='Write the private archive to PostgreSQL')
    args = parser.parse_args()
    try:
        if not args.apply:
            snapshot = read_snapshot(args.source)
            print(json.dumps({'mode': 'preview', 'source_id': snapshot['source_id'], 'counts': snapshot['counts'],
                              'authentication_tables_excluded': True, 'source_unchanged': True}))
            return 0
        from dotenv import dotenv_values
        target = (dotenv_values(args.database_env).get('DATABASE_URL') if args.database_env else os.getenv('DATABASE_URL', '')) or ''
        if not target.startswith(('postgres://', 'postgresql://')):
            raise ValueError('A PostgreSQL DATABASE_URL is required')
        output = args.output_directory.resolve()
        output.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock_fd = os.open(output / 'migration.lock', os.O_CREAT | os.O_RDWR, 0o600)
        with os.fdopen(lock_fd, 'r+') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
            source_id = source_identifier(args.source)
            recovery_path = output / ('recovery-' + source_id[:16] + '.json')
            prior = {}
            if recovery_path.exists():
                prior = json.loads(recovery_path.read_text())
                if prior.get('source_id') != source_id:
                    raise ValueError('Existing recovery file belongs to a different source')
            token = prior.get('token') or secrets.token_urlsafe(32)
            snapshot = read_snapshot(args.source, backup_path=output / ('service-' + stamp + '.sqlite'))
            # Save the secret before committing the remote archive, so a process
            # interruption cannot leave a successfully-created archive unclaimable.
            if not recovery_path.exists():
                write_private(recovery_path, {'source_id': source_id, 'token': token, 'status': 'pending'})
            result = archive_snapshot(target, snapshot, token=token)
            if result['recovery_token']:
                write_private(recovery_path, {'source_id': source_id, 'token': result['recovery_token'],
                                             'expires': result['claim_expires'], 'status': 'ready'})
            else:
                write_private(recovery_path, {'source_id': source_id, 'status': 'already_claimed'})
            result.pop('recovery_token')
            result.update(mode='applied', source_unchanged=True,
                          recovery_file=str(recovery_path) if not result['claimed'] else None)
            write_private(output / ('report-' + stamp + '.json'), result)
            print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as error:
        # Driver messages can contain credentials or user text; never echo them.
        print(json.dumps({'status': 'failed', 'error_type': type(error).__name__,
                          'message': 'History migration did not complete. Source data was not modified; no existing cloud data was overwritten.'}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
