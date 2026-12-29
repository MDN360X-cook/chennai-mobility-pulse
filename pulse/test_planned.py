"""Upcoming closures and cancellations: reading dates, merging, changes with history, confirmation, review and the API.
No network, no real AI: the AI is replaced by the keyword rules, and "now" is set by the test."""
import os, tempfile
from datetime import date, datetime, timedelta, timezone
import pipeline as p, dates, planned, review, collectors as c

class Clock(datetime):
    at = datetime(2026, 12, 27, 6, 0, tzinfo=timezone.utc)          # Sunday 27 December, 11:30 in Chennai
    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz) if tz else cls.at.replace(tzinfo=None)
p.datetime = Clock
p.verify = lambda con, inc: con.execute("UPDATE incidents SET verified_at='x' WHERE id=?", (inc["id"],))
p.nominatim = lambda con, q: None
AI = {}                                                              # text -> extra answer of the AI
def llm(con, prompt):
    text = prompt.split("Posts:\n")[-1].split(") ", 1)[-1]
    e = p.rule_extract(text)
    return {"results": [{"i": 0, **e, "relevance": 0.9, "status": "unknown", **next((v for k, v in AI.items() if k in text), {})}]}
p.llm_json = llm

def on(day, hour=6):
    Clock.at = datetime(2026, 12, day, hour, tzinfo=timezone.utc) if day <= 31 else datetime(2027, 1, day - 31, hour, tzinfo=timezone.utc)

def fresh():
    p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db")
    on(27)
    return p.db()

n = 0
def add(con, text, source="news", at=None, sid=None):
    global n; n += 1
    c.save(con, source, sid or f"s{n}", text, f"author{n}", (at or Clock.at).isoformat(), f"https://example.org/{n}")
    con.commit()
    while p.process_batch(con, 1): pass
    r = con.execute("SELECT reject_reason, processed FROM raw_posts ORDER BY rowid DESC LIMIT 1").fetchone()
    return r[0]

plans = lambda con: [dict(r) for r in con.execute("SELECT * FROM planned_events ORDER BY id")]
incs = lambda con: [dict(r) for r in con.execute("SELECT * FROM incidents ORDER BY id")]
up = lambda con, d=None: planned.listing(con, d)["events"]

# ---- dates, counted from the posting day; a doubtful one is never guessed
at = datetime(2026, 12, 27, 6, 0, tzinfo=timezone.utc)
R = lambda t, a=at: tuple(d and d.isoformat() for d in dates.plan_range(t, a)[:2])
for text, want in [("Adyar flyover to be closed on 29 December", ("2026-12-29", "2026-12-29")),
                   ("Adyar flyover to be closed from December 30 to January 3", ("2026-12-30", "2027-01-03")),
                   ("Flyover to be closed on 02/01/2027", ("2027-01-02", "2027-01-02")),
                   ("அடையாறு மேம்பாலம் நாளை மூடல்", ("2026-12-28", "2026-12-28")),
                   ("அடையாறு மேம்பாலம் நாளை மறுநாள் மூடல்", ("2026-12-29", "2026-12-29")),
                   ("அடையாறு மேம்பாலம் டிச. 29 மூடல்", ("2026-12-29", "2026-12-29")),
                   ("Flyover to be closed tomorrow", ("2026-12-28", "2026-12-28")),
                   ("Flyover to be closed the day after tomorrow", ("2026-12-29", "2026-12-29")),
                   ("Trains to be cancelled on Wednesday", ("2026-12-30", "2026-12-30")),
                   ("Trains to be cancelled from Thursday", ("2026-12-31", None)),
                   ("Trains to be cancelled on Saturday and Sunday", ("2027-01-02", None)),      # posted on a Sunday: see below
                   ("புதன்கிழமை மேம்பாலம் மூடல்", ("2026-12-30", "2026-12-30")),
                   ("Flyover to be closed on Sunday", (None, None)),                             # this Sunday, or the next?
                   ("Flyover to be closed next Wednesday", (None, None)), ("Flyover to be closed soon", (None, None)),
                   ("Flyover to be closed next week", (None, None)), ("Flyover to be closed", (None, None)),
                   ("Flyover closed, will reopen on January 5", (None, None)), ("மேம்பாலம் ஜன. 5 திறக்கப்படும்", (None, None))]:
    got = R(text)
    if "Saturday and Sunday" in text:
        assert got == (None, None), got
        assert R(text, at + timedelta(days=2)) == ("2027-01-02", "2027-01-03")
    else:
        assert got == want, (text, got, want)
