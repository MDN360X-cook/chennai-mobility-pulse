"""
The one list of problem types: 4 main categories with 33 subcategories, and Uncategorised for what fits nowhere. Everything else (AI
prompt, keyword rules, severity, routing, UI filters, icons) reads it from here; the UI gets it from GET /api/taxonomy.

The rows below are the defaults. Staff change names, order and keywords on the "Categories & keywords" page: categories.py keeps that in the
database and calls apply(), so MAIN_LABEL and SUBS always hold the current list. IDs never change.

The main category is always looked up from the subcategory, never guessed separately. `old` is the closest of the 11 category names used
before; incidents.category keeps it so older code still works.
"""
import re, unicodedata

NOWHERE = "uncategorised"
NO_AGENCY = "Not decided"
DEFAULT_MAINS = [("general", "Road", "சாலை", "traffic"), ("mtc_bus", "Bus", "பேருந்து", "bus"), ("metro", "Metro", "மெட்ரோ", "metro"),
                 ("suburban", "Suburban train", "புறநகர் ரயில்", "train"), (NOWHERE, "Uncategorised", "வகைப்படுத்தப்படாதவை", "other")]
AGENCY_OF = {"mtc_bus": "MTC", "metro": "CMRL", "suburban": "Southern Railway"}

CONGESTION, WATER, DAMAGE, CLOSURE, HAZARD, TRANSIT = ("Traffic congestion", "Waterlogging & drainage", "Road damage", "Road closures",
                                                       "Accidents & hazards", "Public transport")          # the assessment groups in assess.py
SR = "Southern Railway"
PLANNING = "CUMTA planning"                               # frequency, stops, routes and connections are planned, not repaired

# id, main, English, Tamil, base severity, authority, assessment group, icon, old category
_ROWS = [
    ("bus_delay", "mtc_bus", "Delay / not arriving", "தாமதம் / வரவில்லை", 15, "MTC", TRANSIT, "bus", "bus_delay"),
    ("bus_low_frequency", "mtc_bus", "Low frequency / not enough services", "குறைந்த சேவை / போதிய பேருந்துகள் இல்லை", 15, PLANNING, TRANSIT, "bus", "bus_delay"),
    ("bus_breakdown", "mtc_bus", "Breakdown", "பேருந்து பழுது", 20, "MTC", TRANSIT, "bus", "bus_breakdown"),
    ("bus_overcrowding", "mtc_bus", "Overcrowding", "கூட்ட நெரிசல்", 15, "MTC", TRANSIT, "bus", "overcrowding"),
    ("bus_route_change", "mtc_bus", "Route change or cancelled", "வழித்தட மாற்றம் அல்லது ரத்து", 15, PLANNING, TRANSIT, "bus", "bus_delay"),
    ("bus_accident", "mtc_bus", "Bus accident", "பேருந்து விபத்து", 40, "MTC", HAZARD, "accident", "accident"),
    ("bus_stop", "mtc_bus", "Bus stop / terminus problem", "பேருந்து நிறுத்தம் / நிலையப் பிரச்சினை", 10, PLANNING, TRANSIT, "bus", "bus_delay"),
    ("bus_staff_fare", "mtc_bus", "Staff, fare or ticket problem", "பணியாளர், கட்டணம் அல்லது டிக்கெட் பிரச்சினை", 10, "MTC", TRANSIT, "bus", "bus_delay"),

    ("metro_delay", "metro", "Delay", "தாமதம்", 30, "CMRL", TRANSIT, "metro", "metro_disruption"),
    ("metro_low_frequency", "metro", "Low frequency / not enough services", "குறைந்த சேவை / போதிய ரயில்கள் இல்லை", 15, "CMRL", TRANSIT, "metro", "metro_disruption"),
    ("metro_stopped", "metro", "Service stopped / technical fault", "சேவை நிறுத்தம் / தொழில்நுட்பக் கோளாறு", 30, "CMRL", TRANSIT, "metro", "metro_disruption"),
    ("metro_overcrowding", "metro", "Overcrowding", "கூட்ட நெரிசல்", 15, "CMRL", TRANSIT, "metro", "overcrowding"),
    ("metro_station", "metro", "Station, lift or escalator problem", "நிலையம், லிஃப்ட் அல்லது எஸ்கலேட்டர் பிரச்சினை", 10, "CMRL", TRANSIT, "metro", "metro_disruption"),
    ("metro_ticket", "metro", "Ticket / QR / card problem", "டிக்கெட் / QR / அட்டை பிரச்சினை", 10, "CMRL", TRANSIT, "metro", "metro_disruption"),
    ("metro_parking", "metro", "Parking or last-mile problem", "வாகன நிறுத்தம் அல்லது இணைப்புப் பயணப் பிரச்சினை", 10, "CMRL", TRANSIT, "metro", "metro_disruption"),

    ("suburban_delay", "suburban", "Delay", "தாமதம்", 30, SR, TRANSIT, "train", "train_disruption"),
    ("suburban_low_frequency", "suburban", "Low frequency / not enough services", "குறைந்த சேவை / போதிய ரயில்கள் இல்லை", 15, SR, TRANSIT, "train", "train_disruption"),
    ("suburban_cancelled", "suburban", "Cancelled or diverted", "ரத்து அல்லது மாற்றுப் பாதை", 30, SR, TRANSIT, "train", "train_disruption"),
    ("suburban_line_block", "suburban", "Line block / maintenance", "பாதை அடைப்பு / பராமரிப்புப் பணி", 30, SR, TRANSIT, "train", "train_disruption"),
    ("suburban_signal_fault", "suburban", "Signal or technical fault", "சிக்னல் அல்லது தொழில்நுட்பக் கோளாறு", 30, SR, TRANSIT, "train", "train_disruption"),
    ("suburban_overcrowding", "suburban", "Overcrowding", "கூட்ட நெரிசல்", 15, SR, TRANSIT, "train", "overcrowding"),
    ("suburban_derailment", "suburban", "Derailment or accident", "தடம் புரளல் அல்லது விபத்து", 40, SR, HAZARD, "accident", "accident"),
    ("suburban_station", "suburban", "Station problem", "நிலையப் பிரச்சினை", 10, SR, TRANSIT, "train", "train_disruption"),

    ("congestion", "general", "Congestion", "போக்குவரத்து நெரிசல்", 25, "GCTP", CONGESTION, "traffic", "congestion"),
    ("accident", "general", "Accident", "விபத்து", 40, "GCTP", HAZARD, "accident", "accident"),
    ("pothole", "general", "Pothole / road damage", "பள்ளம் / சாலை சேதம்", 15, "GCC", DAMAGE, "road", "road_damage"),
    ("waterlogging", "general", "Waterlogging", "மழைநீர் தேக்கம்", 30, "GCC", WATER, "water", "waterlogging"),
    ("road_closed", "general", "Road or flyover closed", "சாலை அல்லது மேம்பாலம் மூடல்", 40, "GCTP", CLOSURE, "closed", "road_blocked"),
    ("road_blockade", "general", "Road blocked by a protest", "சாலை மறியல்", 40, "GCTP", CLOSURE, "closed", "road_blocked"),
    ("road_work", "general", "Road work / metro work diversion", "சாலைப் பணி / மெட்ரோ பணி மாற்றுப்பாதை", 40, "GCTP", CLOSURE, "work", "road_blocked"),
    ("signal_not_working", "general", "Signal not working", "சிக்னல் வேலை செய்யவில்லை", 25, "GCTP", CONGESTION, "signal", "congestion"),
    ("obstruction", "general", "Fallen tree or obstruction", "விழுந்த மரம் அல்லது தடை", 40, "GCTP", CLOSURE, "tree", "road_blocked"),
    ("footpath", "general", "Footpath / pedestrian problem", "நடைபாதை / பாதசாரி பிரச்சினை", 10, "GCC", HAZARD, "walk", "pedestrian"),
    ("illegal_parking", "general", "Illegal parking", "சட்டவிரோத வாகன நிறுத்தம்", 10, "GCTP", CONGESTION, "parking", "congestion"),

    (NOWHERE, NOWHERE, "Uncategorised", "வகைப்படுத்தப்படாதவை", 15, NO_AGENCY, TRANSIT, "other", NOWHERE),
]
DEFAULT_SUBS = {r[0]: dict(zip(("id", "main", "label", "label_ta", "severity", "authority", "group", "icon", "old"), r)) for r in _ROWS}
SUBS = {i: {**s, "hidden": False, "is_default": True} for i, s in DEFAULT_SUBS.items()}
MAIN_LABEL = {m[0]: m[1] for m in DEFAULT_MAINS}
OLD = ["congestion", "accident", "road_blocked", "bus_delay", "bus_breakdown", "metro_disruption", "overcrowding", "waterlogging",
       "road_damage", "pedestrian", "train_disruption", NOWHERE]
