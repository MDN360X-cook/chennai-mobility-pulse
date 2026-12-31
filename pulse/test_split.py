"""B10b: one wrong report is taken out of an incident. The real case #372: sewage at a bus stand and a road blockade, joined for their town. Made-up copy, no network, no AI."""
import json, os, sys, tempfile
os.environ["NO_COLLECTORS"] = "1"
from datetime import datetime, timedelta, timezone
import pipeline as p, days, details, review, same, split, taxonomy as tx, trust, app as a
p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); days.init(con)
def no_ai(*x, **k): raise AssertionError("no AI call here")
p.llm_json = no_ai
today = p.report_today(); D2, D1 = today - timedelta(days=2), today - timedelta(days=1)
at = lambda d, h: datetime(d.year, d.month, d.day, h, tzinfo=p.IST).astimezone(timezone.utc).isoformat()
SEWAGE, BLOCK = "பஸ் நிலையத்தில் கழிவு நீர் தேக்கம் திருவள்ளூரில் பயணியர் கடும் அவதி - Dinamalar.", "திருவள்ளூர் டு திருத்தணி சாலை மறியல் - AIMA Media."
g = p.GAZ.match("Tiruvallur"); n = 0
def post(text, when, source="news"):
    global n; n += 1
    con.execute("INSERT INTO raw_posts(source, source_id, text, author_hash, posted_at, url, fetched_at, processed) VALUES(?,?,?,?,?,?,?,1)", (source, f"s{n}", text, f"a{n}", when, f"https://news.google.com/rss/articles/{n}", when))
    return f"s{n}"
def hold(i, sid, **an):
    r = con.execute("SELECT * FROM raw_posts WHERE source_id=?", (sid,)).fetchone()
    con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, url, author_hash, posted_at, relation, analysis) VALUES(?,?,?,?,?,?,?,'original',?)", (i, r["source"], sid, r["text"], r["url"], r["author_hash"], r["posted_at"], json.dumps(an)))
def make(sub, place, first, last, **more):
    s, w = tx.SUBS[sub], p.GAZ.match(place)
    c = {"category": s["old"], "main_category": s["main"], "sub_category": sub, "place": place, "lat": w["lat"], "lon": w["lon"], "radius_m": w["radius_m"], "first_seen": first, "last_seen": last, "scope": "point", "kind": "incident", "flags": "{}", "status": "ongoing", "authority": s["authority"], **more}
    return con.execute(f"INSERT INTO incidents({','.join(c)}) VALUES({','.join('?' * len(c))})", list(c.values())).lastrowid
AVADI = {"source": "youtube", "name": "Thanthi TV (YouTube)", "text": "TNRains | Avadi | Thiruvallur. மழைக்கே தாங்காத ஆவடி", "url": "https://www.youtube.com/watch?v=dCk70dhoJq0", "time": at(D1, 9), "quote": ""}
def case():
    """#372 as it was stored."""
    x, y = post(SEWAGE, at(D2, 18)), post(BLOCK, at(D1, 13))
    i = make("waterlogging", "Tiruvallur", at(D2, 18), at(D1, 13), flags='{"road_blocked": true, "vehicles_stuck": true}', cause="road diversion", summary="Waterlogging at Tiruvallur bus station", verification="corroborated", verify_confidence=.5, verified_at=at(D1, 14), evidence=json.dumps([AVADI]))
    hold(i, x, summary="Waterlogging at Tiruvallur bus station", status="ongoing", claims={"issue": "sewage", "location": "திருவள்ளூரில்"})
    hold(i, y, summary="Road diversion on Thiruvallur-Thiruthani route", cause="road diversion", status="ongoing", claims={"issue": "road diversion", "cause": "road work", "location": "திருவள்ளூர்"})
    con.execute("INSERT INTO incident_details(incident_id, sig, data, en, ta) VALUES(?,'x','{\"exactness\": \"Area only\", \"road\": null, \"junction\": null, \"landmark\": null, \"lat\": null, \"lon\": null}','A road diversion and sewage.','x')", (i,))
    for c, sup in (("issue", [{"source": "news", "name": "Dinamalar", "text": SEWAGE, "url": "https://news.google.com/rss/articles/1"}]), ("location", [AVADI])):
        con.execute("INSERT INTO claim_checks VALUES(?,?,?,?,?,?,?,?,?)", (i, c, c, "supported", .9, json.dumps(sup), "[]", "", at(D1, 14)))
    p.recount(con, i); p.refresh_status(con, i); p.rescore(con, i); days.update_incident(con, i); con.commit(); return i, x, y
