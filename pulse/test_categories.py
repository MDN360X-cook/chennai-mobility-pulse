"""Categories and keywords in the database: what staff change, undo, and what the reading does with it. No network, no real AI."""
import os, tempfile
import pipeline as p, taxonomy as tx, categories as cat, collectors as c
p.DB = c.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); p.db().close()
C = "Priya"
def no(fn, *a, **k):
    try: fn(con, C, *a, **k)
    except cat.CategoryError as e: return str(e)
    raise AssertionError("should have been refused")
def undo_last(): return cat.undo(con, C, id=con.execute("SELECT max(id) FROM tax_history").fetchone()[0])

# nothing lost on the way into the database, and a second start changes nothing
assert [m["id"] for m in tx.mains()] == ["general", "mtc_bus", "metro", "suburban", "uncategorised"] and [m["label"] for m in tx.mains()][:4] == ["Road", "Bus", "Metro", "Suburban train"]
assert set(tx.SUBS) == set(tx.DEFAULT_SUBS) and all(tx.SUBS[i][k] == v for i, s in tx.DEFAULT_SUBS.items() for k, v in s.items())
n = con.execute("SELECT count(*) FROM tax_keywords").fetchone()[0]
cat.init(con); assert n == con.execute("SELECT count(*) FROM tax_keywords").fetchone()[0] > 200 and not con.execute("SELECT 1 FROM tax_history").fetchone()

# every default keyword is one the rules really act on
say = {"mtc_bus": "MTC bus ", "metro": "metro train ", "suburban": "suburban train "}
for s, by in tx.KEYWORDS.items():
    for w in "|".join(by.values()).split("|"):
        assert tx.classify(say.get(tx.main_of(s), "") + w)[0] == s, (s, w, tx.classify(say.get(tx.main_of(s), "") + w))

# names, order, hiding
cat.rename(con, C, kind="main", id="general", label="Roads"); assert tx.label("waterlogging") == "Roads › Waterlogging"
undo_last(); assert tx.label("waterlogging") == "Road › Waterlogging"
cat.move(con, C, kind="sub", id="pothole", by=-1); assert [s["id"] for s in tx.subs_of("general")][1:3] == ["pothole", "accident"]
cat.move(con, C, kind="main", id="metro", by=-1); assert [m["id"] for m in tx.mains()][1:3] == ["metro", "mtc_bus"]
assert not cat.move(con, C, kind="main", id="general", by=-1)["changed"]
cat.hide(con, C, kind="sub", id="footpath"); assert tx.is_hidden("footpath") and "footpath" not in tx.guide() and "pothole" in tx.guide()
assert no(cat.hide, kind="main", id="uncategorised") and no(cat.delete, kind="sub", id="footpath") and no(cat.rename, kind="sub", id="gone", label="xx")
cat.restore_defaults(con, C); assert not tx.is_hidden("footpath") and [s["id"] for s in tx.subs_of("general")] == [i for i, s in tx.DEFAULT_SUBS.items() if s["main"] == "general"]

# a category added by staff: an ID that never comes back, deleted only while unused
a = cat.add_main(con, C, label="Ferry")["id"]; s = cat.add_sub(con, C, main=a, label="Ferry late")["id"]
assert a == s == "custom_1" and tx.label(s) == "Ferry › Ferry late" and s in tx.guide() and tx.SUBS[s]["authority"] == tx.NO_AGENCY
assert no(cat.add_sub, main=a, label="ferry late")
first = [r[0] for r in con.execute("SELECT id FROM tax_history ORDER BY id DESC LIMIT 2")][1]
assert "later" in no(cat.undo, id=first)
cat.delete(con, C, kind="main", id=a); assert s not in tx.SUBS and a not in tx.MAIN_LABEL
s2 = cat.add_sub(con, C, main="mtc_bus", label="Dirty bus")["id"]; assert s2 == "custom_2" and tx.SUBS[s2]["authority"] == "MTC"

# keywords
assert tx.classify("Pothole near Alandur")[0] == "pothole"
k = con.execute("SELECT id FROM tax_keywords WHERE sub='pothole' AND word='pothole'").fetchone()[0]
cat.switch_keyword(con, C, id=k, enabled=False); assert tx.classify("Pothole near Alandur")[0] is None and tx.classify("Damaged road near Alandur")[0] == "pothole"
assert no(cat.delete_keyword, id=k) and no(cat.edit_keyword, id=k, word="hole")
undo_last(); assert tx.classify("Pothole near Alandur")[0] == "pothole"
w = cat.add_keyword(con, C, sub=s2, word=" Dirty  Seats ", lang="english")["id"]
assert tx.classify("MTC bus late with dirty seats") == (s2, False) and tx.wanted("dirty seats again") and not tx.wanted("dirty seating")
assert "already" in no(cat.add_keyword, sub=s2, word="dirty seats") and "belongs to" in no(cat.add_keyword, sub="pothole", word="dirty seats") and no(cat.add_keyword, sub=s2, word="1")
t = cat.add_keyword(con, C, sub=s2, word="அழுக்கான இருக்கை", lang="english")["id"]
assert con.execute("SELECT lang FROM tax_keywords WHERE id=?", (t,)).fetchone()[0] == "tamil" and tx.classify("பஸ்ஸில் அழுக்கான இருக்கைகள்")[0] == s2
assert cat.searches() == ([('Chennai ("dirty seats")', "en"), ('சென்னை ("அழுக்கான இருக்கை")', "ta")], [])
for i in range(30): cat.add_keyword(con, C, sub=s2, word=f"seat type {chr(97 + i % 26)}{i}")
q, left = cat.searches(); assert len(q) == cat.MAX_SEARCHES and left, "the number of searches is limited, and what is left out is shown"
x = cat.add_keyword(con, C, sub="congestion", word="data traffic", type="exclude")["id"]
assert tx.classify("Heavy data traffic")[0] is None and tx.classify("Heavy traffic")[0] == "congestion"

