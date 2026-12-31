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
    return one_day(text, posted_at)


# "closed for one day on 29 December", "yesterday, as a one-day trial": the day it names is also the last one
_ONE_DAY = re.compile(r"\btrial (?:run|basis|closure|diversion)\b|\bon a trial\b|\b(?:one|single|1)[- ]day\b(?! (?:after|before|later|ago|earlier))|\bfor (?:a|one) day\b|ஒரு ?நாள்(?! (?:கழித்து|முன்))|சோதனை ?முயற்சி", re.I)


def one_day(text, posted_at):
    """The single day of a trial or a one-day closure, when the text names that day. Else None: it is never guessed."""
    t, posted = text or "", posted_at.astimezone(IST).date()
    if not _ONE_DAY.search(t):
        return None
    days = {d for rx, day_first in _LIST for m in rx.finditer(t) for d in [_single(m, day_first, posted)] if d}
    if days:
        return days.pop() if len(days) == 1 else None
    for back, rx in ((1, r"\byesterday\b|நேற்று"), (0, r"\btoday\b|இன்று"), (-1, r"\btomorrow\b|நாளை")):
        if re.search(rx, t, re.I):
            return posted - timedelta(days=back)
    return None


def _single(m, day_first, posted):
    a, b, y = m.groups()
    mon, ds = (month_no(b), a) if day_first else (month_no(a), b)
    ds = re.findall(r"\d+", ds)
    return day_near(mon, int(ds[0]), y, posted) if mon and len(ds) == 1 else None


_DAY = r"\d{1,2}(?!\d)(?:st|nd|rd|th)?"
_LIST = [(re.compile(_M_EN + r"\s*(" + _DAY + r"(?:\s*(?:,|and|&)\s*" + _DAY + r"\b)*)(?!\s*(?:am|pm|:|\.\d))" + _Y, re.I), 0),
         (re.compile(r"\b(" + _DAY + r"(?:\s*(?:,|and|&)\s*" + _DAY + r")*)\s+" + _M_EN + _Y, re.I), 1),
         (re.compile(_M_TA + r"\s*(\d{1,2}(?:\s*,\s*\d{1,2})*)(?!\d)(?!\s*(?:நாட்|நாள்|மணி|பேர்))" + _Y), 0)]      # "ஜனவரியில் 15 நாட்கள்" is 15 days in January
_WEEK_EN = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_WEEK_TA = ("திங்கள்", "செவ்வா", "புதன்", "வியாழ", "வெள்ளிக்", "சனிக்", "ஞாயி")


def stated_range(text, posted_at, weekdays=True):
    """-> (first day, last day) a notice says it applies to: "today", "from today until January 3", "on Sunday", "December 30, 31". Either
    may be None. Words like "tomorrow" count from the day of posting."""
    posted, t = posted_at.astimezone(IST).date(), text or ""
    from_today = re.search(r"from today|starting today|இன்று ?முதல்", t, re.I)
    end = stated_end(t, posted_at)
    if end:
        if end == one_day(t, posted_at):
            return end, end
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


# "reopens on 5 January" dates the end of a closure, not its start
_REOPEN = re.compile(r"\b(?:re-?open\w*|resum\w*|restor\w*|complet\w*|normal\w*|ready)\b[^.;|]{0,40}|[^.;|,]{0,30}(?:மீண்டும் ?)?திறக்க\S*|[^.;|,]{0,30}திறப்பு", re.I)
_VAGUE = re.compile(r"\bnext (?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\b(?:next|this|coming) (?:week|month|year|few days)\b|\b(?:soon|shortly|in the coming days)\b|அடுத்த ?(?:வார|மாத)|விரைவில்", re.I)
_IN_MONTH = re.compile(r"\b(?:in|during|from) " + _M_EN + r"(?!\s*\d)|" + _M_TA[:-3] + r"(?<=ல்)(?!\s*\d{1,2}(?!\d)(?!\s*(?:நாட்|நாள்)))", re.I)
MONTH_ONLY = "it names a month but no day"
_SLASH = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d\d)\b")
_BARE_WEEKDAY = re.compile(r"(?<!last )(?<!every )(?<!previous )(?<!until )(?<!till )(?<!through )(?<!since )\b(" + "|".join(_WEEK_EN) + r")\b", re.I)


def plan_range(text, posted_at):
    first, last, why = _plan_range(text, posted_at)
    if first and first == last and re.search(r"\b(?:from|starting|effective|commencing|onwards)\b|முதல்", text or "", re.I):
        last = None                                       # "from Thursday": the end is not stated
    return first, last, why


def _plan_range(text, posted_at):
    """-> (first day, last day, why not clear) of a notice about the future. The first day is None when the text leaves room for doubt: it is
    never guessed. "Tomorrow" and "Sunday" count from the day of posting."""
    posted, t = posted_at.astimezone(IST).date(), _REOPEN.sub(" ", text or "")
    t = _SLASH.sub(lambda m: f"{m[1]} {_EN[int(m[2]) - 1]} {m[3]}" if 1 <= int(m[2]) <= 12 else m[0], t)
    if re.search(r"\bday after tomorrow\b|நாளை ?மறுநா|நாளை ?மறுதின", t, re.I):
        return posted + timedelta(days=2), posted + timedelta(days=2), None
    first, last = stated_range(t, posted_at, weekdays=False)
    if first or last:
        return (first, last, None) if first else (None, last, "the notice gives an end date but no start date")
    if (m := _IN_MONTH.search(t)) and 1 <= (month_no(m[1] or m[2]) - posted.month) % 12 <= 3:
        return None, None, MONTH_ONLY                     # "for 15 days in January", said in December
    if m := _VAGUE.search(t):
        return None, None, f'"{m[0].strip()}" does not name a day'
    if re.search(r"\b(?:this |the |coming )?weekend\b|வார ?இறுதி", t, re.I):
        sat = posted + timedelta(days=(5 - posted.weekday()) % 7)
        return (sat, sat + timedelta(days=1), None) if posted.weekday() < 5 else (None, None, "posted during a weekend, so it could mean this one or the next")
    found = sorted({i for i, (en, ta) in enumerate(zip(_WEEK_EN, _WEEK_TA)) if ta in t or en in {m.lower() for m in _BARE_WEEKDAY.findall(t)}},
                   key=lambda i: (i - posted.weekday()) % 7)
    if not found:
        return None, None, None
    days = [posted + timedelta(days=(i - posted.weekday()) % 7) for i in found]
    if days[0] == posted:
        return None, None, "it names the weekday it was posted on: that day or a week later"
    if len(days) > 2 or len(days) == 2 and days[1] - days[0] != timedelta(days=1):
        return None, None, "it names several separate weekdays"
    return days[0], days[-1], None


def after_move(text):
    """The part of "closure on 29 December postponed to 5 January" that holds the new date."""
    if m := re.search(_M_TA + r"\s*(\d{1,2})\s*(?:-?\s*(?:ஆம்|ம்)?\s*தேதி)?\s*-?க்கு", text or ""):
        return m[0]
    m = re.search(r"\b(?:postponed?|deferred|put off|rescheduled|pushed (?:back)?|preponed|advanced|brought forward)\b(.*)", text or "", re.I | re.S)
    return re.sub(r"^\s*from\b.*?\bto\b", " ", m[1], flags=re.I | re.S) if m else ""


def today():
    return datetime.now(IST).date()
