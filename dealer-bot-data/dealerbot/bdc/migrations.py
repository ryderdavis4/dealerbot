"""Versioned, forward-only SQLite migrations. Applied once per database file at connect time (db.connect calls apply()).
Each migration runs inside one transaction and is recorded in schema_migrations; re-running is a no-op."""
import time

def _cols(c, table):
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}

def _add(c, table, col, ddl):
    if col not in _cols(c, table):
        c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

def _script(c, sql):
    # executescript() would COMMIT the open migration transaction, so run statements one by one
    for stmt in sql.split(";"):
        if stmt.strip():
            c.execute(stmt)

def m2_bdc_core(c):
    # normalized lead model: lifecycle + priority + assignment + preferences + next action (existing columns are kept)
    for col, ddl in (("lifecycle", "TEXT NOT NULL DEFAULT 'new'"), ("priority", "INTEGER"), ("priority_reasons", "TEXT NOT NULL DEFAULT '[]'"),
                     ("assigned_to", "TEXT"), ("last_contact_at", "REAL"), ("last_inbound_at", "REAL"), ("next_action", "TEXT"), ("next_action_at", "REAL"),
                     ("preferences", "TEXT NOT NULL DEFAULT '{}'"), ("email_consent", "TEXT NOT NULL DEFAULT 'transactional'"),
                     ("escalation", "TEXT"), ("flags", "TEXT NOT NULL DEFAULT '[]'"), ("merged_count", "INTEGER NOT NULL DEFAULT 0")):
        _add(c, "leads", col, ddl)
    _script(c, """
    CREATE INDEX IF NOT EXISTS leads_lifecycle ON leads(tenant_id, lifecycle);
    CREATE TABLE IF NOT EXISTS user_roles(user_id TEXT NOT NULL, tenant_id TEXT NOT NULL, role TEXT NOT NULL, set_by TEXT, set_at REAL NOT NULL,
      PRIMARY KEY(user_id, tenant_id));
    CREATE TABLE IF NOT EXISTS mfa(user_id TEXT PRIMARY KEY, secret_enc TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL,
      enabled_at REAL, last_step INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS bdc_settings(tenant_id TEXT PRIMARY KEY, kill_switch INTEGER NOT NULL DEFAULT 0, kill_reason TEXT, kill_by TEXT, kill_at REAL,
      tiers TEXT NOT NULL DEFAULT '{}', status_map TEXT NOT NULL DEFAULT '{}', showroom_hours TEXT NOT NULL DEFAULT '{}', caps TEXT NOT NULL DEFAULT '{}',
      updated_at REAL, updated_by TEXT);
    CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, type TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{}',
      idem_key TEXT NOT NULL, created_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
      next_at REAL NOT NULL, last_error TEXT, done_at REAL, UNIQUE(tenant_id, idem_key));
    CREATE INDEX IF NOT EXISTS events_due ON events(status, next_at);
    CREATE TABLE IF NOT EXISTS automation_rules(id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, name TEXT NOT NULL, trigger TEXT NOT NULL,
      conditions TEXT NOT NULL DEFAULT '{}', actions TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT 'Draft',
      rate_per_hour INTEGER NOT NULL DEFAULT 120, max_attempts INTEGER NOT NULL DEFAULT 3, consecutive_failures INTEGER NOT NULL DEFAULT 0,
      builtin TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, updated_by TEXT, UNIQUE(tenant_id, builtin));
    CREATE TABLE IF NOT EXISTS automation_runs(id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, rule_id TEXT NOT NULL, event_id TEXT NOT NULL,
      attempt INTEGER NOT NULL, status TEXT NOT NULL, dry_run INTEGER NOT NULL DEFAULT 0, started_at REAL NOT NULL, finished_at REAL,
      steps TEXT NOT NULL DEFAULT '[]', error TEXT, UNIQUE(rule_id, event_id, attempt));
    CREATE INDEX IF NOT EXISTS runs_tenant ON automation_runs(tenant_id, started_at DESC);
    CREATE TABLE IF NOT EXISTS send_ledger(idem_key TEXT NOT NULL, tenant_id TEXT NOT NULL, lead_id TEXT, draft_id TEXT, channel TEXT NOT NULL,
      content_sha TEXT NOT NULL, at REAL NOT NULL, outcome TEXT NOT NULL, PRIMARY KEY(tenant_id, idem_key));
    CREATE INDEX IF NOT EXISTS ledger_lead ON send_ledger(tenant_id, lead_id, channel, at);
    CREATE TABLE IF NOT EXISTS suppression(tenant_id TEXT NOT NULL, kind TEXT NOT NULL, value_sha TEXT NOT NULL, reason TEXT NOT NULL, at REAL NOT NULL,
      PRIMARY KEY(tenant_id, kind, value_sha));
    CREATE TABLE IF NOT EXISTS cadence_steps(id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, lead_id TEXT NOT NULL, step INTEGER NOT NULL,
      due_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'scheduled', why TEXT, draft_id TEXT, UNIQUE(lead_id, step));
    CREATE INDEX IF NOT EXISTS cadence_due ON cadence_steps(status, due_at);
    CREATE TABLE IF NOT EXISTS sync_log(id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL, at REAL NOT NULL, direction TEXT NOT NULL,
      system TEXT NOT NULL, kind TEXT NOT NULL, ok INTEGER NOT NULL, count INTEGER NOT NULL DEFAULT 0, errors TEXT NOT NULL DEFAULT '[]', detail TEXT NOT NULL DEFAULT '{}');
    CREATE INDEX IF NOT EXISTS sync_tenant ON sync_log(tenant_id, id DESC);
    CREATE TABLE IF NOT EXISTS webhook_seen(tenant_id TEXT NOT NULL, sig_sha TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(tenant_id, sig_sha));
    """)
    # existing leads: derive lifecycle from the legacy workflow status (never invents activity)
    c.execute("""UPDATE leads SET lifecycle = CASE
        WHEN stopped IS NOT NULL THEN 'do_not_contact' WHEN status='sold' THEN 'sold' WHEN status='appointment' THEN 'appointment_set'
        WHEN status IN ('replied','staff') THEN 'working' ELSE 'new' END WHERE lifecycle='new'""")

def m3_audit_chain(c):
    # tamper-evident audit: each BDC audit row carries a hash of the previous row (verify with bdc.audit.verify_chain)
    _add(c, "audit", "prev_sha", "TEXT")
    _add(c, "audit", "row_sha", "TEXT")

MIGRATIONS = [(2, "bdc_core", m2_bdc_core), (3, "audit_chain", m3_audit_chain)]

def apply(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at REAL NOT NULL)")
    done = {r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
    applied = []
    for v, name, fn in MIGRATIONS:
        if v in done:
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            fn(conn)
            conn.execute("INSERT INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)", (v, name, time.time()))
            conn.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('schema_version',?)", (str(v),))
            conn.execute("COMMIT")
            applied.append(v)
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    return applied

def status(conn):
    return [dict(version=r[0], name=r[1], applied_at=r[2]) for r in conn.execute("SELECT version,name,applied_at FROM schema_migrations ORDER BY version").fetchall()]
