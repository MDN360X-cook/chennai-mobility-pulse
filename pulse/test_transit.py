"""Bus, metro and suburban train problems: lines, routes, dates, service complaints, merging, the seven searches and the report form.
No network, no real AI: the AI is replaced by fixed answers, and "now" is 27 December 2026."""
import json, os, re, tempfile
from datetime import datetime, timedelta, timezone
import pipeline as p, transit as tr, taxonomy as tx, dates, collectors as c

class Clock(datetime):
    at = datetime(2026, 12, 27, 6, 0, tzinfo=timezone.utc)
    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz) if tz else cls.at.replace(tzinfo=None)
p.datetime = Clock
p.verify = lambda con, inc: con.execute("UPDATE incidents SET verified_at='x' WHERE id=?", (inc["id"],))
p.nominatim = lambda con, q: None

HEAD = [
    ("6 புறநகா் மின்சார ரயில்கள் இன்று முழுமையாக ரத்து.", "suburban_cancelled", "network", None, "incident", "2026-12-27", "2026-12-27", "Whole network"),
    ("இன்றுமுதல் ஜன. 3 வரை 4 புறநகா் ரயில்கள் முழுமையாக ரத்து!.", "suburban_cancelled", "network", None, "incident", "2026-12-27", "2027-01-03", "Whole network"),
    ("Chennai EMU Train Cancellations on Sunday: Southern Railway Announces Service Changes", "suburban_cancelled", "network", None, "incident", "2026-12-27", "2026-12-27", "Whole network"),
    ("Resume AC suburban train services with lower fares at Arakkonam station, commuters tell Southern Railway", "suburban_low_frequency", "point", None, "service_issue", None, None, "Arakkonam"),
    ("Chennai Student turns to postcard to address bus shortage", "bus_low_frequency", "network", None, "service_issue", None, None, "Whole network"),
    ("21G bus varala, 40 mins ah wait panren Saidapet la", "bus_delay", "point", "21G", "incident", None, None, "Saidapet"),
    ("Five New AC Electric Buses Introduced on Vadapalani-Besant Nagar 5E Route in Chennai", None),
    ("Chennai Metro Phase 2: Corridor 4 Leads Construction Progress", None),
    ("Bengaluru suburban rail to introduce 3-coach AC trains with metro-style design", None)]

def fresh():
    p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db")
    return p.db()

def add(con, text, sid=None, at=None, source="news", author="Paper"):
    c.save(con, source, sid or text[:40], text, author, (at or Clock.at).isoformat(), "")
    con.commit()

def one_by_one(con, llm):
    p.llm_json = llm
    while p.process_batch(con, 1): pass

# ---- the nine headlines: with the AI answering, and with the keyword rules alone
def stub(con, prompt):
    posts = prompt.split("Posts:\n")[-1]
    assert "(posted Sun 27 Dec 2026" in posts                       # the AI is told the day, or "today" means nothing
    h = next(h for h in HEAD if h[0][:30] in posts)
    return {"results": [{"i": 0, "is_mobility": bool(h[1]), "relevance": 0.9 if h[1] else 0.1, "sub_category": h[1], "location_mentions": []}]}
for llm in (stub, lambda con, prompt: None):
    for h in HEAD:
        con = fresh(); add(con, h[0])
        one_by_one(con, llm)
        got = con.execute("SELECT * FROM incidents").fetchall()
        if h[1] is None:
            assert not got, (h[0], dict(got[0]))
            continue
        i = got[0]
        assert (i["sub_category"], i["scope"], i["route_no"], i["kind"], i["start_date"], i["end_date"], i["place"]) == h[1:], (h, dict(i))
        assert (i["lat"] is None) == (h[2] != "point")              # no pin is made up for a problem without a place

# ---- the AI's own reading is used only where the text supports it
def says(**kw):
    return lambda con, prompt: {"results": [{"i": 0, "is_mobility": True, "relevance": 0.9, "location_mentions": [], **kw}]}
