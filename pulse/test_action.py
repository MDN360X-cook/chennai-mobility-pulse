"""B4: severity from damage and frequency, the official's last word, proof, who should act, quick or long-term, work steps. Made-up posts, no network, no AI."""
import base64, io, json, os, tempfile
os.environ["NO_COLLECTORS"] = "1"
from datetime import datetime, timedelta, timezone
from PIL import Image
import pipeline as p, action, assess, days, review, roads, severity, app as a, details
p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db()
NOW, n = datetime.now(timezone.utc), 0
def make(sub, place, *texts, every=0, **more):
    """One report per text, each `every` days apart, each from another person."""
    global n
    s = p.tx.SUBS[sub]; g = p.GAZ.match(place) or {"lat": None, "lon": None}
    at = [(NOW - timedelta(days=every * (len(texts) - 1 - k), minutes=5)).isoformat() for k in range(len(texts))]
    c = {"category": s["old"], "main_category": s["main"], "sub_category": sub, "place": place, "lat": g["lat"], "lon": g["lon"], "radius_m": 800, "first_seen": at[0], "last_seen": at[-1],
         "status": "ongoing", "verification": "unverified", "scope": "point", "kind": "incident", "flags": "{}", "summary": texts[0][:80], "authority": p.authority_of(sub, g["lat"], g["lon"]), **more}
    i = con.execute(f"INSERT INTO incidents({','.join(c)}) VALUES({','.join('?' * len(c))})", list(c.values())).lastrowid
    for t, when in zip(texts, at):
        n += 1
        con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, url, author_hash, posted_at, relation, analysis) VALUES(?,'reddit',?,?,?,?,?,'original','{}')", (i, str(n), t, f"https://example.org/{n}", f"a{n}", when))
    p.recount(con, i); p.rescore(con, i); con.commit(); return i
row = lambda i: dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
card = lambda i: a.incident_rows(con, ids=[i])[0]
def refused(f, *x, **k):
    try: f(*x, **k)
    except (action.ActionError, review.ReviewError) as e: return str(e)
    raise AssertionError("should have been refused")

# 1. severity: damage and frequency, the reason in words, and never the trust
closed = make("road_closed", "Adyar", *["Adyar flyover closed"] * 9, every=1, flags='{"road_blocked": true}')
w = severity.work_out(con, row(closed)); assert w["text"].startswith("High: road closed, 9 days, 9 reports") or w["text"].startswith("Critical: road closed, 9 days, 9 reports"), w
one = make("road_closed", "Adyar", "Adyar flyover closed"); assert row(one)["severity"] < row(closed)["severity"]
levels = set()
for v in ("unverified", "corroborated", "agency_confirmed", "conflicting", "rejected"):
    con.execute("UPDATE incidents SET verification=? WHERE id=?", (v, one)); p.rescore(con, one); levels.add(row(one)["severity"])
assert len(levels) == 1, levels
hurt, dead = make("accident", "Guindy", "Bike crash at Guindy, one injured", flags='{"injury": true}'), make("accident", "Guindy", "Bike crash at Guindy, two killed", flags='{"injury": true}')
plain = make("accident", "Guindy", "Bike crash at Guindy")
assert row(plain)["severity"] < row(hurt)["severity"] < row(dead)["severity"] and "2 deaths" in card(dead)["severity_why"]["text"], card(dead)["severity_why"]
old_news = make("accident", "Guindy", *["Bike crash at Guindy"] * 3, every=3); assert "day" not in severity.work_out(con, row(old_news))["text"].split("report")[0]      # a week of news is not a week of crash
three = make("pothole", "Adyar", *["Big pothole in Adyar"] * 3); assert row(three)["severity"] > row(make("pothole", "Adyar", "Big pothole in Adyar"))["severity"]
for g, f in assess.WEIGHTS.items(): assert not [x for x, _ in f if "confirm" in x.lower()], g