# an old category name -> its subcategory. "overcrowding" never said bus, metro or train, so it has none
FROM_OLD = {"congestion": "congestion", "accident": "accident", "road_blocked": "road_closed", "bus_delay": "bus_delay",
            "bus_breakdown": "bus_breakdown", "metro_disruption": "metro_stopped", "waterlogging": "waterlogging", "road_damage": "pothole",
            "pedestrian": "footpath", "train_disruption": "suburban_cancelled", NOWHERE: NOWHERE}
UNDECIDED = "Overcrowding: the report does not say bus, metro or train"

# The words the rules below look for, as staff see them on the "Categories & keywords" page. Switching one off hides it from the rules.
COMMON = {"bus", "buses", "train", "trains", "metro", "road", "roads", "traffic", "chennai", "today", "problem", "issue", "station", "service", "பேருந்து", "பஸ்", "ரயில்", "மெட்ரோ", "சாலை", "சென்னை"}
KEYWORDS = {
    "bus_delay": {"english": "delay|late|not coming|waiting|no bus", "tamil": "தாமதம்|வரவில்லை|காத்திருப்பு", "tanglish": "varala|varavae"},
    "bus_low_frequency": {"english": "shortage|frequency|not enough|insufficient|more buses", "tamil": "பற்றாக்குறை|போதிய|குறைவான"},
    "bus_breakdown": {"english": "breakdown|broke down|stalled|puncture", "tamil": "பழுது|நடுவழியில்"},
    "bus_overcrowding": {"english": "overcrowded|crowd|packed", "tamil": "கூட்டம்|கூட்ட நெரிசல்|நிரம்பி", "tanglish": "kootam|nikka idam illa"},
    "bus_route_change": {"english": "cancelled|route change|route diverted|curtailed", "tamil": "ரத்து"},
    "bus_accident": {"english": "accident|crash|collision|hit by", "tamil": "விபத்து|மோதி|மோதல்"},
    "bus_stop": {"english": "bus stop damaged|bus shelter damaged|bus stop no shelter|bus stand dirty"},
    "bus_staff_fare": {"english": "conductor|rude|overcharged|fare|ticket", "tamil": "நடத்துனர்|ஓட்டுநர்|டிக்கெட்|கட்டணம்"},
    "metro_delay": {"english": "delay|late|waiting", "tamil": "தாமதம்|வரவில்லை", "tanglish": "varala"},
    "metro_low_frequency": {"english": "frequency|not enough|shortage", "tamil": "பற்றாக்குறை|போதிய"},
    "metro_stopped": {"english": "stopped|suspended|disrupted|technical|glitch|snag|cancelled", "tamil": "பாதிப்பு|கோளாறு|நிறுத்தம்|ரத்து"},
    "metro_overcrowding": {"english": "overcrowded|crowd|packed", "tamil": "கூட்டம்|கூட்ட நெரிசல்", "tanglish": "kootam"},
    "metro_station": {"english": "lift|elevator|escalator", "tamil": "எஸ்கலேட்டர்|லிஃப்ட்"},
    "metro_ticket": {"english": "ticket|qr|smart card|travel card|token|fare", "tamil": "டிக்கெட்|பயணச்சீட்டு|கட்டணம்"},
    "metro_parking": {"english": "parking|last mile|feeder", "tamil": "பார்க்கிங்"},
    "suburban_delay": {"english": "delay|late|waiting", "tamil": "தாமதம்|வரவில்லை", "tanglish": "varala"},
    "suburban_low_frequency": {"english": "shortage|frequency|not enough|resume|restore", "tamil": "பற்றாக்குறை|போதிய"},
    "suburban_cancelled": {"english": "cancelled|diverted|short terminated|not running", "tamil": "ரத்து|மாற்று பாதை"},
    "suburban_line_block": {"english": "line block|mega block|maintenance|engineering work|yard remodelling", "tamil": "பராமரிப்பு"},
    "suburban_signal_fault": {"english": "signal failure|overhead wire|overhead cable|technical|snag|fault", "tamil": "கோளாறு|பழுது"},
    "suburban_overcrowding": {"english": "overcrowded|crowd|packed", "tamil": "கூட்டம்|கூட்ட நெரிசல்", "tanglish": "kootam"},
    "suburban_derailment": {"english": "derailed|derailment|accident|collision", "tamil": "தடம் புரண்டது|விபத்து"},
    "suburban_station": {"english": "platform|foot overbridge|entrance|ticket counter", "tamil": "நடைமேடை"},
    "congestion": {"english": "traffic|jam|congestion|slow moving|bumper to bumper", "tamil": "நெரிசல்|போக்குவரத்து"},
    "accident": {"english": "accident|crash|collision|collided|hit by", "tamil": "விபத்து|மோதி|மோதல்"},
    "pothole": {"english": "pothole|plot hole|damaged road|road damage|crater|worst road", "tamil": "குண்டும் குழியும்|சாலை பள்ளம்", "tanglish": "kuzhi|pallam|road mosam"},
    "waterlogging": {"english": "waterlogging|waterlogged|flood|flooding|water stagnation|knee deep|inundated", "tamil": "வெள்ளம்|தண்ணீர்|நீர் தேங்கி", "tanglish": "thanni"},
    "road_closed": {"english": "road closed|road blocked|flyover closed|bridge closed|closure|blocked", "tamil": "சாலை மூடல்|பாலம் மூடல்"},
    "road_blockade": {"english": "road blockade|road roko|rasta roko", "tamil": "சாலை மறியல்|மறியல்"},
    "road_work": {"english": "diversion|diverted|road work", "tamil": "மாற்று பாதை|போக்குவரத்து மாற்றம்"},
    "signal_not_working": {"english": "signal not working|signal failure|signal fault|signal off", "tamil": "சிக்னல் பழுது|சிக்னல் வேலை செய்யவில்லை", "tanglish": "signal work aagala"},
    "obstruction": {"english": "tree fell|fallen tree|uprooted tree|lorry overturned|truck stalled|vehicle breakdown", "tamil": "மரம் விழுந்தது|மரம் சாய்ந்து", "tanglish": "maram vizhund"},
    "footpath": {"english": "footpath|pavement|sidewalk|pedestrian|crossing|streetlight|wheelchair", "tamil": "நடைபாதை|பாதசாரி"},
    "illegal_parking": {"english": "illegal parking|wrong parking|double parking|no parking", "tamil": "சட்டவிரோத பார்க்கிங்"},
    NOWHERE: {"english": "auto refused|auto fare|cab cancelled|cab overcharged|share auto fare", "tamil": "ஆட்டோ கட்டணம்"},
}