assert R("Flyover to be closed tomorrow", datetime(2026, 12, 27, 19, 0, tzinfo=timezone.utc))[0] == "2026-12-29"      # 00:30 in Chennai is already the 28th
assert R("Trains cancelled this weekend", at + timedelta(days=2)) == ("2027-01-02", "2027-01-03")

# ---- a notice is a plan, not an incident; notices about the same event merge
con = fresh()
add(con, "Adyar flyover to be closed on 29 December for metro work")
add(con, "அடையாறு மேம்பாலம் டிச. 29 மூடல்")
[ev] = plans(con)
assert not incs(con) and (ev["place"], ev["sub_category"], ev["status"], ev["start_date"], ev["end_date"]) == ("Adyar", "road_closed", "planned", "2026-12-29", "2026-12-29"), ev
[e] = up(con)
assert e["label"] == "Planned" and len(e["sources"]) == 2 and e["sources"][0]["url"].startswith("https://")
add(con, "Velachery road to be closed on 29 December"); assert len(plans(con)) == 2          # another place
# on the day: planned, not confirmed; still no incident by itself
on(29); assert up(con)[0]["label"] == "Planned for today, not yet confirmed" and not incs(con)
p.refresh_statuses(con); assert not incs(con)
# a repeat of the old notice confirms nothing; a report of the day does, and the two are linked
add(con, "Adyar flyover to be closed on December 29: diversions", at=Clock.at - timedelta(days=1)); assert not incs(con) and len(plans(con)) == 2
add(con, "Adyar flyover closed today for metro work")
[i] = incs(con); ev = plans(con)[0]
assert i["review_status"] == "pending" and i["n_reports"] == 1 and (ev["status"], ev["incident_id"]) == ("happened", i["id"])
assert [h["what"] for h in planned.for_incident(con, i["id"])["history"]] == ["Announced", "Reported as happening"]
assert [e["place"] for e in up(con)] == ["Velachery"]
assert [e["place"] for e in up(con, "2026-12-28")] == ["Adyar", "Velachery"] and up(con, "2026-12-26") == []      # an earlier date shows what was known then
# a jam nearby does not confirm a closure
add(con, "Heavy traffic jam at Velachery"); assert plans(con)[1]["status"] == "planned"
# merging or rejecting the incident keeps the link right
review.act(con, i["id"], "reject", "Asha", "wrong place"); assert (plans(con)[0]["status"], plans(con)[0]["incident_id"]) == ("planned", None)
# nobody confirmed it: it leaves the list after its last day, and never becomes an incident
on(30); assert up(con) == []

# ---- a changed or cancelled date updates the event and keeps its history
con = fresh()
add(con, "Adyar flyover to be closed on 29 December"); on(28)
add(con, "Adyar flyover closure on 29 December postponed to 5 January")
[ev] = plans(con); assert (ev["start_date"], ev["status"]) == ("2027-01-05", "planned"), ev
assert [h["what"] for h in up(con)[0]["history"]] == ["Announced", "Moved from 29 Dec 2026 to 5 Jan 2027"]
assert up(con, "2026-12-27")[0]["start_date"] == "2026-12-29"
on(29); add(con, "Adyar flyover closure on January 5 called off")
[ev] = plans(con); assert ev["status"] == "cancelled" and up(con)[0]["label"] == "Called off" and len(up(con)[0]["history"]) == 3
on(36); add(con, "Adyar flyover closed today"); assert plans(con)[0]["status"] == "cancelled" and len(incs(con)) == 1      # it happened after all: an ordinary incident
con = fresh()
add(con, "Adyar flyover to be closed on 29 December"); on(28)
add(con, "Adyar flyover closure postponed"); [ev] = plans(con); assert (ev["status"], ev["start_date"]) == ("review", None)
add(con, "Adyar flyover to be closed on 2 January"); [ev] = plans(con); assert (ev["status"], ev["start_date"]) == ("planned", "2027-01-02")
add(con, "Adyar flyover to be closed from January 2 to January 4"); [ev] = plans(con); assert ev["end_date"] == "2027-01-04"
# a second date without a word about a change: both are kept, and it is said
add(con, "Adyar flyover to be closed on 20 January"); assert [x["status"] for x in plans(con)] == ["planned"] * 2 and "2 Jan 2027" in plans(con)[1]["note"]
# "trains cancelled for a line block" is the plan, not the end of one
assert not planned.CALLED_OFF.search("Line block on Sunday: suburban trains to be cancelled") and not planned.CALLED_OFF.search("Diversions announced, 12 buses cancelled tomorrow")
assert planned.CALLED_OFF.search("Adyar flyover will not be closed on Tuesday") and planned.CALLED_OFF.search("Traffic diversion at Adyar cancelled")
assert "none like it" in add(con, "Guindy flyover closure called off")

