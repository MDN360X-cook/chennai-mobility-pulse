"""The one list of categories, the classification rules, merging, "Related" links and reclassifying. No network, no real AI."""
import collections, os, sys, tempfile
import pipeline as p, taxonomy as tx
assert len(tx.SUBS) == 35 and [m["id"] for m in tx.mains()] == ["general", "mtc_bus", "metro", "suburban", "uncategorised"]
assert collections.Counter(s["main"] for s in tx.SUBS.values()) == {"mtc_bus": 8, "metro": 7, "suburban": 8, "general": 11, "uncategorised": 1}
import assess
for s in tx.SUBS.values():
    assert s["label"] and s["label_ta"] and p.TAMIL_RE.search(s["label_ta"]) and s["group"] in assess.WEIGHTS and s["icon"] in tx.ICONS and s["old"] in tx.OLD and s["severity"] > 0, s
assert set(tx.FROM_OLD) == set(tx.OLD) - {"overcrowding"} and tx.label("waterlogging") == "Road › Waterlogging"

CASES = [
    # a road closed for metro construction is General; Metro means the passenger service
    ("Adyar Flyover Fully Closed Today for Chennai Metro Rail Construction Work", "road_closed"),
    ("Traffic diversion on Mount Road due to metro work", "road_work"),
    ("Metro water dug up the road, road is blocked near Vadapalani", "road_closed"),
    ("Chennai Metro services stopped due to a technical glitch", "metro_stopped"),
    ("Escalator at Guindy metro station not working for a week", "metro_station"),
    ("Metro QR ticket machine not scanning", "metro_ticket"),
    # bus accidents
    ("MTC bus accident near Guindy, two injured", "bus_accident"),
    ("21G bus hits a lamp post, crash near Saidapet", "bus_accident"),
    ("Private bus accident at Poonamallee", "accident"),
    ("Three killed, 34 injured as two T.N. govt. buses collide head-on near Sriperumbudur", "accident"),
    ("SETC bus crash on GST Road", "accident"),
    # derailments
    ("தாம்பரதில் குருவாயூர் எக்ஸ்பிரஸ் ரயிலின் 4 பெட்டிகள் தடம் புரண்டு விபத்து. - Dinamalar.", "suburban_derailment"),
    ("Suburban train derails near Beach station", "suburban_derailment"),
    # signals
    ("Signal not working at Tidel Park junction", "signal_not_working"),
    ("Traffic signal near Guindy railway station not working", "signal_not_working"),
    ("Suburban trains delayed after signal failure at Tambaram", "suburban_signal_fault"),
    # crowds
    ("Romba crowd in the 5E bus", "bus_overcrowding"),
    ("Metro train is packed at Alandur", "metro_overcrowding"),
    ("Overcrowded suburban train from Tambaram", "suburban_overcrowding"),
    # the rest of the list
    ("21G bus varala, 40 mins ah wait panren Saidapet la", "bus_delay"),
    ("Chennai Student turns to postcard to address bus shortage", "bus_low_frequency"),
    ("செங்கல்பட்டில் பழுதாகி நின்ற சென்னை மாநகர பேருந்து: முடங்கியது முக்கிய பிரதான சாலை", "bus_breakdown"),
    ("6 புறநகா் மின்சார ரயில்கள் இன்று முழுமையாக ரத்து.", "suburban_cancelled"),
    ("EMU services: line block between Beach and Egmore", "suburban_line_block"),
    ("Chennai Egmore train delayed 2 hours", "suburban_delay"),
    ("Tree fell on the road in Besant Nagar", "obstruction"),
    ("Vehicles parked on the footpath in T Nagar, illegal parking", "illegal_parking"),
    ("Footpath encroachment in MKB Nagar leaves no space for pedestrians", "footpath"),
    ("Pothole near Alandur", "pothole"), ("Heavy traffic jam in Velachery", "congestion"),
    ("Flooding on Velachery main road, buses not coming", "waterlogging"),
    ('[Comment on video "Adyar Bridge Closed | Traffic Diversions"] Ithuku apuram traffic romba athigama irukum', "congestion"),
]
bad = [(t[:60], tx.classify(t), want) for t, want in CASES if tx.classify(t) != (want, False)]
assert not bad, bad
assert tx.classify("Romba crowd at Tambaram, nikka idam illa") == (None, True), "no vehicle named: a person decides"
assert tx.classify("Nice sunset at the beach") == (None, False)

# the same rules correct the AI's choice
S = tx.settle
assert S("road_work", "திருவள்ளூர் டு திருத்தணி சாலை மறியல்") == ("road_blockade", None) and S("road_closed", "Adyar flyover closed") == ("road_closed", None)
assert S("metro_stopped", "Adyar flyover closed for metro work") == ("road_closed", None)
assert S("metro_stopped", "Metro services stopped, metro work at Adyar") == ("metro_stopped", None)
assert S("bus_accident", "Omni bus accident at Koyambedu") == ("accident", None) and S("accident", "MTC bus accident") == ("bus_accident", None)
assert S("accident", "4 coaches derailed at Tambaram") == ("suburban_derailment", None)
assert S("suburban_signal_fault", "Signal dead near Guindy railway station") == ("signal_not_working", None)
assert S("bus_overcrowding", "Romba crowd at Tambaram") == (None, tx.UNDECIDED) and S("bus_overcrowding", "metro is overcrowded") == ("metro_overcrowding", None)
assert S("bus_delay", "TNSTC bus late at Kilambakkam")[1] and S("waterlogging", "x") == ("waterlogging", None)
assert tx.long_distance("Guruvayur Express derailed") and not tx.long_distance("Train derailed - The New Indian Express") and not tx.long_distance("Suburban special EMU cancelled")

