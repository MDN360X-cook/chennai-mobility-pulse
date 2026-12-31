"""N1: Abishek's language tools with their corrections. Made-up posts in a temporary database; the AI's answers are stubbed and nothing leaves this computer."""
import json, logging, os, tempfile
from datetime import datetime, timedelta, timezone
import people
D = tempfile.mkdtemp(); people.SALT_FILE = os.path.join(D, "salt.key")
import pipeline as p, collectors as c, app, interact, nlp_upgrade as nlp, places, taxonomy as tx
p.DB = c.DB = os.path.join(D, "t.db")
p.geocode = lambda *a, **k: None
p.verify = lambda con, inc: con.execute("UPDATE incidents SET verified_at='x' WHERE id=?", (inc["id"],))
AI = {}
p.llm_json = lambda con, prompt: {"results": [{"i": 0, "relevance": 0.0, "is_mobility": False, **AI}]}
def no_net(*a, **k): raise AssertionError("a request left this computer")
con, n = p.db(), 0

def send(text, sub, where, source="mastodon", **k):
    global n; n += 1
    AI.clear(); AI.update({"is_mobility": True, "relevance": 0.9, "sub_category": sub, "location_mentions": where, **k})
    at = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    c.save(con, source, f"s{n}", text, f"user{n}", at, f"https://example.org/{n}"); con.commit()
    while p.process_batch(con, 1): pass
    r = con.execute("SELECT i.*, r.analysis FROM incidents i JOIN incident_reports r ON r.incident_id=i.id WHERE r.source_id=?", (f"s{n}",)).fetchone()
    return dict(r) if r else None

# ---------------------------------------------------------------- language: Abishek's examples
L = nlp.detect_language
for want, texts in {
    "mixed": ("Porur la heavy traffic, அரை மணி நேரமாக நகரவே இல்லை", "Saidapet bridge அருகே accident, ambulance வந்துருச்சு", "Marina beach road la தண்ணீர் தேங்கி இருக்கு, vehicles மெதுவா போகுது"),
    "tamil": ("அடையாறு பாலம் அருகே சாலையில் பெரிய குழி", "MTC பேருந்து தாமதம்"),
    "tanglish": ("Velachery la thanni nikkudhu, bus varala", "Kathipara la semma traffic da", "Highway la accident, anga oru lorry"),
    "english": ("Haha chennai traffic memes are the best, rate this one", "Selling my old scooter in Tambaram, message me for details", "Throwback to the 2023 Michaung cyclone, Velachery was underwater",
                "Good morning everyone have a great day"),
    "not known language": ("في قناتي على اليوتيوب", "यह सड़क बहुत खराब है और ट्रैफिक जाम है", "ഈ റോഡിൽ വലിയ ഗതാഗതക്കുരുക്കാണ്", "ఇక్కడ చాలా ట్రాఫిక్ ఉంది", "ಇಲ್ಲಿ ತುಂಬಾ ಟ್ರಾಫಿಕ್ ಇದೆ", "今天交通很堵", "сегодня сильные пробки на дороге"),
}.items():
    for t in texts: assert L(t) == want, (t, L(t), want)
# corrections: one weak word is not Tanglish; only another script is unknown; the video title and the newspaper's name do not count
for t in ("gold price per sovereign", "Silk sari sale at T Nagar, 500 per piece", "Oru Kal film review", "Anga restaurant opens in Adyar", "LA traffic is worse than Chennai", "# ChennaiMetro", "#ChennaiMetro",
          "IIT Madras researchers develop low-cost sensor", "je vous aime"): assert L(t) == "english", (t, L(t))
assert L('[Comment on video "MTC Bus accident | Sriperumbudur"] ரோடு சரியில்லை') == "tamil" and L('[Comment on video "அடையாறு மேம்பாலம் மூடல்"] Mazhai than romba') == "tanglish"
assert L("சென்னை அடையாறு மேம்பாலம் இன்று மூடல் - Daily Thanthi.") == "tamil" and L("கழிவுநீர் தேக்கம்   (Polimer News)") == "tamil" and L("அடையாறு மேம்பாலம் மூடல் | Adyar Bridge | Heavy traffic") == "mixed"
assert L("Road › Waterlogging at Velachery. தண்ணீர் தேங்கி உள்ளது") == "tamil"
r = send("यह सड़क बहुत खराब है Guindy pothole", "pothole", ["Guindy"], language="english")          # unknown is a label, not a reason to drop a post
assert r and r["place"] == "Guindy" and json.loads(r["analysis"])["language"] == "not known language"
assert interact._lang("not known language") == "english"