# 2. the official can change priority, category, place and description; the original, who, when and why stay, and a later fetch changes nothing back
assert "name" in refused(action.change, con, one, "priority", "Low", "", "x") and "why" in refused(action.change, con, one, "priority", "Low", "Asha", "") and refused(action.change, con, one, "severity", "Low", "Asha", "x")
assert refused(action.change, con, one, "priority", "Urgent", "Asha", "x") and refused(action.change, con, one, "place", "Atlantis", "Asha", "x") and refused(action.change, con, one, "agency", "Nobody", "Asha", "x")
before = row(one)
action.change(con, one, "priority", "Critical", "Asha", "ambulance route")
action.change(con, one, "category", "waterlogging", "Asha", "it is water")
action.change(con, one, "place", "Velachery", "Asha", "the caller meant Velachery")
action.change(con, one, "description", "Water on the road at Velachery.", "Asha", "clearer")
action.change(con, one, "agency", "State Highways", "Asha", "their road")
def fetched():
    """What a later fetch does: it writes its own values and works everything out again."""
    con.execute("UPDATE incidents SET place='Adyar', lat=13.0, lon=80.25, category='road_blocked', main_category='general', sub_category='road_closed', summary='x', authority='GCTP', severity=3, severity_band='Low' WHERE id=?", (one,))
    p.recount(con, one); p.refresh_status(con, one); p.rescore(con, one); p.settle_area(con); con.commit()
fetched(); r, c = row(one), card(one)
assert (r["place"], r["sub_category"], r["summary"], r["authority"], r["severity_band"]) == ("Velachery", "waterlogging", "Water on the road at Velachery.", "State Highways", "Critical") and r["lat"] == p.GAZ.match("Velachery")["lat"], r
ch = c["action"]["changes"]; assert set(ch) == {"priority", "category", "place", "description", "agency"} and ch["place"]["original"] == "Adyar" and (ch["priority"]["actor"], ch["priority"]["reason"]) == ("Asha", "ambulance route") and ch["priority"]["at"], ch
assert c["facts"]["en"] == "Water on the road at Velachery." and c["authority"] == "State Highways" and c["priority_set"] and c["rank"] >= 75 and ch["priority"]["original"] in ("High", "Medium")
# a real later report through the pipeline keeps them too
post = {"source": "reddit", "source_id": "late", "text": "Waterlogging at Velachery, road closed", "url": "https://example.org/late", "author_hash": "late", "posted_at": NOW.isoformat()}
g = p.GAZ.match("Velachery"); got, new = p.fuse(con, post, {"issue_type": "waterlogging", "category": "waterlogging", "sub_category": "waterlogging", "status": "ongoing", "summary": "new words", "evidence": {"road_blocked": True}}, "Velachery", g["lat"], g["lon"], g["radius_m"])
assert (got, new) == (one, False), (got, new); assert row(one)["severity_band"] == "Critical" and row(one)["summary"] == "Water on the road at Velachery." and row(one)["authority"] == "State Highways"
for f in ("priority", "category", "place", "description", "agency"): action.change(con, one, f, "", "Asha", "mistake")
r = row(one); assert (r["place"], r["sub_category"], r["lat"]) == ("Adyar", "road_closed", before["lat"]) and r["summary"] == before["summary"] and r["authority"] == "GCTP" and not action.held(con, one) and r["severity_band"] == severity.work_out(con, r)["band"], r
assert len(action.full(con, one)["history"]) == 10 and "no change" in refused(action.change, con, one, "priority", "", "Asha", "x")
review.act(con, one, "correct", "Ravi", "review page", place="Velachery"); fetched(); assert row(one)["place"] == "Velachery"          # the review page's correction is held the same way

# 3. proof: photos without hidden data, a note, the point of the visit replaces the estimate
def photo(lat=None, lon=None, size=(80, 40)):
    img, ex = Image.new("RGB", size, "red"), Image.Exif(); ex[0x010F] = "SecretPhone"; ex[0x0112] = 6
    dms = lambda v: (int(v), int(v * 60 % 60), round(v * 3600 % 60, 4))
    if lat: ex[0x8825] = {1: "N", 2: dms(lat), 3: "E", 4: dms(lon)}
    b = io.BytesIO(); img.save(b, "JPEG", exif=ex, comment=b"SecretComment"); return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
