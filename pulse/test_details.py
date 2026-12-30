""""When, where, why", descriptions, articles and repeated problems. No network: the AI, OpenStreetMap and the papers are replaced."""
import json, os, tempfile
os.environ["NO_COLLECTORS"] = "1"
from datetime import datetime, timedelta, timezone
import pipeline as p, details as d, articles, repeated, days, collectors, app as a
p.DB = collectors.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); collectors.db().close()
p.verify = lambda con, inc: None
G = "https://news.google.com/rss/articles/"; n = 0
def make(texts, sub="congestion", place="Adyar", ago=0, scope="point", **more):
    global n
    at = (p.datetime.now(timezone.utc) - timedelta(days=ago)).isoformat(); s = p.tx.SUBS[sub]; g = p.GAZ.match(place)
    i = con.execute("INSERT INTO incidents(category, main_category, sub_category, place, lat, lon, radius_m, first_seen, last_seen, n_reports, n_independent, verification, status, scope, kind, severity, severity_band, authority, cause) "
                    "VALUES(?,?,?,?,?,?,1000,?,?,?,1,'unverified','ongoing',?,'incident',40,'Medium',?,?)",
                    (s["old"], s["main"], sub, place, g and g["lat"], g and g["lon"], at, at, len(texts), scope, more.get("authority", "GCTP"), more.get("cause"))).lastrowid
    for t in texts:
        n += 1; con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, url, author_hash, posted_at, relation, analysis) VALUES(?,'news',?,?,?,?,?,'original',?)",
                            (i, str(n), t, G + str(n), f"a{n}", at, json.dumps({"cause": more.get("cause")})))
    con.commit(); days.update_incident(con, i); con.commit()
    return i
inc = lambda i: dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
view = lambda i: d.view(con, inc(i))

# ---- the place: OpenStreetMap must agree with the name and the area, and the name must be in the report
OSM = {"Adyar Flyover": [{"name": "Adyar Flyover", "kind": "highway", "type": "x", "lat": 13.0066, "lon": 80.2560}], "LB Road": [{"name": "LB Road", "kind": "highway", "type": "x", "lat": 13.0040, "lon": 80.2570}],
       "Gandhi Road": [{"name": "Gandhi Road", "kind": "highway", "type": "x", "lat": 12.83, "lon": 79.70}], "Tiger Junction": [{"name": "Tiger Junction", "kind": "highway", "type": "x", "lat": 13.0050, "lon": 80.2550}]}
d.osm = lambda con, name, near, now: OSM.get(name, [])
named = lambda name, w=None: {"name": name, "as_written": w or name}
def loc(text, **ans): return d.locate(con, inc(make([text])), [{"text": text, "url": ""}], ans, text, "now")
x = loc("Jam at Tiger Junction in Adyar", junction=named("Tiger Junction")); assert x["exactness"] == d.EXACT and x["lat"] == 13.005
x = loc("Adyar flyover closed", landmark=named("Adyar Flyover", "Adyar flyover")); assert x["exactness"] == d.NEAR and x["lat"] == 13.0066
x = loc("Work at the Adyar flyover junction", junction=named("Adyar Flyover junction")); assert x["exactness"] == d.NEAR and x["lat"] == 13.0066          # the map knows only the flyover
x = loc("Jam on LB Road, Adyar", road=named("LB Road")); assert x["exactness"] == d.ROAD
x = loc("Jam on Gandhi Road, Adyar", road=named("Gandhi Road")); assert x["exactness"] == d.AREA and x["road"] == "Gandhi Road" and x["lat"] is None       # that road is in Kancheepuram
x = loc("Heavy jam in Adyar", road=named("LB Road")); assert x["exactness"] == d.AREA and x["road"] is None                                                   # not in the report: made up
# GST Road alone is not a pin at Meenambakkam, unless the source names the area
i = make(["Chennai | GST Road | People | Traffic (Sun News)"], place="Meenambakkam"); v = view(i)
assert v["unplaced"] and v["exactness"] == d.ROAD and v["road"] == "GST Road" and v["maps"] is None
row = next(x for x in a.incident_rows(con, ids=[i])); assert row["lat"] is None and row["place"] == "GST Road" and inc(i)["lat"]
assert i not in [x["id"] for x in a.api_map_points()["points"]]
assert not view(make(["Jam on GST Road at Meenambakkam - DT Next"], place="Meenambakkam"))["unplaced"]
# Maps: only at a confirmed position (rule changed on purpose, 30 Dec 2026: no search links for an area or a road)
f = lambda **k: {"exactness": d.AREA, "road": None, "junction": None, "landmark": None, "lat": 13.0, "lon": 80.25, **k}
assert d.maps_link(f(exactness=d.EXACT)) == {"url": "https://www.google.com/maps/search/?api=1&query=13.000000,80.250000", "label": "Open in Maps"} and d.maps_link(f(exactness=d.NEAR))
assert not d.maps_link(f(exactness=d.NEAR, lat=None)) and not d.maps_link(f(road="LB Road", exactness=d.ROAD)) and not d.maps_link(f()) and not d.maps_link(f(exactness=None))
assert view(make(["Metro trains late"], "metro_delay", "Whole network", scope="network"))["maps"] is None
OSM["Avadi railway station"] = [{"name": "Avadi", "kind": "railway", "type": "station", "lat": 13.1183, "lon": 80.1015}, {"name": "Avadi", "kind": "place", "type": "town", "lat": 13.1147, "lon": 80.1098}]
i = inc(make(["Yard work at Avadi railway station"], "suburban_line_block", "Avadi")); x = d.locate(con, i, [{"text": "Yard work at Avadi railway station", "url": ""}], {"landmark": named("Avadi railway station")}, "Yard work at Avadi railway station", "now")
assert x["exactness"] == d.NEAR and x["lat"] == 13.1183