row = lambda i: dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
card = lambda i: a.incident_rows(con, ids=[i])[0]
lists = lambda i: {r["date"]: (r["state"], r["sub_category"]) for r in con.execute("SELECT * FROM incident_days WHERE incident_id=? ORDER BY date", (i,))}
held = lambda i: {r[0] for r in con.execute("SELECT source_id FROM incident_reports WHERE incident_id=?", (i,))}
def refused(f, *x, **k):
    try: f(*x, **k)
    except (split.SplitError, review.ReviewError, a.HTTPException) as e: return str(getattr(e, "detail", e))
    raise AssertionError("should have been refused")
out = lambda i, sid, mode="separate", **k: a.api_take_out(i, a.TakeOut(actor="Asha", source="news", source_id=sid, mode=mode, **k))

# 6. reading: a blockade is no diversion, sewage is no rain
for t in (BLOCK, "Residents stage road roko on GST Road demanding subway", "Villagers block highway near Koolur bypass demanding a subway", "Road blockade at Tiruvallur"):
    assert tx.PROTEST.search(t) and tx.classify(t)[0] == tx.BLOCKADE and p.rule_extract(t)["evidence"]["road_blocked"], t
for t in ("Traffic blocked on GST Road after lorry stalled", "ரயில் மறியல் செய்த பயணிகள்", "Road work at Adyar, diversion in place", "People stuck as water blocks the road in Velachery"): assert not tx.PROTEST.search(t), t
for w in ("சாலை மறியல்", "போராட்டம்", "கழிவு நீர்", "never name the people"): assert w in p.EXTRACT_PROMPT and w in p.NEW_PROMPT, w
assert "சாலை மறியல்" in details.PROMPT and trust.SEWAGE.search(SEWAGE) and tx.classify(SEWAGE)[0] == "waterlogging"

# 7. the rules find it, and do not join the two again
i, x, y = case(); final = [d.isoformat() for d in (D2, D1)]
found = split.suspects(con); assert [(f[0]["id"], f[1]["source_id"]) for f in found] == [(i, y)] and "blockade" in found[0][2], [(f[1]["text"], f[2]) for f in found]
con.executemany("INSERT OR REPLACE INTO day_records(date, state, closed_at) VALUES(?, 'final', ?)", [(d, at(today, 0)) for d in final]); con.commit()

# 5. "Doesn't support this": the item goes, the level is counted again without the AI, and it is not used again
assert row(i)["verification"] == "corroborated"; a.api_not_support(i, a.NotSupport(actor="Asha", url=AVADI["url"], reason="Avadi is another town"))
loc = con.execute("SELECT * FROM claim_checks WHERE incident_id=? AND claim='location'", (i,)).fetchone(); assert loc["status"] == "unverified" and "Asha" in loc["note"] and "Avadi" not in loc["supporting"] + row(i)["evidence"] and row(i)["verification"] == "unverified"
assert split.key_of({**AVADI, "url": AVADI["url"] + "&t=3"}) in split.refused(con, i) and "not used" in refused(a.api_not_support, i, a.NotSupport(actor="Asha", url=AVADI["url"]))
con.execute("DELETE FROM not_support"); class_ = type("S", (), {"name": "t", "search": lambda self, c, inc: [dict(AVADI), {**AVADI, "text": "Sewage at Tiruvallur bus stand (Sun News)", "url": "https://www.youtube.com/watch?v=abcdefghijk"}]})
old_sources, p.SOURCES = p.SOURCES, [class_()]; seen = {}; real = p.check_claims; p.check_claims = lambda con, inc, claims, reports, ev: seen.update(ev=[e["url"] for e in ev]) or {}
p.verify(con, row(i)); assert seen["ev"] == ["https://www.youtube.com/watch?v=abcdefghijk"], seen                # Avadi after rain says nothing about sewage at the bus stand
con.execute("INSERT INTO not_support(incident_id, key) VALUES(?,?)", (i, "yt:abcdefghijk")); p.verify(con, row(i)); assert seen["ev"] == []
p.check_claims, p.SOURCES = real, old_sources; con.commit()