hole = make("pothole", "Adyar", "Big pothole in Adyar"); est = row(hole)
assert card(hole)["facts"]["exactness"] != details.EXACT
action.add_proof(con, hole, "Asha", "Half a metre wide", [photo(13.0041, 80.2565), photo()])
r, c = row(hole), card(hole); assert abs(r["lat"] - 13.0041) < 1e-4 and abs(r["lon"] - 80.2565) < 1e-4 and r["lat"] != est["lat"], (r["lat"], r["lon"])
assert c["facts"]["exactness"] == details.EXACT and abs(c["facts"]["lat"] - 13.0041) < 1e-4 and c["facts"]["maps"] and c["action"]["step"] == "Site visited" and c["action"]["changes"]["spot"]["original"].startswith("13.0")
pr = action.full(con, hole)["proof"]; assert len(pr) == 2 and {x["point_from"] for x in pr} == {"photo", None}
for x in pr:
    raw = open(action.photo(con, x["file"]), "rb").read(); im = Image.open(io.BytesIO(raw)); assert not im.getexif() and b"Secret" not in raw and im.size == (40, 80) and "comment" not in im.info       # turned upright, nothing hidden left
assert action.photo(con, "../t.db") is None and action.photo(con, "nope.jpg") is None and action.folder().startswith(os.path.dirname(p.DB))
con.execute("UPDATE incidents SET lat=12.9, lon=80.1, place='Tambaram' WHERE id=?", (hole,)); p.settle_area(con); p.rescore(con, hole); assert abs(row(hole)["lat"] - 13.0041) < 1e-4
files = len(os.listdir(action.folder()))
for bad in ({"photos": ["data:;base64," + base64.b64encode(b"<svg onload=x>").decode()]}, {"photos": ["%%"]}, {}, {"lat": 28.6, "lon": 77.2}, {"lat": 13.0}, {"photos": [photo()] * 6}, {"photos": [photo()], "lat": float("nan"), "lon": 80.2}): assert refused(action.add_proof, con, hole, "Asha", "", **bad)
assert len(os.listdir(action.folder())) == files
far = make("pothole", "Adyar", "Another pothole in Adyar"); action.add_proof(con, far, "Asha", "", [photo(28.6, 77.2)]); assert row(far)["lat"] == est["lat"]        # taken in Delhi: not this place
action.add_proof(con, far, "Asha", "", lat=13.002, lon=80.25); assert row(far)["lat"] == 13.002
action.change(con, far, "place", "Velachery", "Asha", "x"); assert card(far)["facts"]["exactness"] != details.EXACT and row(far)["lat"] == p.GAZ.match("Velachery")["lat"]       # the later decision counts
assert "proof/" in open(os.path.join(os.path.dirname(os.path.abspath(p.__file__)), "..", ".gitignore"), encoding="utf-8").read().split()

# 4. who should act
who = lambda i, where=None: action.suggest(con, row(i), where)
s = who(make("bus_delay", "Adyar", "Bus driver was so rude and did not stop at Adyar")); assert (s["agency"], s["note"]) == ("MTC", "for enquiry")
assert who(make("bus_staff_fare", "Adyar", "Conductor kept the change"))["note"] == "for enquiry" and who(make("bus_delay", "Adyar", "21G is late"))["note"] is None
for x in ("bus_low_frequency", "bus_stop", "bus_route_change"): assert who(make(x, "Adyar", "bus problem"))["agency"] == "CUMTA planning"
assert who(make("metro_ticket", "Guindy", "QR not working"))["agency"] == "CMRL" and who(make("suburban_delay", "Guindy", "train late"))["agency"] == "Southern Railway"
jam = make("congestion", "Adyar", "Jam in Adyar"); s = who(jam, {"known": True, "police": "J2 Adyar PS", "body": "Chennai Corporation"}); assert (s["agency"], s["note"]) == ("GCTP", "J2 Adyar PS area") and who(jam)["note"] is None
out = make("congestion", "Tambaram", "Jam in Tambaram"); assert who(out)["agency"] == "Traffic Police of that area"
assert who(make("pothole", "Adyar", "pothole"))["agency"] == "GCC" and who(make("pothole", "Adyar", "pothole, NHAI must repair it"))["agency"] == "NHAI"
t = make("pothole", "Tambaram", "pothole in Tambaram"); assert who(t)["agency"] == action.NOT_KNOWN and card(t)["facts"]["agency"] is None and "Responsible agency not known" in card(t)["facts"]["missing"]
s = who(t, {"known": True, "body": "Tambaram Corporation"}); assert (s["agency"], s["note"]) == ("Local body", "Tambaram Corporation")