# ---- what is stated and what is missing
v = view(make(["Jam in Adyar - DT Next."], authority="Local authority")); assert v["when"]["label"] == "reported at" and v["why"] is None and v["agency"] is None
assert v["missing"] == ["Exact spot not stated", "Date of the event not stated", "Cause not stated", "Responsible agency not known"]
v = view(make(["Adyar jam today after metro work - DT Next."], cause="metro work")); assert v["when"]["label"] == "stated" and v["why"]["by"] == "DT Next" and "metro work" in v["why"]["quote"]

i = make(["Two buses collide near Sriperumbudur - DT Next."], "accident", "Sriperumbudur")
con.execute("INSERT INTO incident_details(incident_id, sig, data) VALUES(?, 'x', ?)", (i, json.dumps({"exactness": d.AREA, "road": None, "junction": "Bakthavatchalam Nagar Junction", "landmark": None, "lat": None, "lon": None, "day": "2026-12-28"})))
v = view(i); assert v["when"]["label"] == "stated" and v["when"]["iso"] == "2026-12-28" and v["missing"][0] == "Exact position on the map not confirmed" and "Date of the event not stated" not in v["missing"]

# ---- the description: same facts in both languages, nothing added
T = "Three killed, 34 injured as two buses collide near Sriperumbudur. " + "The injured were taken to hospital and traffic was slow for hours after the crash. " * 3      # an article: from a headline alone only one sentence is allowed
T = T.strip(); I = inc(make([T], "accident", "Sriperumbudur"))
en, ta = "Near Sriperumbudur, 2 buses crashed on 28 December. 3 people died and 34 were hurt.", "ஸ்ரீபெரும்புதூர் அருகே டிசம்பர் 28 அன்று 2 பேருந்துகள் மோதின. 3 பேர் உயிரிழந்தனர், 34 பேர் காயமடைந்தனர்."
check = lambda e, t: d.problem_with(e, t, I, T, ["2026-12-28"])
assert check(en, ta) is None, check(en, ta)
assert "numbers differ" in check(en, ta.replace("34", "43")) and "in no report" in check(en.replace("34", "36"), ta.replace("34", "36"))
assert "in no report" in check(en + " Guindy was blocked.", ta) and "Sriperumbudur" in check(en, ta.replace("ஸ்ரீபெரும்புதூர்", "கிண்டி"))
assert check("3 killed, 34 injured as 2 buses collide near Sriperumbudur.", ta) and check(en, "") and check(en, en)

