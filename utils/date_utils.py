import re
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_ist() -> datetime:
    return datetime.now(IST)


def today_ist_str() -> str:
    return now_ist().strftime("%Y-%m-%d")


def parse_posting_date(raw: str, reference_utc: Optional[datetime] = None) -> Optional[datetime]:
    """
    Deterministically parses ISO timestamps, epoch milliseconds/seconds, or
    relative strings like '12 hours ago', '2 days ago', 'Just now', 'Today'.
    Returns timezone-aware UTC datetime or None if unverifiable.
    """
    if not raw:
        return None
    ref = reference_utc or now_utc()
    text = str(raw).strip()

    # Epoch seconds or milliseconds
    if re.fullmatch(r"\d{10,13}", text):
        val = int(text)
        if len(text) == 13:
            val = val / 1000.0
        try:
            return datetime.fromtimestamp(val, tz=timezone.utc)
        except (ValueError, OverflowError, OSError):
            return None

    # ISO-8601
    iso_candidate = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    # Common date formats
    for fmt in (
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d %b %Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            dt = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue

    lower = text.lower()
    if any(k in lower for k in ["just now", "moments ago", "few seconds ago"]):
        return ref

    if "today" in lower:
        return ref - timedelta(hours=2)
    if "yesterday" in lower:
        return ref - timedelta(hours=24)

    m = re.search(r"(\d+)\s*\+?\s*(minute|min|hour|hr|day|week|month)s?\s*ago", lower)
    if m:
        amount = int(m.group(1))
        unit = m.group(2)
        if unit in ("minute", "min"):
            return ref - timedelta(minutes=amount)
        if unit in ("hour", "hr"):
            return ref - timedelta(hours=amount)
        if unit == "day":
            return ref - timedelta(days=amount)
        if unit == "week":
            return ref - timedelta(weeks=amount)
        if unit == "month":
            return ref - timedelta(days=30 * amount)

    return None


def compute_age_hours(posted_at: Optional[datetime], reference_utc: Optional[datetime] = None) -> Optional[float]:
    if posted_at is None:
        return None
    ref = reference_utc or now_utc()
    if posted_at.tzinfo is None:
        posted_at = posted_at.replace(tzinfo=timezone.utc)
    delta = ref - posted_at.astimezone(timezone.utc)
    return max(0.0, delta.total_seconds() / 3600.0)


def format_age_label(posted_at: Optional[datetime], age_hours: Optional[float]) -> str:
    if posted_at is None or age_hours is None:
        return "Unknown"
    ist_str = posted_at.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")
    if age_hours < 1:
        mins = max(1, int(age_hours * 60))
        age_str = f"{mins} mins ago"
    elif age_hours < 24:
        hrs = int(round(age_hours))
        age_str = f"{hrs} hour{'s' if hrs != 1 else ''} ago"
    else:
        days = int(age_hours // 24)
        rem_hrs = int(round(age_hours % 24))
        age_str = f"{days}d {rem_hrs}h ago"
    return f"{ist_str} ({age_str})"
