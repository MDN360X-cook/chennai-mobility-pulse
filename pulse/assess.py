"""
Evidence-based severity assessment, one engine per dashboard category group.

Each engine is a list of factors (name, weight, score 0-100 or None). A factor with no data is None ("unknown"), never 0:
it is left out of the score and lowers `coverage`, and with it the confidence. Level 1-5 comes from the weighted score of the
KNOWN factors. Weights and thresholds are proposals that have not been calibrated against real Chennai incidents.
This sits beside the incident's stored severity (the one on the map); it does not replace it.
"""
import re, time, requests, os
import pipeline, weather

GROUP = {"congestion": "Traffic congestion", "waterlogging": "Waterlogging & drainage", "road_damage": "Road damage",
         "road_blocked": "Road closures", "accident": "Accidents & hazards", "pedestrian": "Accidents & hazards",
         "bus_delay": "Public transport", "bus_breakdown": "Public transport", "overcrowding": "Public transport",
         "metro_disruption": "Public transport", "train_disruption": "Public transport"}
LEVELS = ["Low", "Moderate", "High", "Severe", "Critical"]
FRC_SCORE = {"FRC0": 100, "FRC1": 100, "FRC2": 80, "FRC3": 60, "FRC4": 40, "FRC5": 20, "FRC6": 20}   # TomTom functional road class

# (factor, weight). Weights per group sum to 100.
WEIGHTS = {
    "Traffic congestion": [("Speed drop", 35), ("TomTom reported delay", 15), ("Duration", 15), ("Road importance", 15),
                           ("Reports from different sources", 10), ("Road blocked or vehicles stuck", 10)],
    "Waterlogging & drainage": [("Water depth", 30), ("Road accessibility", 25), ("Rainfall (last 6 h)", 15), ("Duration", 15),
                                ("Road importance", 10), ("Reports from different sources", 5)],
    "Road damage": [("Size and depth of damage", 30), ("Accident linked to the damage", 20), ("Road importance", 20),
                    ("Repeated complaints", 20), ("Duration", 10)],
    "Road closures": [("Official confirmation", 25), ("Road blocked", 25), ("Traffic impact (speed drop)", 20),
                      ("Road importance", 15), ("Duration", 10), ("Alternative routes", 5)],
    "Accidents & hazards": [("Injuries or deaths", 40), ("Road obstruction", 20), ("Official or emergency confirmation", 15),
                            ("Vehicles stuck", 10), ("Reports from different sources", 10), ("Duration", 5)],
    "Public transport": [("Service affected and officially confirmed", 30), ("Delay length", 25), ("Overcrowding or service impact", 20),
                         ("Reports from different sources", 15), ("Duration", 10)],
}

_flow = {}                                               # (lat, lon rounded ~100 m) -> (time, result)

def tomtom_flow(lat, lon):
    """Current vs normal speed and road class at a point (TomTom Flow Segment, same key as the incident feed). None if unavailable."""
    import demo_ctx
    if demo_ctx.DEMO:
        return demo_ctx.get("flow", demo_ctx.flow_key(lat, lon))
    key = os.getenv("TOMTOM_KEY")
    if not key:
        return None
    k = (round(lat, 3), round(lon, 3))
    hit = _flow.get(k)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    try:
        r = requests.get("https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json", timeout=10,
                         params={"key": key, "point": f"{lat},{lon}", "unit": "KMPH"})
        r.raise_for_status()
        d = r.json()["flowSegmentData"]
        out = {"current": d["currentSpeed"], "free": d["freeFlowSpeed"], "frc": d.get("frc"), "closed": bool(d.get("roadClosure"))}
    except Exception:
        out = None
    _flow[k] = (time.time(), out)
    return out

