"""Reads a stated end date ("until 3 January", "Dec 29 to Jan 3", "ஜன. 3 வரை") from a report. Dates are Chennai calendar dates."""
import re
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
_EN = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_TA = ("ஜன", "பிப்", "மார்", "ஏப்", "மே", "ஜூன்", "ஜூலை", "ஆக", "செப்", "அக்", "நவ", "டிச")
_M_EN = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
_M_TA = r"((?:" + "|".join(_TA) + r")[\u0b80-\u0bff]*)\.?"
_D = r"(\d{1,2})(?:st|nd|rd|th)?\b"
_Y = r"(?:,?\s*(20\d\d))?"
_A, _B = _M_EN + r"\s*" + _D + _Y, _D + r"\s*(?:of\s+)?" + _M_EN + _Y          # "January 3", "3 January"
_END = [(re.compile(r"\b(?:until|till|up ?to|through)\s+(?:the\s+)?" + _A, re.I), 0), (re.compile(r"\b(?:until|till|up ?to|through)\s+(?:the\s+)?" + _B, re.I), 1),
        (re.compile(r"(?:" + _A.replace("(", "(?:").replace("(?:?", "(?") + r")\s*(?:to|-|–)\s*" + _A, re.I), 0),
        (re.compile(r"(?:" + _B.replace("(", "(?:").replace("(?:?", "(?") + r")\s*(?:to|-|–)\s*" + _B, re.I), 1),
        (re.compile(_M_TA + r"\s*(\d{1,2})" + _Y + r"[^\d\s]{0,12}\s*(?:(?:ஆம்|ம்)?\s*தேதி\s*)?வரை"), 0),
        (re.compile(r"(\d{1,2})\s*" + _M_TA + _Y + r"\s*வரை"), 1)]


def month_no(s):
    s = s.lower()
    return next((i % 12 + 1 for i, m in enumerate(_EN + _TA) if s.startswith(m)), None)


def day_near(month, day, year, posted):
    """The date meant by "3 January" in a post: without a year, the one nearest to (and not long before) the posting day."""
    for y in ([int(year)] if year else (posted.year - 1, posted.year, posted.year + 1)):
        try:
            d = date(y, month, day)
        except ValueError:
            return None
        if year or d >= posted - timedelta(days=60):
            return d
    return None


def stated_end(text, posted_at):
    """The last day the report says the problem will last, or None when it gives no end date."""
    posted = posted_at.astimezone(IST).date()
    for rx, day_first in _END:
        m = rx.search(text or "")
        if m:
            a, b, y = m.groups()
            month, day = (month_no(b), int(a)) if day_first else (month_no(a), int(b))
            d = month and day_near(month, day, y, posted)
            if d:
                return d
    return None


def today():
    return datetime.now(IST).date()