def single(text, **kw):
    con = fresh(); add(con, text); one_by_one(con, says(**kw))
    return con.execute("SELECT * FROM incidents").fetchone() or con.execute("SELECT * FROM planned_events").fetchone()      # Phase 7: a coming day is a plan, not an incident
i = single("Chennai buses late in the morning", sub_category="bus_delay", route_no="99Z")
assert i["route_no"] is None                                        # a route number that is not in the text is not believed
i = single("Chennai suburban trains to be cancelled for works", sub_category="suburban_cancelled", start_date="2026-12-30", end_date="2026-12-29")
assert i["start_date"] is None and i["status"] == "review"          # impossible dates are dropped, and a person sets the right one
i = single(HEAD[0][0], sub_category="suburban_cancelled", line="Beach - Tambaram"); assert i["scope"] == "network"       # seen with the real AI: a line nobody named
i = single("Chennai suburban trains between Beech and Tambarm to be cancelled this weekend", sub_category="suburban_cancelled", line="Beach - Tambaram", start_date="2027-01-02", end_date="2027-01-03")
# changed on purpose in Phase 7: posted on a Sunday, "this weekend" could mean that day or the next Saturday, so a person sets the date
assert (i["scope"], i["line_id"], i["place"], i["status"], i["start_date"]) == ("line", "suburban_south", "Beach – Tambaram", "review", None) and "2 Jan 2027" in i["note"]
i = single("Accident at Porur today, road blocked", sub_category="accident"); assert i["end_date"] is None      # "today" is not an end date for an accident

# seen with the real AI: a cancellation called a complaint, and "resume" read as "resolved"
i = single(HEAD[1][0], sub_category="suburban_cancelled", kind="service_issue"); assert (i["kind"], i["end_date"]) == ("incident", "2027-01-03")
i = single(HEAD[3][0], sub_category="suburban_low_frequency", status="resolved"); assert (i["kind"], i["status"]) == ("service_issue", "ongoing")

i = single("Chennai EMU Train Cancellations on Sunday", sub_category="suburban_cancelled", start_date="2027-01-03", end_date="2027-01-03"); assert i["start_date"] == "2026-12-27"      # posted on that Sunday
i = single("சென்னை - அரக்கோணம் குளிா்சாதன ரயில் நிறுத்தம்!.", sub_category="metro_station")
assert (i["sub_category"], i["line_id"], i["place"]) == ("suburban_cancelled", "suburban_west", "Chennai Central – Arakkonam")

# ---- when the free AI limit is used up, posts wait instead of being judged by keyword rules; a typed report does not wait
con = fresh(); add(con, "Chennai Metro trains delayed", "1"); add(con, "Accident at Porur", "2", source="citizen"); p.llm_json = lambda *a: None
p._ai["until"] = p.time.time() + 600; p.process_batch(con); assert con.execute("SELECT place FROM incidents").fetchall()[0][0] == "Porur" and con.execute("SELECT count(*) FROM incidents").fetchone()[0] == 1
p._ai["until"] = 0; p.process_batch(con); assert con.execute("SELECT count(*) FROM incidents").fetchone()[0] == 2

# ---- places
L = lambda t, m, **k: tr.locate(t, m, **k)
for t in ("EMUs on Beach–Tambaram–Chengalpattu route cancelled", "கடற்கரை - தாம்பரம் ரயில்கள் ரத்து"):
    assert L(t, "suburban")["line_id"] == "suburban_south", t
assert L("சென்ட்ரல் – அரக்கோணம் தடத்தில் மின்சார ரயில் சேவை ரத்து", "suburban")["line_id"] == "suburban_west"
assert L("Blue line metro delay", "metro")["line_id"] == "metro_blue" and L("Delhi metro pink line hit", "metro") is None
assert L("Bengaluru metro delay", "metro") is None and L("Mumbai suburban trains cancelled", "suburban") is None
assert L("மெட்ரோ ரயில் சேவை பாதிப்பு", "metro") is None and L("மெட்ரோ ரயில் சேவை பாதிப்பு", "metro", local=True)["scope"] == "network"      # a Chennai edition is Chennai context
for t, n in (("M70 bus breakdown", "M70"), ("bus no. 5E late", "5E"), ("Bus 29C", "29C"), ("bus late by 40 min", None), ("two buses collide, 34 injured", None), ("5th bus", None)):
    assert tr.route_no(t) == n, (t, tr.route_no(t))
