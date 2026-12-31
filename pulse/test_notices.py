"""B12: an official notice (planned) or a reported problem (not planned), who ordered it, dates, alternatives, links to effects, and an official's change.
Made-up database, no network, no AI."""
import os, tempfile, unicodedata
os.environ["NO_COLLECTORS"] = "1"
from datetime import datetime, timedelta, timezone
import pipeline as p, action, days, notices as n, taxonomy as tx, app as a
p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); days.init(con)
def no_ai(*x, **k): raise AssertionError("no AI call here")
p.llm_json = no_ai
D = p.report_today() - timedelta(days=1); at = datetime(D.year, D.month, D.day, 10, tzinfo=p.IST).astimezone(timezone.utc).isoformat()
k = 0
def make(sub, *texts, place="Adyar", source="news", **more):
    global k
    s, w = tx.SUBS[sub], p.GAZ.match(place)
    c = {"category": s["old"], "main_category": s["main"], "sub_category": sub, "place": place, "lat": w["lat"], "lon": w["lon"], "radius_m": w["radius_m"], "first_seen": at, "last_seen": at, "scope": "point",
         "kind": "incident", "status": "ongoing", "review_status": "pending", "verification": "unverified", "flags": "{}", "evidence": "[]", "n_reports": len(texts), "severity": 40, "severity_band": "Medium", "updated_at": at, **more}
    i = con.execute(f"INSERT INTO incidents({','.join(c)}) VALUES({','.join('?' * len(c))})", list(c.values())).lastrowid
    for t in texts:
        k += 1
        con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, url, author_hash, posted_at, relation, analysis) VALUES(?,?,?,?,?,?,?,'original','{}')", (i, source, f"s{k}", t, f"https://news.example/{k}", f"a{k}", at))
    days.update_incident(con, i); con.commit()
    return i
nature = lambda i: n.by_id(con, i)["nature"]

# the same subcategory, planned or not
works = make("road_closed", "Adyar flyover closed for Chennai Metro Rail construction work - Paper", cause="construction work")
flood = make("road_closed", "Subway closed after flooding at Guindy - Paper", place="Guindy", cause="flooding")
assert (nature(works), nature(flood)) == ("notice", "problem"), (n.by_id(con, works), n.by_id(con, flood))
assert nature(make("road_closed", "Road closed near Porur - Paper", place="Porur")) == "problem"                                    # nobody says it was planned: never guessed
assert nature(make("suburban_cancelled", "Trains cancelled today after overhead cable snag - Paper", place="Avadi")) == "problem"
assert nature(make("suburban_cancelled", "Trains cancelled till Jan 3 - Paper", place="Arakkonam", end_date=(D + timedelta(days=5)).isoformat())) == "notice"
assert nature(make("road_closed", unicodedata.normalize("NFD", "புத்தாண்டு கொண்டாட்டங்களை முன்னிட்டு சாலை மூடல் - Paper"), place="Marina")) == "notice"            # Tamil vowel signs written in two parts
assert nature(make("road_blockade", "Residents block road, demand subway - Paper", place="Tiruvallur")) == "problem" and nature(make("congestion", "Traffic jam at Tambaram for road work - Paper", place="Tambaram")) == "problem"
assert nature(make("bus_route_change", "The route is changed again and again", source="youtube", place="Ambattur")) == "problem"                 # a complaint is no notice

# who ordered it, dates and alternatives: only what a source says
v = n.by_id(con, works); assert (v["ordered_by"], v["end"], v["alternatives"]) == (None, None, []), v                                   # "metro rail" is the reason, not who ordered it
sr = make("suburban_delay", f"[Official notice: Southern Railway, Chennai Division, {D.day} {D:%b %Y}] CHANGES IN PATTERN OF SUBURBAN TRAIN SERVICES ON 30TH & 31ST DECEMBER {D.year}.", source="official", place="Avadi", kind="service_issue")
v = n.by_id(con, sr); assert (v["nature"], v["ordered_by"]) == ("notice", "Southern Railway") and (v["start"] or "").endswith("12-30") and v["end"].endswith("12-31"), v         # not the date in the heading
gctp = make("road_work", "Traffic diversions for festival - Paper", place="Marina")
con.execute("INSERT INTO article_extracts VALUES(?,?,?,?,?)", (f"https://news.example/{k}", "x", "The Greater Chennai Traffic Police have announced changes. Vehicles from Adyar will be diverted through R.A. Puram and Luz. Crowds are expected.", "ok", at))
v = n.by_id(con, gctp); assert v["ordered_by"] == "Greater Chennai Traffic Police" and [x["text"] for x in v["alternatives"]] == ["Vehicles from Adyar will be diverted through R.A. Puram and Luz."] and v["alternatives"][0]["url"], v
assert n.who_ordered([{"text": "Police said two people were hurt", "url": "", "source": "news"}]) is None

# linked to its effect only when a report says so
quiet, said = make("congestion", "Heavy traffic at Adyar - Paper"), make("congestion", "Heavy traffic at Adyar as the flyover is closed - Paper")
rel = [{"id": quiet, "role": "effect"}, {"id": said, "role": "effect"}, {"id": flood, "role": "same"}]
assert [r["id"] for r in n.linked(con, works, rel)] == [said, flood] and n.linked(con, quiet, [{"id": works, "role": "cause"}]) == [] and len(n.linked(con, said, [{"id": works, "role": "cause"}])) == 1
assert n.linked(con, quiet, [{"id": flood, "role": "cause"}])                                                                       # between two problems nothing changes

# an official's word is the last; it can be taken back
def refused(*x):
    try: action.change(con, *x)
    except action.ActionError as e: return str(e)
assert "notice or" in refused(works, "nature", "maybe", "Asha", "x") and "Say why" in refused(works, "nature", "problem", "Asha", "")
action.change(con, works, "nature", "problem", "Asha", "It was an emergency repair"); v = n.by_id(con, works); assert v["nature"] == "problem" and "Asha" in v["why"]
action.change(con, works, "nature", "", "Asha", "my mistake"); assert nature(works) == "notice"

# the pages: every incident stays in its day's list, with its label
rows = {r["id"]: r for r in a.incident_rows(con, on=D.isoformat())}; assert {works, flood, sr, gctp} <= set(rows) and rows[works]["notice"]["label"] == "Official notice" and rows[flood]["notice"]["label"] == "Reported problem"
assert set(a.api_in_force(p.report_today().isoformat())["items"][0]["notice"]) >= {"ordered_by", "alternatives"}
print("notices ok")