# 5. quick fix or long-term: a suggestion, then the official's tag
assert action.view(con, row(t))["term"] == "quick" and action.view(con, row(make("bus_low_frequency", "Adyar", "too few buses")))["term"] == "long" and action.view(con, row(make("waterlogging", "Adyar", *["water"] * 3, every=1)))["term"] == "long"
action.change(con, t, "term", "long", "Asha", "the whole road"); v = action.view(con, row(t)); assert v["term"] == "long" and v["term_set"] and v["changes"]["term"]["original"] == "Quick fix"

# 6. New -> Confirmed -> Site visited -> Solution planned -> Closed, each with its date; Confirmed and Closed are the reviewer's own buttons
st = lambda i: {x["step"]: x for x in action.steps(con, row(i))}
j = make("pothole", "Adyar", "pothole"); assert st(j)["New"]["now"] and st(j)["New"]["at"] and st(j)["Confirmed"]["at"] is None
review.act(con, j, "confirm", "Asha"); assert st(j)["Confirmed"]["now"] and st(j)["Confirmed"]["actor"] == "Asha"
action.set_step(con, j, "Site visited", "Asha"); action.set_step(con, j, "Solution planned", "Ravi", "tender next week"); assert st(j)["Solution planned"]["now"] and st(j)["Site visited"]["at"] and st(j)["Confirmed"]["at"]
review.act(con, j, "confirm", "Asha"); assert st(j)["Solution planned"]["now"]                                                   # confirming again does not go back
action.set_step(con, j, "Closed", "Ravi"); assert (row(j)["status"], row(j)["review_status"]) == ("resolved", "resolved") and all(x["at"] for x in st(j).values())
assert "closed" in refused(action.set_step, con, j, "Site visited", "Ravi") and refused(action.set_step, con, j, "Done", "Ravi")
action.set_step(con, j, "Confirmed", "Ravi"); assert row(j)["review_status"] == "confirmed" and row(j)["status"] != "resolved" and st(j)["Closed"]["at"] is None
review.act(con, j, "reject", "Ravi", "not real"); assert "rejected" in refused(action.set_step, con, j, "Solution planned", "Ravi")

# 7. heat by severity or by number of reports
many, few = [next(x[2] for x in p.heat_points(con, by=b) if abs(x[0] - 13.0041) < 1e-4) for b in ("severity", "reports")]; assert few == 0.1 and many != few
for x in con.execute("SELECT id FROM incidents").fetchall(): days.update_incident(con, x[0])
con.commit(); assert a.api_heatmap(by="reports")["points"] != a.api_heatmap()["points"]

# a closed date: only an official's change moves its level, and the log says so
d = p.report_today().isoformat(); z = make("pothole", "Adyar", "pothole"); days.update_incident(con, z)
con.execute("INSERT OR REPLACE INTO day_records(date, state, closed_at) VALUES(?, 'final', ?)", (d, (NOW - timedelta(minutes=1)).isoformat())); con.commit()
lv = lambda: con.execute("SELECT severity_band FROM incident_days WHERE incident_id=? AND date=?", (z, d)).fetchone()[0]; was = lv()
con.execute("UPDATE incidents SET flags='{\"road_blocked\": true, \"injury\": true}' WHERE id=?", (z,)); p.rescore(con, z); days.update_incident(con, z); con.commit(); assert row(z)["severity_band"] != was == lv()
out = a.api_change(z, a.OfficialChange(actor="Asha", field="priority", value="Critical", reason="school")); assert lv() == "Critical" and out["history"][0]["value"] == "Critical"
assert "priority" in con.execute("SELECT note FROM day_log WHERE incident_id=? ORDER BY rowid DESC", (z,)).fetchone()[0]
action.init(con); action.init(con); assert action.level(con, z) == "Critical"
print("action ok")
