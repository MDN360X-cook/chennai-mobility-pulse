"""
Offline check of the Arctic Shift collector (no network, throwaway database):   python test_arctic.py
Covers: own subreddit takes every post, other subreddits only mobility posts, removed posts skipped, the same post seen by
both Reddit routes is stored once, the date cursor moves forward, and a 429 pauses the collector instead of retrying.
"""
import os, tempfile, time
import collectors as c


class Resp:
    def __init__(self, code, data=None, headers=None):
        self.status_code, self._d, self.headers = code, data, headers or {}

    def json(self):
        return {"data": self._d}


def post(i, title, sub, created, body="", **kw):
    return {"id": i, "title": title, "selftext": body, "author": "u" + i, "created_utc": created,
            "permalink": f"/r/{sub}/comments/{i}/x/", "url": kw.pop("url", f"https://www.reddit.com/r/{sub}/comments/{i}/"), **kw}


def demo():
    c.DB = os.path.join(tempfile.mkdtemp(), "t.db")
    c.time.sleep = lambda s: None
    now = int(time.time())
    feeds = {
        "chennai_greivance": [post("own1", "good morning everyone", "chennai_greivance", now - 600)],      # own sub: every post
        "Chennai": [post("c1", "Heavy traffic at Guindy right now", "Chennai", now - 500),
                    post("c2", "Best biryani in town", "Chennai", now - 400),                             # not mobility
                    post("c3", "Waterlogging near Velachery", "Chennai", now - 300, removed_by_category="moderator"),
                    post("c4", "Pothole on Adyar bridge", "Chennai", now - 200, body="[removed]",
                         url="https://i.redd.it/abc.jpg")],
        "chennaicity": [], "tamilnadu": [],
    }
    calls = []

    def fake(url, params=None, **k):
        calls.append(dict(params))
        return Resp(200, feeds[params["subreddit"]])
    c.requests.get = fake

    con = c.db()
    # the RSS route already stored c1 earlier, under the same id format
    c.save(con, "reddit", "t3_c1", "Heavy traffic at Guindy right now", "x", "t", "u"); con.commit()

    c.poll_arctic()
    rows = {r[0]: r for r in con.execute("SELECT source_id, text, image_url, url FROM raw_posts")}
    assert "t3_own1" in rows, "own subreddit must take every post"
    assert "t3_c2" not in rows, "non-mobility post from a public subreddit must be skipped"
    assert "t3_c3" not in rows, "removed posts must be skipped"
    assert "t3_c4" in rows and rows["t3_c4"][1] == "Pothole on Adyar bridge", "a [removed] body keeps the title only"
    assert rows["t3_c4"][2] == "https://i.redd.it/abc.jpg", "image link kept"
    assert rows["t3_c4"][3].startswith("https://www.reddit.com/r/Chennai/comments/c4"), "permalink becomes a full URL"
    assert con.execute("SELECT count(*) FROM raw_posts WHERE source_id='t3_c1'").fetchone()[0] == 1, "RSS + Arctic = one row"
    assert [p["subreddit"] for p in calls] == c.REDDIT_SUBS + c.CITY_SUBS, "one request per subreddit"

    # cursor moved to the newest post, so the next run asks only for newer ones
    assert int(c.get_cursor(con, "arctic:Chennai")) == now - 200
    calls.clear(); c.poll_arctic()
    assert next(p for p in calls if p["subreddit"] == "Chennai")["after"] == now - 200, "second run must use the cursor"
    assert con.execute("SELECT count(*) FROM raw_posts").fetchone()[0] == 3, "re-reading stores nothing twice"

    # 429 -> pause, no retry storm
    calls.clear()
    c.requests.get = lambda url, params=None, **k: (calls.append(1), Resp(429, headers={"x-ratelimit-reset": "30"}))[1]
    c.poll_arctic(); c.poll_arctic(); c.poll_arctic()
    assert len(calls) == 1, f"after a 429 only one request, got {len(calls)}"
    assert c._ar["wait"] >= 60

    # switch-off flag
    c._ar["until"] = 0; os.environ["ARCTIC_SHIFT"] = "0"; calls.clear(); c.poll_arctic()
    assert not calls, "ARCTIC_SHIFT=0 must disable it"
    print("ok")


if __name__ == "__main__":
    demo()
