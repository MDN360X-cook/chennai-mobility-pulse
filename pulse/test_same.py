"""B10: facts decide whether two reports are one event. Made-up posts in a temporary database, the AI stubbed."""
import json, os, tempfile
from datetime import datetime, timedelta, timezone
os.environ["NO_COLLECTORS"] = "1"
import days, pipeline as p, publishers, review, same, taxonomy as tx

p.SOURCES.clear(); p.verify = lambda *a: None
now = datetime.now(timezone.utc).replace(microsecond=0); ago = lambda h: (now - timedelta(hours=h)).isoformat()
TOWN = {"Sriperumbudur": (12.967, 79.946, 2000), "Kancheepuram": (12.836, 79.705, 2500), "Chengalpattu": (12.694, 79.981, 1500), "Tambaram": (12.925, 80.1, 1500), "Adyar": (13.006, 80.257, 1200),
        "Meenambakkam": (12.987, 80.176, 1200), "Velachery": (12.978, 80.22, 1200)}
def fresh():
    global con, n
    p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con, n = p.db(), 0
def put(text, h, place, sub, src="news", url=None, spot=None, who=None, **ext):
    global n; n += 1
    la = TOWN.get(place, (None, None, 0))
    con.execute("INSERT INTO raw_posts(source, source_id, text, author_hash, url, posted_at, fetched_at, processed) VALUES(?,?,?,?,?,?,?,1)", (src, f"s{n}", text, who or f"a{n}", url or f"https://x/{n}", ago(h), ago(h)))
    return p.fuse(con, {"source": src, "source_id": f"s{n}", "text": text, "author_hash": who or f"a{n}", "posted_at": ago(h), "url": url or f"https://x/{n}"},
                  {"category": tx.SUBS[sub]["old"], "sub_category": sub, "summary": text, "evidence": {}, "status": "ongoing", **ext}, place, *la, spot)[0]
get = lambda i, k: con.execute(f"SELECT {k} FROM incidents WHERE id=?", (i,)).fetchone()[0]
maybe = lambda: {(r["a"], r["b"]): r for r in con.execute("SELECT * FROM maybe_same")}
links = lambda: {tuple(r) for r in con.execute("SELECT cause_id, effect_id FROM related")}

# ---- the real cases that are one event
fresh()
fly = put("Adyar flyover closed for metro construction work - The Hindu", 60, "Adyar", "road_closed")
assert put("Metro work: traffic diverted at Adyar flyover - Dinamalar.", 6, "Adyar", "road_work") == fly                          # closed and diverted are one closure, days later
bus = put("Three killed, 34 injured as two T.N. govt. buses collide head-on near Sriperumbudur - The Hindu.", 40, "Sriperumbudur", "accident")
assert put("Sriperumbudur bus collision: 34 injured in hospital - DT Next.", 30, "Sriperumbudur", "bus_accident") == bus             # Road and Bus: one crash
assert get(bus, "main_category") == "general"
early = put("Two buses collide near Kancheepuram, 14 injured", 40, "Kancheepuram", "accident"); assert early != bus
assert put("Two buses collide head-on near Sriperumbudur: 3 dead, 20 injured - News7 Tamil.", 39, "Sriperumbudur", "accident") == bus        # the number of injured grows during the day
line = dict(scope="line", line_id="west", from_stop=None, to_stop=None)
ac = put("AC local train between Chennai Central and Arakkonam cancelled - The Hindu.", 20, "Chennai Central – Arakkonam", "suburban_cancelled", spot=line)
assert put("When will the Central-Arakkonam AC train resume? It is cancelled again - Dinamani.", 10, "Chennai Central – Arakkonam", "suburban_cancelled", spot=line) == ac
fresh()
at = put("Arakkonam-Chennai AC electric train suddenly stopped, passengers shocked", 30, "Arakkonam", "suburban_cancelled", spot=dict(scope="point"))
assert put("AC electric train cancelled on the Central-Arakkonam line - Dinamalar.", 14, "Chennai Central – Arakkonam", "suburban_cancelled", spot=line) == at
assert (get(at, "place"), get(at, "line_id"), get(at, "scope")) == ("Chennai Central – Arakkonam", "west", "line")                 # the line is what is affected
fresh(); fly = put("Adyar flyover closed for metro construction work - The Hindu", 60, "Adyar", "road_closed")
ac = put("AC local train between Chennai Central and Arakkonam cancelled - The Hindu.", 20, "Chennai Central – Arakkonam", "suburban_cancelled", spot=line)
bus = put("Three killed, 34 injured as two T.N. govt. buses collide head-on near Sriperumbudur - The Hindu.", 40, "Sriperumbudur", "accident")

