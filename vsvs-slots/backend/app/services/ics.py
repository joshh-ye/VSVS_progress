"""Parse an .ics calendar export into busy (start, end, title) triples.

Handles the things real Google / Apple / Outlook exports contain that the
old regex parser did not:
  * UTC ("Z") and TZID-qualified timestamps → converted to CALENDAR_TZ
  * all-day events (DATE values) → treated as busy for the whole day window
  * recurring events (RRULE / RDATE / EXDATE) → expanded within the range
  * cancelled events (STATUS:CANCELLED) → skipped

Everything returned is a naive local datetime, matching how sections and
availability are stored.
"""

from datetime import date, datetime, time, timedelta

from dateutil.rrule import rruleset, rrulestr
from icalendar import Calendar

from ..config import DAY_END_HOUR, DAY_START_HOUR
from .google_cal import CAL_TZ


def _to_local(value) -> datetime | None:
    """Normalise an icalendar DTSTART/DTEND value to naive local time."""
    if isinstance(value, datetime):
        if value.tzinfo is None:  # floating time → assume local
            return value
        return value.astimezone(CAL_TZ).replace(tzinfo=None)
    if isinstance(value, date):  # all-day
        return datetime.combine(value, time(0, 0))
    return None


def _all_day(value) -> bool:
    return isinstance(value, date) and not isinstance(value, datetime)


def parse_ics(text: str, range_start: datetime, range_end: datetime) -> list[tuple[datetime, datetime, str]]:
    cal = Calendar.from_ical(text)
    busy: list[tuple[datetime, datetime, str]] = []

    for ev in cal.walk("VEVENT"):
        if str(ev.get("STATUS", "")).upper() == "CANCELLED":
            continue
        if str(ev.get("TRANSP", "")).upper() == "TRANSPARENT":
            continue  # "free" events (e.g. reminders) don't block time
        dtstart_prop = ev.get("DTSTART")
        if dtstart_prop is None:
            continue
        raw_start = dtstart_prop.dt
        dtend_prop = ev.get("DTEND")
        if dtend_prop is not None:
            raw_end = dtend_prop.dt
        else:
            dur = ev.get("DURATION")
            raw_end = raw_start + (dur.dt if dur is not None else timedelta(hours=1))
        title = str(ev.get("SUMMARY", "")).strip()[:200]

        start = _to_local(raw_start)
        end = _to_local(raw_end)
        if start is None or end is None:
            continue
        if _all_day(raw_start):
            # An all-day event blocks the whole program day window. DTEND for
            # all-day events is exclusive (the next day).
            start = start.replace(hour=DAY_START_HOUR)
            end = (end - timedelta(days=1)).replace(hour=DAY_END_HOUR)
            if end <= start:
                end = start.replace(hour=DAY_END_HOUR)
        duration = end - start
        if duration <= timedelta(0):
            continue

        rrule_prop = ev.get("RRULE")
        if rrule_prop is None and ev.get("RDATE") is None:
            if start < range_end and end > range_start:
                busy.append((start, end, title))
            continue

        # Recurring: expand with dateutil. Build the rule in local naive time
        # so UNTIL/EXDATE compare cleanly with the naive dtstart.
        rules = rruleset()
        try:
            if rrule_prop is not None:
                rule_text = rrule_prop.to_ical().decode()
                rule_text = _normalise_until(rule_text)
                rules.rrule(rrulestr(rule_text, dtstart=start))
        except Exception:
            # Unparseable rule: fall back to the single first occurrence.
            if start < range_end and end > range_start:
                busy.append((start, end, title))
            continue
        for prop in _as_list(ev.get("RDATE")):
            for item in prop.dts:
                dt = _to_local(item.dt)
                if dt:
                    rules.rdate(dt if isinstance(item.dt, datetime) else dt.replace(hour=start.hour, minute=start.minute))
        for prop in _as_list(ev.get("EXDATE")):
            for item in prop.dts:
                dt = _to_local(item.dt)
                if dt:
                    rules.exdate(dt if isinstance(item.dt, datetime) else dt.replace(hour=start.hour, minute=start.minute))

        for occ in rules.between(range_start - duration, range_end, inc=True):
            occ_start = occ
            occ_end = occ + duration
            if occ_start < range_end and occ_end > range_start:
                busy.append((occ_start, occ_end, title))

    busy.sort()
    return busy[:5000]


def _as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _normalise_until(rule_text: str) -> str:
    """dateutil refuses a tz-aware UNTIL with a naive dtstart; convert any
    UNTIL=...Z to local naive so expansion works."""
    parts = []
    for part in rule_text.split(";"):
        if part.startswith("UNTIL=") and part.endswith("Z"):
            stamp = part[len("UNTIL="):-1]
            try:
                dt = datetime.strptime(stamp, "%Y%m%dT%H%M%S")
            except ValueError:
                dt = datetime.strptime(stamp, "%Y%m%d")
            from datetime import timezone

            local = dt.replace(tzinfo=timezone.utc).astimezone(CAL_TZ).replace(tzinfo=None)
            part = "UNTIL=" + local.strftime("%Y%m%dT%H%M%S")
        parts.append(part)
    return ";".join(parts)
