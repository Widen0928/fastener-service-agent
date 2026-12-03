"""Owner-scoped demonstration business tools; model tools never confirm orders.

Inventory, assets and historical repairs are deliberately synthetic fixtures.
New work orders are demonstration records only: they do not reserve stock,
contact a merchant, establish a repair diagnosis, or arrange a site visit.
"""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import hashlib
import json
from pathlib import Path
import re
import time
from threading import BoundedSemaphore
import unicodedata
import uuid

DATA_LABEL = '模拟业务数据，非厂家库存或真实客户维修记录'
NOTICE = '仅保存演示工单；不联系商家、不安排维修、不锁定或扣减库存。'
ROOT = Path(__file__).resolve().parent
SERIES = ('LFU', 'LFH', 'LFN', 'LFW', 'LFM', 'LFE', 'LFS', 'LFG', 'LFL', 'LSF', 'GPH', 'GP', 'GT')
READ_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix='demo-business-read')
READ_SLOTS = BoundedSemaphore(4)


def normalize_model(value):
    """Normalize explicit aliases only; a bare '80' never implies LFU-80."""
    if not isinstance(value, str):
        return None
    text = unicodedata.normalize('NFKC', value).upper().strip()
    text = re.sub(r'[\s_]+', '-', text)
    text = text.translate(str.maketrans({'—': '-', '–': '-', '－': '-'}))
    # The catalogue has LFU and LFU-N. Never collapse the N variant into LFU.
    special = re.fullmatch(r'LFU-?N-?([1-9][0-9]{0,3})|LFU-?([1-9][0-9]{0,3})-?N', text)
    if special:
        return 'LFU-N-' + (special.group(1) or special.group(2))
    matched = re.fullmatch(r'(' + '|'.join(SERIES) + r')-?([1-9][0-9]{0,3})', text)
    return matched.group(1) + '-' + matched.group(2) if matched else None


def _result(status, **values):
    return {'status': status, 'demo': True, 'data_label': DATA_LABEL, **values}


def _missing(*fields):
    return _result('missing_parameters', missing=list(fields), message='请补充：' + '、'.join(fields) + '。')


