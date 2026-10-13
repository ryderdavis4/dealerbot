"""Structured (JSON-lines) logging to stdout."""
import json, sys, time, threading
_lock = threading.Lock()

def log(event, **kv):
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event}
    rec.update({k: v for k, v in kv.items() if v is not None})
    line = json.dumps(rec, default=str, ensure_ascii=False)
    with _lock:
        sys.stdout.write(line + "\n"); sys.stdout.flush()
