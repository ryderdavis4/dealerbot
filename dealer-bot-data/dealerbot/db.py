"""SQLite storage (WAL, per-thread connections, explicit transactions)."""
import sqlite3, threading, os, json, contextlib
from . import config

SCHEMA_VERSION = 1
_local = threading.local()
_init_lock = threading.Lock()
_inited = set()

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS tenants(
  id TEXT PRIMARY KEY, key TEXT UNIQUE NOT NULL, lead_secret TEXT NOT NULL, name TEXT NOT NULL, website TEXT NOT NULL,
  brands TEXT NOT NULL DEFAULT '[]', address TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
  timezone TEXT NOT NULL, window_open INTEGER NOT NULL DEFAULT 9, window_close INTEGER NOT NULL DEFAULT 20,
  settings TEXT NOT NULL DEFAULT '{}', rev INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL,
  sync_job_id TEXT, last_sync_enqueued REAL);
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL, pw_hash TEXT NOT NULL,
  created_at REAL NOT NULL, last_login REAL, disabled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS memberships(
  user_id TEXT NOT NULL REFERENCES users(id), tenant_id TEXT NOT NULL REFERENCES tenants(id),
  role TEXT NOT NULL CHECK(role IN ('manager','salesperson')), created_at REAL NOT NULL, PRIMARY KEY(user_id, tenant_id));