def _scope(owner, thread):
    if not isinstance(owner, str) or not owner.strip() or len(owner) > 160:
        raise ValueError('owner must be a non-empty server-verified identity')
    if not isinstance(thread, str) or not thread.strip() or len(thread) > 160:
        raise ValueError('thread must be a non-empty conversation identity')
    return owner, thread


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _digest(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


SCHEMA = (
    '''CREATE TABLE IF NOT EXISTS demo_business_parts (
        part_id TEXT PRIMARY KEY, model TEXT NOT NULL, name TEXT NOT NULL,
        stock INTEGER NOT NULL, unit TEXT NOT NULL
    )''',
    '''CREATE TABLE IF NOT EXISTS demo_business_devices (
        device_id TEXT PRIMARY KEY, model TEXT NOT NULL, label TEXT NOT NULL,
        serial TEXT NOT NULL
    )''',
    '''CREATE TABLE IF NOT EXISTS demo_business_repairs (
        record_id TEXT PRIMARY KEY, device_id TEXT NOT NULL, occurred_at TEXT NOT NULL,
        symptom TEXT NOT NULL, outcome TEXT NOT NULL, parts_json TEXT NOT NULL
    )''',
    '''CREATE TABLE IF NOT EXISTS demo_service_contexts (
        owner TEXT NOT NULL, thread TEXT NOT NULL, context_token TEXT NOT NULL,
        model TEXT NOT NULL, device_id TEXT NOT NULL, updated_at REAL NOT NULL,
        PRIMARY KEY(owner, thread)
    )''',
    '''CREATE TABLE IF NOT EXISTS demo_service_drafts (
        id TEXT PRIMARY KEY, draft_key TEXT UNIQUE NOT NULL, owner TEXT NOT NULL,
        thread TEXT NOT NULL, context_token TEXT NOT NULL, request_digest TEXT NOT NULL,
        snapshot_json TEXT NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL,
        expires_at REAL NOT NULL
    )''',
    '''CREATE TABLE IF NOT EXISTS demo_service_tickets (
        id TEXT PRIMARY KEY, draft_id TEXT UNIQUE NOT NULL, owner TEXT NOT NULL,
        thread TEXT NOT NULL, context_token TEXT NOT NULL, snapshot_json TEXT NOT NULL,
        status TEXT NOT NULL, created_at REAL NOT NULL
    )''',
)


class DemoBusinessProvider:
    """Read-only business queries against explicitly simulated local/cloud tables."""
    def __init__(self, store):
        self.store = store

    def lookup_parts_stock(self, model, part_query):
        with self.store.connect() as c:
            parts = [dict(row) for row in c.execute(
                'SELECT part_id,model,name,stock,unit FROM demo_business_parts WHERE model=? ORDER BY part_id',
                (model,))]
        query = unicodedata.normalize('NFKC', part_query).casefold()
        if query:
            parts = [p for p in parts if query in p['name'].casefold() or query in p['part_id'].casefold()]
        return parts

    def lookup_device_history(self, model, device_id):
        where, params = ('device_id=?', (device_id,)) if device_id else ('model=?', (model,))
        with self.store.connect() as c:
            devices = [dict(row) for row in c.execute(
                'SELECT device_id,model,label,serial FROM demo_business_devices WHERE ' + where + ' ORDER BY device_id', params)]
            if model:
                devices = [d for d in devices if d['model'] == model]
            for device in devices:
                repairs = []
                for row in c.execute(
                    'SELECT record_id,occurred_at,symptom,outcome,parts_json FROM demo_business_repairs WHERE device_id=? ORDER BY occurred_at DESC,record_id',
                    (device['device_id'],)):
                    item = dict(row)
                    item['parts_used'] = json.loads(item.pop('parts_json'))
                    repairs.append(item)
                device['repairs'] = repairs
        return devices


class BusinessTools:
    """Three model tools plus an explicit, separately authorized confirmation API.

    Call set_context on an equipment selection/correction. An explicit device
    switch must pass force_new=True even if the new machine has the same model.
    Confirmation must receive the current token from server-side dialogue state,
    not simply echo the token sent by an untrusted form or a language model.
    """
    def __init__(self, store, provider=None, clock=None, read_timeout=2.0):
        self.store = store
        self.provider = provider or DemoBusinessProvider(store)
        self.clock = clock or time.time
        if not isinstance(read_timeout, (int, float)) or not 0 < read_timeout <= 10:
            raise ValueError('read_timeout must be greater than zero and at most ten seconds')
        self.read_timeout = read_timeout
        self._prepared = False

    def _read(self, method, *arguments):
        # A timed-out read may still finish in the background, but its result is
        # discarded. The slot is retained until completion, bounding in-flight
        # work instead of spawning unlimited abandoned threads. Providers must
        # also have finite driver/network timeouts; Python cannot kill a thread.
        if not READ_SLOTS.acquire(blocking=False):
            raise TimeoutError('business read slots unavailable')
        try:
            future = READ_POOL.submit(method, *arguments)
        except Exception:
            READ_SLOTS.release()
            raise
        future.add_done_callback(lambda _: READ_SLOTS.release())
        try:
            return future.result(timeout=self.read_timeout)
        except FutureTimeout:
            future.cancel()
            raise TimeoutError('business read deadline exceeded') from None

    @contextmanager
    def _write(self):
        with self.store.connect() as c:
            # database.py maps this to a transaction-scoped PostgreSQL advisory
            # lock. Serial writes plus UNIQUE(draft_id) prevent duplicate jobs.
            c.execute('BEGIN IMMEDIATE')
            yield c

    def prepare(self):
        if self._prepared:
            return
        fixture = json.loads((ROOT / 'data/demo_service_business.json').read_text())
        with self._write() as c:
            for statement in SCHEMA:
                c.execute(statement)
            c.executemany('INSERT OR IGNORE INTO demo_business_parts(part_id,model,name,stock,unit) VALUES (?,?,?,?,?)',
                          [(p['part_id'], p['model'], p['name'], p['stock'], p['unit']) for p in fixture['parts']])
            c.executemany('INSERT OR IGNORE INTO demo_business_devices(device_id,model,label,serial) VALUES (?,?,?,?)',
                          [(d['device_id'], d['model'], d['label'], d['serial']) for d in fixture['devices']])
            c.executemany('INSERT OR IGNORE INTO demo_business_repairs(record_id,device_id,occurred_at,symptom,outcome,parts_json) VALUES (?,?,?,?,?,?)',
                          [(r['record_id'], r['device_id'], r['occurred_at'], r['symptom'], r['outcome'], _json(r['parts_used'])) for r in fixture['repairs']])
        self._prepared = True

    def lookup_parts_stock(self, model='', part_query=''):
        if not model:
            return _missing('model')
        canonical = normalize_model(model)
        if not canonical:
            return _result('invalid_parameters', field='model', message='请提供明确的徕富系列与型号，不能由吨位推断系列。')
        if not isinstance(part_query, str) or len(part_query) > 100:
            return _result('invalid_parameters', field='part_query', message='零件名称限100字符。')
        self.prepare()
        try:
            parts = self._read(self.provider.lookup_parts_stock, canonical, part_query.strip())
        except (TimeoutError, ConnectionError):
            return _result('timeout', retryable=True, model=canonical, parts=[], message='模拟业务查询超时，请稍后重试；未推测库存。')
        return _result('ok' if parts else 'not_found', model=canonical, parts=parts,
                       message='以下仅为模拟库存，不代表实机适配、实际价格或可交付数量。' if parts else '该型号或零件没有模拟库存记录，不能据此认定厂家缺货。')

    def lookup_device_history(self, model='', device_id=''):
        if not model and not device_id:
            return _missing('model 或 device_id')
        canonical = normalize_model(model) if model else ''
        if model and not canonical:
            return _result('invalid_parameters', field='model', message='型号不明确，不能串用相近机型的历史。')
        if not isinstance(device_id, str) or len(device_id) > 100:
            return _result('invalid_parameters', field='device_id', message='设备编号限100字符。')
        self.prepare()
        try:
            devices = self._read(self.provider.lookup_device_history, canonical, device_id.strip())
        except (TimeoutError, ConnectionError):
            return _result('timeout', retryable=True, devices=[], message='模拟设备记录查询超时；未生成维修历史。')
        return _result('ok' if devices else 'not_found', devices=devices,
                       message='全部为虚构演示设备与记录；历史现象不证明当前故障原因。' if devices else '未找到匹配的模拟设备记录；不会返回其他型号或真实客户数据。')

    def set_context(self, owner, thread, model, device_id=None, force_new=False):
        owner, thread = _scope(owner, thread)
        # An explicit unknown-model correction must invalidate an earlier draft,
        # including the case where a device switch removes the previous model.
        canonical = '' if model in ('', None) else normalize_model(model)
        invalid_field = ''
        if canonical is None:
            canonical, invalid_field, force_new = '', 'model', True
        if device_id is not None and (not isinstance(device_id, str) or len(device_id) > 100):
            device_id, invalid_field, force_new = '', 'device_id', True
        self.prepare()
        with self._write() as c:
            previous = c.execute('SELECT * FROM demo_service_contexts WHERE owner=? AND thread=?', (owner, thread)).fetchone()
            chosen_device = device_id.strip() if device_id is not None else (previous['device_id'] if previous and previous['model'] == canonical and not force_new else '')
            if chosen_device:
                device = c.execute('SELECT model FROM demo_business_devices WHERE device_id=?', (chosen_device,)).fetchone()
                if not device or device['model'] != canonical:
                    # A wrong new device must not leave the previous draft live.
                    chosen_device, invalid_field, force_new = '', 'device_id', True
            changed = bool(force_new or not previous or previous['model'] != canonical or previous['device_id'] != chosen_device)
            token = uuid.uuid4().hex if changed else previous['context_token']
            if changed:
                c.execute('UPDATE demo_service_drafts SET status=? WHERE owner=? AND thread=? AND status=?',
                          ('stale', owner, thread, 'awaiting_confirmation'))
                c.execute('''INSERT INTO demo_service_contexts(owner,thread,context_token,model,device_id,updated_at)
                             VALUES (?,?,?,?,?,?) ON CONFLICT(owner,thread) DO UPDATE SET
                             context_token=excluded.context_token,model=excluded.model,device_id=excluded.device_id,updated_at=excluded.updated_at''',
                          (owner, thread, token, canonical, chosen_device, self.clock()))
        return _result('invalid_parameters' if invalid_field else 'ok' if canonical else 'missing_parameters', context_token=token, model=canonical,
                       device_id=chosen_device, context_changed=changed,
                       **({'field': invalid_field, 'message': '设备信息不明确或不匹配，已使旧草稿失效，请重新核对。'} if invalid_field
                          else {'missing': ['model'], 'message': '已清除旧设备型号，请补充当前设备型号。'} if not canonical else {}))

    def _context(self, c, owner, thread, context_token):
        row = c.execute('SELECT * FROM demo_service_contexts WHERE owner=? AND thread=?', (owner, thread)).fetchone()
        return row if row and row['context_token'] == context_token else None

    @staticmethod
    def _public_draft(row):
        return {'id': row['id'], 'context_token': row['context_token'], **json.loads(row['snapshot_json']),
                'status': row['status'], 'created_at': row['created_at'], 'expires_at': row['expires_at'],
                'demo': True, 'data_label': DATA_LABEL}

    @staticmethod
    def _public_ticket(row):
        return {'id': row['id'], 'draft_id': row['draft_id'], **json.loads(row['snapshot_json']),
                'status': row['status'], 'created_at': row['created_at'], 'demo': True, 'data_label': DATA_LABEL}

    def prepare_service_ticket(self, owner, thread, context_token, symptom='', observations=None, part_id='', idempotency_key=''):
        owner, thread = _scope(owner, thread)
        if not isinstance(symptom, str) or len(symptom.strip()) < 2:
            return _missing('symptom')
        if len(symptom) > 1200 or not isinstance(part_id, str) or len(part_id) > 100:
            return _result('invalid_parameters', field='symptom 或 part_id')
        if not isinstance(idempotency_key, str) or (idempotency_key and not re.fullmatch(r'[A-Za-z0-9_-]{8,128}', idempotency_key)):
            return _result('invalid_parameters', field='idempotency_key')
        if observations is None:
            observations = []
        if not isinstance(observations, list) or len(observations) > 12:
            return _result('invalid_parameters', field='observations', message='检查记录限12条。')
        reported = []
        for item in observations:
            if isinstance(item, str):
                text, kind = item, 'reported'
            elif isinstance(item, dict):
                text, kind = item.get('text'), item.get('kind', 'reported')
            else:
                return _result('invalid_parameters', field='observations')
            if not isinstance(text, str) or not text.strip() or len(text) > 300 or kind not in ('reported', 'correction'):
                return _result('invalid_parameters', field='observations')
            reported.append({'text': text.strip(), 'kind': kind})
        self.prepare()
        with self._write() as c:
            context = self._context(c, owner, thread, context_token)
            if not context:
                return _result('stale_context', message='设备上下文已变化，请重新核对当前设备后准备草稿。')
            if not context['model']:
                return _missing('明确的设备型号')
            part = None
            if part_id:
                row = c.execute('SELECT part_id,model,name,stock,unit FROM demo_business_parts WHERE part_id=? AND model=?',
                                (part_id, context['model'])).fetchone()
                if not row:
                    return _result('invalid_parameters', field='part_id', message='零件未找到或与当前设备型号不匹配。')
                part = dict(row)
            snapshot = {'model': context['model'], 'device_id': context['device_id'], 'symptom': symptom.strip(),
                        'observations': reported, 'requested_part': part, 'notice': NOTICE}
            request_digest = _digest(snapshot)
            draft_key = _digest([owner, thread, context_token, idempotency_key or request_digest])
            existing = c.execute('SELECT * FROM demo_service_drafts WHERE draft_key=? AND owner=? AND thread=?',
                                 (draft_key, owner, thread)).fetchone()
            if existing:
                if existing['request_digest'] != request_digest:
                    return _result('idempotency_conflict', message='该提交标识已用于另一份草稿；修改内容请使用新的提交标识。')
                if existing['status'] != 'awaiting_confirmation' or existing['expires_at'] <= self.clock():
                    return _result('draft_unavailable', draft_id=existing['id'], message='原草稿已确认、失效或过期；请显式准备新的草稿。')
                return _result('awaiting_confirmation', draft_id=existing['id'], draft=self._public_draft(existing), requires_confirmation=True, reused=True)
            now = self.clock()
            identifier = uuid.uuid4().hex
            c.execute('''INSERT INTO demo_service_drafts(id,draft_key,owner,thread,context_token,request_digest,snapshot_json,status,created_at,expires_at)
                         VALUES (?,?,?,?,?,?,?,?,?,?)''',
                      (identifier, draft_key, owner, thread, context_token, request_digest, _json(snapshot), 'awaiting_confirmation', now, now + 1800))
            row = c.execute('SELECT * FROM demo_service_drafts WHERE id=?', (identifier,)).fetchone()
        return _result('awaiting_confirmation', draft_id=identifier, draft=self._public_draft(row), requires_confirmation=True, reused=False,
                       message='演示草稿已保存。只有用户在界面明确确认后才会创建演示工单。' + NOTICE)

    def get_draft(self, owner, thread, draft_id):
        owner, thread = _scope(owner, thread)
        self.prepare()
        with self.store.connect() as c:
            row = c.execute('SELECT * FROM demo_service_drafts WHERE id=? AND owner=? AND thread=?', (draft_id, owner, thread)).fetchone()
        if not row:
            return _result('not_found', message='当前会话未找到该草稿。')
        return _result('ok', draft=self._public_draft(row))

    def confirm_service_ticket(self, owner, thread, draft_id, context_token, confirmed=False):
        owner, thread = _scope(owner, thread)
        if confirmed is not True:
            return _result('confirmation_required', message='必须由用户明确确认；模型工具不能代替确认。')
        self.prepare()
        with self._write() as c:
            row = c.execute('SELECT * FROM demo_service_drafts WHERE id=? AND owner=? AND thread=?', (draft_id, owner, thread)).fetchone()
            if not row:
                return _result('not_found', message='当前会话未找到该草稿。')
            context = self._context(c, owner, thread, context_token)
            if not context or context['context_token'] != row['context_token'] or row['status'] == 'stale':
                return _result('stale_context', message='已换台或设备信息已变更，不能确认旧设备草稿。')
            existing = c.execute('SELECT * FROM demo_service_tickets WHERE draft_id=? AND owner=? AND thread=?', (draft_id, owner, thread)).fetchone()
            if existing:
                return _result('created', ticket=self._public_ticket(existing), ticket_id=existing['id'], reused=True, message='该演示工单已经创建，本次未重复提交。' + NOTICE)
            if row['status'] != 'awaiting_confirmation' or row['expires_at'] <= self.clock():
                return _result('draft_unavailable', message='草稿已失效或过期，请重新核对信息。')
            identifier = 'DEMO-WO-' + uuid.uuid4().hex[:16]
            c.execute('''INSERT INTO demo_service_tickets(id,draft_id,owner,thread,context_token,snapshot_json,status,created_at)
                         VALUES (?,?,?,?,?,?,?,?)''',
                      (identifier, draft_id, owner, thread, context_token, row['snapshot_json'], 'open', self.clock()))
            c.execute('UPDATE demo_service_drafts SET status=? WHERE id=? AND owner=? AND thread=?', ('confirmed', draft_id, owner, thread))
            ticket = c.execute('SELECT * FROM demo_service_tickets WHERE id=?', (identifier,)).fetchone()
        return _result('created', ticket=self._public_ticket(ticket), ticket_id=identifier, reused=False,
                       message='演示工单已保存。' + NOTICE)

    def get_ticket(self, owner, thread, ticket_id):
        owner, thread = _scope(owner, thread)
        self.prepare()
        with self.store.connect() as c:
            row = c.execute('SELECT * FROM demo_service_tickets WHERE id=? AND owner=? AND thread=?', (ticket_id, owner, thread)).fetchone()
        return _result('ok', ticket=self._public_ticket(row)) if row else _result('not_found')


# These definitions deliberately omit any "confirm" or "create" tool. The
# application must supply owner/thread/context from its verified server state.
TOOL_DEFINITIONS = [
    {'type': 'function', 'function': {'name': 'lookup_parts_stock',
        'description': '根据明确的徕富型号查询模拟零件和库存；不能由吨位猜系列，也不承诺实机适配。',
        'parameters': {'type': 'object', 'properties': {'model': {'type': 'string'}, 'part_query': {'type': 'string'}}, 'required': ['model'], 'additionalProperties': False}}},
    {'type': 'function', 'function': {'name': 'lookup_device_history',
        'description': '按明确型号或DEMO设备编号查询虚构演示设备和历史记录；不是客户真实维修档案。',
        'parameters': {'type': 'object', 'properties': {'model': {'type': 'string'}, 'device_id': {'type': 'string'}}, 'additionalProperties': False}}},
    {'type': 'function', 'function': {'name': 'prepare_service_ticket',
        'description': '为当前已核对设备保存演示工单草稿，不能创建工单；必须等待用户在界面另行明确确认。',
        'parameters': {'type': 'object', 'properties': {'symptom': {'type': 'string'}, 'part_id': {'type': 'string'}}, 'required': ['symptom'], 'additionalProperties': False}}},
]