# what the AI really wrote on 30 Dec 2026: each of these was wrong and must stay hidden
s = d.sound; assert s("Renigunta") == s("ரேணிகுண்டா") and s("Kadapa") == s("கடப்பா") != s("கடகா") and s("Velachery") == s("வேளச்சேரி") and s("Arakkonam") == s("அரக்கோணம்")
TR = "அரக்கோணம் முதல் கடப்பா, திருச்சானூர் செல்லும் 4 ரயில்கள் ரத்து. ரேணிகுண்டா நிலையத்தில் பணிகள். " * 4; K = {**I, "place": "Whole network"}
tr = lambda e, t, src=TR, **k: d.problem_with(e, t, K, src, [], **k) or ""
good = ("4 trains from Arakkonam to Kadapa were cancelled because of work at Renigunta station.", "ரேணிகுண்டா நிலையப் பணிகளால் அரக்கோணம் முதல் கடப்பா வரை 4 ரயில்கள் ரத்து செய்யப்பட்டன.")
assert tr(*good) == "", tr(*good)
assert "Trichy" in tr("4 trains from Arakkonam to Trichy were cancelled.", "அரக்கோணம் முதல் திருச்சி வரை 4 ரயில்கள் ரத்து.")            # the report says Tiruchanur
assert "Kadapa" in tr(good[0], good[1].replace("கடப்பா", "கடகா"))
H = "Tambaram | தலைக்கேறிய போதையால் விபத்து"
assert "headline" in tr("A drunk driver crashed in Tambaram. The vehicle lost control.", "தாம்பரத்தில் விபத்து. வாகனம் கட்டுப்பாட்டை இழந்தது.", H)
assert "clock time" in tr("At 09:22 a drunk driver crashed in Tambaram.", "09:22 மணிக்கு தாம்பரத்தில் விபத்து.", H)
assert "Meenambakkam" in (d.problem_with("3 buses collided on GST Road in Meenambakkam.", "GST ரோட்டில் 3 பஸ்கள் மோதின.", {**I, "place": "Meenambakkam"}, "GST Road | 3 பஸ் மோதல்", [], True) or "")
assert tr("A drunk driver crashed in Tambaram.", "தாம்பரத்தில் குடிபோதையில் விபத்து.", H) == "" and tr("Two buses collided.", "இரண்டு பஸ்கள் மோதின.", "2 பஸ்கள் மோதல்") == ""        # right, only bent or spelled out
assert tr("Sewage stood in Poonamallee.", "பூவிருந்தவல்லியில் கழிவுநீர் தேங்கியது.", "பூவிருந்தவல்லி சாலையில் கழிவுநீர்") == "" and d.numbers("a two-wheeler hit two cars") == {"2"} and d.numbers("a two-wheeler fell") == set()
assert not d.is_cause("Suburban train cancellations", "suburban_cancelled") and not d.is_cause("collision", "accident") and d.is_cause("collision", "congestion") and d.is_cause("drunk driving", "accident") and d.is_cause("metro work", "road_closed")

assert d.true_cause("reckless driving", "தலைக்கேறிய போதையால் விபத்து") == "drunk driving" and d.true_cause("metro rail work", "Metro Rail construction") == "metro rail work" and d.true_cause("protest", "protest by staff") == "protest"
assert not d.is_cause("sewage water accumulation", "waterlogging") and d.is_cause("heavy rain", "waterlogging") and not d.is_cause("potholes", "pothole")
c = d.cause_in("4 trains were cancelled because of railway work at Renigunta station.", [{"text": "x", "url": "u", "source": "news"}], [TR])
assert c["text"].startswith("railway work") and "பணிகள்" in c["quote"] and d.cause_in("4 trains were cancelled because of a strike.", [{"text": "x", "url": "u", "source": "news"}], [TR]) is None