assert all(l["stations"] and l["shape"] for l in tr.LINES.values()) and set(tr.LINES) == {"suburban_south", "suburban_west", "suburban_north", "suburban_southwest", "mrts", "metro_blue", "metro_green", "metro_yellow"}

# ---- dates
at = datetime(2026, 12, 27, 4, tzinfo=timezone.utc)
D = lambda t: tuple(d and d.isoformat() for d in dates.stated_range(t, at))
assert D("cancelled on December 30, 31") == ("2026-12-30", "2026-12-31") and D("Dec 29 to Jan 3") == ("2026-12-29", "2027-01-03")
assert D("cancelled tomorrow") == ("2026-12-28",) * 2 and D("no trains on Tuesday") == ("2026-12-29",) * 2 and D("trains cancelled") == (None, None)

# ---- merging: by line, route or network, with subcategory and date, never by distance
ON = lambda con: {r[0] for r in con.execute("SELECT id FROM incidents WHERE " + p.OPEN_SQL, (p._since(hours=24),))}
con = fresh(); rules = lambda con, prompt: None
add(con, "Chennai suburban trains cancelled today", "1", author="A"); add(con, "Southern Railway cancels Chennai EMU trains today due to works", "2", author="B")
add(con, "Beach - Tambaram suburban trains cancelled today", "3", author="A"); add(con, "Chennai suburban trains cancelled on December 30", "4", author="C")
add(con, "21G bus late at Saidapet", "5", author="D"); add(con, "21G bus very late, no bus at Guindy for an hour", "6", author="E"); add(con, "29C bus late at Saidapet", "7", author="F")
one_by_one(con, rules)
rows = con.execute("SELECT id, sub_category, place, n_reports, start_date, status FROM incidents ORDER BY id").fetchall()
assert [(r["n_reports"], r["start_date"]) for r in rows] == [(2, "2026-12-27"), (1, "2026-12-27"), (2, None), (1, None)], [tuple(r) for r in rows]
# changed on purpose in Phase 7: Wednesday's cancellation is a plan on Sunday, and becomes an incident only when Wednesday's news says so
assert ON(con) == {1, 2, 3, 4} and con.execute("SELECT start_date, status FROM planned_events").fetchall()[0][:] == ("2026-12-30", "planned")
Clock.at += timedelta(days=3); p.refresh_statuses(con); assert ON(con) == set()
add(con, "Chennai suburban trains cancelled today", "8", author="G"); one_by_one(con, rules)
assert ON(con) == {5} and con.execute("SELECT status, status_note FROM incidents WHERE id=1").fetchone()[:] == ("resolved", "the stated end date, 27 Dec 2026, has passed")
assert con.execute("SELECT incident_id FROM planned_events").fetchone()[0] == 5

# ---- a complaint stays for 7 days after its latest report, a delay for one day
con = fresh(); add(con, "Chennai bus shortage, commuters demand more buses", "1"); add(con, "Chennai Metro trains delayed", "2"); one_by_one(con, rules)
Clock.at += timedelta(days=6); p.refresh_statuses(con)
assert ON(con) == {1} and con.execute("SELECT kind, status FROM incidents WHERE id=1").fetchone()[:] == ("service_issue", "ongoing")
Clock.at += timedelta(days=2); p.refresh_statuses(con); assert ON(con) == set()
Clock.at = datetime(2026, 12, 27, 6, tzinfo=timezone.utc)