# ---------------------------------------------------------------- minutes ago: only a time that has passed
M = nlp.extract_minutes_ago
for t, want in {"Accident at Perambur 20 mins ago": 20, "Perambur la 20 nimisham munnadi accident aachu": 20, "Tambaram bus stand la 1 mani neram aachu": 60, "2 hours ago near Guindy": 120, "ippo thaan accident aachu at Adyar": 5,
                "accident just now": 5, "20 mins back": 20, "half an hour ago": 30, "ara mani neram munnadi": 30, "an hour ago": 60, "1 hour 20 mins ago": 80, "20 நிமிடங்களுக்கு முன்பு விபத்து": 20, "2 மணி நேரத்திற்கு முன்பு": 120,
                "அரை மணி நேரம் முன்னாடி": 30, "1 மணி நேரம் ஆச்சு": 60}.items(): assert M(t) == want, (t, M(t), want)
for t in ("இரவு 7 மணி வரை", "இரவு 7 மணிக்கு முன்பு", "20min rain", "every 20 minutes", "Train will arrive in 20 mins", "Heavy traffic on OMR", "Porur la ara mani neram ah traffic nikkudhu", "அரை மணி நேரமாக நகரவே இல்லை",
          "bus every 2 hours", "7 mani munnadi vaanga", "20 minutes back to normal", "2 மணி நேரம் தாமதம்", "one and a half hour ago"): assert M(t) is None, (t, M(t))
N = lambda ext, t: p.normalize(ext, t)["minutes_ago"]
assert N({"minutes_ago": 45}, "accident 20 mins ago") == 45 and N({"minutes_ago": 0}, "accident 20 mins ago") == 0 and N({}, "accident 20 mins ago") == 20      # the AI's answer comes first

# ---------------------------------------------------------------- the category
T = lambda sub, t: p.set_type({"sub_category": sub, "is_mobility": True}, t)
e = T("bus_breakdown", "Porur flyover la lorry breakdown aagiduchu, traffic semma jam"); assert e["sub_category"] == "obstruction" and e["main_category"] == "general" and e["category"] == "road_blocked", e
assert T("bus_breakdown", "Car broke down behind MTC bus which also broke down")["sub_category"] == "bus_breakdown"
e = T("road_closed", "Guindy la accident aayiduchu, road block aagiduchu"); assert e["sub_category"] == "accident" and e["evidence"]["road_blocked"] is True, e
assert T("road_closed", "Road closed at Guindy after MTC bus accident")["sub_category"] == "bus_accident"
for t in ("சேதமடைந்த ஒரகடம் சிப்காட் சாலை விபத்து அச்சத்தில் வாகன ஓட்டிகள்", "சாலை மூடல், விபத்து அச்சம்", "Accident prone stretch of GST Road closed", "Road closed to prevent accidents", "விபத்துகளை தடுக்க சாலை மூடல்", "Road closed as it may cause accidents"):      # as in #398
    assert not nlp.accident_happened(t) and nlp.right_category("road_closed", t) == "road_closed", t
assert nlp.accident_happened("Two killed in crash at accident prone spot") and nlp.accident_happened("அடையாறில் விபத்து")
assert T("road_closed", "Residents block road after accident at Avadi, road roko")["sub_category"] == tx.BLOCKADE                # a protest stays a protest
e = T("overcrowding", "T Nagar Pondy Bazaar la romba crowded, footpath la nadakave mudiyala"); assert e["sub_category"] == "footpath" and e["category"] == "pedestrian", e
assert nlp.right_category("bus_overcrowding", "Bus overcrowded, people wait on the footpath") == "bus_overcrowding"

