"""Split grid on/off segments from /api/grid into local-time hourly buckets."""
from datetime import datetime, timedelta, timezone


def parse_utc(value):
    """Parse an ISO timestamp from the API (UTC, 'Z' suffix) into an aware datetime."""
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def bucket_hours(segments, start, hours):
    """
    Return `hours` buckets starting at `start` (an aware datetime on an hour boundary).
    Each bucket: {"start": aware datetime, "on": seconds, "off": seconds,
    "generator": seconds}. Seconds not counted in on/off had no data.

    "on" stays the total time with AC input; "generator" is the part of it the user
    marked as a genset run, so on - generator is real utility ("gov") power.
    """
    buckets = [{"start": start + timedelta(hours=i), "on": 0.0, "off": 0.0, "generator": 0.0}
               for i in range(hours)]
    range_end = start + timedelta(hours=hours)
    for seg in segments or []:
        s, e = parse_utc(seg.get("start")), parse_utc(seg.get("end"))
        state = seg.get("state")
        if not s or not e or state not in ("on", "off") or e <= start or s >= range_end:
            continue
        is_generator = state == "on" and seg.get("source") == "generator"
        s, e = max(s, start), min(e, range_end)
        idx = int((s - start).total_seconds() // 3600)
        while s < e and idx < hours:
            chunk_end = min(e, start + timedelta(hours=idx + 1))
            seconds = (chunk_end - s).total_seconds()
            buckets[idx][state] += seconds
            if is_generator:
                buckets[idx]["generator"] += seconds
            s = chunk_end
            idx += 1
    return buckets


def local_hour_floor(now=None):
    now = now or datetime.now().astimezone()
    return now.replace(minute=0, second=0, microsecond=0)


def last_24_hours(segments, now=None):
    """24 buckets ending with the current (partial) local hour."""
    top = local_hour_floor(now)
    return bucket_hours(segments, top - timedelta(hours=23), 24)


def last_7_days(segments, now=None):
    """7 rows (oldest first) of 24 local hours each; the last row is today."""
    today = local_hour_floor(now).replace(hour=0)
    return [bucket_hours(segments, today - timedelta(days=6 - d), 24) for d in range(7)]


def on_fraction(bucket):
    """Share of the covered part of the hour that had grid power, or None if no data."""
    covered = bucket["on"] + bucket["off"]
    return None if covered < 60 else bucket["on"] / covered


def generator_fraction(bucket):
    """Share of the covered part of the hour that ran on a generator, or None."""
    covered = bucket["on"] + bucket["off"]
    return None if covered < 60 else bucket.get("generator", 0.0) / covered


def utility_on(bucket):
    """Seconds of real utility power in the hour."""
    return max(0.0, bucket["on"] - bucket.get("generator", 0.0))


def total_on_hours(buckets):
    return sum(b["on"] for b in buckets) / 3600.0


def total_generator_hours(buckets):
    return sum(b.get("generator", 0.0) for b in buckets) / 3600.0