# Lucide icon shapes. Colour shows severity; the icon shows what the problem is
ICONS = {
    "other": ("Other", '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>'),
    "traffic": ("Traffic", '<path d="M19 17h2c.6 0 1-.4 1-1v-3c0-.9-.7-1.7-1.5-1.9C18.7 10.6 16 10 16 10s-1.3-1.4-2.2-2.3c-.5-.4-1.1-.7-1.8-.7H5c-.6 0-1.1.4-1.4.9l-1.4 2.9A3.7 3.7 0 0 0 2 12v4c0 .6.4 1 1 1h2"/><circle cx="7" cy="17" r="2"/><path d="M9 17h6"/><circle cx="17" cy="17" r="2"/>'),
    "water": ("Waterlogging", '<path d="M12 22a7 7 0 0 0 7-7c0-2-1-3.9-3-5.5s-3.5-4-4-6.5c-.5 2.5-2 4.9-4 6.5C6 11.1 5 13 5 15a7 7 0 0 0 7 7z"/>'),
    "road": ("Road damage", '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>'),
    "closed": ("Closure", '<circle cx="12" cy="12" r="10"/><path d="m4.9 4.9 14.2 14.2"/>'),
    "work": ("Road work", '<rect x="2" y="6" width="20" height="8" rx="1"/><path d="M17 14v7"/><path d="M7 14v7"/><path d="M17 3v3"/><path d="M7 3v3"/><path d="M10 14 2.3 6.3"/><path d="m14 6 7.7 7.7"/><path d="m8 6 8 8"/>'),
    "accident": ("Accident", '<path d="M7.86 2h8.28L22 7.86v8.28L16.14 22H7.86L2 16.14V7.86z"/><path d="M12 8v4"/><path d="M12 16h.01"/>'),
    "signal": ("Signal", '<rect x="8" y="2" width="8" height="18" rx="3"/><path d="M12 6.5h.01"/><path d="M12 11h.01"/><path d="M12 15.5h.01"/><path d="M12 20v2"/>'),
    "tree": ("Obstruction", '<path d="m17 14 3 3.3a1 1 0 0 1-.7 1.7H4.7a1 1 0 0 1-.7-1.7L7 14h-.3a1 1 0 0 1-.7-1.7L9 9h-.2A1 1 0 0 1 8 7.3L12 3l4 4.3a1 1 0 0 1-.8 1.7H15l3 3.3a1 1 0 0 1-.7 1.7H17Z"/><path d="M12 22v-3"/>'),
    "walk": ("Footpath", '<path d="M4 16v-2.38C4 11.5 2.97 10.5 3 8c.03-2.72 1.49-6 4.5-6C9.37 2 10 3.8 10 5.5c0 3.11-2 5.66-2 8.68V16a2 2 0 1 1-4 0Z"/><path d="M20 20v-2.38c0-2.12 1.03-3.12 1-5.62-.03-2.72-1.49-6-4.5-6C14.63 6 14 7.8 14 9.5c0 3.11 2 5.66 2 8.68V20a2 2 0 1 0 4 0Z"/><path d="M16 17h4"/><path d="M4 13h4"/>'),
    "parking": ("Parking", '<circle cx="12" cy="12" r="10"/><path d="M9 17V7h4a3 3 0 0 1 0 6H9"/>'),
    "bus": ("Bus", '<path d="M8 6v6"/><path d="M15 6v6"/><path d="M2 12h19.6"/><path d="M18 18h3s.5-1.7.8-2.8c.1-.4.2-.8.2-1.2 0-.4-.1-.8-.2-1.2l-1.4-5C20.1 6.8 19.1 6 18 6H4a2 2 0 0 0-2 2v10h3"/><circle cx="7" cy="18" r="2"/><path d="M9 18h5"/><circle cx="16" cy="18" r="2"/>'),
    "metro": ("Metro", '<rect width="16" height="16" x="4" y="3" rx="2"/><path d="M4 11h16"/><path d="M12 3v8"/><path d="m8 19-2 3"/><path d="m18 22-2-3"/><path d="M8 15h.01"/><path d="M16 15h.01"/>'),
    "train": ("Train", '<path d="M8 3.1V7a4 4 0 0 0 8 0V3.1"/><path d="m9 15-1-1"/><path d="m15 15 1-1"/><path d="M9 19c-2.8 0-5-2.2-5-5v-4a8 8 0 0 1 16 0v4c0 2.8-2.2 5-5 5Z"/><path d="m8 19-2 3"/><path d="m16 19 2 3"/>'),
}

