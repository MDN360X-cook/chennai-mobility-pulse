"""
SYNTHETIC demo history for the Analytics page, heatmap and hotspots.   NOT real data.

    python seed_demo.py            add ~2 weeks of sample incidents (re-running replaces the previous sample)
    python seed_demo.py --clear    remove every sample row again

Everything it writes is marked:  report source = "demo",  report text starts "[DEMO DATA]",  incident summary
starts "[DEMO]".  All sample incidents are dated at least 4 hours in the past, so none appears as a live incident.
Real rows are never touched.  Never present these numbers as real city data.
"""
import sys, json, math, random, hashlib
from datetime import datetime, timezone, timedelta
import pipeline as p

DAYS = 14
# (place, category, [days ago on which an incident happened])  - deliberately recurring, with a rain-driven rise
PLAN = [
    ("Velachery", "waterlogging", [0, 1, 2, 4, 5, 8, 9]),
    ("Adyar", "waterlogging", [1, 2, 5]),
    ("Tambaram", "congestion", [0, 2, 3, 6, 7, 9, 10, 12]),
    ("Perungudi", "congestion", [0, 1, 3, 7, 8]),
    ("Guindy", "accident", [1, 5, 10]),
    ("Guindy", "congestion", [0, 4, 8, 11]),
    ("Koyambedu", "bus_delay", [0, 3, 6, 9]),
    ("Koyambedu", "overcrowding", [2, 7]),
    ("T Nagar", "pedestrian", [3, 6, 10]),
    ("T Nagar", "congestion", [1, 5]),
    ("Porur", "road_damage", [2, 9]),
    ("Porur", "congestion", [4]),
    ("Chennai Central", "metro_disruption", [5]),
    ("Chennai Central", "overcrowding", [4, 11]),
    ("Mylapore", "road_blocked", [8]),
    ("Anna Nagar", "road_blocked", [10]),
    ("Anna Nagar", "accident", [6]),
]
PHRASES = {
    "waterlogging": "water standing on the road, vehicles slowing down",
    "congestion": "heavy traffic, vehicles barely moving",
    "accident": "collision, one lane blocked",
    "bus_delay": "buses not arriving for a long time",
    "overcrowding": "bus very crowded, people hanging from the doors",
    "pedestrian": "footpath blocked, people walking on the road",
    "road_damage": "large pothole, two-wheelers swerving",
    "metro_disruption": "metro service delayed near the station",
    "road_blocked": "road closed, traffic diverted",
}


def clear(con):
    ids = [r[0] for r in con.execute("SELECT id FROM incidents WHERE summary LIKE '[DEMO]%'")]
    for i in ids:
        for tbl in ("incident_reports", "evidence_log", "claim_checks", "status_log"):
            con.execute(f"DELETE FROM {tbl} WHERE incident_id=?", (i,))
        con.execute("DELETE FROM incidents WHERE id=?", (i,))
    con.execute("DELETE FROM incident_reports WHERE source='demo'")
    con.commit()
    return len(ids)


def seed(con, days=DAYS, seed_value=42):
    rng = random.Random(seed_value)
    clear(con)
    now = datetime.now(timezone.utc)
    gaz = {x["name"]: x for x in p.GAZ.places}
    made = 0
    for place, cat, offsets in PLAN:
        g = gaz[place]
        for d in offsets:
            if d >= days:
                continue
            start = now - timedelta(days=d, hours=rng.randint(2, 15), minutes=rng.randint(0, 59))
            if d == 0:                                    # keep today's sample out of the live window
                start = min(start, now - timedelta(hours=4, minutes=rng.randint(0, 120)))
            end = start + timedelta(minutes=rng.randint(20, 150))
            n_reports = rng.choice([1, 1, 2, 2, 3, 4, 5])
            n_ind = max(1, min(n_reports, rng.choice([1, 2, 2, 3, 4])))
            ver = "agency_confirmed" if rng.random() < 0.08 else "corroborated" if n_ind >= 2 else "unverified"
            flags = {"road_blocked": cat in ("accident", "road_blocked") or rng.random() < 0.15,
                     "vehicles_stuck": cat in ("congestion", "waterlogging") and rng.random() < 0.6,
                     "injury": cat == "accident" and rng.random() < 0.4}
            status = "potentially_resolved" if d == 0 else "resolved"
            lat = g["lat"] + rng.uniform(-0.002, 0.002)
            lon = g["lon"] + rng.uniform(-0.002, 0.002)
            cur = con.execute(
                "INSERT INTO incidents(category, place, lat, lon, radius_m, first_seen, last_seen, n_reports, n_sources, "
                "n_independent, authority, verification, verify_confidence, verify_reason, flags, summary, status, "
                "status_note, resolved_at, language, completeness, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (cat, place, lat, lon, g["radius_m"], start.isoformat(), end.isoformat(), n_reports, n_ind, n_ind,
                 p.authority_of(p.tx.FROM_OLD.get(cat)), ver, round(rng.uniform(0.5, 0.9), 2) if ver != "unverified" else 0.3,
                 "Sample data for demonstration", json.dumps(flags), f"[DEMO] {place}: {PHRASES[cat]}", status,
                 "sample data", (end + timedelta(minutes=45)).isoformat() if status == "resolved" else None,
                 rng.choice(["english", "english", "tanglish", "tamil"]), None, p.now_iso()))
            inc_id = cur.lastrowid
            for k in range(n_reports):
                posted = start + (end - start) * (k / max(1, n_reports))
                rel = "original" if k < n_ind else "copy"
                con.execute(
                    "INSERT INTO incident_reports(incident_id, source, source_id, text, url, author_hash, posted_at, "
                    "image_url, analysis, relation, similarity) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (inc_id, "demo", f"demo-{inc_id}-{k}", f"[DEMO DATA] {place}: {PHRASES[cat]}", "",
                     hashlib.sha256(f"demo{inc_id}{k}".encode()).hexdigest()[:16], posted.isoformat(), None,
                     json.dumps({"status": "ongoing", "claims": {}, "summary": PHRASES[cat]}), rel,
                     100.0 if rel == "copy" else 0.0))
            p.rescore(con, inc_id)                        # same severity formula as real incidents
            made += 1
    con.commit()
    return made


if __name__ == "__main__":
    con = p.db()
    if "--clear" in sys.argv:
        print(f"Removed {clear(con)} sample incident(s).")
    else:
        print(f"Added {seed(con)} SYNTHETIC sample incidents (marked [DEMO]). Remove with: python seed_demo.py --clear")