# ---------------------------------------------------------------- the place beside "near", "at", "kitta", "அருகே"
assert nlp.near_names("Pothole near Adyar Depot Gate today")[:3] == ["Adyar Depot Gate", "Adyar Depot", "Adyar"] and "triplicane" in nlp.near_names("triplicane kitta kuzhi")
assert nlp.near_names("at home, near the High Court, at 7 pm") == [] and nlp.near_names("near Toll Plaza") == []
f = lambda t: p.beside_place({"text": t, "source": "mastodon", "author_hash": "x"})
g = f("Chennai: big pothole near Triplicane"); assert g and g["name"] == "Triplicane", g
assert f("Chennai: jam near Toll Plaza") is None and f("Chennai: jam at High Court") is None and f("Chennai: water at Gandhi Street") is None and f("Madurai: pothole near Triplicane") is None
r = send("Chennai: big pothole near Triplicane", "pothole", []); assert r and r["place"] == "Triplicane", r                    # the AI gave no place
r = send("Chennai: pothole in Guindy near Triplicane", "pothole", ["Guindy"]); assert r["place"] == "Guindy", r                # a place that was found stays
r = send("Chennai: Thillai Ganga Nagar subway flooded near Nanganallur", "waterlogging", ["Thillai Ganga Nagar subway"]); assert r, r
before = p.beside_place; p.beside_place = no_net                                                                              # never asked for these two
r = send("Chennai Central - Arakkonam AC train cancelled at Arakkonam", "suburban_cancelled", ["Chennai Central", "Arakkonam"]); assert r and "Central" in r["place"] and "Arakkonam" in r["place"], r
r = send("Chennai: Residents turn up to fix pothole on Thillai Ganga Nagar subway after death", "pothole", ["Thillai Ganga Nagar subway"]); assert r and "Thillai Ganga Nagar" in r["place"], r
p.beside_place = before

# ---------------------------------------------------------------- names: MKB Nagar, and Tanglish spellings with the same rules as every other name
assert all(not places.general(x) for x in ("MKB Nagar", "M.K.B. Nagar", "KK Nagar", "K.K. Nagar")) and all(places.general(x) for x in ("T Nagar", "T. Nagar", "New Colony", "A B Road", "1 2 Nagar"))
for t in ("Chennai: Footpath encroachment in MKB Nagar leaves no space for pedestrians - DT Next.", "Chennai: pothole in M.K.B. Nagar"):
    g = places.find(t, ["MKB Nagar"]); assert g and g["name"] == "MKB Nagar" and g["kind"] == "area" and p.haversine_m(g["lat"], g["lon"], 13.1193, 80.2625) < 500, g
assert places.find("Chennai: pothole in M.G.R. Nagar", ["M.G.R. Nagar"]) is None                                               # many towns, and four places here
r = send("Chennai: Footpath encroachment in MKB Nagar leaves no space for pedestrians - DT Next.", "footpath", ["MKB Nagar"], "news"); assert r and r["place"] == "MKB Nagar", r
for said, name in (("adaiyaaru", "Adyar"), ("aalanthur", "Alandur")):
    g = places.find(f"Chennai {said} bridge la heavy traffic"); assert g and g["name"] == name and g["kind"] == "area", g
assert places.find("Chennai kindy school traffic") is None and places.find("Mallapur road jam") is None                        # also another word, or another town
assert not any(p.GAZ.match(s, fuzzy=False) for s in places.spellings())                                                        # our own list comes first
assert all(places.spellings()[s]["shared"] for s in places.UNSURE if s in places.spellings())
assert p.known_spot({"text": "adaiyaaru bridge la traffic", "source": "news", "author_hash": "x"}, []) is None                  # nothing ties it to Chennai

# ---------------------------------------------------------------- tokens in the log, nothing else about the request changed
assert nlp.groq_usage_summary({"usage": {"prompt_tokens": 2000, "completion_tokens": 500, "prompt_tokens_details": {"cached_tokens": 1200}}}) == "tokens in=2000 (cached=1200, 60%) out=500" and nlp.groq_usage_summary({}) is None
sent, lines = [], []
class Answer:
    status_code = 200
    def raise_for_status(self): pass
    def json(self): return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
