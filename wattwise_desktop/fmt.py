"""Formatting helpers (same wording as the phone app's lib/grid.dart)."""
from datetime import datetime, timedelta

import grid_buckets


def parse(value):
    """API timestamp -> aware local datetime (or None)."""
    try:
        dt = grid_buckets.parse_utc(value)
    except (TypeError, ValueError):
        return None
    return dt.astimezone() if dt else None


def now():
    return datetime.now().astimezone()


def clock(dt):
    return dt.strftime("%H:%M") if dt else "—"


def duration(td):
    total = max(0, int(td.total_seconds() // 60))
    h, m = divmod(total, 60)
    return f"{h}h {m}m" if h else f"{m}m"


def hours(h):
    whole = int(h)
    m = int(round((h - whole) * 60))
    if m == 60:
        whole, m = whole + 1, 0
    return f"{whole}h {m:02d}m"


def day_word(dt, ref=None):
    """'' for today, 'tomorrow ' or 'Wed ' otherwise."""
    ref = ref or now()
    if dt.date() == ref.date():
        return ""
    if dt.date() == (ref + timedelta(days=1)).date():
        return "tomorrow "
    return dt.strftime("%a ")


def watts(v):
    try:
        return f"{int(round(float(v or 0))):,}"
    except (TypeError, ValueError):
        return "0"


def num(v):
    try:
        f = float(v or 0)
    except (TypeError, ValueError):
        return "0"
    return f"{f:.0f}" if f == int(f) else f"{f:.1f}"


def ago(dt):
    if not dt:
        return None
    mins = max(0, round((now() - dt).total_seconds() / 60))
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins} min ago"
    return f"{round(mins / 60)} h ago"


def describe_hour(bucket):
    start = bucket["start"]
    rng = f"{start:%H:%M}–{start + timedelta(hours=1):%H:%M}"
    if grid_buckets.on_fraction(bucket) is None:
        return f"{rng} · no data"
    gen = round(bucket.get("generator", 0.0) / 60)
    on, off = round(grid_buckets.utility_on(bucket) / 60), round(bucket["off"] / 60)
    return (f"{rng} · {on} min grid"
            + (f", {gen} min generator" if gen else "")
            + (f", {off} min off" if off else ""))


def count_outages(segments, since):
    count = 0
    for prev, seg in zip(segments, segments[1:]):
        start = parse(seg.get("start"))
        if seg.get("state") == "off" and prev.get("state") == "on" and start and start >= since:
            count += 1
    return count