def level_of(score):
    return 1 + min(4, int(score // 20))

def _f(name, score, note, source):
    return {"name": name, "score": None if score is None else round(max(0, min(100, score))), "note": note, "source": source}

def factors_for(group, inc, ctx):
    """ctx: minutes (active), flow (dict|None), rain (dict|None), delay_s (TomTom reported delay|None), independent (int), reports (int)."""
    fl, rain, fg = ctx.get("flow"), ctx.get("rain"), inc.get("flags") or {}
    status = inc.get("verification")
    official = bool(fg.get("official_source")) or status == "agency_confirmed"
    mins, indep = ctx.get("minutes", 0), ctx.get("independent", 0)

    drop = None if not fl or not fl["free"] else max(0, 1 - fl["current"] / fl["free"])
    speed = (_f("Speed drop", None, "No live speed for this road", "TomTom Flow") if drop is None else
             _f("Speed drop", drop * 100, f"{fl['current']} km/h now against {fl['free']} km/h normal ({round(drop * 100)}% slower)", "TomTom Flow"))
    importance = (_f("Road importance", None, "Road class unknown", "TomTom Flow") if not fl or not fl.get("frc") else
                  _f("Road importance", FRC_SCORE.get(fl["frc"], 40), f"Road class {fl['frc']} (FRC0 = motorway, FRC6 = local street)", "TomTom Flow"))
    duration = (_f("Duration", None, "Too new to judge how long it lasts", "Report times") if mins < 15 else
                _f("Duration", mins / 120 * 100, f"Active for {int(mins)} minutes (full marks at 2 hours)", "Report times"))
    reports = _f("Reports from different sources", indep * 25, f"{indep} report(s) counted as separate from each other (full marks at 4)", "Our reports")
    blocked = bool(fg.get("road_blocked"))
    stuck = bool(fg.get("vehicles_stuck"))
    unknown = lambda n, why, src="Not collected": _f(n, None, why, src)

    def block_or_stuck(n):
        return _f(n, 100 if blocked else 60 if stuck else None, "Road blocked in the reports" if blocked else "Vehicles stuck in the reports" if stuck else "Nothing reported either way", "Reports")

    table = {
        "Speed drop": speed, "Road importance": importance, "Duration": duration, "Reports from different sources": reports,
        "TomTom reported delay": (_f("TomTom reported delay", None, "No TomTom delay report here", "TomTom incidents") if ctx.get("delay_s") is None else
                                  _f("TomTom reported delay", ctx["delay_s"] / 900 * 100, f"{ctx['delay_s']} s delay reported (full marks at 15 min)", "TomTom incidents")),
        "Road blocked or vehicles stuck": block_or_stuck("Road blocked or vehicles stuck"),
        "Road accessibility": block_or_stuck("Road accessibility"),
        "Road blocked": block_or_stuck("Road blocked"),
        "Vehicles stuck": _f("Vehicles stuck", 100 if stuck else None, "Vehicles stuck in the reports" if stuck else "Nothing reported", "Reports"),
        "Rainfall (last 6 h)": (_f("Rainfall (last 6 h)", None, "Weather service unavailable", "Open-Meteo") if not rain else
                                _f("Rainfall (last 6 h)", rain["mm_6h"] / 30 * 100, f"{rain['mm_6h']} mm in 6 hours (full marks at 30 mm); modelled, not a gauge", "Open-Meteo")),
        "Water depth": unknown("Water depth", "No depth source connected. Citizen reports rarely give it"),
        "Size and depth of damage": unknown("Size and depth of damage", "Needs a photo and image analysis, which is not built"),
        "Accident linked to the damage": _f("Accident linked to the damage", 100 if fg.get("injury") else None, "Injury mentioned" if fg.get("injury") else "Nothing reported", "Reports"),
        "Repeated complaints": _f("Repeated complaints", ctx.get("reports", 0) * 20, f"{ctx.get('reports', 0)} report(s) (full marks at 5)", "Our reports"),
        "Official confirmation": _f("Official confirmation", 100 if official else None, "An official source confirms" if official else "No official source yet", "Official sources"),
        "Traffic impact (speed drop)": _f("Traffic impact (speed drop)", None if drop is None else drop * 100, speed["note"], "TomTom Flow"),
        "Alternative routes": unknown("Alternative routes", "No routing data connected"),
        "Injuries or deaths": _f("Injuries or deaths", 100 if fg.get("injury") else None,
                                 "Injury mentioned in reports (not confirmed by police)" if fg.get("injury") else "Unknown. We never assume none, and never infer it from tone", "Reports"),
        "Road obstruction": block_or_stuck("Road obstruction"),
        "Official or emergency confirmation": _f("Official or emergency confirmation", 100 if official else None, "An official source confirms" if official else "No official source yet", "Official sources"),
        "Service affected and officially confirmed": _f("Service affected and officially confirmed", 100 if official else None,
                                                        "An official source confirms" if official else "No operator confirmation yet", "Official sources"),
        "Delay length": unknown("Delay length", "No operator delay data connected"),
        "Overcrowding or service impact": _f("Overcrowding or service impact", 70 if inc.get("category") in ("overcrowding", "bus_breakdown", "metro_disruption", "train_disruption") else None,
                                             "Service impact reported" if inc.get("category") in ("overcrowding", "bus_breakdown", "metro_disruption", "train_disruption") else "Not reported", "Reports"),
    }
    return [{**table[name], "weight": w} for name, w in WEIGHTS[group]]

def assess(inc, ctx):
    """-> the assessment dict. Pure: all outside data arrives through ctx."""
    group = GROUP.get(inc["category"], "Traffic congestion")
    factors = factors_for(group, inc, ctx)
    known = [f for f in factors if f["score"] is not None]
    wk = sum(f["weight"] for f in known)
    score = round(sum(f["weight"] * f["score"] for f in known) / wk) if wk else None
    coverage = wk / 100
    status = inc.get("verification")
    vconf = (inc.get("verify_confidence") or 0.6) if status in ("corroborated", "agency_confirmed") else 0.3
    level = level_of(score) if score is not None else None
    provisional = coverage < 0.5
    return {"group": group, "score": score, "level": level, "label": LEVELS[level - 1] if level else "Cannot assess",
            "coverage": round(coverage * 100), "confidence": round(100 * (0.6 * vconf + 0.4 * coverage)),
            "provisional": provisional,
            "needs_review": bool(level and level >= 4 and status not in ("corroborated", "agency_confirmed")),
            "factors": factors}

def context_for(con, inc):
    """Gathers the outside data an engine needs for one incident row."""
    flow = tomtom_flow(inc["lat"], inc["lon"]) if inc["category"] in (
        "congestion", "road_blocked", "waterlogging", "road_damage", "accident") else None
    try:
        rain = weather.rain(inc["lat"], inc["lon"], inc["first_seen"]) if inc["category"] == "waterlogging" else None
    except Exception:
        rain = None
    delay = None
    for r in con.execute("SELECT text FROM incident_reports WHERE incident_id=? AND source='tomtom'", (inc["id"],)):
        m = re.search(r"delay (\d+)s", r["text"])
        if m:
            delay = max(delay or 0, int(m.group(1)))
    n = con.execute("SELECT count(*) c FROM incident_reports WHERE incident_id=? AND source NOT IN ('tomtom','railway')", (inc["id"],)).fetchone()["c"]
    mins = (pipeline.parse_time(inc["last_seen"]) - pipeline.parse_time(inc["first_seen"])).total_seconds() / 60
    return {"flow": flow, "rain": rain, "delay_s": delay, "independent": inc["n_independent"] or 0, "reports": n, "minutes": max(0, mins)}
