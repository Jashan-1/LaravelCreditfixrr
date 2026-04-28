# utils/date_utils.py
from datetime import datetime, date
from dateutil import parser  # pip install python-dateutil
import re
import logging

logger = logging.getLogger(__name__)

US_INPUT_REGEX = re.compile(r'^\s*(\d{1,2})[\/\-](\d{1,2})(?:[\/\-](\d{2,4}))?\s*$')

def today_date():
    """Return today's date object (naive, local)."""
    return date.today()

def format_us(d: date | datetime) -> str:
    """Return MM/DD/YYYY string for a date or datetime."""
    if isinstance(d, datetime):
        d = d.date()
    return d.strftime("%m/%d/%Y")

def parse_to_date_us(date_str: str, today: date | None = None) -> date:
    """
    Parse incoming date string treating month-first (US) by default.
    Heuristics:
      - Accepts MM/DD/YYYY, MM/DD/YY, M/D, 'Dec 1 2024', 'December 1, 2024', ISO, etc.
      - If year is missing and result is in the future, subtract one year.
      - Always prefers month-first parsing (dayfirst=False).
    Raises ValueError if unparseable.
    """
    if today is None:
        today = today_date()

    if not date_str or not date_str.strip():
        raise ValueError("Empty date string")

    s = date_str.strip()

    # quick match for numeric month/day pattern (fast & deterministic)
    m = US_INPUT_REGEX.match(s)
    if m:
        mm = int(m.group(1))
        dd = int(m.group(2))
        yy = m.group(3)
        if yy:
            # normalize two-digit year
            y = int(yy)
            if y < 100:
                # heuristic: two-digit year -> 2000+
                y += 2000 if y < 70 else 1900
        else:
            y = today.year

        try:
            parsed = date(y, mm, dd)
        except ValueError:
            # invalid date (e.g., 2/30) -> fall back to parser
            parsed = _fallback_parse(s, today)
            parsed = _roll_year_if_future(parsed, today)
            return parsed

        # If parsed in future and year was omitted, subtract 1 year
        if not yy and parsed > today:
            try:
                candidate = parsed.replace(year=parsed.year - 1)
                if candidate <= today:
                    logger.debug("Adjusted missing-year %s -> %s", parsed, candidate)
                    return candidate
            except ValueError:
                pass

        return _roll_year_if_future(parsed, today)

    # fallback to dateutil parser but force month-first (dayfirst=False)
    return _fallback_parse(s, today)

def _fallback_parse(s: str, today: date) -> date:
    # Use dateutil parser with dayfirst=False (US)
    try:
        dt = parser.parse(s, dayfirst=False, default=datetime(today.year, 1, 1))
        parsed = dt.date()
        return _roll_year_if_future(parsed, today)
    except Exception as e:
        logger.exception("Failed to parse date '%s': %s", s, e)
        raise ValueError(f"Unrecognized date format: {s}") from e

def _roll_year_if_future(parsed: date, today: date) -> date:
    """If parsed > today, try subtracting 1 year (handles missing-year inputs)."""
    if parsed > today:
        try:
            candidate = parsed.replace(year=parsed.year - 1)
            if candidate <= today:
                logger.debug("Rolled parsed date %s back to %s", parsed, candidate)
                return candidate
        except Exception:
            pass
    return parsed

# helpers for comparisons
def to_date_for_compare(date_str: str, today: date | None = None) -> date:
    """Convenience - parse string and return date object for all comparisons."""
    return parse_to_date_us(date_str, today)
