"""Sync job queue shared by the legacy /api/tenants endpoint and the v2 platform."""
import os, re, json, queue, threading, secrets, traceback
from . import engine
from .adapters import now_iso
from .logs import log

JOBS_DIR = os.environ.get("DEALERBOT_JOBS_DIR", os.path.join(engine.ROOT, "state", "jobs"))
MAX_CONCURRENT_JOBS = 2
MAX_QUEUE = 20
JOB_RE = re.compile(r"^j_[0-9a-f]{24}$")
os.makedirs(JOBS_DIR, exist_ok=True)
job_q = queue.Queue(maxsize=MAX_QUEUE)
_started = [False]

def job_path(jid): return os.path.join(JOBS_DIR, jid + ".json")
def save_job(job): engine.atomic_write(job_path(job["job_id"]), job)
def load_job(jid): return engine.read_json(job_path(jid)) if JOB_RE.match(jid or "") else None

def _progress_for(tid):
    d = engine.tenant_dir(tid); msgs = []
    for f in sorted(os.listdir(d)):
        if f.startswith(".progress-"):
            p = engine.read_json(os.path.join(d, f))
            if p: msgs.append(f"{p.get('store')}: {p.get('message')}")
    return msgs

def enqueue(tid):
    cfg = engine.load_config(tid)
    if job_q.full(): raise RuntimeError("sync queue is full")
    jid = "j_" + secrets.token_hex(12)
    job = {"job_id": jid, "tenant_id": tid, "status": "queued", "created_at": now_iso(),
           "progress": {"stores_total": 1 + len(cfg["competitors"]), "stores_done": 0, "detail": []}, "counts": {}, "message": "queued"}
    save_job(job)
    cfg["last_job_id"] = jid
    engine.atomic_write(os.path.join(engine.tenant_dir(tid), "config.json"), cfg)
    job_q.put_nowait(jid)
    return jid

def worker():
    while True:
        jid = job_q.get()
        job = load_job(jid)
        if not job: continue
        tid = job["tenant_id"]
        job.update(status="running", started_at=now_iso(), message="syncing dealer inventory and competitor prices"); save_job(job)
        done_evt = threading.Event()
        def ticker():
            while not done_evt.wait(3):
                j = load_job(jid) or job
                if j.get("status") == "running":
                    j["progress"]["detail"] = _progress_for(tid); save_job(j)
        threading.Thread(target=ticker, daemon=True).start()
        def cb(sid, res):
            j = load_job(jid) or job
            j["progress"]["stores_done"] += 1
            j["counts"][sid] = {"status": res.get("status"), "units": (res.get("counts") or {}).get("total"), "priced": (res.get("counts") or {}).get("with_price"),
                                "platform": res.get("platform"), "errors": (res.get("errors") or [])[:5]}
            save_job(j)
        try:
            st = engine.sync_tenant(tid, include_used=True, parallel="thread", progress_cb=cb)
            done_evt.set()
            job = load_job(jid) or job
            s = st.get("status")
            job["status"] = {"ok": "done", "partial": "done", "needs_feed": "needs_feed"}.get(s, "error")
            own = (st.get("stores") or {}).get("own", {})
            if job["status"] == "needs_feed":
                job["message"] = (f"Could not read inventory from the dealer's public site (platform: {own.get('platform')}). A feed (CSV/XML/API) is needed for this dealer.")
            elif job["status"] == "error":
                job["message"] = "; ".join(own.get("errors") or ["sync failed"])[:500]
            else:
                job["message"] = f"synced; {st.get('priced_pairs')} priced model/trim matches" + (" (some stores partial, see counts)" if s == "partial" else "")
            job["counts"]["matched_models"] = st.get("matched_models"); job["counts"]["priced_pairs"] = st.get("priced_pairs")
        except Exception as e:
            done_evt.set()
            log("job_crashed", job=jid, trace=traceback.format_exc()[-800:])
            job = load_job(jid) or job
            job.update(status="error", message=f"internal error: {type(e).__name__}")
        job["progress"]["detail"] = []; job["finished_at"] = now_iso(); save_job(job)
        log("job_done", job=jid, tenant=tid, status=job["status"])

def recover_jobs():
    for f in os.listdir(JOBS_DIR):
        if f.endswith(".json") and not f.startswith("."):
            j = engine.read_json(os.path.join(JOBS_DIR, f))
            if j and j.get("status") in ("queued", "running"):
                j.update(status="error", message="server restarted before the job finished; re-submit", finished_at=now_iso()); save_job(j)

def start_workers():
    if _started[0]: return
    _started[0] = True
    recover_jobs()
    for _ in range(MAX_CONCURRENT_JOBS):
        threading.Thread(target=worker, daemon=True).start()
