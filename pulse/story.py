"""
Are two reports about the same accident? News of one crash keeps coming for a day or two, in two languages and with different place names
("Sriperumbudur", or only its district "Kancheepuram"), so place and hour alone would make a new incident of every follow-up.
"""
import re
from rapidfuzz import fuzz

WINDOW_H = 48                                            # how long after a crash a story about it can still join it
SAME = 1.5
DISTRICTS = {"Kancheepuram", "Chengalpattu", "Tiruvallur"}      # also district names: "in Kancheepuram" may mean 40 km from the town
_NUM = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_NUM |= {"ஒருவர்": 1, "இருவர்": 2, "மூவர்": 3, "நால்வர்": 4, "ஐவர்": 5}
_N = r"(\d{1,3}|" + "|".join(_NUM) + r")\+?"
_WHO = r"(?:\s+(?:people|persons|passengers|men|women|youths|others|பேர்))?"
_DEAD = re.compile(rf"(?<!\w){_N}{_WHO}\s+(?:were\s+|are\s+)?(?:killed|dead|die\b|died|dies|பலி|உயிரிழ|மரண|சாவு)|\bkill(?:s|ed|ing)\s+(?:at least\s+)?{_N}(?!\w)", re.I)
_HURT = re.compile(rf"(?<!\w){_N}{_WHO}\s+(?:were\s+|are\s+)?(?:injured|hurt|wounded|(?:படு)?காய)|\binjur(?:es|ed|ing)\s+(?:over\s+|at least\s+)?{_N}(?!\w)", re.I)
_RIDES = {"bus": r"\bbus(?:es)?\b|பேருந்து|பஸ்", "lorry": r"\b(?:lorry|lorries|trucks?|tankers?)\b|லாரி", "car": r"\bcars?\b|(?<![\u0b80-\u0bff])கார்(?![\u0b80-\u0bff])",
          "bike": r"\b(?:bikes?|two-?wheelers?|motor ?(?:cycles?|bikes?)|scooters?)\b|பைக்|இருசக்கர|இரு சக்கர", "auto": r"\bautos?(?:rickshaws?)?\b|ஆட்டோ",
          "train": r"\btrains?\b|ரயில்"}


def _count(rx, text):
    m = rx.search(text)
    w = m and next(g for g in m.groups() if g).lower()
    return None if not m else int(w) if w.isdigit() else _NUM[w]


def headline(text):
    return re.split(r"\s[-|]\s|\.\s|\n", (text or "").strip(), maxsplit=1)[0].lower()


def facts(text):
    return {"dead": _count(_DEAD, text or ""), "hurt": _count(_HURT, text or ""), "rides": {k for k, rx in _RIDES.items() if re.search(rx, text or "", re.I)}}


def match(a, b, big=False):
    """How well two texts agree, 0 to 5; SAME or more is the same accident. `big` says b's accident already has several reports: a follow-up
    that gives no numbers ("compensation for the victims of the bus accident") is then about that one."""
    x, y = facts(a), facts(b)
    if x["rides"] and y["rides"] and not x["rides"] & y["rides"] or None not in (x["dead"], y["dead"]) and abs(x["dead"] - y["dead"]) > 2:
        return 0
    if len(headline(a)) > 25 and fuzz.ratio(headline(a), headline(b)) >= 90:
        return 5
    n = bool(x["rides"] & y["rides"]) + (x["dead"] == y["dead"] and (x["dead"] or 0) > 1) + (x["hurt"] == y["hurt"] and (x["hurt"] or 0) > 1)
    n += fuzz.token_sort_ratio(a.lower(), b.lower()) >= 80
    return SAME if n == 1 and big and x["rides"] & y["rides"] and x["dead"] is None and x["hurt"] is None else n


def best(text, others):
    """The best match with any of an accident's reports."""
    return max((match(text, o, len(others) >= 3) for o in others), default=0)


def near(points, d, place_a, place_b, radius):
    """Is the distance right for the same accident? Neighbouring names for the same article, or a district's name for its town, are."""
    if points < SAME:
        return False
    return d <= max(radius, 3000 if points == 5 else 0) or points >= 2 and place_a != place_b and d <= 45000 and bool({place_a, place_b} & DISTRICTS)


# ---------------------------------------------------------------- videos and the comments under them
def video_id(url):
    m = re.search(r"youtube\.com/watch\?v=([\w-]{6,})", url or "")
    return m and m[1]


def is_comment(url):
    return bool(video_id(url)) and "&lc=" in url


def own_words(text):
    """A comment without the video title that the collector puts in front of it."""
    return re.sub(r'^\[Comment on video ".*?"\]\s*', "", text or "", flags=re.S)