# ---- one request for several incidents, asked again only when the reports change
con.execute("DELETE FROM incidents"); con.execute("DELETE FROM incident_reports"); con.execute("DELETE FROM incident_days"); articles.own_link = lambda r: None
i = make([T + " on December 28 - DT Next."], "accident", "Sriperumbudur"); asked = []
def ai(con, prompt): asked.append(prompt); return {"items": [{"id": 1, "road": named("Made Up Road"), "cause": {"text": "rash driving", "quote": "rash driving"}, "time": "at noon", "en": en, "ta": ta}]}
p.llm_json = ai; d._wait["until"] = 0
assert d.run(con) == 1 and d.run(con) == 0 and len(asked) == 1
v = view(i); assert v["en"] == en and v["ta"] == ta and v["why"] is None and v["road"] is None and v["when"]["time"] is None          # words that are in no report are dropped
con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, url, posted_at, relation, analysis) VALUES(?,'news','new','Bus crash: 40 hurt - The Hindu',?,?,'original','{}')", (i, G + "z", p.now_iso()))
con.commit(); d._wait["until"] = 0; assert d.run(con) == 1 and len(asked) == 2
con.execute("UPDATE incident_details SET sig='old'"); d._wait["until"] = 0; p.llm_json = lambda c, q: None; assert d.run(con) == 0 and view(i)["en"] == en and d._wait["until"] > 0     # no AI: the old text stays
con.execute("INSERT OR REPLACE INTO cursors VALUES('details_calls', ?)", (f"{p.today().isoformat()}|{d.PER_DAY}",)); d._wait["until"] = 0; p.llm_json = ai; assert d.run(con) == 0        # the day's share is used up

# a refused description gets one more try, with the reason
con.execute("DELETE FROM incident_details"); con.execute("DELETE FROM cursors WHERE source='details_calls'"); tries = []
p.llm_json = lambda c, q: tries.append(q) or {"items": [{"id": 1, "en": "99 people were hurt near Sriperumbudur.", "ta": "ஸ்ரீபெரும்புதூர் அருகே 99 பேர் காயம்."}]}
for _ in range(4): d._wait["until"] = 0; d.run(con)
assert len(tries) == 2 and "refused" not in tries[0] and "refused: a number that is in no report" in tries[1] and view(i)["en"] is None

# ---- articles: never through Google, robots.txt respected, a short extract kept, asked once
import importlib; importlib.reload(articles); d.articles = articles; got = []
class R: status_code, text = 200, "<html><body><article><p>" + "The flyover is closed for metro work until March. " * 60 + "</p></article></body></html>"
articles.requests = type("Q", (), {"get": staticmethod(lambda url, **k: got.append(url) or R())}); collectors.allowed = lambda u: "blocked" not in u
articles._feeds.update(at=9e12, items=[("DT Next", "adyar flyover closed for metro work", "https://www.dtnext.in/a"), ("The Hindu", "adyar flyover closed for metro work", "https://www.thehindu.com/b")])
r = {"source": "news", "text": "Adyar flyover closed for metro work - DT Next.", "url": G + "q"}
assert articles.own_link(r) == "https://www.dtnext.in/a" and articles.own_link({**r, "text": "Something else entirely happened - DT Next."}) is None
t = articles.start_of(con, r, "now"); assert "closed for metro work" in t and len(t) == articles.READ and got == ["https://www.dtnext.in/a"]
assert con.execute("SELECT length(extract), link FROM article_extracts WHERE status='ok'").fetchone()[:2] == (articles.KEEP, "https://www.dtnext.in/a")
b = {"source": "news", "text": "x", "url": "https://blocked.in/a"}; assert articles.start_of(con, b, "now") == "" == articles.start_of(con, b, "now") and len(got) == 1