# reading: the AI's list comes from here; disagreement, hidden and unknown go to a person or to Uncategorised, not away
T = lambda sub, text: p.set_type({"sub_category": sub, "is_mobility": True}, text)
assert T("congestion", "Heavy traffic at Guindy")["category_note"] is None
e = T("congestion", "Pothole at Guindy"); assert e["sub_category"] == "congestion" and "the keywords as Road › Pothole" in e["category_note"]
e = T("no_such_id", "Something odd on the way"); assert (e["sub_category"], e["main_category"], e["tags"]) == (tx.NOWHERE, tx.NOWHERE, None)
e = T(tx.NOWHERE, "Auto driver refused the meter at Adyar"); assert e["tags"] == "auto-cab"
assert p.rule_extract("Share auto drivers overcharge at Adyar")["sub_category"] == tx.NOWHERE and tx.wanted("Share auto drivers overcharge at Adyar") and not tx.wanted("New auto showroom")
cat.hide(con, C, kind="sub", id="congestion"); e = T("congestion", "Heavy traffic"); assert e["sub_category"] == tx.NOWHERE and "hidden" in e["category_note"]
undo_last()
asked = []
def ai(con_, prompt):
    if "Posts:" not in prompt: return None
    asked.append(prompt)
    return {"results": [{"i": 0, "is_mobility": True, "relevance": .9, "sub_category": tx.NOWHERE, "location_mentions": ["Adyar"], "status": "ongoing", "summary": "x"}]}
p.llm_json = ai; p.SOURCES.clear()
def post(i, text): con.execute("INSERT INTO raw_posts(source, source_id, author_hash, text, url, posted_at, fetched_at) VALUES('mastodon',?,?,?,'',?,?)", (i, i, text, p.now_iso(), p.now_iso()))
post("1", "Auto driver refused the meter at Adyar"); p.process_batch(con); con.commit()
r = con.execute("SELECT * FROM incidents").fetchone()
assert (r["main_category"], r["tags"], r["place"], r["scope"], r["authority"]) == (tx.NOWHERE, "auto-cab", "Adyar", "point", tx.NO_AGENCY) and f"{s2} = MTC Bus: Dirty bus" in asked[0]

# trying a keyword changes nothing; applying it is counted first, asks a person about incidents and never touches a decided one
post("2", "Dirty seats, nothing else"); con.execute("UPDATE raw_posts SET processed=1, reject_reason='Not a mobility report' WHERE source_id='2'"); con.commit()
r = cat.test(con, word="meter"); assert (r["matches"], r["posts"], r["warning"]) == (1, 2, None) and r["examples"][0]["now"] == "Uncategorised"
assert cat.test(con, word="bus")["warning"]
r = cat.apply(con, id=w); assert (r["read_again"], r["ai_requests"], r["done"]) == (1, 1, False) and not con.execute("SELECT 1 FROM raw_posts WHERE processed=0").fetchone()
cat.apply(con, id=w, confirm=True); assert con.execute("SELECT source_id FROM raw_posts WHERE processed=0").fetchone()[0] == "2"
m = cat.add_keyword(con, C, sub="bus_staff_fare", word="refused the meter")["id"]
import review
assert cat.apply(con, id=m)["check"] == 1
review.act(con, 1, "confirm", C); assert cat.apply(con, id=m)["check"] == 0, "a reviewer's decision stands"
review.act(con, 1, "correct", C, category=s2)
assert "hidden" in no(cat.delete, kind="sub", id=s2), "in use: it can only be hidden"
assert cat.restore_defaults(con, C) and s2 in tx.SUBS

# the page and the routes
import app
from fastapi import HTTPException
def web(fn, *a, **k):
    try: return fn(*a, app.CategoryChange(**k))
    except HTTPException as e: return e.status_code
b = app.api_categories(); assert len(b["mains"]) == 5 and b["searches"]["keyword"] == cat.MAX_SEARCHES and b["history"][0]["actor"] == C
assert web(app.api_category_change, "rename", kind="main", id="metro", label="M") == 400 and web(app.api_category_change, "nothing") == 404
assert web(app.api_category_test, word="meter")["matches"] == 1
assert web(app.api_category_change, "rename", kind="main", id="metro", label="Metro rail")["changed"] and "Metro rail" in [m["label"] for m in app.api_taxonomy()["mains"]]
os.environ["REVIEW_KEY"] = "k"
assert web(app.api_category_change, "rename", kind="main", id="metro", label="Metro") == web(app.api_category_test, word="meter") == web(app.api_category_apply, id=1) == 403
os.environ.pop("REVIEW_KEY")
print("categories: database, undo, keywords, hidden, uncategorised, searches, test and apply OK")