# ---------------------------------------------------------------- through the pipeline
p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); p.db().close()          # twice: the schema step repeats safely
p.SOURCES.clear()
p.reading._news = lambda *a: []                          # no live search for older news of the same event
n = 0
def run(text, sub, place="Tambaram", **more):
    """One news item, the AI stubbed to answer `sub`. -> its incident row"""
    global n; n += 1
    p.llm_json = lambda c, prompt: {"results": [{"i": 0, "is_mobility": True, "relevance": .9, "sub_category": sub, "location_mentions": [place], "status": "ongoing", "summary": text[:60], **more}]} if "Posts:" in prompt else None
    con.execute("INSERT INTO raw_posts(source, source_id, author_hash, text, url, posted_at, fetched_at) VALUES('news',?,?,?,'',?,?)", (f"n{n}", f"a{n}", text, p.now_iso(), p.now_iso()))
    p.process_batch(con); con.commit()
    r = con.execute("SELECT i.* FROM incidents i JOIN incident_reports r ON r.incident_id=i.id WHERE r.source_id=?", (f"n{n}",)).fetchone()
    return dict(r) if r else None

d = run("Guruvayur Express: 4 coaches derailed at Tambaram", "accident")
assert (d["main_category"], d["sub_category"], d["category"], d["authority"], d["long_distance"]) == ("suburban", "suburban_derailment", "accident", "Southern Railway", 1), d
j = run("Heavy traffic jam at Tambaram", "congestion")
assert j["id"] != d["id"] and j["main_category"] == "general", "different main categories never merge"
a = run("Two cars crash at Tambaram", "accident")
assert a["id"] != j["id"] and (a["id"], j["id"]) in [tuple(r) for r in con.execute("SELECT cause_id, effect_id FROM related")], "a cause and its effect are linked, not merged (changed on purpose, B10)"
b = run("MTC bus varala at Tambaram, waiting 40 min", "bus_delay")
assert b["id"] not in (d["id"], j["id"]) and b["authority"] == "MTC"
links = [tuple(r) for r in con.execute("SELECT cause_id, effect_id FROM related")]
assert (j["id"], b["id"]) in links and (b["id"], j["id"]) not in links, links
f = run("MTC bus breakdown at Tambaram", "bus_breakdown")
assert f["id"] != b["id"], "another bus problem is another incident"
x = run("Tree fell on the road at Guindy", "made_up_id", "Guindy")
assert x["sub_category"] == "obstruction", "an ID that is not on the list falls back to the rules"
assert run("Something odd at Adyar bus", "made_up_id", "Adyar")["sub_category"] == "uncategorised", "what fits nowhere is kept, not thrown away"
c = run("Romba crowd at Velachery", "bus_overcrowding", "Velachery")
assert c["sub_category"] is None and c["main_category"] is None and c["category"] == "overcrowding" and c["category_note"] == tx.UNDECIDED
import review
assert c["id"] in review.queue_ids(con) and any(tx.UNDECIDED in w for w in review.why(c))
review.act(con, c["id"], "correct", "Priya", category="metro_overcrowding")
c = dict(con.execute("SELECT * FROM incidents WHERE id=?", (c["id"],)).fetchone())
assert (c["main_category"], c["sub_category"], c["authority"], c["category_note"]) == ("metro", "metro_overcrowding", "CMRL", None)

# reclassifying stored incidents: rules only, reviewers' decisions kept, safe to repeat
def old(cat, *texts, note=None):
    global n
    i = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen, authority) VALUES(?,'Tambaram',12.92,80.11,800,?,?,'GCTP')", (cat, p.now_iso(), p.now_iso())).lastrowid
    for t in texts:
        n += 1; con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, posted_at, relation) VALUES(?,'news',?,?,?,?,'original')", (i, f"o{n}", t, f"o{n}", p.now_iso()))
    return i
def no_ai(*_): raise AssertionError("reclassifying must not call the AI")
p.llm_json = no_ai
one, unclear, fixed = old("accident", "Express train derailed at Tambaram"), old("congestion", "Something is wrong here"), old("pedestrian", "MTC bus accident")
review._log(con, fixed, "Priya", "correct", "pending", "pending", "", {"category": ["accident", "pedestrian"]})
p.reclassify(con)
g = lambda i: dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
assert (g(one)["sub_category"], g(one)["authority"]) == ("suburban_derailment", "Southern Railway")
assert g(unclear)["sub_category"] == "congestion" and g(unclear)["category_note"] and unclear in review.queue_ids(con)
assert g(fixed)["sub_category"] == "footpath" and g(fixed)["category"] == "pedestrian" and not g(fixed)["category_note"]
before = [tuple(r) for r in con.execute("SELECT * FROM incidents")]
p.reclassify(con)
assert before == [tuple(r) for r in con.execute("SELECT * FROM incidents")], "a second run changes nothing"

# old TomTom records stay in the file but are neither listed nor counted
import app
tt = old("congestion"); con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, posted_at, relation) VALUES(?,'tomtom','tt','[jam]','tt',?,'original')", (tt, p.now_iso())); con.commit()
rows = app.incident_rows(con)
assert tt not in [r["id"] for r in rows] and one in [r["id"] for r in rows]
assert any(l["role"] == "cause" for r in rows if r["id"] == b["id"] for l in r["related"])
body = app.api_taxonomy()
assert sum(len(m["subs"]) for m in body["mains"]) == 35
print("taxonomy: 34 subcategories and Uncategorised, rules, merging, related links, reclassifying OK")