# ---------------------------------------------------------------- the current list, as staff changed it
_now = {"mains": [{"id": i, "label": en, "label_ta": ta, "icon": icon, "hidden": False, "is_default": True} for i, en, ta, icon in DEFAULT_MAINS],
        "include": [], "exclude": {}, "off": {}, "added": []}

def apply(mains, subs, keywords):
    """Take over the list from the database (categories.load). Other threads may be reading: entries are replaced whole, and none is removed
    while incidents use it."""
    global _now
    new = {}
    for s in subs:
        base = DEFAULT_SUBS.get(s["id"]) or {"severity": 15, "group": TRANSIT, "icon": next((m["icon"] for m in mains if m["id"] == s["main"]), "road"), "old": NOWHERE}
        new[s["id"]] = {**base, **{k: s[k] for k in ("id", "main", "label", "label_ta", "authority")}, "hidden": bool(s["hidden"]), "is_default": bool(s["is_default"])}
    SUBS.update(new)
    for gone in set(SUBS) - set(new):
        SUBS.pop(gone, None)
    MAIN_LABEL.update({m["id"]: m["label"] for m in mains})
    for gone in set(MAIN_LABEL) - {m["id"] for m in mains}:
        MAIN_LABEL.pop(gone, None)
    by = lambda rows: {s: [word_rx(k["word"]) for k in rows if k["sub"] == s] for s in {k["sub"] for k in rows}}
    on = [k for k in keywords if k["enabled"]]
    mine = [k for k in on if k["type"] == "include" and not k["is_default"]]
    _now = {"mains": [{**m, "hidden": bool(m["hidden"]), "is_default": bool(m["is_default"])} for m in mains], "order": [s["id"] for s in subs],
            "include": [(word_rx(k["word"]), k["word"], k["sub"]) for k in mine], "exclude": by([k for k in on if k["type"] == "exclude"]),
            "off": by([k for k in keywords if k["is_default"] and not k["enabled"]]), "added": [(k["word"], k["lang"]) for k in reversed(mine)]}

