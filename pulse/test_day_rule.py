"""B2b: a day's main list holds only what was reported that day; what is still valid is in its own box. Made-up posts, no network, no AI."""
import json, os, tempfile
os.environ["NO_COLLECTORS"] = "1"
from datetime import date, datetime, timedelta, timezone
import pipeline as p, days, dates, app as a, repeated
p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); days.init(con)
real = datetime
class Clock(datetime):
    at = None
    @classmethod
    def now(cls, tz=None): return cls.at.astimezone(tz) if tz else cls.at.replace(tzinfo=None)
for m in (p, days, a): m.datetime = Clock
p.rescore = lambda *x, **k: None
ist = lambda d, h, m=0, month=12, y=2026: real(y, month, d, h, m, tzinfo=p.IST)
D = lambda d, month=12, y=2026: f"{y}-{month:02}-{d:02}"
n = 0
def make(sub, place, *reports, **more):
    """reports: (text, when, status[, source[, author[, url]]])"""
    global n
    s = p.tx.SUBS[sub]; g = p.GAZ.match(place) or {"lat": 13.0, "lon": 80.2}
    iso = [r[1].astimezone(timezone.utc).isoformat() for r in reports]
    cols = {"category": s["old"], "main_category": s["main"], "sub_category": sub, "place": place, "lat": g["lat"], "lon": g["lon"], "radius_m": 800, "first_seen": iso[0], "last_seen": iso[-1],
            "n_reports": len(reports), "severity": 40, "severity_band": "Medium", "verification": "unverified", "status": "ongoing", "scope": "point", "kind": "incident", **more}
    i = con.execute(f"INSERT INTO incidents({','.join(cols)}) VALUES({','.join('?' * len(cols))})", list(cols.values())).lastrowid
    for r, t in zip(reports, iso):
        n += 1; text, _, st, source, author, url = (*r, *("news", f"a{n}", f"https://example.org/{n}")[len(r) - 3:])
        con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, url, author_hash, posted_at, relation, analysis) VALUES(?,?,?,?,?,?,?,'original',?)",
                    (i, source, str(n), text, url, author, t, json.dumps({"status": st})))
    p.refresh_status(con, i); con.commit(); return i
def at(*x, **k): Clock.at = ist(*x, **k)
def listed(i):
    days.update(con, everything=True)
    return {r["date"]: r["state"] for r in con.execute("SELECT date, state FROM incident_days WHERE incident_id=? ORDER BY date", (i,))}
box = lambda d: {x["id"]: x for x in days.still_in_force(con, d)}

# ---- Adyar: New on 29, Reopened on 30 with its source, absent on 31
at(31, 12)
SUN = "https://www.youtube.com/watch?v=abcdefg1"
adyar = make("road_closed", "Adyar", ("Adyar flyover to be closed on December 29", ist(28, 9), None), ("Adyar flyover closed for metro work", ist(29, 9), "ongoing"),
             ("Adyar flyover closed, heavy traffic", ist(29, 22), None), ("Adyar flyover reopened, traffic normal", ist(30, 14), "resolved", "news", "polimer", SUN), start_date=D(29))
assert listed(adyar) == {D(29): "new", D(30): "reopened"}, listed(adyar)
d30 = a.incidents(D(30))["incidents"][0]; assert d30["day"]["source"]["url"] == SUN and d30["status"] == "resolved" and a.incidents(D(29))["incidents"][0]["status"] == "ongoing"
assert not a.incidents("")["incidents"] and not box(D(31)) and not a.api_clusters()["clusters"] and len(a.api_clusters(date=D(30))["clusters"]) == 1
# closed again: it starts again; and gone again after the next reopening
again = make("road_closed", "Guindy", ("Guindy flyover closed", ist(24, 9), "ongoing"), ("Guindy flyover reopened", ist(25, 9), "resolved"), ("Guindy flyover was closed on Thursday, a look back", ist(26, 9), None),
             ("Guindy flyover closed again", ist(28, 9), "ongoing"), ("Guindy flyover still closed", ist(29, 9), "ongoing"), ("Guindy flyover reopened", ist(30, 9), "resolved"))
assert listed(again) == {D(24): "new", D(25): "reopened", D(28): "new", D(29): "continuing", D(30): "reopened"}, listed(again)
# a comment alone reopens nothing, one person neither; a second person or an agency does
C = SUN + "&lc=1"
talk = make("road_closed", "Porur", ("Porur road closed", ist(29, 9), "ongoing", "news", "n1", SUN), ("it is open now", ist(30, 9), "resolved", "youtube", "u1", C))
assert listed(talk) == {D(29): "new"} and p.cleared(con, talk) is None
assert p.cleared(con, make("road_closed", "Porur", ("Porur road closed", ist(29, 9), "ongoing"), ("open now", ist(30, 9), "resolved", "mastodon", "m1"))) is None
assert p.cleared(con, make("road_closed", "Porur", ("Porur road closed", ist(29, 9), "ongoing"), ("road opened", ist(30, 9), "resolved", "official", "gctp")))
assert p.cleared(con, make("congestion", "Porur", ("Heavy traffic at Porur", ist(29, 9), "ongoing"), ("traffic eased", ist(29, 11), "resolved"))) is None      # the one-publisher rule is for reopenings
con.execute("DELETE FROM incident_days WHERE incident_id IN (SELECT id FROM incidents WHERE place='Porur')"); con.execute("DELETE FROM incidents WHERE place='Porur'")

