"""A person's report near a data-feed incident, posts read a day late, and Tamil place names."""
import os, tempfile
from datetime import datetime, timedelta, timezone
import pipeline as p

for text, place in [("சென்னை அடையாறு மேம்பாலம் இன்று மூடல்", "Adyar"), ("அடையார் மேம்பாலம் மூடல்", "Adyar"), ("போரூரில் விபத்து", "Porur"),
                    ("ஆவடியில் ரயில் தாமதம்", "Avadi"), ("கிண்டியில் நெரிசல்", "Guindy"), ("தி நகர் சாலை", "T Nagar"), ("தாம்பரத்தில் ரயில் தடம் புரண்டது", "Tambaram"), ("மாதவரத்தில் விபத்து", "Madhavaram")]:
    m = p.GAZ.match(text, fuzzy=False); assert m and m["name"] == place, (text, m and m["name"])
for x in p.GAZ.places:                                              # every name in the list finds a place
    for a in x["aliases"]: assert p.GAZ.match(f"near {a} today", fuzzy=False), a
assert p.GAZ.match("கிண்டல் வீடியோ", fuzzy=False) is None              # "teasing" is not Guindy
assert p.GAZ.match("Thillai Ganga Nagar subway") is None            # was read as Anna Nagar
assert p.GAZ.match("Anna Nagr")["name"] == "Anna Nagar" and p.GAZ.match("velachary")["name"] == "Velachery"

p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db()
now = datetime.now(timezone.utc).replace(microsecond=0); ago = lambda h: (now - timedelta(hours=h)).isoformat()
def fuse(src, sid, cat, text, h, lat=13.0012, lon=80.2565, place="Adyar", r=1000):
    return p.fuse(con, {"source": src, "source_id": sid, "text": text, "author_hash": sid, "posted_at": ago(h), "url": ""},
                  {"category": cat, "summary": text, "evidence": {}, "status": "ongoing"}, place, lat, lon, r)[0]
row = lambda i: tuple(con.execute("SELECT category, summary, place, n_reports FROM incidents WHERE id=?", (i,)).fetchone())

jam = fuse("railway", "t1", "congestion", "[jam] Stationary traffic", 5, 13.0010, 80.2560, r=600)
shut = fuse("railway", "t2", "road_blocked", "[road closed] Bridge closed", 4.8, 13.0060, 80.2570, r=600)
assert jam == shut or row(shut)[0] == "road_blocked"
got = fuse("news", "n1", "road_blocked", "Adyar flyover closed for metro work", 6)
assert row(got)[:3] == ("road_blocked", "Adyar flyover closed for metro work", "Adyar"), row(got)   # not "[jam] ..."
assert fuse("news", "n2", "road_blocked", "Flyover at Adyar shut, take other roads", 9) == got       # later reports find the same one

assert con.execute("SELECT first_seen FROM incidents WHERE id=?", (got,)).fetchone()[0] == ago(9)      # an earlier post read later moves the start

jam2 = fuse("railway", "t3", "congestion", "[jam] Queuing traffic", 2, 13.08, 80.27, "Chennai Central", 600)
old = fuse("news", "n3", "accident", "Accident near Central", 22, 13.08, 80.27, "Chennai Central")
assert old != jam2 and row(jam2)[0] == "congestion"                 # yesterday's accident is not today's jam

shut2 = fuse("railway", "t4", "road_blocked", "[road closed] Closed", 1, 12.9, 80.1, "Tambaram", 600)
fuse("news", "n4", "congestion", "Slow traffic at Tambaram", 1, 12.9, 80.1, "Tambaram")
assert row(shut2)[0] == "road_blocked"                              # a milder report does not downgrade a closure
print("fusion people ok")