def mains():
    """The main categories in their order, Uncategorised last."""
    return sorted(_now["mains"], key=lambda m: m["id"] == NOWHERE)

def subs_of(main):
    order = {i: n for n, i in enumerate(_now.get("order") or DEFAULT_SUBS)}
    return sorted((s for s in list(SUBS.values()) if s["main"] == main), key=lambda s: order.get(s["id"], 999))

def is_hidden(sub):
    s = SUBS.get(sub)
    return bool(s) and (s["hidden"] or any(m["hidden"] for m in _now["mains"] if m["id"] == s["main"]))

def is_transit(main):
    """Bus, metro and train problems sit on a line or route; every other category, also one staff added, sits at a place."""
    return main in AGENCY_OF

def guide():
    """The list the AI chooses from: 'ID = main: subcategory', without what staff have hidden."""
    said = {"mtc_bus": "MTC Bus"}                         # the prompt means the city's own buses by it
    return "\n".join([f"{s['id']} = {said.get(m['id'], m['label'])}: {s['label']}" for m in mains() if m["id"] != NOWHERE for s in subs_of(m["id"]) if not is_hidden(s["id"])]
                     + [f"{NOWHERE} = a real transport problem in Chennai that fits none of the others, such as an auto, cab or share auto that refuses, overcharges or is missing"])

def main_of(x):
    """Main category of a subcategory ID, or of an old category name. None when it cannot be told."""
    s = SUBS.get(x) or SUBS.get(FROM_OLD.get(x))
    return s["main"] if s else None

def label(x):
    """'Road › Waterlogging'"""
    s = SUBS.get(x) or SUBS.get(FROM_OLD.get(x))
    if not s:
        return (x or "").replace("_", " ").capitalize()
    return s["label"] if s["id"] == NOWHERE else f"{MAIN_LABEL.get(s['main'], s['main'])} › {s['label']}"

def public():
    """What GET /api/taxonomy returns."""
    return {"mains": [{**{k: m[k] for k in ("id", "label", "label_ta", "icon", "hidden")}, **({"icon": "other"} if m["id"] == NOWHERE else {}), "subs": subs_of(m["id"])} for m in mains()],
            "icons": {k: {"label": n, "svg": svg} for k, (n, svg) in ICONS.items()}, "from_old": FROM_OLD, "undecided": UNDECIDED}

# ---------------------------------------------------------------- reading a text by rules
_rx = lambda p: re.compile(p, re.I)
TAMIL = re.compile(r"[஀-௿]")

def word_rx(word):
    """A keyword as a whole word or phrase. Tamil adds endings to a word (விபத்து, விபத்தில்), so there the end may change."""
    word = unicodedata.normalize("NFC", word).lower()
    if TAMIL.search(word):
        return re.compile(r"(?<![\w஀-௿])" + re.escape(word.removesuffix("ம்").rstrip("ு்")).replace(r"\ ", r"\s+"))
    return re.compile(r"(?<!\w)" + re.escape(word).replace(r"\ ", r"[\s-]+") + r"(?:e?s)?(?!\w)", re.I)