# ---- every analysis works with incidents that have no position
con = fresh(); add(con, "Chennai suburban trains cancelled today", "1"); add(con, "Accident at Porur", "2"); one_by_one(con, rules)
assert len(p.locality_stats(con)) == len(p.clusters(con)) == len(p.heat_points(con)) == 1 and p.emerging(con) == [] and p.trends_over_time(con)
import commitments, assess
commitments.init(con); commitments.add(con, "Drain work at Porur", "Porur", None, None, "t"); commitments.listing(con)
inc = dict(con.execute("SELECT * FROM incidents WHERE id=1").fetchone()); inc["flags"] = {}
assess.assess(inc, assess.context_for(con, inc)); assert p.WeatherRain().search(con, inc) == [] and p.where(inc) == "the whole Chennai Suburban Train network"
# another source about the same service can stand as evidence, another city or a long-distance train cannot
assert p.about_same_service(inc, "Chennai EMU services cancelled") and not p.about_same_service(inc, "Mumbai suburban trains cancelled") and not p.about_same_service(inc, "Chennai Egmore express train cancelled")

# ---- a second question for a transit post the AI dropped, within the same 20 calls
con = fresh(); add(con, "Chennai suburban trains cancelled today", "1"); add(con, "Nice day in Chennai, metro is great", "2"); calls = []
def drops(con, prompt):
    n = prompt.split("Posts:\n")[-1].count("(posted"); calls.append(n)
    return {"results": [{"i": k, "is_mobility": n == 1, "relevance": 0.9, "sub_category": "suburban_cancelled" if n == 1 else None} for k in range(n)]}
p.llm_json = drops; p.process_batch(con)
assert calls == [2, 1] and con.execute("SELECT count(*) FROM incidents").fetchone()[0] == 1
con = fresh(); add(con, "Bengaluru metro trains delayed badly", "1"); p.llm_json = lambda *a: 1 / 0; p.process_batch(con)
assert "another city" in con.execute("SELECT reject_reason FROM raw_posts").fetchone()[0]       # no AI call spent on it

# ---- old incidents get a kind and scope once; railway records become one incident per train and date; a reviewed one is left alone
con = fresh()
for n, st in ((1, "pending"), (2, "confirmed")):
    con.execute("INSERT INTO incidents(id, category, main_category, sub_category, place, lat, lon, radius_m, first_seen, last_seen, review_status) VALUES(?,?,?,?,?,13,80,500,?,?,?)",
                (n, "train_disruption", "suburban", "suburban_cancelled", "Egmore", Clock.at.isoformat(), Clock.at.isoformat(), st))
    for k in ("66070", "12622"):
        con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, posted_at) VALUES(?,'railway',?,?,'r',?)",
                    (n, f"exc:{k}:2026-12-2{6 + n}:CANCELLED", f"[Indian Railways exception, via RailRadar] Train {k} X (Tiruchanur to Chennai Central): cancelled.", Clock.at.isoformat()))
con.commit()
assert p.upgrade_transit(con) == 2 and p.upgrade_transit(con) == 0
assert con.execute("SELECT review_status, merged_into FROM incidents WHERE id=1").fetchone()[:] == ("merged", 3) and con.execute("SELECT review_status FROM incidents WHERE id=2").fetchone()[0] == "confirmed"
assert con.execute("SELECT count(*) FROM incident_reports").fetchone()[0] == 4 and {r[0] for r in con.execute("SELECT train_no FROM incidents WHERE id > 2")} == {"66070", "12622"}

# ---- the seven searches: a week the first time, then since the last read; the same headline of the same paper is stored once
f = c.transit_feeds(None); assert len(f) == 7 and all("when%3A168h" in x for x in f)
now = datetime(2026, 12, 27, 6, tzinfo=timezone.utc)
assert "when%3A56h" in c.transit_feeds((now - timedelta(hours=50)).isoformat(), now)[0] and "when%3A24h" in c.transit_feeds((now - timedelta(hours=2)).isoformat(), now)[0]
class R:
    ok, status_code = True, 200
    def raise_for_status(self): pass