# ---- the paper's own sitemap: found by place and kind of problem, accepted only when the headline is the same
day = p.today(); at = p.now_iso(); L = "https://www.dinakaran.com/news/"
articles.sitemap = lambda url: [(L + "chennai-city-bus-breaks-down-chengalpattu/", day.isoformat()), (L + "chengalpattu-bus-stand-opened/", day.isoformat()), (L + "cricket-final/", day.isoformat()), (L + "chengalpattu-bus-breakdown-old/", "2026-01-01")] if "dinakaran" in url else []
T1 = "செங்கல்பட்டில் பழுதாகி நின்ற சென்னை மாநகர பேருந்து"; pages = {L + "chennai-city-bus-breaks-down-chengalpattu/": f'<title>{T1}: முடங்கியது சாலை</title>', L + "chengalpattu-bus-stand-opened/": "<title>செங்கல்பட்டு பேருந்து நிலையம் திறப்பு</title>"}
opened = []; articles._page = lambda link: opened.append(link) or pages.get(link, "")
r = {"source": "news", "text": T1 + " - Dinakaran.", "url": G + "dk", "posted_at": at}; I2 = {"place": "Chengalpattu", "sub_category": "bus_breakdown", "category": "bus_delay"}
c = articles.candidates(r, I2); assert set(c) == set(pages), c
assert articles.find_page(r, I2) == L + "chennai-city-bus-breaks-down-chengalpattu/" and L + "cricket-final/" not in opened
assert articles.find_page({**r, "text": "செங்கல்பட்டில் பேருந்து கவிழ்ந்து மூவர் காயம் - Dinakaran."}, I2) is None                 # another story of the same town
assert articles._locs("<url><loc><![CDATA[https://x.in/a?b=1&amp;c=2]]></loc><lastmod>2026-12-28T10:00</lastmod></url>") == [("https://x.in/a?b=1&c=2", "2026-12-28")]
assert articles.tidy("உள்ளடக்கத்திற்கு செல்ல UPDATED : டிச 29, 2026 06:11 PM · 1 நிமிட வாசிப்பு அ நிறம் | அளவு திருவள்ளூர்: பஸ் நிலையம்") == "திருவள்ளூர்: பஸ் நிலையம்"

# ---- railway records need no AI
RR = "[Indian Railways exception, via RailRadar] Train "
rail = lambda t: d.railway_text([{"text": RR + t}])
assert rail("66070 Tiruchanur - Chennai Central Suburban MEMU (Tiruchanur to Chennai Central Suburban): cancelled. [Train is Cancelled]")[0] == "Train 66070 from Tiruchanur to Chennai Central Suburban is cancelled."
e, x = rail("12842 Coromandel Express (MGR Chennai Central to Howrah Jn): rescheduled. [Train is Rescheduled, Now it will start from Train Source: PURATCHI THALAIVAR DR. MGR CTL CHENNAI(MAS) at 09:00 30-Dec (02:00 hrs. late) (Tentative)]")
assert e == "Train 12842 from MGR Chennai Central to Howrah Jn starts from MGR Chennai Central at 09:00 on 30 December, 2 h late." and d.numbers(e) == d.numbers(x)
assert "does not run between Arakkonam Jn and Tiruchanur" in rail("66069 X (A to B): partially cancelled. [Train is Partially Cancelled from: ARAKKONAM JN(AJJ) to TIRUCHANUR(TCNR). Now it will terminate at Y]")[0]
assert rail("something else") == (None, None)

# ---- repeated problems: days with a new event, not articles
con.execute("DELETE FROM incidents"); con.execute("DELETE FROM incident_reports"); con.execute("DELETE FROM incident_days"); con.execute("DELETE FROM incident_details")
for ago in (1, 3, 6): make(["Jam in Adyar - DT Next.", "Traffic crawls in Adyar - The Hindu."], ago=ago)
make([f"Crash story {k} near Porur - Paper {k}." for k in range(9)], "accident", "Porur", ago=2)                     # one event, many articles
make(["Flyover closed in Guindy - DT Next."], "road_closed", "Guindy", ago=3); make(["Guindy flyover still closed - The Hindu."], "road_closed", "Guindy", ago=2)      # one closure, told twice
make(["Jam on GST Road - DT Next."], place="Meenambakkam", ago=2); make(["GST Road jammed - The Hindu."], place="Meenambakkam", ago=5)
g = a.api_repeated(); assert [(x["where"], x["days"], x["incidents"], x["sources"]) for x in g["groups"]] == [("Adyar", 3, 3, 2), ("GST Road", 2, 2, 2)], g
assert g["since"] == (p.report_today() - timedelta(days=6)).isoformat() and g["groups"][0]["last"] == (p.report_today() - timedelta(days=1)).isoformat()      # report days: just after midnight it is still the day before
tr_ = a.api_trends(); assert [(x["place"], x["days"]) for x in tr_["recurring"]] == [("Adyar", 3), ("GST Road", 2)]      # the Briefing shows the same list
assert "Meenambakkam" not in [x["place"] for x in p.locality_stats(con)] and "Adyar" in [x["place"] for x in p.locality_stats(con)]
assert repeated.groups(con, upto=(p.today() - timedelta(days=6)).isoformat())["groups"] == []
print("details ok")