METRO_WORKS = _rx(r"metro[\s-]*(rail|train)?[\s-]*(phase[\s-]*(2|ii|two)[\s-]*)?(construction|works?|project|tunnel\w*|pillars?)\b|மெட்ரோ ?(ரயில்)? ?(கட்டுமான|பணி|திட்ட|சுரங்க)")
METRO_WATER = _rx(r"metro ?water|குடிநீர் வாரிய")                                 # the water board digs up roads; it runs no trains
METRO = _rx(r"\bmetros?\b|\bcmrl\b|மெட்ரோ")
STATION = _rx(r"railway station|rly stn|ரயில் ?நிலைய\S*")                          # a landmark, not a train
TRAIN = _rx(r"\btrains?\b|suburban (rail|service|line)|\boverhead (cable|wire|line)|\bm?emus?\b|\bmrts\b|railway|\blocal train|ரயில்|இரயில்|ரெயில்|derail|தடம் ?புர")
BUS = _rx(r"\bbus(es)?\b|\bmtc\b|பேருந்து|பஸ்|மாநகரப்? ?போக்குவரத்து")
MTC = _rx(r"\bmtc\b|metropolitan transport|\bcity bus|மாநகரப்? ?(போக்குவரத்து|பேருந்து|பஸ்|அரசு)|\b([a-z]\d{1,3}|\d{1,3}[a-z]{1,2}) (bus|பஸ்)|\bbus (no\.? ?|number |route )?([a-z]\d{1,3}|\d{1,3}[a-z]{1,2})\b|\broute (no\.? ?)?\d")
OTHER_BUS = _rx(r"\b(private|omni|college|school|company|tourist|staff|contract) (\w+ )?bus|\b(tnstc|setc|ksrtc|apsrtc)\b|தனியார் ?(\S+ )?(பேருந்து|பஸ்)|ஆம்னி|(பள்ளி|கல்லூரி)ப்? ?(பேருந்து|பஸ்|வேன்)|விரைவு ?போக்குவரத்து")
ACCIDENT = _rx(r"accident|crash|collision|collid|விபத்து|\bhit by\b|மோதி|மோதல்")
DERAIL = _rx(r"derail|தடம் ?புர")
SIGNAL = _rx(r"signals?|சிக்னல்")
FAULT = _rx(r"not work|fail|fault|snag|glitch|broke|out of order|\boff\b|work (aagala|agala|aagale|illa)|dead|problem|disrupt|technical|பழுத|கோளாறு|வேலை செய்யவில்லை|இயங்கவில்லை|செயல்படவில்லை")
WATER_RX = _rx(r"waterlog|flood|thanni|water stagn|knee.deep|inundat|தண்ணீர்|வெள்ளம்|நீர்.{0,12}(தேங்|தேக்க|சூழ்)|தேங்கி.{0,12}நீர்")
PROTEST = re.compile(r"(?<!ரயில் )மறியல்|\b(?:road|rasta|street)[ -]?rokk?o\b|\broad blockade\b|\bblockade (?:of|on|at) (?:the )?[^.|]{0,40}\b(?:road|highway|bypass|nh)\b"
                     r"|\b(?:residents|villagers|public|people|protest\w*|agitat\w*)\b[^.|]{0,40}\bblock(?:ed|ing|ade)?\b[^.|]{0,30}\b(?:road|highway|traffic|bypass|gst)\b", re.I)      # a road blocked by people, on purpose
BLOCKADE = "road_blockade"                                # its own subcategory: the road is not closed by an authority
CLOSED = _rx(r"road (is |was |are )?(block|clos|shut)|closure|\b(flyover|bridge|subway|underpass|road)\b.{0,40}\b(closed|shut|close)\b|\bclosed\b.{0,25}\b(flyover|bridge|subway|underpass|road)\b|(சாலை|பால|பாதை).*மூட(ல்|ப்ப)")
DIVERT = _rx(r"diversion|divert|road ?work|மாற்று ?(வழி|பாதை)|போக்குவரத்து மாற்ற")
TREE = _rx(r"(tree|branch).{0,20}(fell|fallen|uproot)|(fell|fallen|uprooted) tree|maram vizhund|மரம்.{0,25}(விழு|சாய்|முறி)|(lorry|truck|vehicle|container|car).{0,25}(stalled|broke down|breakdown|overturn)")
BLOCKED = _rx(r"\bblocked\b|road block|obstruct")
CROWD = _rx(r"overcrowd|crowd|packed|kootam|nikka idam illa|கூட்டம்|கூட்ட ?நெரிசல்|நிரம்பி|பயணிகள் நெரிசல்")
CANCEL = _rx(r"cancel|\brath|short.?terminat|not (running|operat)|ரத்து|இயங்காது|நிறுத்த(ம்|ப்பட)")
LOW = _rx(r"shortage|frequency|\b(resume|restore|reintroduc)|not enough|insufficient|too few|very few|\bmore (bus|train|service)|பற்றாக்குறை|போதிய|போதுமான|குறைவான")
LATE = _rx(r"varala|varavae|varalai|not (come|coming|arriv)|\blate\b|delay|waiting|\bwait\b|no (bus|train|metro)\b|வரவில்லை|தாமத|காத்திரு")
BREAKDOWN = _rx(r"break ?down|broke ?down|broken|stalled|puncture|பழுத|நடுவழியில்")
STOPPED = _rx(r"stopp|halt|suspend|disrupt|affected|technical|glitch|snag|not running|fault|பாதிப்பு|பாதிக்க|கோளாறு|நிறுத்த")
TICKET = _rx(r"ticket|\bqr\b|smart ?card|travel card|token|\bfares?\b|டிக்கெட்|பயணச்சீட்டு|கட்டண")
STAFF = _rx(r"conductor|driver.{0,20}(rude|refus|drunk|rash)|rude|overcharg|நடத்துனர்|ஓட்டுநர்")
PARKED = _rx(r"(illegal|wrong|double|no)[\s-]*park|parked (on|in|along|illegally|vehicles)|encroach\w* by (parked|vehicles)|(சட்டவிரோத|முறையற்ற).{0,15}(பார்க்கிங்|நிறுத்த)")
POTHOLE = _rx(r"pot ?hole|plot ?hole|damaged road|road damage|craters?|worst road|road (romba )?(mosam|nalla illa|suthama)|kuzhi|pallam|குண்டும் குழியும்|(சாலை|ரோடு).{0,20}(பள்ளம்|பள்ளங்|குழி)")
WALK = _rx(r"footpath|pavement|sidewalk|pedestrian|crossing|streetlight|wheelchair|நடைபாதை|பாதசாரி")
JAM = _rx(r"traffic|\bjam\b|congest|slow.moving|bumper|போக்குவரத்து|நெரிசல்")
LONG_DISTANCE = _rx(r"express|\bexp\b|superfast|\bsf\b|\bmail\b|vande bharat|tejas|rajdhani|shatabdi|duronto|\bspecial\b|எக்ஸ்பிரஸ்|விரைவு ?ரயில்|வந்தே பாரத்")
LOCAL_TRAIN = _rx(r"suburban|\bm?emus?\b|\bmrts\b|local train|புறநகர்|மின்சார ?ரயில்|பறக்கும் ?ரயில்")