CREATE TABLE IF NOT EXISTS sessions(
  id_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, tenant_id TEXT NOT NULL, csrf TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL, last_seen REAL NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS invites(
  id_hash TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, email TEXT NOT NULL, role TEXT NOT NULL, created_by TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL, used_at REAL);
CREATE TABLE IF NOT EXISTS leads(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, created_at REAL NOT NULL, source TEXT NOT NULL, channel_in TEXT NOT NULL DEFAULT 'webhook',
  first TEXT NOT NULL DEFAULT '', last TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
  vehicle TEXT NOT NULL DEFAULT '{}', comments TEXT NOT NULL DEFAULT '', timeframe TEXT NOT NULL DEFAULT '', trade TEXT NOT NULL DEFAULT '',
  lang TEXT NOT NULL DEFAULT 'en', status TEXT NOT NULL DEFAULT 'new', unread INTEGER NOT NULL DEFAULT 1, is_test INTEGER NOT NULL DEFAULT 0,
  stopped TEXT, sms_consent INTEGER NOT NULL DEFAULT 0, sms_consent_source TEXT, sms_consent_at REAL, sms_consent_text TEXT,
  consent_note TEXT, dedupe_key TEXT, external_id TEXT, first_response_at REAL, first_response_method TEXT, first_approved_at REAL, raw_sha TEXT, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS leads_tenant ON leads(tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS leads_dedupe ON leads(tenant_id, dedupe_key);
CREATE INDEX IF NOT EXISTS leads_raw ON leads(tenant_id, raw_sha);
CREATE TABLE IF NOT EXISTS drafts(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, lead_id TEXT NOT NULL, kind TEXT NOT NULL, day INTEGER, channel TEXT NOT NULL,
  to_addr TEXT NOT NULL DEFAULT '', subject TEXT NOT NULL DEFAULT '', body TEXT NOT NULL, orig_body TEXT NOT NULL,
  status TEXT NOT NULL, drafter TEXT NOT NULL, facts TEXT NOT NULL DEFAULT '{}', hold_reason TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL, approved_by TEXT, approved_at REAL, scheduled_for REAL, sent_at REAL,
  edited INTEGER NOT NULL DEFAULT 0, delivery TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS drafts_tenant ON drafts(tenant_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS drafts_lead ON drafts(lead_id);
CREATE TABLE IF NOT EXISTS messages(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, lead_id TEXT NOT NULL, direction TEXT NOT NULL, channel TEXT NOT NULL,
  subject TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '', at REAL NOT NULL, draft_id TEXT, provider TEXT, provider_id TEXT, is_test INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS messages_lead ON messages(lead_id, at);
CREATE TABLE IF NOT EXISTS appointments(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, lead_id TEXT NOT NULL, start_ts REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  notes TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS appts_tenant ON appointments(tenant_id, start_ts);
CREATE TABLE IF NOT EXISTS followups(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, lead_id TEXT NOT NULL, day INTEGER NOT NULL, due_at REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'scheduled', why TEXT, draft_id TEXT);
CREATE INDEX IF NOT EXISTS followups_due ON followups(status, due_at);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT, user_id TEXT, at REAL NOT NULL, action TEXT NOT NULL,
  entity TEXT, entity_id TEXT, detail TEXT NOT NULL DEFAULT '{}', ip TEXT);
CREATE INDEX IF NOT EXISTS audit_tenant ON audit(tenant_id, id DESC);
CREATE TABLE IF NOT EXISTS outbox(
  id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, lead_id TEXT, draft_id TEXT, channel TEXT NOT NULL, to_addr TEXT NOT NULL,
  subject TEXT NOT NULL DEFAULT '', body TEXT NOT NULL, at REAL NOT NULL, sink TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS outbox_tenant ON outbox(tenant_id, at DESC);
"""

def path():
    return config.DB_PATH

def connect():
    p = path()
    c = getattr(_local, "conn", None)
    if c is not None and getattr(_local, "path", None) == p:
        return c
    os.makedirs(os.path.dirname(p), exist_ok=True)
    conn = sqlite3.connect(p, timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=8000")
    with _init_lock:
        if p not in _inited:
            conn.executescript(SCHEMA)
            conn.execute("INSERT OR IGNORE INTO meta(k,v) VALUES('schema_version',?)", (str(SCHEMA_VERSION),))
            from .bdc import migrations as _mig      # versioned migrations (BDC core, audit chain); no-op when already applied
            _mig.apply(conn)
            _inited.add(p)
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass
    _local.conn, _local.path = conn, p
    return conn

def reset_thread_conn():
    c = getattr(_local, "conn", None)
    if c:
        try: c.close()
        except Exception: pass
    _local.conn = None

@contextlib.contextmanager
def tx():
    """BEGIN IMMEDIATE ... COMMIT/ROLLBACK (re-entrant: an inner tx joins the outer one)."""
    c = connect()
    if getattr(_local, "in_tx", False):
        yield c
        return
    c.execute("BEGIN IMMEDIATE")
    _local.in_tx = True
    try:
        yield c
        c.execute("COMMIT")
    except BaseException:
        c.execute("ROLLBACK")
        raise
    finally:
        _local.in_tx = False

def one(sql, args=()):
    return connect().execute(sql, args).fetchone()

def all_(sql, args=()):
    return connect().execute(sql, args).fetchall()

def run(sql, args=()):
    return connect().execute(sql, args)

def jl(s, default=None):
    try:
        return json.loads(s) if s else default
    except ValueError:
        return default

def bump(tenant_id):
    """Increment the tenant change counter (clients poll it for real-time updates)."""
    connect().execute("UPDATE tenants SET rev = rev + 1 WHERE id=?", (tenant_id,))

def audit(tenant_id, user_id, action, entity=None, entity_id=None, detail=None, ip=None):
    """Append-only audit row. Each row carries sha256(previous row hash + this row), so edits or deletions are detectable
    (bdc.audit_verify walks the chain)."""
    import hashlib
    c = connect()
    at, det = config.now(), json.dumps(detail or {}, default=str)
    if tenant_id in config.DEMO_TENANTS:
        c.execute("INSERT INTO audit(tenant_id,user_id,at,action,entity,entity_id,detail,ip) VALUES(?,?,?,?,?,?,?,?)", (tenant_id, user_id, at, action, entity, entity_id, det, ip))
        return
    prev = c.execute("SELECT row_sha FROM audit WHERE row_sha IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    prev = prev[0] if prev else ""
    row = hashlib.sha256(json.dumps([prev, tenant_id, user_id, at, action, entity, entity_id, det, ip], default=str).encode()).hexdigest()
    c.execute("INSERT INTO audit(tenant_id,user_id,at,action,entity,entity_id,detail,ip,prev_sha,row_sha) VALUES(?,?,?,?,?,?,?,?,?,?)",
              (tenant_id, user_id, at, action, entity, entity_id, det, ip, prev, row))