class Net:
    HTTPError, get = p.requests.HTTPError, no_net
    def post(self, url, **k): sent.append(k["json"]); return Answer()
keep, key, p.requests, os.environ["GROQ_API_KEY"] = p.requests, os.environ.get("GROQ_API_KEY"), Net(), "x"
h = logging.Handler(); h.emit = lambda r: lines.append(r.getMessage()); p.log.addHandler(h); p.log.setLevel(logging.INFO)
assert p._groq("one prompt") == "{}" and [m["role"] for m in sent[0]["messages"]] == ["user"] and any("cached=0" in x for x in lines), (sent, lines)       # not split: saved answers stay valid
p.requests = keep; os.environ.pop("GROQ_API_KEY"); p.log.removeHandler(h)
if key is not None: os.environ["GROQ_API_KEY"] = key

# ---------------------------------------------------------------- the tester page: rough English there only, key needed, nothing stored
E = lambda t: nlp.interpret_to_english(t, p.GAZ)
r = E("Velachery la mazhai thanni nikkudhu, bus varala"); assert r["language"] == "tanglish" and r["place"] == "Velachery" and "waterlogging" in r["english"].lower() and "rain" in r["english"] and r["status"] == "ongoing", r
r = E("வேளச்சேரியில் மழை காரணமாக தண்ணீர் தேங்கி உள்ளது"); assert r["place"] == "Velachery" and "waterlogging" in r["english"].lower(), r
r = E("adaiyaaru bridge kitta 20 nimisham munnadi accident aachu"); assert r["place"] == "Adyar" and r["minutes_ago"] == 20 and "accident" in r["english"].lower(), r
r = E("இங்கு மிகுந்த போக்குவரத்து நெரிசல் உள்ளது"); assert "traffic" in r["issues"] and "cancel" not in r["issues"], r
r = E("போக்குவரத்து மாற்றம்"); assert r["issues"] == ["diversion"] and "congestion" not in r["english"] and r["gloss"] == {"போக்குவரத்து": "traffic"}, r      # "ரத்து" (cancelled) is not a word of it
assert "pothole" in E("Intha road romba mosama irukku")["issues"] and E("Heavy traffic near Guindy flyover")["english"] == "Heavy traffic near Guindy flyover" and "Not known" in E("今天交通很堵")["english"]
def refused(**k):
    try: app.api_nlp_test(app.NlpTest(**k)); return None
    except app.HTTPException as e: return e.status_code
os.environ["REVIEW_KEY"] = "k"; assert refused(text="x") == 403 and refused(text="x", key="wrong") == 403 and refused(text=" ", key="k") == 400 and refused(text="x" * 1001, key="k") == 400
count = lambda: [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
con.commit(); was = count(); assert refused(text="Velachery la thanni", key="k") is None and count() == was
os.environ.pop("REVIEW_KEY")
# Data tables: the language and the AI's own English summary, or nothing
i = con.execute("SELECT incident_id FROM incident_reports ORDER BY incident_id LIMIT 1").fetchone()[0]
con.execute("INSERT OR REPLACE INTO incident_details(incident_id, en) VALUES(?, 'A summary by the AI.')", (i,)); con.commit()
rows = app.api_reports()["reports"]; assert all(r["detected_language"] in ("english", "tamil", "tanglish", "mixed", "not known language") and "english_interpretation" not in r for r in rows)
assert {r["english_summary"] for r in rows if r["incident_id"] == i} == {"A summary by the AI."} and any(r["english_summary"] is None for r in rows)
page = open("data.html", encoding="utf-8").read(); assert 'href="/nlp-test"' in page and "'detected_language'" in page and "'english_summary'" in page
# what is not used stays out
src = open("nlp_upgrade.py", encoding="utf-8").read(); assert not any(x in src for x in ("sentence_transformers", "mobility_gate", "abuse_filter", "foreign_filter", "mtc_stops", "split_extract_prompt"))
assert not any(os.path.exists(os.path.join("data", f)) for f in ("mtc_routes.json", "mtc_stops.csv", "abuse_filter.json", "foreign_filter.json", "mobility_gate.json"))
print("nlp ok")