def prep(text):
    """The words a reporter wrote: a YouTube comment without the video's title, no newspaper names ("Indian Express" is not a train)."""
    t = re.sub(r'^\[Comment on video ".*?"\] ', "", text or "", flags=re.S)
    t = unicodedata.normalize("NFC", t).replace("ா்", "ர்")   # one spelling for the same Tamil letters; Dinamani writes ர் as ா + ்
    return re.sub(r"(new )?indian express|express news|metro ?plus|metro ?vaartha", " ", t, flags=re.I)

def vehicles(text):
    """Which services a text names. Metro construction, the water board and a railway station used as a landmark do not count."""
    t = METRO_WATER.sub(" ", METRO_WORKS.sub(" ", prep(text)))
    metro = bool(METRO.search(t))
    t = re.sub(r"metro ?(rail|train)s?|மெட்ரோ ?ரயில்", "metro", t, flags=re.I)
    return {v for v, on in (("metro", metro), ("suburban", TRAIN.search(STATION.sub(" ", t))), ("mtc_bus", BUS.search(t))) if on}

def long_distance(text):
    """A long-distance train rather than a suburban or MRTS one."""
    t = prep(text)
    return bool(LONG_DISTANCE.search(t)) and not LOCAL_TRAIN.search(t)

AUTO_CAB = _rx(r"\b(share[\s-]?)?autos?\b|auto ?rickshaws?|\b(cabs?|taxis?|call taxi|ola|uber|rapido)\b|ஆட்டோ|டாக்சி|வாடகை ?கார்")
RIDE_TROUBLE = _rx(r"refus|over ?charg|extra (money|charge|fare)|\bmeters?\b|\bfares?\b|\brude|harass|cancel|not (come|coming|available)|vara ?(la|maat)|adhigam|kaasu|கட்டண|மீட்டர்|மறு(க்|த்)|வசூல")

def tags(text):
    """Labels for what has no category of its own yet."""
    return "auto-cab" if AUTO_CAB.search(prep(text)) else None

def wanted(text):
    """Worth reading although the fixed word filter does not know it: a keyword staff added, or trouble with an auto or cab."""
    t = prep(text)
    return any(rx.search(t.lower()) for rx, _, _ in _now["include"]) or bool(AUTO_CAB.search(t) and RIDE_TROUBLE.search(t))

def added_words():
    """(word, language) of the include keywords staff added, newest first."""
    return list(_now["added"])

def excluded(sub, text):
    """Does an exclude keyword say that a text is not about this subcategory?"""
    t = prep(text).lower()
    return any(rx.search(t) for rx in _now["exclude"].get(sub, ()))

def _crowd(text):
    """Overcrowding belongs to the one vehicle or station the text names."""
    v = vehicles(text)
    if not v and STATION.search(text or ""):
        v = {"suburban"}
    return {"metro": "metro_overcrowding", "suburban": "suburban_overcrowding", "mtc_bus": "bus_overcrowding"}[v.pop()] if len(v) == 1 else None

def _transit(t, v):
    """The service problem of the one vehicle a text names, or None when it names no problem of that service."""
    if v == "metro":
        order = ((_rx(r"parking|last.mile|feeder|பார்க்கிங்"), "metro_parking"), (_rx(r"lift|elevator|escalator|எஸ்கலேட்டர்|லிஃப்ட்"), "metro_station"),
                 (TICKET, "metro_ticket"), (CROWD, "metro_overcrowding"), (LOW, "metro_low_frequency"), (CANCEL, "metro_stopped"),
                 (STOPPED, "metro_stopped"), (LATE, "metro_delay"))
    elif v == "suburban":
        order = ((_rx(r"line block|mega block|maintenance|engineering work|yard remodel|பராமரிப்பு"), "suburban_line_block"),
                 (_rx(r"cancel|divert|short.?terminat|not running|ரத்து|மாற்று ?பாதை"), "suburban_cancelled"),
                 (_rx(r"overhead (cable|wire|line|equip)|\bohe\b|technical|snag|fault|கோளாறு|பழுத"), "suburban_signal_fault"), (CROWD, "suburban_overcrowding"),
                 (LOW, "suburban_low_frequency"), (LATE, "suburban_delay"), (_rx(r"platform|escalator|\blifts?\b|entrance|ticket counter|foot ?over ?bridge|நடைமேடை"), "suburban_station"))
    else:
        order = ((BREAKDOWN, "bus_breakdown"), (STAFF, "bus_staff_fare"), (CROWD, "bus_overcrowding"),
                 (_rx(r"cancel|route (change|divert|curtail)|curtail|(bus|buses|பேருந்து).{0,25}(divert|மாற்ற)|ரத்து"), "bus_route_change"),
                 (LOW, "bus_low_frequency"), (LATE, "bus_delay"), (TICKET, "bus_staff_fare"),
                 (_rx(r"(bus (stop|stand|shelter|terminus)|பேருந்து ?(நிறுத்த|நிலைய)).{0,40}(damag|broken|no (shelter|light|seat)|dirty|unsafe|missing|problem|shift|சேத|இல்லை)"), "bus_stop"))
    return next((s for rx, s in order if rx.search(t)), None)

