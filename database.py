"""Small DB-API bridge for local SQLite and hosted PostgreSQL.

Application queries use SQLite's question-mark bind syntax. Only the explicitly
used SQLite extensions are translated; values always remain driver parameters.
"""
from collections.abc import Mapping
import re
import sqlite3


class Row(Mapping):
    """sqlite3.Row-like access by column name or integer index."""
    def __init__(self, names, values):
        self._names = tuple(names)
        self._values = tuple(values)
        self._positions = {name: index for index, name in enumerate(names)}

    def __getitem__(self, key):
        return self._values[key if isinstance(key, (int, slice)) else self._positions[key]]

    def __iter__(self):
        return iter(self._names)

    def __len__(self):
        return len(self._names)


def split_statements(sql):
    """Split scripts at unquoted semicolons, preserving literals and comments."""
    return _scan_sql(sql, split=True)


def bind_sql(sql):
    """Convert unquoted qmarks to psycopg binds without touching literal text."""
    return _scan_sql(sql, split=False)


def _scan_sql(sql, split):
    pieces, current = [], []
    index, state, dollar = 0, None, None
    while index < len(sql):
        char = sql[index]
        nxt = sql[index:index + 2]
        if not split and char == '%':
            current.append('%%')
            index += 1
            continue
        if state in ("'", '"'):
            current.append(char)
            if char == state:
                if index + 1 < len(sql) and sql[index + 1] == state:
                    current.append(state)
                    index += 1
                else:
                    state = None
        elif state == '--':
            current.append(char)
            if char == '\n':
                state = None
        elif state == '/*':
            current.append(char)
            if nxt == '*/':
                current.append('/')
                index += 1
                state = None
        elif dollar:
            if sql.startswith(dollar, index):
                current.append(dollar)
                index += len(dollar) - 1
                dollar = None
            else:
                current.append(char)
        elif char in ("'", '"'):
            state = char
            current.append(char)
        elif nxt in ('--', '/*'):
            state = nxt
            current.append(nxt)
            index += 1
        elif char == '$' and (tag := re.match(r'\$(?:[A-Za-z_][A-Za-z_0-9]*)?\$', sql[index:])):
            dollar = tag.group()
            current.append(dollar)
            index += len(dollar) - 1
        elif split and char == ';':
            statement = ''.join(current).strip()
            if statement:
                pieces.append(statement)
            current = []
        else:
            # Psycopg interprets percent signs whenever parameters are supplied.
            current.append('%%' if not split and char == '%' else '%s' if not split and char == '?' else char)
        index += 1
    result = ''.join(current).strip() if split else ''.join(current)
    if split:
        if result:
            pieces.append(result)
        return pieces
    return result


# Explicit layouts keep SQLite's implicit-column upserts deterministic.
_REPLACEMENTS = {
    'diagnostics': (('id', 'state'), 'id'),
    'document_imports': (('id', 'digest', 'pages', 'characters', 'chunks'), 'id'),
    'feedback_delivery': (('run_id', 'status'), 'run_id'),
}


def translate_sql(sql):
    sql = sql.strip().rstrip(';')
    if re.fullmatch(r'BEGIN\s+IMMEDIATE', sql, re.I):
        # A transaction-scoped lock supplies SQLite's serialized write semantics
        # for the legacy diagnostic/ticket flows (not exposed by the cloud app).
        return 'SELECT pg_advisory_xact_lock(613495021)'
    pragma = re.fullmatch(r'PRAGMA\s+table_info\(([A-Za-z_][A-Za-z_0-9]*)\)', sql, re.I)
    if pragma:
        name = pragma.group(1)
        return ("SELECT ordinal_position - 1 AS cid, column_name AS name, data_type AS type, "
                "CASE WHEN is_nullable = 'NO' THEN 1 ELSE 0 END AS \"notnull\", "
                "column_default AS dflt_value, 0 AS pk FROM information_schema.columns "
                f"WHERE table_schema = current_schema() AND table_name = '{name}' ORDER BY ordinal_position")
    if re.search(r'\bsqlite_master\b', sql, re.I):
        sql = re.sub(r'\bsqlite_master\b', 'information_schema.tables', sql, flags=re.I)
        sql = re.sub(r"\btype\s*=\s*'table'", "table_schema=current_schema() AND table_type='BASE TABLE'", sql, flags=re.I)
        sql = re.sub(r'\bname\s*=', 'table_name=', sql, flags=re.I)
    if re.match(r'CREATE\s+TABLE', sql, re.I):
        sql = re.sub(r'INTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT', 'BIGSERIAL PRIMARY KEY', sql, flags=re.I)
        sql = re.sub(r'\bREAL\b', 'DOUBLE PRECISION', sql, flags=re.I)
        sql = re.sub(r'TEXT\s+DEFAULT\s+CURRENT_TIMESTAMP', 'TEXT DEFAULT (CURRENT_TIMESTAMP::text)', sql, flags=re.I)
    ignore = bool(re.match(r'INSERT\s+OR\s+IGNORE\b', sql, re.I))
    if ignore:
        sql = re.sub(r'^INSERT\s+OR\s+IGNORE\b', 'INSERT', sql, flags=re.I) + ' ON CONFLICT DO NOTHING'
    replacement = re.match(r'INSERT\s+OR\s+REPLACE\s+INTO\s+([A-Za-z_][A-Za-z_0-9]*)\s+VALUES', sql, re.I)
    if replacement:
        table = replacement.group(1).lower()
        if table not in _REPLACEMENTS:
            raise ValueError('No PostgreSQL upsert layout is registered for this table')
        columns, primary = _REPLACEMENTS[table]
        sql = re.sub(r'^INSERT\s+OR\s+REPLACE\b', 'INSERT', sql, flags=re.I)
        sql += ' ON CONFLICT (' + primary + ') DO UPDATE SET ' + ','.join(
            name + '=EXCLUDED.' + name for name in columns if name != primary)
    return sql


class Cursor:
    def __init__(self, cursor):
        self._cursor = cursor

    @property
    def rowcount(self):
        return self._cursor.rowcount

    @property
    def description(self):
        return self._cursor.description

    def _row(self, values):
        if values is None:
            return None
        return Row([column.name for column in self._cursor.description], values)

    def fetchone(self):
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        return [self._row(row) for row in self._cursor.fetchall()]

    def __iter__(self):
        for row in self._cursor:
            yield self._row(row)

    def close(self):
        self._cursor.close()


class PostgresConnection:
    def __init__(self, url):
        import psycopg
        self._connection = psycopg.connect(url, connect_timeout=10)

    def execute(self, sql, params=()):
        translated = translate_sql(sql)
        cursor = self._connection.cursor()
        # A parameterless query must bypass percent parsing (LIKE 'source:%').
        cursor.execute(bind_sql(translated) if params else translated, params if params else None)
        return Cursor(cursor)

    def executemany(self, sql, params):
        cursor = self._connection.cursor()
        cursor.executemany(bind_sql(translate_sql(sql)), params)
        return Cursor(cursor)

    def executescript(self, sql):
        for statement in split_statements(sql):
            self.execute(statement)

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        self.rollback() if kind else self.commit()
        return False


def open_connection(target):
    if str(target).startswith(('postgres://', 'postgresql://')):
        return PostgresConnection(str(target))
    connection = sqlite3.connect(str(target), timeout=10)
    connection.row_factory = sqlite3.Row
    return connection