# 1 and 2. taken out: two incidents, and nothing of the blockade stays in the first
assert "name" in refused(a.api_take_out, i, a.TakeOut(actor=" ", source="news", source_id=y)) and "not in this" in refused(out, i, "nope") and refused(out, i, y, "burn") and refused(out, i, y, "move") and refused(out, i, y, "move", to=i)
sev = row(i)["severity"]; new = out(i, y, reason="another event")["went_to"]
A, B = card(i), card(new)
assert held(i) == {x} and held(new) == {y} and (A["n_reports"], B["n_reports"]) == (1, 1) and [q["name"] for q in A["publishers"]] == ["Dinamalar"] and [q["name"] for q in B["publishers"]] == ["AIMA Media"], (A["publishers"], B["publishers"])
assert A["cause"] is None and not A["flags"]["road_blocked"] and not A["flags"]["vehicles_stuck"] and A["last_seen"] == at(D2, 18) and A["facts"]["en"] is None and A["claims"] == [] and "diversion" not in json.dumps({k: v for k, v in A.items() if k != "taken_out"}), A
assert (B["sub_category"], B["place"], B["summary"], B["cause"]) == (tx.BLOCKADE, "Tiruvallur", "Road blocked by a protest", None) and B["flags"]["road_blocked"] and B["first_seen"] == at(D1, 13) and "diversion" not in json.dumps(B), B
assert A["severity"] < sev, (A["severity"], sev)
assert (A["verification"], B["verification"]) == ("pending", "pending") and {j for j, _ in details.wanted(con)} >= {i, new}                                        # both are checked and described again
# 8. the second day shows the blockade as New and not the sewage, although the day was closed; the log says why
assert lists(i) == {final[0]: ("new", "waterlogging")} and lists(new) == {final[1]: ("new", tx.BLOCKADE)}, (lists(i), lists(new))
assert "taken out" in con.execute("SELECT note FROM day_log WHERE incident_id=? AND date=? ORDER BY rowid DESC", (i, final[1])).fetchone()[0]
log = con.execute("SELECT count(*) FROM day_log").fetchone()[0]; days.update_incident(con, i); con.commit(); assert log == con.execute("SELECT count(*) FROM day_log").fetchone()[0]       # once, not at every update
h = review.history(con, i)[0]; assert (h["action"], h["actor"], h["reason"]) == ("split", "Asha", "another event") and A["taken_out"][0]["went_to"] == new and B["taken_out"][0]["was_in"] == i
assert "Reject" in refused(out, i, x) and "Reject" in refused(out, new, y)                                                                  # the last report stays

# 4. never the same pair again: re-read, repair, the AI's question, whatever the category says
def reread(text, sid, when, sub):
    s = tx.SUBS[sub]; con.execute("DELETE FROM incident_reports WHERE source_id=?", (sid,))
    r = dict(con.execute("SELECT * FROM raw_posts WHERE source_id=?", (sid,)).fetchone())
    return p.fuse(con, r, {"category": s["old"], "sub_category": sub, "status": "ongoing", "summary": "x", "evidence": {}, "_any_age": True}, g["name"], g["lat"], g["lon"], g["radius_m"])[0]
con.execute("UPDATE incidents SET review_status='rejected' WHERE id=?", (new,))
again = reread(BLOCK, y, at(D1, 13), "waterlogging"); assert again not in (i, None), "read again with the same wrong category, it still does not go back"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "benchmark")); import real_eval                                   # the pair is a benchmark example too
pairs, joined = real_eval.staff_pairs(con); assert pairs >= 1 and joined == [], (pairs, joined)
con.execute("SELECT 1"); assert split.apart(con, [("news", y)], i) and split.apart(con, split.keys_of(con, i), again)
me = same.of_incident(con, row(again)); assert i not in [c["id"] for c in same.candidates(con, me, any_age=True)] and review.join_duplicates(con) == 0
import repair_duplicates; assert not [r for r in repair_duplicates.plan(con) if {r[1]["id"], r[2]["id"]} == {i, again}]
con.execute("DELETE FROM incident_reports WHERE source_id=?", (y,)); con.execute("UPDATE incidents SET review_status='rejected' WHERE id=?", (again,)); con.commit()