def feed(url, **k):
    r = R(); n = abs(hash(url)); r.content = (f"<rss><channel><item><title>Chennai suburban trains cancelled - DT Next</title><guid>{n}</guid><link>https://x/{n}</link>"
                                              "<source url='https://x'>DT Next</source><pubDate>Sun, 27 Dec 2026 04:00:00 GMT</pubDate></item></channel></rss>").encode(); return r
con = fresh(); real, c.requests.get, c.article_text = c.requests.get, feed, lambda u: ""
c.poll_rss(); c.requests.get = real
assert con.execute("SELECT count(DISTINCT author_hash), count(*) FROM raw_posts").fetchone()[:] == (3, 3) and c.get_cursor(con, "news:transit")      # DT Next once, and one each from the two city feeds
assert c._yt_rank("புறநகர் ரயில்கள் ரத்து: பயணிகள் அவதி") == 0 and c._yt_rank("Mumbai suburban trains cancelled") is None

# ---- the "Report a problem" form
import app
from fastapi import HTTPException
class Req:
    def __init__(self, ip): self.client = type("C", (), {"host": ip})
con = fresh(); p.llm_json = lambda *a: 1 / 0                        # the form never needs the AI
def send(ip="1", **k): return app.report_problem(app.Problem(**k), Req(ip))
def refused(code, **k):
    try: send(**k)
    except HTTPException as e: assert e.status_code == code, e.detail; return e.detail
    raise AssertionError(k)
r = send(sub_category="bus_delay", route_no="21g", stop="Saidapet", minutes=40, note="innum varala")
i = con.execute("SELECT * FROM incidents WHERE id=?", (r["incident_id"],)).fetchone()
assert (i["main_category"], i["sub_category"], i["route_no"], i["place"], i["verification"] in ("pending", "unverified"), i["authority"]) == ("mtc_bus", "bus_delay", "21G", "Saidapet", True, tx.SUBS["bus_delay"]["authority"])
rep = con.execute("SELECT * FROM incident_reports").fetchone(); assert rep["source"] == "citizen" and "waited 40 minutes" in rep["text"]
assert con.execute("SELECT processed FROM raw_posts").fetchone()[0] == 1      # not read again by the AI
assert send(sub_category="bus_delay", route_no="21G", ip="2")["incident_id"] == r["incident_id"]                                 # same route, same day
assert con.execute("SELECT n_independent FROM incidents WHERE id=?", (r["incident_id"],)).fetchone()[0] == 1                      # two typed reports are not two sources
r = send(sub_category="metro_station", line_id="metro_blue", stop="Guindy"); assert r["place"] == "Guindy"
r = send(sub_category="suburban_delay", line_id="suburban_south"); assert con.execute("SELECT scope, lat FROM incidents WHERE id=?", (r["incident_id"],)).fetchone()[:] == ("line", None)
r = send(sub_category="bus_delay", route_no="29C", stop="Nowhere Xyz"); assert con.execute("SELECT scope, lat, from_stop FROM incidents WHERE id=?", (r["incident_id"],)).fetchone()[:] == ("route", None, "Nowhere Xyz")
refused(400, sub_category="nonsense"); refused(400, sub_category="bus_delay"); refused(400, sub_category="metro_delay", line_id="suburban_south")
refused(400, sub_category="metro_delay", line_id="metro_blue", stop="Porur"); refused(400, sub_category="pothole"); refused(400, sub_category="bus_delay", route_no="<b>")
refused(400, sub_category="bus_delay", route_no="21G", note="x" * 301); refused(400, sub_category="bus_delay", route_no="21G", minutes=9999)
send(sub_category="bus_delay", route_no="21G"); refused(429, sub_category="bus_delay", route_no="21G")       # five in ten minutes, from the same sender
c.note_result(con, "poll_rss", "ok"); c.note_result(con, "poll_arctic", "failed"); c.note_result(con, "poll_bluesky", "skipped"); con.commit()
assert [(x["name"], x["state"]) for x in app.sources_read(con)] == [("News (Google News, The Hindu, Dinamani)", "ok"), ("Reddit archive", "failed")]
print("transit ok")
