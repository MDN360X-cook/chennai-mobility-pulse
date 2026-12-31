"""Offline checks (no network, no keys):  ../venv/Scripts/python.exe test_pipeline.py"""
import pipeline as p

def demo():
    p.ACTIVE_HOURS, p.QUIET_MIN = 3, 60            # these checks were written for the 3 h window; test_daily.py covers 24 h
    assert p.detect_language("Velachery la semma traffic") == "tanglish"
    assert p.detect_language("கிண்டி அருகே விபத்து") == "tamil"
    assert p.detect_language("accident near கிண்டி flyover") == "mixed"
    assert p.detect_language("Accident at Guindy flyover") == "english"
    n = p.normalize({"is_mobility": True, "language": "tamil"}, "thanni nikkudhu")     # LLM says tamil, text is Latin
    assert n["language"] == "tanglish" and n["status"] == "ongoing" and n["relevance"] == 1.0
    assert p.normalize({"is_mobility": False}, "lol")["relevance"] == 0.0
    assert p.normalize({}, "accident cleared now")["status"] == "resolved"
    assert p.normalize({"status": "unknown"}, "vandi stuck, thanni nikkudhu")["status"] == "ongoing"
    assert p.normalize({"status": "unknown"}, "some road")["status"] == "unknown"
    assert p.GAZ.match("வேளச்சேரி தண்ணீர்")["name"] == "Velachery"
    assert p.GAZ.match("Heavy traffic near the station") is None
    # source independence: 10 posts are not 10 confirmations
    import tempfile, os
    p.DB = os.path.join(tempfile.mkdtemp(), "t.db")
    con = p.db()
    inc = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen) "
                      "VALUES('waterlogging','Velachery',12.98,80.21,800,'x','x')").lastrowid
    def add(author, text, image=None):
        post = {"author_hash": author, "text": text, "image_url": image, "source": "reddit"}
        rel, sim = p.classify_report(con, inc, post)
        con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, image_url, relation) "
                    "VALUES(?,?,?,?,?,?,?)", (inc, "reddit", text + author, text, author, image, rel))
        return rel
    assert add("a", "Velachery waterlogging, vehicle stuck near bus stand") == "original"
    assert add("b", "Velachery waterlogging,vehicle stuck near bus stand!!") == "copy"     # reposted text
    assert add("a", "Water level rising now at Velachery main road") == "update"           # same author again
    assert add("c", "Buses not coming, Velachery flooded badly", "img1") == "original"     # independent wording
    assert add("d", "Totally different words about the flood", "img1") == "copy"           # same image reposted
    assert add("e", "Rapido cancelled my ride, road under water at Velachery") == "original"
    assert con.execute("SELECT count(*) FROM incident_reports WHERE relation='original'").fetchone()[0] == 3
    # ---- claim-level verification (LLM and outside sources stubbed)
    import json as _j
    def make_inc(reports):
        i = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen) "
                        "VALUES('waterlogging','Velachery',12.98,80.21,800,'2026-11-05T10:00:00','x')").lastrowid
        for k, (src, au, text, ana) in enumerate(reports):
            con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, relation, "
                        "analysis) VALUES(?,?,?,?,?,?,?)", (i, src, f"{i}-{k}", text, au, "original", _j.dumps(ana)))
        return dict(con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone())
    verdict = lambda i: con.execute("SELECT verification FROM incidents WHERE id=?", (i,)).fetchone()[0]
    two = [("reddit", "a", "Velachery waterlogging", {"summary": "waterlogging", "claims": {"cause": "rain"}}),
           ("mastodon", "b", "Velachery thanni nikkudhu", {"summary": "water standing", "claims": {}})]

    p.SOURCES = []
    p.llm_json = lambda c, pr: None
    inc = make_inc(two); p.verify(con, inc)                       # two independent authors, no LLM
    got = {r["claim"]: r["status"] for r in con.execute("SELECT claim, status FROM claim_checks WHERE incident_id=?", (inc["id"],))}
    assert got == {"issue": "supported", "location": "supported", "cause": "unverified"}, got
    row = con.execute("SELECT verification, completeness FROM incidents WHERE id=?", (inc["id"],)).fetchone()
    assert row["verification"] == "corroborated" and abs(row["completeness"] - 2 / 3) < 1e-6   # cause stays unverified

    inc = make_inc(two[:1]); p.verify(con, inc)                   # one report, nothing to compare
    assert verdict(inc["id"]) == "unverified"

    # the AI is asked only when the reports leave something open, so one of them now really says the opposite (B11, changed on purpose 31 Dec 2026)
    denied = [two[0], ("mastodon", "b", "Velachery road cleared, water gone", {"summary": "clear", "claims": {}})]
    p.llm_json = lambda c, pr: {"claims": {"issue": {"status": "contradicted", "confidence": 0.9,
                                "supporting": [], "contradicting": ["R2"], "quote": "Velachery road cleared", "note": "cleared"}}}
    inc = make_inc(denied); p.verify(con, inc)                       # one source says otherwise: a person decides (rule changed on purpose, 30 Dec 2026)
    assert verdict(inc["id"]) == "conflicting"
    p.llm_json = lambda c, pr: {"claims": {"issue": {"status": "contradicted", "confidence": 0.9,
                                "supporting": [], "contradicting": ["R2", "R3"], "quotes": {"R2": "Velachery road cleared", "R3": "all clear now"}, "note": "cleared"}}}
    inc = make_inc(denied + [("bluesky", "c", "Velachery all clear now", {"summary": "clear", "claims": {}})]); p.verify(con, inc)
    assert verdict(inc["id"]) == "rejected"                       # two different sources do

    class Official(p.EvidenceSource):
        name = "fake"
        def search(self, c, i):
            return [{"source": "official", "text": "GCTP advisory: waterlogging at Velachery, traffic diverted", "url": "u"}]
    ok = {"status": "supported", "confidence": 0.9, "supporting": ["E1"], "contradicting": [], "note": "x",
          "quote": "waterlogging at Velachery"}
    p.SOURCES = [Official()]
    p.llm_json = lambda c, pr: {"claims": {"issue": ok, "location": ok}}
    inc = make_inc(two[:1]); p.verify(con, inc)                   # an agency supports issue AND place
    assert verdict(inc["id"]) == "agency_confirmed"

    p.SOURCES = []                                                # a post never supports its own claim
    p.llm_json = lambda c, pr: {"claims": {"issue": dict(ok, supporting=["R1"])}}
    inc = make_inc([("reddit", "a", "Velachery waterlogging", {}), ("reddit", "a", "still rising here", {})]); p.verify(con, inc)
    assert verdict(inc["id"]) == "unverified"

    p.SOURCES = [Official()]                                      # a made-up quote is rejected
    p.llm_json = lambda c, pr: {"claims": {"issue": dict(ok, quote="flooded due to a cyclone"), "location": ok}}
    inc = make_inc(two[:1]); p.verify(con, inc)
    got = {r["claim"]: r["status"] for r in con.execute("SELECT claim, status FROM claim_checks WHERE incident_id=?", (inc["id"],))}
    assert got["issue"] == "unverified" and got["location"] == "supported", got
    s_ = lambda st, c=0.7, src=("reddit",): {"status": st, "confidence": c, "sources": list(src)}
    assert p.overall_status({"issue": s_("supported"), "location": s_("supported"),
                             "cause": s_("contradicted", 0.6)})[0] == "conflicting"   # one bad claim blocks 'corroborated'
    assert p.overall_status({"issue": s_("supported"), "location": s_("unverified")})[0] == "unverified"
    # ---- Phase C: time and impact intelligence
    from datetime import datetime, timezone, timedelta
    NOW = datetime.now(timezone.utc)
    mins = lambda m: (NOW - timedelta(minutes=m)).isoformat()
    assert p.freshness(mins(5))["label"] == "fresh" and p.freshness(mins(90))["label"] == "ageing" \
        and p.freshness(mins(150))["label"] == "stale"

    def inc_with(reports, place="Guindy", cat="accident"):
        i = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen) "
                        "VALUES(?,?,13.0,80.2,800,?,?)", (cat, place, mins(10), mins(1))).lastrowid
        for k, (src, au, ago, st) in enumerate(reports):
            con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, posted_at, "
                        "relation, analysis) VALUES(?,?,?,?,?,?,?,?)",
                        (i, src, f"c{i}-{k}", "t", au, mins(ago), "original", _j.dumps({"status": st})))
        return i
    status = lambda reps: p.incident_status(con, inc_with(reps))[0]
    assert status([("reddit", "a", 90, "ongoing")]) == "ongoing"                 # silence proves nothing while no fetch has run since
    con.execute("INSERT OR REPLACE INTO cursors VALUES('last_ok', ?)", (mins(0),))
    assert status([("reddit", "a", 10, "ongoing")]) == "ongoing"
    assert status([("reddit", "a", 90, "ongoing")]) == "potentially_resolved"                      # went quiet
    assert status([("reddit", "a", 40, "ongoing"), ("reddit", "b", 5, "resolved")]) == "potentially_resolved"   # one 'cleared'
    assert status([("reddit", "a", 40, "ongoing"), ("reddit", "b", 6, "resolved"),
                   ("citizen", "c", 5, "resolved")]) == "resolved"                                # two authors agree
    assert status([("reddit", "a", 40, "ongoing"), ("official", "o", 5, "resolved")]) == "resolved"   # an agency says so
    assert status([("reddit", "b", 20, "resolved"), ("reddit", "a", 3, "ongoing")]) == "ongoing"       # trouble came back
    assert "disagree" in p.incident_status(con, inc_with([("reddit", "b", 10, "resolved"), ("reddit", "a", 5, "ongoing")]))[1]
    assert p.incident_status(con, inc_with([("reddit", "a", 12, "ongoing"), ("reddit", "b", 8, "resolved"),
                                            ("citizen", "c", 5, "resolved")])) == ("resolved", "2 report(s) say it has cleared")
    sev = lambda i: con.execute("SELECT severity FROM incidents WHERE id=?", (i,)).fetchone()[0]
    big = inc_with([("reddit", "a", 5, "ongoing")], cat="congestion")
    con.execute("UPDATE incidents SET n_independent=5, flags=?, verification='corroborated', status='ongoing' WHERE id=?",
                (_j.dumps({"road_blocked": True, "injury": True}), big))
    p.rescore(con, big); before = sev(big)
    con.execute("UPDATE incidents SET status='resolved' WHERE id=?", (big,))
    p.rescore(con, big)
    assert sev(big) <= before - 40 and before >= 75, (before, sev(big))     # critical while open, much lower once cleared
    assert con.execute("SELECT peak_severity FROM incidents WHERE id=?", (big,)).fetchone()[0] >= 75   # history remembers the peak

    tr = lambda reps: p.trend(con, inc_with(reps))["label"]
    assert tr([("reddit", "a", 5, "ongoing"), ("reddit", "b", 10, "ongoing"), ("reddit", "c", 50, "ongoing")]) == "rising"
    assert tr([("reddit", "a", 50, "ongoing"), ("reddit", "b", 40, "ongoing"), ("reddit", "c", 5, "ongoing")]) == "fading"
    assert tr([("reddit", "a", 120, "ongoing")]) == "quiet"

    inc_with([("reddit", "a", 5, "ongoing"), ("reddit", "b", 9, "ongoing"), ("citizen", "c", 14, "ongoing"),
              ("mastodon", "d", 18, "ongoing")], place="Adyar")                                   # sudden burst
    inc_with([("reddit", "a", 5, "ongoing"), ("reddit", "b", 9, "ongoing")], place="Porur")       # only two: not a spike
    places = [e["place"] for e in p.emerging(con)]
    assert "Adyar" in places and "Porur" not in places, places

    for d in (1, 2, 3):
        con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen) "
                    "VALUES('waterlogging','Tambaram',12.9,80.1,800,?,?)", ((NOW - timedelta(days=d)).isoformat(),) * 2)
    assert p.recurrence(con, {"place": "Tambaram", "category": "waterlogging"})["days"] == 3

    assert p.impact_of({"road_blocked": True, "injury": True}, "accident")["level"] == "high"
    assert p.impact_of({}, "congestion")["level"] == "low"
    assert p.impact_of({"vehicles_stuck": True}, "bus_delay")["level"] == "moderate"

    post = lambda au, sid, text: {"source": "reddit", "source_id": sid, "text": text, "author_hash": au,
                                  "posted_at": p.now_iso(), "url": "", "image_url": None}
    ext = lambda cat, ev: {"category": cat, "summary": "s", "evidence": ev, "status": "ongoing"}
    i1, _ = p.fuse(con, post("x1", "e1", "Crash at Saidapet bridge"), ext("accident", {}), "Saidapet", 13.02, 80.22, 800)
    p.fuse(con, post("x2", "e2", "Saidapet bridge crash, someone is badly hurt"), ext("accident", {"injury": True}),
           "Saidapet", 13.02, 80.22, 800)
    assert "injury" in con.execute("SELECT escalation FROM incidents WHERE id=?", (i1,)).fetchone()[0]   # got worse

    old = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen) "
                      "VALUES('waterlogging','Velachery',12.9815,80.2180,800,?,?)", (mins(300), mins(300))).lastrowid
    con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, relation) "
                "VALUES(?,?,?,?,?,?)", (old, "reddit", "old1", "Heavy waterlogging at Velachery flyover, buses stuck", "z", "original"))
    i2, _ = p.fuse(con, post("n1", "n1", "Heavy waterlogging at Velachery flyover, buses stuck"),
                   ext("waterlogging", {}), "Velachery", 12.9815, 80.2180, 800)
    assert con.execute("SELECT recirculated FROM incidents WHERE id=?", (i2,)).fetchone()[0] == 1   # old wording, expired incident

    # ---- Phase D: spatial and historical intelligence
    def mk(place, cat, days_ago, lat, lon, sev=50, n_ind=1, ver="unverified"):
        t = NOW - timedelta(days=days_ago)
        i = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen, severity, "
                        "n_reports, n_independent, verification, status) VALUES(?,?,?,?,800,?,?,?,?,?,?,'ongoing')",
                        (cat, place, lat, lon, t.isoformat(), t.isoformat(), sev, n_ind, n_ind, ver)).lastrowid
        con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, posted_at, relation, "
                    "analysis) VALUES(?,?,?,?,?,?,?,?)", (i, "reddit", f"d{i}", "t", "z", t.isoformat(), "original", "{}"))
        return i
    mk("TestA", "waterlogging", 0, 20.0, 70.0, sev=60, n_ind=2, ver="corroborated")
    mk("TestA", "waterlogging", 1, 20.001, 70.001)
    mk("TestA", "accident", 2, 20.0005, 70.0005)
    mk("TestB", "congestion", 0, 20.5, 70.5)
    loc = {x["place"]: x for x in p.locality_stats(con, 30)}
    assert loc["TestA"]["incidents"] == 3 and loc["TestA"]["days_seen"] == 3 and loc["TestA"]["hotspot"]
    assert not loc["TestB"]["hotspot"] and loc["TestA"]["score"] > loc["TestB"]["score"]
    assert loc["TestA"]["top_category"] == "waterlogging"

    mk("ClusterA1", "congestion", 0, 21.0, 71.0)
    mk("ClusterA2", "accident", 0, 21.003, 71.003)                    # about 470 m away: same area
    mk("ClusterB", "congestion", 0, 22.0, 72.0)                       # far away: its own group
    gone = mk("ClusterGone", "accident", 0, 21.001, 71.001)
    con.execute("UPDATE incidents SET status='resolved' WHERE id=?", (gone,))   # cleared incidents are not clustered
    groups = {tuple(g["places"]): g for g in p.clusters(con, hours=6)}
    assert ("ClusterA1", "ClusterA2") in groups and groups[("ClusterA1", "ClusterA2")]["incidents"] == 2, groups.keys()
    assert ("ClusterB",) in groups and groups[("ClusterB",)]["incidents"] == 1

    assert [20.0, 70.0, 0.6] in p.heat_points(con, days=7)            # weight = severity / 100

    mk("TrendP", "pedestrian", 0, 23.0, 73.0)
    mk("TrendP", "pedestrian", 10, 23.0, 73.0)
    mk("TrendP", "pedestrian", 12, 23.0, 73.0)
    tt = p.trends_over_time(con, days=14)
    ped = {c["category"]: c for c in tt["category_change"]}["pedestrian"]
    assert len(tt["days"]) == 14 and tt["days"][-1]["incidents"] >= 1
    assert (ped["recent"], ped["previous"], ped["change_pct"]) == (1, 2, -50), ped

    top = {"severity": 80, "verification": "corroborated", "verify_confidence": 0.8, "status": "ongoing"}
    r_top = p.rank_score(top, "high", 1.0)
    assert p.rank_score(dict(top, status="resolved"), "high", 1.0) < r_top * 0.4          # cleared sinks
    assert p.rank_score(top, "high", 0.1) < r_top                                         # old fades
    assert p.rank_score(dict(top, verification="unverified"), "high", 1.0) < r_top        # trust counts

    # ---- authority review: the human decides, every action is audited, automation cannot undo it
    import review
    def rev(i, **kw):
        return con.execute("SELECT review_status, reviewed_by, verification, status, category, place, merged_into, "
                           "n_reports FROM incidents WHERE id=?", (i,)).fetchone()
    def refuses(fn, *a, **k):
        try:
            fn(*a, **k)
        except review.ReviewError:
            return True
        return False

    a = inc_with([("reddit", "r1", 20, "ongoing")], place="Mylapore", cat="congestion")
    assert refuses(review.act, con, a, "confirm", "")                           # a reviewer name is required
    assert refuses(review.act, con, a, "explode", "Priya")                      # unknown action
    assert refuses(review.act, con, 99999, "confirm", "Priya")                  # unknown incident
    review.act(con, a, "confirm", "Priya", "matches what I know")
    assert rev(a)["review_status"] == "confirmed" and rev(a)["reviewed_by"] == "Priya"
    base = {"severity": 50, "verification": "unverified", "status": "ongoing"}
    assert p.rank_score(dict(base, review_status="confirmed"), "low", 1.0) > p.rank_score(base, "low", 1.0)
    review.act(con, a, "keep_pending", "Priya", "wait for more reports")
    assert rev(a)["review_status"] == "pending"

    n_before = rev(a)["n_reports"]
    assert refuses(review.act, con, a, "reject", "Priya")                       # rejecting needs a reason
    review.act(con, a, "reject", "Priya", "duplicate of a known event")
    assert rev(a)["verification"] == "rejected" and rev(a)["review_status"] == "rejected"
    p.verify(con, dict(con.execute("SELECT * FROM incidents WHERE id=?", (a,)).fetchone()))
    assert rev(a)["verification"] == "rejected"                                 # re-verification must not undo it
    p.fuse(con, post("late1", "late1", "Mylapore jam again"), ext("congestion", {}), "Mylapore", 13.0, 80.2, 800)
    assert rev(a)["n_reports"] == n_before                                      # new posts do not join a rejected incident

    b = inc_with([("reddit", "r2", 20, "ongoing")], place="Mylapore", cat="congestion")
    review.act(con, b, "resolve", "Priya", "road reopened")
    assert rev(b)["status"] == "resolved" and rev(b)["review_status"] == "resolved"
    con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, posted_at, relation, "
                "analysis) VALUES(?,?,?,?,?,?,?,?)", (b, "reddit", "again", "t", "q", mins(1), "original", _j.dumps({"status": "ongoing"})))
    p.refresh_status(con, b)
    assert rev(b)["status"] == "resolved"                                       # new chatter does not silently reopen it

    c = inc_with([("reddit", "r3", 10, "ongoing")], place="Guindy", cat="congestion")
    assert refuses(review.act, con, c, "correct", "Priya")                      # nothing to correct
    assert refuses(review.act, con, c, "correct", "Priya", category="nonsense")
    assert refuses(review.act, con, c, "correct", "Priya", place="Atlantis")
    review.act(con, c, "correct", "Priya", "wrong place", category="accident", place="Adyar")
    row = rev(c)
    g_adyar = p.GAZ.match("Adyar")
    assert (row["category"], row["place"], row["verification"]) == ("accident", "Adyar", "pending")
    assert con.execute("SELECT lat, authority FROM incidents WHERE id=?", (c,)).fetchone()[0] == g_adyar["lat"]

    m1 = inc_with([("reddit", "m1", 15, "ongoing"), ("citizen", "m2", 12, "ongoing")], place="MergeTest", cat="congestion")
    m2 = inc_with([("mastodon", "m3", 9, "ongoing")], place="MergeTest", cat="congestion")
    assert refuses(review.act, con, m2, "merge", "Priya", merge_into=m2)        # into itself
    assert refuses(review.act, con, m2, "merge", "Priya", merge_into=a)         # into a rejected incident
    assert refuses(review.act, con, m2, "merge", "Priya")                       # a merge target is required
    m4 = inc_with([("mastodon", "m5", 9, "ongoing")], place="MergeTest", cat="congestion")
    review.act(con, m4, "merge", "Priya", "same event", merge_into=m1)
    assert rev(m1)["n_reports"] == 3 and rev(m4)["review_status"] == "merged" and rev(m4)["merged_into"] == m1
    assert refuses(review.act, con, m4, "confirm", "Priya")                     # a merged incident is a tombstone
    assert {x["place"]: x for x in p.locality_stats(con, 30)}["MergeTest"]["incidents"] == 2   # m1 + the unmerged m2

    log = review.history(con, a)
    assert [x["action"] for x in log] == ["reject", "keep_pending", "confirm"] and log[0]["actor"] == "Priya"
    assert "category" in review.history(con, c)[0]["details"]

    q_ok = inc_with([("reddit", "q1", 5, "ongoing")], place="Porur", cat="congestion")
    feed = con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen) "
                       "VALUES('congestion','Porur',13.04,80.15,500,?,?)", (mins(5), mins(1))).lastrowid
    con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, posted_at, relation) "
                "VALUES(?,?,?,?,?,?,?)", (feed, "tomtom", "tt-q", "[jam] x", "tomtom", mins(5), "original"))
    ids = review.queue_ids(con)
    assert q_ok in ids and feed not in ids and a not in ids and b not in ids and m4 not in ids   # decided / feed-only stay out
    assert review.why({"verification": "conflicting", "severity": 10})[0].startswith("Claims conflict")

    # ---- citizen messages: draft -> person approves -> SIMULATED send; never real, never to opted-out people
    import interact
    seq = [0]
    def mkinc(status="resolved", direction=None, place="Egmore", cat="congestion"):
        return con.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen, status, "
                           "direction, language) VALUES(?,?,13.07,80.26,600,?,?,?,?,'english')",
                           (cat, place, mins(30), mins(5), status, direction)).lastrowid
    def addrep(i, src, au, lang, rel="original"):
        seq[0] += 1
        con.execute("INSERT INTO incident_reports(incident_id, source, source_id, text, author_hash, posted_at, relation, "
                    "analysis) VALUES(?,?,?,?,?,?,?,?)", (i, src, f"m{seq[0]}", "t", au, mins(20), rel, _j.dumps({"language": lang})))
    def refuses_i(fn, *a, **k):
        try:
            fn(*a, **k)
        except interact.InteractionError:
            return True
        return False

    i1 = mkinc(status="ongoing")
    addrep(i1, "reddit", "aaaa11", "english")
    assert refuses_i(interact.draft_for_incident, con, i1, "resolution_notice", "Priya")   # not resolved: no false 'it cleared'
    con.execute("UPDATE incidents SET status='resolved' WHERE id=?", (i1,))
    for src, au, lang, rel in (("citizen", "bbbb22", "tanglish", "original"), ("mastodon", "cccc33", "tamil", "original"),
                               ("tomtom", "tomtom", "english", "original"), ("news", "nnnn44", "english", "original"),
                               ("reddit", "aaaa11", "english", "update"), ("reddit", "dddd55", "english", "copy")):
        addrep(i1, src, au, lang, rel)
    drafts = interact.draft_for_incident(con, i1, "resolution_notice", "Priya")
    assert sorted(d["language"] for d in drafts) == ["english", "tamil", "tanglish"]       # feeds/news skipped, no duplicates
    en = next(d for d in drafts if d["language"] == "english")
    assert all(w in en["draft_text"] for w in ("Egmore", "congestion", interact.SENDER, "STOP"))
    assert "Vanakkam" in next(d for d in drafts if d["language"] == "tanglish")["draft_text"]
    assert "வணக்கம்" in next(d for d in drafts if d["language"] == "tamil")["draft_text"]
    assert en["status"] == "awaiting_review" and en["reporter"] == "reporter #aaaa11"
    assert len(interact.draft_for_incident(con, i1, "resolution_notice", "Priya")) == 3
    assert con.execute("SELECT count(*) FROM interactions WHERE incident_id=?", (i1,)).fetchone()[0] == 3   # asking twice adds none

    assert refuses_i(interact.approve, con, en["id"], "")                                  # a person must approve
    sent = interact.approve(con, en["id"], "Priya", "Edited: the road is clear now. Reply STOP to opt out.")
    assert sent["status"] == "sent_simulated" and "SIMULATED" in sent["delivery"] and sent["draft_text"].startswith("Edited")
    assert sent["reviewed_by"] == "Priya" and refuses_i(interact.approve, con, en["id"], "Priya")   # cannot send twice
    ta = next(d for d in drafts if d["language"] == "tamil")
    assert interact.reject(con, ta["id"], "Priya", "not needed")["status"] == "rejected"
    tg = next(d for d in drafts if d["language"] == "tanglish")
    assert interact.opt_out(con, tg["author_ref"])["cancelled"] == 1 and interact.get(con, tg["id"])["status"] == "cancelled"
    assert refuses_i(interact.approve, con, tg["id"], "Priya")                             # STOP cancels what was waiting
    i2 = mkinc(status="resolved", place="Adyar")
    addrep(i2, "citizen", tg["author_ref"], "tanglish")
    assert refuses_i(interact.draft_for_incident, con, i2, "resolution_notice", "Priya")   # opted-out people are never drafted for

    i3 = mkinc(status="unknown", direction=None, place="Porur")
    addrep(i3, "reddit", "eeee66", "tanglish")
    f = interact.draft_for_incident(con, i3, "follow_up", "Priya")[0]
    assert "endha direction" in f["draft_text"] and f["language"] == "tanglish"           # one short question, their language
    i4 = mkinc(status="ongoing", direction="north", place="Saidapet")
    addrep(i4, "reddit", "ffff77", "english")
    assert refuses_i(interact.draft_for_incident, con, i4, "follow_up", "Priya")           # nothing missing: do not bother them
    assert not interact.eligibility(con, "tomtom", "x")["eligible"]
    assert "Reddit prohibits" in interact.eligibility(con, "reddit", "y")["reason"]

    # demo seed: synthetic, clearly marked, repeatable, removable, and invisible to the live map
    import seed_demo, tempfile as _tf, os as _os
    p.DB = _os.path.join(_tf.mkdtemp(), "seed.db")
    scon = p.db()
    scon.execute("INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen, summary) "
                 "VALUES('congestion','RealPlace',13.0,80.2,500,?,?,'a real incident')", (mins(5), mins(1)))
    n1 = seed_demo.seed(scon)
    assert n1 > 40 and seed_demo.seed(scon) == n1                                     # re-running replaces, not duplicates
    assert scon.execute("SELECT count(*) FROM incidents WHERE summary LIKE '[DEMO]%'").fetchone()[0] == n1
    assert scon.execute("SELECT count(*) FROM incident_reports WHERE source='demo' AND text NOT LIKE '[DEMO DATA]%'").fetchone()[0] == 0
    cutoff = (NOW - timedelta(hours=3)).isoformat()
    assert scon.execute("SELECT count(*) FROM incidents WHERE summary LIKE '[DEMO]%' AND last_seen > ?", (cutoff,)).fetchone()[0] == 0
    hot = {x["place"]: x for x in p.locality_stats(scon, 30)}
    assert hot["Velachery"]["hotspot"] and hot["Velachery"]["incidents"] == 7
    assert hot["Velachery"]["avg_severity"] >= 40                                     # peaks, not post-clearance scores
    wl = {c["category"]: c for c in p.trends_over_time(scon, 14)["category_change"]}["waterlogging"]
    assert wl["recent"] > wl["previous"]                                              # the sample shows a rain-driven rise
    assert seed_demo.clear(scon) == n1 and scon.execute("SELECT count(*) FROM incidents").fetchone()[0] == 1   # real row untouched
    p.DB = _os.path.join(_tf.mkdtemp(), "t.db"); p.db()

    # LLM outage: a post the crude rules reject is retried (3 times), not rejected for good
    p.llm_json = lambda c, pr: None
    con.execute("INSERT INTO raw_posts(source, source_id, text, author_hash, posted_at, fetched_at) "
                "VALUES('citizen','retry1','Velachery road is clear now, no water','z',?,?)", (p.now_iso(), p.now_iso()))
    con.commit()
    tries = []
    for _ in range(5):
        con.execute("UPDATE raw_posts SET next_try=NULL WHERE source_id='retry1'")   # pretend the wait has passed
        con.commit(); p.process_batch(con)
        tries.append(tuple(con.execute("SELECT llm_tries, processed FROM raw_posts WHERE source_id='retry1'").fetchone()))
    assert tries[:3] == [(1, 0), (2, 0), (3, 0)] and tries[3][1] == 1, tries            # then it is finally decided

    for t in ("Meenambakkam la vellam, vandi ellam nikkudhu", "தாம்பரத்தில் வெள்ளம், வாகனங்கள் நிற்கின்றன", "Adyar kuzhi romba mosam",
              "சென்னை அடையாறு மேம்பாலம் இன்று மூடல்", "சாலை மூடப்படும்"):
        assert p.MOBILITY_RE.search(t), t                         # Tanglish / Tamil posts reach the LLM
    assert not p.MOBILITY_RE.search("meenapakam la sewage smell varudhu")   # sanitation is out of scope
    # real posts misspell and split words: "plot hole" for pothole, "trafic", "acident"
    for t in ("Thousand lights la plot hole neraya iruku enna pannurmaga parunga", "Egmore trafic jam", "Velachery la acident aayiduchu"):
        assert p.MOBILITY_RE.search(t), t
    # a complaint that names a known Chennai place but has no keyword still reaches the LLM; chatter without a place does not
    assert p.PLACE_CUE_RE.search("Guindy la romba worst irukku") and p.GAZ.match("Guindy la romba worst irukku", fuzzy=False)
    assert not p.GAZ.match("good morning everyone, nice weather", fuzzy=False)
    assert p.GAZ.match("thousand lights la plot hole", fuzzy=False)["name"] == "Thousand Lights"
    # rain evidence: only when rain was recorded, only for a rain/water cause, for the hours before the report
    import weather
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    inc = {"category": "congestion", "cause": "rain", "summary": "", "first_seen": now, "last_seen": now, "lat": 13.1, "lon": 80.2}
    src = p.WeatherRain()
    real = weather.rain
    try:
        weather.rain = lambda la, lo, at=None: {"mm_3h": 0.4, "mm_6h": 1.1, "level": "rain"}
        assert src.search(None, inc) == []                               # 1.1 mm in 6 hours is too little to flood a road (B11: 2.5 mm, changed on purpose)
        weather.rain = lambda la, lo, at=None: {"mm_3h": 0.4, "mm_6h": 3.1, "level": "rain"}
        assert src.search(None, inc)[0]["source"] == "weather"
        assert src.search(None, {**inc, "cause": "accident", "category": "congestion"}) == []              # not a rain or water claim
        asked = []
        weather.rain = lambda la, lo, at=None: asked.append(at) or {"mm_3h": 0.4, "mm_6h": 3.1, "level": "rain", "to": at}
        assert src.search(None, {**inc, "first_seen": "2026-12-29T02:42:00+00:00"})[0]["time"] == "2026-12-29T02:42:00+00:00" == asked[0]    # not "now"
        weather.rain = lambda la, lo, at=None: {"mm_3h": 0, "mm_6h": 0, "level": "none"}
        assert src.search(None, inc) == []                                                                  # a dry model never contradicts a person
    finally:
        weather.rain = real
    # the rain-cause rule needs no AI judge
    saved = p.llm_json
    p.llm_json = lambda con, prompt: None
    try:
        inc2 = {"category": "congestion", "place": "X", "first_seen": "2026-01-01T00:00:00+00:00", "last_seen": "2026-01-01T00:00:00+00:00"}
        rep = [{"source": "news", "author_hash": "a", "text": "rain jam"}]
        ev = [{"source": "weather", "text": "1.1 mm of rain", "url": "x"}]
        cl = {"cause": [{"text": "rain", "source": "news", "author": "a"}]}
        assert p.check_claims(None, inc2, cl, rep, ev)["cause"]["status"] == "supported"
        cl2 = {"cause": [{"text": "a lorry breakdown", "source": "news", "author": "a"}]}
        assert p.check_claims(None, inc2, cl2, rep, ev)["cause"]["status"] != "supported"      # a different cause is not helped by rain
        assert p.check_claims(None, inc2, cl, rep, [])["cause"]["status"] != "supported"       # no weather evidence, no support
    finally:
        p.llm_json = saved
    print("ok")

if __name__ == "__main__":
    demo()