# ---- day 1 and day 3, not day 2; old rules that are gone: 7 days for complaints, a comment under an old video
hole = make("pothole", "Velachery", ("Pothole at Velachery", ist(27, 9), "ongoing"), ("Velachery pothole still there", ist(29, 9), "ongoing"), ("same here", ist(31, 9), "ongoing", "youtube", "u2", C))
assert listed(hole) == {D(27): "new", D(29): "continuing"} and con.execute("SELECT day_no FROM incident_days WHERE incident_id=? AND date=?", (hole, D(29))).fetchone()[0] == 3
bus = make("bus_delay", "Tambaram", ("Bus 21G always late at Tambaram", ist(26, 9), "ongoing", "mastodon"), kind="service_issue"); assert listed(bus) == {D(26): "new"} and not box(D(28))
crash = make("accident", "Tambaram", ("Two hurt in Tambaram crash", ist(28, 9), None), ("Tambaram crash: driver held", ist(30, 9), None)); assert listed(crash) == {D(28): "new"}
early = make("accident", "Tambaram", ("Crash at 5:59", ist(29, 5, 59), None)); assert listed(early) == {D(28): "new"}      # 6 AM to 6 AM

# ---- Still in force: #335 and #380, until the end date and never in the main list
t335 = make("suburban_cancelled", "Whole network", ("4 suburban trains cancelled till January 3", ist(28, 9), "ongoing"), ("Suburban train cancellations", ist(29, 21), "ongoing"), start_date=D(28), end_date=D(3, 1, 2027), scope="network", kind="incident")
t380 = make("suburban_cancelled", "Arakkonam", ("Arakkonam MEMU trains cancelled till Jan 3 - News Today", ist(28, 22), "ongoing"), end_date=D(3, 1, 2027))
assert listed(t335) == {D(28): "new", D(29): "continuing"} and listed(t380) == {D(28): "new"}
assert t335 not in box(D(29)) and t380 in box(D(29)) and {t335, t380} <= set(box(D(31)))
assert box(D(31))[t380]["valid_till"] == D(3, 1, 2027) and box(D(31))[t380]["last_reported"] == D(28)
assert not {t335, t380} & {x["id"] for x in a.incidents("")["incidents"]} and a.api_day(D(31))["total"] == 0 and a.api_in_force(D(31))["items"]
at(4, 9, month=1, y=2027); assert not box(D(4, 1, 2027)) and t335 in box(D(3, 1, 2027)); at(31, 12)
work = make("road_work", "Marina", ("Road work at Marina, traffic change - Dinakaran", ist(30, 9), "ongoing")); assert work not in box(D(31))       # no end date, no agency
pol = make("road_closed", "Marina", ("Traffic police announced closure of Marina loop road", ist(30, 9), "ongoing")); assert box(D(31))[pol]["valid_till"] is None
notice = make("suburban_delay", "Whole network", ("CHANGES IN PATTERN OF MEMU TRAIN SERVICES FROM 28TH DECEMBER 2026 TO 03RD JANUARY 2027.", ist(27, 9), None, "official"), kind="service_issue")
assert box(D(31))[notice]["valid_till"] == D(3, 1, 2027)
rail = make("suburban_cancelled", "Train 1", ("[RailRadar] Train 1 cancelled", ist(29, 9), "ongoing", "railway"), start_date=D(30), end_date=D(30)); assert rail not in box(D(30)) and listed(rail) == {D(29): "new"}

# ---- trials
od = lambda t, when=ist(29, 9): str(dates.one_day(t, when) or "")
assert od("Adyar flyover closed on trial run on 29 December") == od("closed today for one day") == od("அடையாறு மேம்பாலம் இன்று சோதனை முயற்சியாக மூடல்") == D(29)
assert od("மெட்ரோ ரயில் பணிக்காக நேற்று ஒருநாள் சோதனை முயற்சியாக அடையாறு மேம்பாலம் மூடப்பட்ட நிலையில்", ist(30, 14)) == D(29)
assert od("flyover closed on a trial basis") == od("closed today") == od("one day after the crash, road closed today") == ""        # no day named: not guessed
assert dates.stated_range("Flyover closed on 29 December as a one-day trial", ist(29, 9)) == (date(2026, 12, 29), date(2026, 12, 29))

# ---- the same numbers everywhere
for d in (D(28), D(29), D(30)):
    ids = {x["id"] for x in a.incidents(d)["incidents"]}
    day = a.api_day(d); csv_ = a.api_export(d).body.decode("utf-8-sig").strip().splitlines()
    assert day["total"] == len(ids) == len(csv_) - 1 == len(day["incidents"]), d
    assert {x["id"] for x in a.api_map_points(hours=24, date=d, feed=1)["points"]} <= ids and sum(c["incidents"] for c in a.api_clusters(date=d, feed=1)["clusters"]) <= len(ids)
# Repeated problems still counts a closure that went on for days as one, although it is listed only on two of them
make("road_closed", "Guindy", ("Guindy flyover closed", ist(20, 9), "ongoing"), ("Guindy flyover still closed", ist(29, 12), "ongoing"))
days.update(con, everything=True); REP = [g for g in repeated.groups(con)["groups"] if g["where"].startswith("Guindy")]
assert not REP, REP
print("day rule ok")