# 3. undo gives everything back and allows the join again
i, x, y = case(); b4 = {k: row(i)[k] for k in split.COLUMNS}; t = out(i, y); con.commit()
assert a.api_undo_take_out(t["taken"], a.UndoSplit(actor="Asha"))["changed"] == [i, t["went_to"]]
now = {k: row(i)[k] for k in split.COLUMNS}; assert now == b4, {k: (b4[k], now[k]) for k in now if now[k] != b4[k]}
assert held(i) == {x, y} and row(t["went_to"])["review_status"] == "merged" and lists(t["went_to"]) == {} and set(lists(i)) == set(final) and not split.apart(con, [("news", y)], i) and card(i)["taken_out"][0]["undone_at"]
assert "nothing to undo" in refused(a.api_undo_take_out, t["taken"], a.UndoSplit(actor="Asha")) and review.history(con, i)[0]["action"] == "undo_split"

# 1. moved to another incident, from the list of nearby ones; and set aside
other = make("road_closed", "Tiruvallur", at(D1, 12), at(D1, 12), summary="Road blocked"); z = post("Residents block road at Tiruvallur, demand subway - The Hindu", at(D1, 12)); hold(other, z, status="ongoing"); p.recount(con, other); p.rescore(con, other); days.update_incident(con, other); con.commit()
assert other in [q["id"] for q in a.api_nearby(i)["nearby"]]
con.execute("UPDATE incident_days SET severity=41, severity_band='Medium' WHERE incident_id=? AND date=?", (other, final[1])); con.commit()
level = lambda j, d: tuple(con.execute("SELECT severity, severity_band FROM incident_days WHERE incident_id=? AND date=?", (j, d)).fetchone())
t = out(i, y, "move", to=other); assert level(other, final[1]) == (41, "Medium")                # a closed date keeps its level when a report moves in
import severity; assert level(i, final[0])[0] == severity.work_out(con, dict(row(i)), p._until(final[0]).isoformat())["score"]      # and the other one counts only what was known by then
assert held(other) == {y, z} and held(i) == {x} and row(other)["n_reports"] == 2 and row(other)["last_seen"] == at(D1, 13)
a.api_undo_take_out(t["taken"], a.UndoSplit(actor="Asha")); assert held(other) == {z} and held(i) == {x, y} and row(other)["last_seen"] == at(D1, 12)
t = out(i, y, "not_mobility", reason="an advert"); k = con.execute("SELECT * FROM kept_posts WHERE source_id=?", (y,)).fetchone()
assert t["went_to"] is None and k["state"] == "Set aside" and "Asha" in k["why"] and held(i) == {x} and split.set_aside(con, "news", y)
assert p.fuse(con, dict(con.execute("SELECT * FROM raw_posts WHERE source_id=?", (y,)).fetchone()), {"category": "road_blocked", "sub_category": "road_closed", "evidence": {}}, g["name"], g["lat"], g["lon"], g["radius_m"]) == (None, False)
a.api_undo_take_out(t["taken"], a.UndoSplit(actor="Asha")); assert held(i) == {x, y} and not con.execute("SELECT 1 FROM kept_posts WHERE source_id=?", (y,)).fetchone()

# the report the incident was opened with can be the wrong one; and an official's own values stay
t = out(i, x); A = card(i); assert A["sub_category"] == tx.BLOCKADE and A["first_seen"] == at(D1, 13) and card(t["went_to"])["sub_category"] == "waterlogging", A["sub_category"]
a.api_undo_take_out(t["taken"], a.UndoSplit(actor="Asha")); import action
action.change(con, i, "place", "Avadi", "Ravi", "seen there"); t = out(i, y); assert row(i)["place"] == "Avadi"; a.api_undo_take_out(t["taken"], a.UndoSplit(actor="Asha")); assert row(i)["place"] == "Avadi"
assert not [c for c in con.execute("SELECT report FROM taken_out") if SEWAGE in c[0] or BLOCK in c[0]]                                      # the text is not kept a second time
split.init(con); split.init(con); print("split ok")