# ---- an unclear date waits for a person
con = fresh()
add(con, "Kathipara flyover to be closed next week for repairs")
[ev] = planned.queue(con); assert ev["status"] == "review" and "next week" in ev["note"] and up(con) == [] and planned.listing(con)["waiting_for_review"] == 1
for bad in (dict(start="soon"), dict(start="2027-01-05", end="2027-01-01")):
    try: planned.act(con, ev["id"], "set_dates", "Asha", **bad); assert 0
    except ValueError: pass
planned.act(con, ev["id"], "set_dates", "Asha", "2027-01-05", "2027-01-06")
assert planned.queue(con) == [] and up(con)[0]["start_date"] == "2027-01-05" and up(con)[0]["history"][-1]["actor"] == "Asha"

# ---- typed notices are never shown as published ones, and cannot call a plan off
con = fresh()
add(con, "Adyar flyover to be closed on 29 December", source="citizen"); assert plans(con)[0]["status"] == "review"
add(con, "Adyar flyover to be closed on 29 December"); assert [x["status"] for x in plans(con)] == ["planned"]
assert "typed" in add(con, "Adyar flyover closure called off", source="citizen") and plans(con)[0]["status"] == "planned"

# ---- what is happening stays an incident
con = fresh()
for t in ("Adyar flyover closed, will reopen on January 5", "Velachery road to remain closed until January 3", "Guindy flyover closed today"):
    add(con, t)
assert len(incs(con)) == 3 and not plans(con) and all(i["status"] != "planned" for i in incs(con)), (incs(con), plans(con))

# ---- trains: a cancellation of tomorrow is a plan; the record of that day, or a report, makes it an incident
con = fresh()
T = "[Indian Railways exception, via RailRadar] Train 66070 Tiruchanur - Chennai Central Suburban MEMU (Tiruchanur to Chennai Central Suburban): cancelled."
add(con, T, "railway", sid="exc:66070:2026-12-28:cancelled"); assert not incs(con) and up(con)[0]["start_date"] == "2026-12-28"
planned.relisted(con, "exc:66070:2026-12-28:cancelled"); con.commit(); assert not p.process_batch(con, 1)      # still the day before
on(28); planned.relisted(con, "exc:66070:2026-12-28:cancelled"); con.commit()
while p.process_batch(con, 1): pass
[i] = incs(con); assert i["train_no"] == "66070" and plans(con)[0]["incident_id"] == i["id"]
con = fresh()
add(con, "Chennai Beach - Tambaram suburban trains to be cancelled on December 30"); assert not incs(con)
on(30); add(con, "Chennai Beach - Tambaram suburban trains cancelled today"); assert plans(con)[0]["status"] == "happened"

# a notice about days that a running cancellation already covers is one more report of it
con = fresh()
add(con, "Chennai suburban trains cancelled from today until January 3"); add(con, "Chennai suburban trains to be cancelled on December 30, 31")
assert not plans(con) and incs(con)[0]["n_reports"] == 2 and incs(con)[0]["start_date"] == "2026-12-27"

# ---- not in the counts, the days or the commitments; safe to set up twice; the API
import days, commitments
con = fresh(); add(con, "Adyar flyover to be closed on 29 December")
planned.init(con); planned.init(con)
days.update(con, everything=True); assert not con.execute("SELECT 1 FROM incident_days").fetchone()
assert commitments.listing(con) == []
import app
app.datetime = Clock
assert app.incident_rows(con) == []
got = app.api_planned(); assert [e["place"] for e in got["events"]] == ["Adyar"]
os.environ["REVIEW_KEY"] = "k"
try: app.api_planned_action(got["events"][0]["id"], app.PlannedAction(actor="A", action="cancel")); assert 0
except app.HTTPException as e: assert e.status_code == 403
app.api_planned_action(got["events"][0]["id"], app.PlannedAction(actor="A", action="cancel", key="k")); assert app.api_planned()["events"][0]["label"] == "Called off"
del os.environ["REVIEW_KEY"]
print("ok")
