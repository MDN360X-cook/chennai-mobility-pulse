import json, os, tempfile
from datetime import datetime, timezone
import collectors as c

R = c._yt_rank
assert R("🔴LIVE | CM Vijay Ambasamudram Road Show | அம்பாசமுத்திரத்தில் முதலமைச்சர் விஜய் ரோடு ஷோ") is None
assert R("CM Vijay Road Show in Chennai") is None
assert R("Jammu Kashmir | வெண்போர்வையில் காஷ்மீர்... குவியும் சுற்றுலாப் பயணிகள்") is None
assert R("Elephant | சாலையில் யானை உலா வந்ததால் வாகன ஓட்டிகள் அச்சம்") is None
assert R("சென்னையில் போக்குவரத்து மாற்றம்! | News7 Tamil") == 0
assert R("#Breaking : ROAD CLOSED..") is None and R("#Breaking : ROAD CLOSED..", "Kathipara flyover shut for repairs in Chennai") == 0
assert R("Velachery traffic jam") == 0 and R("Chennai book fair opens") == 1
assert c._yt_intro("Guindy road closed today.\n\nSubscribe") == "Guindy road closed today." and c._yt_intro("Traffic in Adyar https://x.y #a") == "Traffic in Adyar"

# a busy rally day must not push the Chennai report out
c.DB = os.path.join(tempfile.mkdtemp(), "t.db"); os.environ["YT_API_KEY"] = "x"
now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def item(v, t, d=""): return {"snippet": {"title": t, "description": d, "publishedAt": now, "resourceId": {"videoId": v}}}
class Res:
    status_code = 200
    def json(self): return {"items": [item(f"r{i}", "CM Vijay Road Show LIVE") for i in range(20)] + [item("b", "Chennai book fair"),
                                      item("a", "சென்னையில் போக்குவரத்து மாற்றம்!", "Guindy Kathipara junction diversion today.\n\nSubscribe")]}
c._yt_get = lambda *a, **k: Res()
c.NEWS_CHANNELS = {"T": "UCx"}
c.find_yt_news_videos()
con = c.db()
rows = [r[0] for r in con.execute("SELECT text FROM raw_posts")]
assert rows == ["சென்னையில் போக்குவரத்து மாற்றம்!. " + ("Description: " if c.reading.ON else "") + "Guindy Kathipara junction diversion today. (T)"], rows
assert list(json.loads(c.get_cursor(con, "yt_news"))) == ["a", "b"]
for t in ("Chennai Street Food | Local Roadside Food", "Exploring the flavours of Chennai at Zaitoon, Mount Road!"):
    assert not c.YT_TROUBLE.search(t), t
assert c.YT_TROUBLE.search("Adyar flyover closed") and c.YT_TROUBLE.search("சென்னையில் போக்குவரத்து மாற்றம்")
print("youtube ok")
