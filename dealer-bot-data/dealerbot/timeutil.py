"""Send-window and timezone helpers (tenant-local time)."""
import datetime, zoneinfo
from . import config

def tz_of(name):
    try:
        return zoneinfo.ZoneInfo(name)
    except Exception:
        return zoneinfo.ZoneInfo(config.DEFAULT_TZ)

def local(ts, tzname):
    return datetime.datetime.fromtimestamp(ts, tz_of(tzname))

def in_window(ts, tzname, open_h=9, close_h=20):
    d = local(ts, tzname)
    return open_h <= d.hour + d.minute / 60 < close_h

def next_open(ts, tzname, open_h=9, close_h=20):
    """Next moment the window is open (== ts if already open)."""
    if in_window(ts, tzname, open_h, close_h):
        return ts
    d = local(ts, tzname)
    if d.hour >= close_h:
        d = d + datetime.timedelta(days=1)
    d = d.replace(hour=open_h, minute=0, second=0, microsecond=0)
    return d.timestamp()

def fmt(ts, tzname, with_date=True):
    d = local(ts, tzname)
    s = d.strftime("%-I:%M %p")
    return (d.strftime("%b %-d, ") + s + " " + d.strftime("%Z")) if with_date else s

def iso(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).isoformat().replace("+00:00", "Z") if ts else None
