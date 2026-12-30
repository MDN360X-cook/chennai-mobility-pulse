"""Verification rules CUMTA reviewers asked about: every incident is checked once, a video never confirms its own comment, other cities are dropped,
agreement of publishers is counted without the AI. No network, fixed AI answers."""
import json, os, tempfile
os.environ["NO_COLLECTORS"] = "1"
from datetime import datetime, timedelta, timezone
import pipeline as p, publishers as pub, cma, days, review
p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); days.init(con)
G = "https://news.google.com/rss/articles/"
news = lambda text, k="x": {"source": "news", "text": text, "url": G + k}

# ---- who published it
for x, name in [(news("Flyover closed - DT Next."), "DT Next"), ({"source": "news", "text": "Flyover closed. \n", "url": "https://www.thehindu.com/a.ece"}, "The Hindu"), (news("Crash - The Hindu."), "The Hindu"),
                (news("Crash - DinaMani."), "Dinamani"), ({"source": "news", "text": "Bridge | Metro (Sun News)", "url": "https://www.youtube.com/watch?v=abcdefg1"}, "Sun News"),
                (news('Crash near town - The New Indian Express. <font color="#6f6f6f">x</font>'), "The New Indian Express"), (news("Yard work - Dailyhunt."), None), (news("Crash - Facebook."), None),
                ({"source": "youtube", "text": '[Comment on video "Sun News: Bridge"] more traffic', "url": "https://www.youtube.com/watch?v=abcdefg1&lc=1"}, None), ({"source": "mastodon", "text": "jam - DT Next", "url": ""}, None)]:
    assert pub.publisher(x) == name, (x, pub.publisher(x))
assert len(pub.listed([news("a - DT Next."), news("b - DT Next."), news("c - Dailyhunt."), news("d - The Hindu.")])) == 2

n = 0
def make(reports, sub="road_closed", place="Adyar", hours=2, **more):
    """reports: (source, text, url, analysis)"""
    global n
    at = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    s = p.tx.SUBS[sub]; g = p.GAZ.match(place)
    i = con.execute("INSERT INTO incidents(category, main_category, sub_category, place, lat, lon, radius_m, first_seen, last_seen, n_reports, n_independent, verification, status, scope, kind) "
                    "VALUES(?,?,?,?,?,?,1000,?,?,?,1,'pending','ongoing','point','incident')", (s["old"], s["main"], sub, place, g["lat"], g["lon"], at, at, len(reports))).lastrowid
    for src, text, url, ana in reports:
        n += 1
        con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, url, author_hash, posted_at, relation, analysis) VALUES(?,?,?,?,?,?,?,'original',?)",
                    (i, src, str(n), text, url, f"author{n}", at, json.dumps(ana)))
    con.commit()
    return dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
class Fixed(p.EvidenceSource):
    items = []
    def search(self, con, inc): return [dict(x, time=x.get("time") or inc["first_seen"]) for x in self.items]
p.SOURCES = [Fixed()]
row = lambda i: dict(con.execute("SELECT * FROM incidents WHERE id=?", (i["id"],)).fetchone())
claims = lambda i: {r["claim"]: r["status"] for r in con.execute("SELECT * FROM claim_checks WHERE incident_id=?", (i["id"],))}
asked = []
def judge(supporting, quote):
    def f(con, prompt):
        asked.append(prompt); v = {"status": "supported", "confidence": .9, "supporting": supporting, "contradicting": [], "quote": quote, "note": "n"}
        return {"claims": {"issue": v, "location": v}}
    p.llm_json = f

# ---- a comment is not confirmed by the video above it, by another comment there, or by the same channel
V = "https://www.youtube.com/watch?v=abcdefg1"
comment = ("youtube", '[Comment on video "Sun News: Adyar Bridge Closed"] Adyar traffic romba athigama irukum', V + "&lc=1", {"summary": "traffic"})
video = {"source": "youtube", "name": "Sun News (YouTube)", "text": "Adyar Bridge Closed traffic", "url": V}
Fixed.items = [video]; judge(["E1"], "Adyar Bridge Closed"); i = make([comment], "congestion"); p.verify(con, i)
assert row(i)["verification"] == "unverified" and not any("Adyar Bridge Closed traffic" in a for a in asked)
i = make([comment, ("youtube", comment[1] + " yes", V + "&lc=2", {"summary": "traffic"})], "congestion"); judge(["R2"], "Adyar traffic"); p.verify(con, i); assert row(i)["verification"] == "unverified"
Fixed.items = [dict(news("Adyar bridge traffic jam - DT Next"), name="DT Next")]; judge(["E1"], "Adyar bridge traffic jam"); i = make([comment], "congestion"); p.verify(con, i)
assert row(i)["verification"] == "corroborated"                                          # somebody else can confirm it

# ---- another city
assert cma.another_city("Ice on Dal Lake in Srinagar slows traffic") and not cma.another_city("Bus from Madurai to Chennai hits a lorry")
inc = make([("news", "Adyar flyover closed - DT Next", G + "1", {})])
assert not p.is_here(inc, news("Dal Lake freezes, road traffic hit in Srinagar - X")) and not p.is_here(inc, news("Adyar bridge near Mangaluru closed"))
assert p.is_here(inc, news("Adyar flyover closed")) and p.is_here(inc, news("அடையாறு மேம்பாலம் மூடல்")) and not p.is_here(inc, news("Road closed after a fight"))

# ---- publishers that state the same cause and day are counted without the AI; one paper in two places is one
Fixed.items = []; p.llm_json = lambda con, prompt: None
a = {"summary": "closed", "claims": {"cause": "construction work", "time": "Today"}}
i = make([("news", "Adyar Flyover closed today for Metro Rail Construction Work - LiveChennai.", G + "a", a), ("news", "Adyar flyover closed today for metro construction - DT Next.", G + "b", a)]); p.verify(con, i)
assert claims(i) == {"issue": "supported", "location": "supported", "time": "supported", "cause": "supported"} and row(i)["verification"] == "corroborated", claims(i)
i = make([("news", "Adyar Flyover closed today for Construction Work - The Hindu.", G + "c", a), ("news", "Adyar flyover closed today for construction", "https://www.thehindu.com/x.ece", a)]); p.verify(con, i)
assert claims(i)["cause"] != "supported" and claims(i)["issue"] != "supported"
assert row(i)["verification"] == "pending" and "waiting for the AI" in row(i)["verify_reason"]                      # no answer from the AI is not a verdict
assert p.verify_new(con) >= 0 and i["id"] not in [r[0] for r in con.execute("SELECT id FROM incidents WHERE verified_at IS NULL")]

# ---- every incident is checked once, whatever its age, and the closed day says so
con.execute("DELETE FROM incidents"); old = make([("news", "Two buses collide near Adyar - DT Next.", G + "d", {}), ("news", "Bus crash near Adyar - The Hindu.", G + "e", {})], "accident", hours=80)
days.update(con, everything=True); d = con.execute("SELECT date FROM incident_days").fetchone()[0]
con.execute("UPDATE day_records SET state='final', closed_at=? WHERE date=?", (p.now_iso(), d)); con.commit()
assert p.verify_new(con) == 1 and row(old)["verification"] == "corroborated" and p.verify_new(con) == 0
days.update_incident(con, old["id"]); assert con.execute("SELECT verification FROM incident_days WHERE date=?", (d,)).fetchone()[0] == "corroborated"
review.act(con, old["id"], "correct", "Asha", category="bus_accident"); assert p.verify_new(con) == 1                # a correction is checked again
review.act(con, old["id"], "reject", "Asha", "no"); assert p.verify_new(con) == 0
print("verify rules ok")
