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


_DAY = r"\d{1,2}(?:st|nd|rd|th)?"
_LIST = [(re.compile(_M_EN + r"\s*(" + _DAY + r"(?:\s*(?:,|and|&)\s*" + _DAY + r"\b)*)(?!\s*(?:am|pm|:|\.\d))" + _Y, re.I), 0),
         (re.compile(r"\b(" + _DAY + r"(?:\s*(?:,|and|&)\s*" + _DAY + r")*)\s+" + _M_EN + _Y, re.I), 1),
         (re.compile(_M_TA + r"\s*(\d{1,2}(?:\s*,\s*\d{1,2})*)" + _Y), 0)]
_WEEK_EN = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_WEEK_TA = ("திங்கள்", "செவ்வா", "புதன்", "வியாழ", "வெள்ளிக்", "சனிக்", "ஞாயி")


def stated_range(text, posted_at, weekdays=True):
    """-> (first day, last day) a notice says it applies to: "today", "from today until January 3", "on Sunday", "December 30, 31". Either
    may be None. Words like "tomorrow" count from the day of posting."""
    posted, t = posted_at.astimezone(IST).date(), text or ""
    from_today = re.search(r"from today|starting today|இன்று ?முதல்", t, re.I)
    end = stated_end(t, posted_at)
    if end:
        first = posted if from_today else None
        if not first:                                     # "December 29 to January 3": the first date written
            for rx, day_first in _LIST:
                m = rx.search(t)
                if m:
                    a, b, y = m.groups()
                    first = day_near(month_no(b if day_first else a) or 0, int(re.search(r"\d+", a if day_first else b)[0]), y, posted) if month_no(b if day_first else a) else None
                    break
        return (first if first and first < end else posted if from_today else None), end
    if from_today:
        return posted, None
    for rx, day_first in _LIST:
        m = rx.search(t)
        if m:
            a, b, y = m.groups()
            mon, days = (month_no(b), a) if day_first else (month_no(a), b)
            ds = [d for d in (day_near(mon, int(x), y, posted) for x in re.findall(r"\d+", days)) if d] if mon else []
            if ds:
                return min(ds), max(ds)
    if re.search(r"\btoday\b|இன்று", t, re.I):
        return posted, posted
    if re.search(r"\btomorrow\b|நாளை", t, re.I):
        d = posted + timedelta(days=1)
        return d, d
    for i, (en, ta) in enumerate(zip(_WEEK_EN, _WEEK_TA) if weekdays else ()):
        if re.search(rf"\b(on|this|coming) {en}\b|{ta}", t, re.I):
            d = posted + timedelta(days=(i - posted.weekday()) % 7)
            return d, d
    return None, None


def today():
    return datetime.now(IST).date()