def classify(text):
    """What the keywords say a text is about -> (subcategory ID or None, True when a problem is there but its type cannot be told).
    A keyword staff added comes first, the longest one that matches; then the built-in rules, without the default words that are switched off."""
    t = prep(text).lower()
    mine = [(len(w), s) for rx, w, s in _now["include"] if s in SUBS and rx.search(t) and not excluded(s, text)]
    if mine:
        return max(mine)[1], False
    for _ in range(4):
        sub, unclear = _rules(text)
        off = [rx for rx in _now["off"].get(sub, ()) if rx.search(prep(text).lower())]
        if not off:
            return (None, False) if sub and excluded(sub, text) else (sub, unclear)
        text = prep(text).lower()
        for rx in off:
            text = rx.sub(" ", text)
    return None, False

def _rules(text):
    """-> (subcategory ID or None, True when a problem is there but its type cannot be told). Used when no AI answer is available, to
    reclassify stored reports without the AI, and to replace an ID that is not on the list."""
    t, named = prep(text), vehicles(text)
    if DERAIL.search(t):
        return ("metro_stopped" if named == {"metro"} else "suburban_derailment"), False
    if ACCIDENT.search(t):
        if "mtc_bus" in named and MTC.search(t) and not OTHER_BUS.search(t):
            return "bus_accident", False
        return ("suburban_derailment" if named == {"suburban"} else "accident"), False
    if PROTEST.search(t):
        return BLOCKADE, False                            # also when the protest is about water or sewage: the road is blocked by people
    if WATER_RX.search(t):
        return "waterlogging", False
    if SIGNAL.search(t) and FAULT.search(t):
        return {"suburban": "suburban_signal_fault", "metro": "metro_stopped"}.get(next(iter(named), None) if len(named) == 1 else
                                                                                   "suburban" if "suburban" in named else None, "signal_not_working"), False
    if TREE.search(t):
        return "obstruction", False
    if CLOSED.search(t):
        return "road_closed", False
    if DIVERT.search(t) and not (named and _transit(t, next(iter(named))) and len(named) == 1):
        return "road_work", False
    if named:
        found = [s for v in ("metro", "suburban", "mtc_bus") if v in named for s in [_transit(t, v)] if s]
        if len(named) > 1 and CROWD.search(t):
            return None, True                             # crowded, but which of the named services?
        if found:
            return found[0], False
    if BLOCKED.search(t):
        return "road_closed", False
    if CROWD.search(t) and not JAM.search(re.sub(r"கூட்ட ?நெரிசல்", "", t)):
        s = _crowd(text)
        return s, s is None
    for rx, s in ((POTHOLE, "pothole"), (PARKED, "illegal_parking"), (WALK, "footpath"), (JAM, "congestion")):
        if rx.search(t):
            return s, False
    if AUTO_CAB.search(t) and RIDE_TROUBLE.search(t):
        return NOWHERE, False
    return None, False

def settle(sub, text):
    """The fixed rules that hold whoever chose the subcategory. -> (subcategory or None, note for the reviewer or None)."""
    t, named = prep(text), vehicles(text)
    main = main_of(sub)
    if DERAIL.search(t) and sub in ("accident", "suburban_delay", "suburban_cancelled", "suburban_signal_fault"):
        return "suburban_derailment", None
    if main == "metro" and "metro" not in named and (METRO_WORKS.search(t) or METRO_WATER.search(t)):       # metro means the passenger service
        return ("road_closed" if CLOSED.search(t) else "road_work"), None
    if main == "metro" and "metro" not in named and "suburban" in named:                # a train that is not the metro
        sub = "suburban_cancelled" if re.search(r"நிறுத்த|ரத்து|cancel|stopp?ed|suspend", t, re.I) else {
            "metro_station": "suburban_station", "metro_overcrowding": "suburban_overcrowding", "metro_low_frequency": "suburban_low_frequency"}.get(sub, "suburban_delay")
        main = "suburban"
    if sub in ("road_closed", "road_work") and PROTEST.search(t):
        return BLOCKADE, None                             # blocked by people, not closed by an agency
    if sub in ("accident", "bus_accident"):
        return ("bus_accident" if MTC.search(t) and BUS.search(t) and not OTHER_BUS.search(t) else "accident"), None
    if main == "mtc_bus" and OTHER_BUS.search(t) and not MTC.search(t):
        if sub == "bus_breakdown":
            return "obstruction", None                    # a private bus standing in the road
        return sub, "The report names a bus that is not run by MTC"
    if sub == "suburban_signal_fault" and SIGNAL.search(t) and "suburban" not in named:
        return "signal_not_working", None
    if sub == "signal_not_working" and _rx(r"\btrains\b|railway signal|ரயில்கள்|suburban|\bemus?\b").search(STATION.sub(" ", t)):
        return "suburban_signal_fault", None
    if sub in ("bus_overcrowding", "metro_overcrowding", "suburban_overcrowding", "overcrowding"):
        only = _crowd(text)
        if only:
            return only, None
        if sub != "overcrowding" and (main in named or main == "suburban" and re.search(r"station|நிலைய", t, re.I)):
            return sub, None
        return None, UNDECIDED
    return sub, None