# ---- what must stay apart
c1 = put("MTC bus broke down at Chengalpattu, traffic hit - Dinakaran.", 30, "Chengalpattu", "bus_breakdown")
c2 = put("Car crash near Chengalpattu, 9 bikes damaged - Dinakaran.", 28, "Chengalpattu", "accident"); assert c1 != c2
t1 = put("4 coaches derailed at Tambaram - Sun News.", 30, "Tambaram", "suburban_derailment")
t2 = put("Drunk driver causes accident in Tambaram (Thanthi TV)", 20, "Tambaram", "accident"); assert t1 != t2
g1 = put("Heavy traffic on GST Road after the holidays - DT Next.", 3, "Meenambakkam", "congestion")
g2 = put("Bus collision on GST Road - Polimer News.", 3, "Meenambakkam", "accident"); assert g1 != g2
assert put("Lorry hits car near Sriperumbudur, one killed", 20, "Sriperumbudur", "accident") != bus                                  # other vehicles
assert put("12 killed as buses collide near Sriperumbudur", 14, "Sriperumbudur", "accident") != bus                                  # other numbers
x = put("Train 66043 cancelled today", 3, "Train 66043", "suburban_cancelled", spot={**line, "train_no": "66043"})
assert put("Train 66044 cancelled today", 3, "Train 66044", "suburban_cancelled", spot={**line, "train_no": "66044"}) not in (x, ac)
assert "different train numbers" in same.clash(*(same.of_incident(con, con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone()) for i in (x, x + 1)))

# ---- a cause and its effect are linked, not joined
jam = put("Traffic jam at Adyar signal", 5, "Adyar", "congestion"); assert jam != fly and (fly, jam) in links()

# ---- not sure: "Possibly the same", for the review queue and once for the AI
t3 = put("Drunk driving: car accident in Tambaram, police inquiry (Polimer News)", 18, "Tambaram", "accident")
assert t3 != t2 and (t2, t3) in maybe() and any(f"Possibly the same as #{t2}" in w for w in review.why({"verification": "x", "maybe_same": same.waiting(con, t3)}))
asked = []
def ai(answer): p.llm_json = lambda c, prompt: (asked.append(prompt), {"answer": answer, "facts": "both name a drunk driver"})[1]
def settle_all():
    k = 0
    while same.settle(con): k += 1
    return k
assert same.settle(con) or True
fresh(); a = put("Drunk driver causes accident in Tambaram (Thanthi TV)", 20, "Tambaram", "accident"); b = put("Drunk driving: accident in Tambaram, police inquiry (Polimer News)", 18, "Tambaram", "accident")
assert a != b; ai("unsure"); asked.clear(); assert settle_all() == 1 and len(asked) == 1 and same.waiting(con, a)[0]["id"] == b and get(b, "merged_into") is None      # asked once; a person decides
con.execute("UPDATE maybe_same SET answer=NULL"); ai("different"); settle_all(); assert not same.waiting(con, a)
con.execute("UPDATE maybe_same SET answer=NULL"); con.execute("UPDATE incidents SET review_status='confirmed', reviewed_by='Priya' WHERE id=?", (a,)); ai("same"); settle_all()
assert get(b, "merged_into") is None and same.waiting(con, a)                                                                  # the AI never overrules a reviewer
con.execute("UPDATE incidents SET review_status='pending', reviewed_by=NULL WHERE id=?", (a,)); con.execute("UPDATE maybe_same SET answer=NULL"); settle_all()
assert get(b, "merged_into") == a and get(a, "n_reports") == 2 and get(a, "n_independent") == 2

# ---- a join can be undone, and is then not made again
review.undo_join(con, b, "Priya", "two accidents")
assert get(b, "merged_into") is None and get(b, "review_status") == "pending" and get(a, "n_reports") == get(b, "n_reports") == 1
assert get(a, "last_seen") == ago(20) and get(b, "first_seen") == ago(18) and not same.waiting(con, a) and settle_all() == 0 and review.join_duplicates(con) == 0
assert [r[0] for r in con.execute("SELECT action FROM review_actions ORDER BY id")] == ["merge", "undo_merge"]
try: review.undo_join(con, b, "Priya"); raise SystemExit("undone twice")
except review.ReviewError: pass

# ---- publishers are counted, not posts
fresh()
i = put("Water on Velachery main road, two feet deep - The Hindu.", 5, "Velachery", "waterlogging", url="https://news.google.com/a", who="g1")
put("Velachery residents wade through flooded main road", 4.8, "Velachery", "waterlogging", url="https://www.thehindu.com/b", who="g2")
put("Flooding in Velachery: residents say the drain is blocked (The Hindu)", 4.6, "Velachery", "waterlogging", url="https://www.youtube.com/watch?v=abcdefg", who="g3")
assert (get(i, "n_reports"), get(i, "n_sources"), get(i, "n_independent")) == (3, 1, 1)                                         # its Google News entry, its feed and its channel: one
put("Velachery main road under water after night rain - Dailyhunt.", 4.4, "Velachery", "waterlogging", url="https://news.google.com/c", who="g4")
assert get(i, "n_sources") == 1                                                                                                 # an aggregator adds nobody
put("Velachery main road flooded again, buses take another way - Dinamalar.", 4.2, "Velachery", "waterlogging", url="https://news.google.com/d", who="g5")
assert (get(i, "n_sources"), get(i, "n_independent")) == (2, 2)
put("Velachery main road flooded again, buses take another way - Dinamani.", 4.1, "Velachery", "waterlogging", url="https://news.google.com/e", who="g6")
assert (get(i, "n_sources"), get(i, "n_independent")) == (3, 2)                                                                  # one agency story in two papers: a copy
# a join works out again who is original
j = put("Velachery main road flooded again, buses take another way - Maalai Malar.", 200, "Velachery", "waterlogging", url="https://news.google.com/f", who="g7", _any_age=True)
assert j != i; d = review.join(con, j, i, "Priya", "same"); assert get(i, "n_independent") == 3 and get(i, "first_seen") == ago(200) and d["reports_moved"] == 1
print("same event: facts, limits, links, one question to the AI, undo and publishers OK")
