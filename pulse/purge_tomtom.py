"""
Remove everything that came from TomTom from the database. Its terms (11.4, 11.6.1) forbid keeping it.

    python purge_tomtom.py              dry run: counts only, changes nothing
    python purge_tomtom.py --delete     deletes, after making a backup in backups/ (stop the server first)

Incidents that only TomTom reported are deleted. Incidents that people or other sources also reported stay: they lose TomTom's reports,
and their times, position, counts, severity and verification are worked out again from what is left.
"""
import json, os, sqlite3, sys
from datetime import datetime
import pipeline as p

HAS = "EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id AND r.source{} 'tomtom')"
DEPENDENT = ("claim_checks", "status_log", "evidence_log", "interactions", "review_actions")


def find(con):
    only = [r[0] for r in con.execute(f"SELECT i.id FROM incidents i WHERE {HAS.format('=')} AND NOT {HAS.format('!=')}")]
    mixed = [r[0] for r in con.execute(f"SELECT i.id FROM incidents i WHERE {HAS.format('=')} AND {HAS.format('!=')}")]
    text = "lower(COALESCE({}, '')) LIKE '%tomtom%'"
    checks = [r[0] for r in con.execute("SELECT DISTINCT incident_id FROM claim_checks WHERE " + " OR ".join(text.format(c) for c in ("supporting", "contradicting", "note", "claimed")))]
    fields = [r[0] for r in con.execute("SELECT id FROM incidents WHERE " + " OR ".join(text.format(c) for c in ("evidence", "verify_reason", "status_note", "summary")))]
    # saved answers do not say which prompt they belong to, so every saved verification answer goes: any of them may have read a TomTom item
    cache = [r["key"] for r in con.execute("SELECT key, value FROM llm_cache") if "tomtom" in r["value"].lower() or "claims" in json.loads(r["value"])]
    marks = ",".join("?" * len(only))
    kept = lambda ids: sorted(set(ids) - set(only))
    return {"only": only, "mixed": mixed, "recheck": kept(mixed + checks + fields), "cache": cache,
            "notes": [r[0] for r in con.execute("SELECT rowid FROM status_log WHERE " + text.format("note"))],
            "raw_posts": con.execute("SELECT count(*) FROM raw_posts WHERE source='tomtom'").fetchone()[0],
            "incident_reports": con.execute("SELECT count(*) FROM incident_reports WHERE source='tomtom'").fetchone()[0],
            "dependent": {t: con.execute(f"SELECT count(*) FROM {t} WHERE incident_id IN ({marks})", only).fetchone()[0] for t in DEPENDENT},
            "checks": checks, "fields": kept(fields)}


def show(con, f):
    name = lambda i: "#%d %s at %s" % tuple(con.execute("SELECT id, category, place FROM incidents WHERE id=?", (i,)).fetchone())
    left = con.execute("SELECT count(*) FROM incidents").fetchone()[0] - len(f["only"])
    print(f"Delete {f['raw_posts']} TomTom rows from raw_posts and {f['incident_reports']} from incident_reports")
    print(f"Delete {len(f['only'])} incidents that only TomTom reported ({left} stay), with their history: "
          + ", ".join(f"{n} {t}" for t, n in f["dependent"].items() if n))
    print(f"Keep and check again without TomTom: {', '.join(map(name, f['recheck'])) or 'none'}")
    print(f"  of these, {len(f['mixed'])} also had TomTom reports, {len(set(f['checks']) - set(f['only']))} quoted TomTom in a claim check, {len(f['fields'])} in a stored field")
    print(f"Delete {len(f['cache'])} saved AI verification answers (llm_cache) and {len(f['notes'])} status notes that name TomTom")


def rebuild(con, i):
    """Work an incident out again from the reports that are left."""
    first = last = None
    for r in con.execute("SELECT posted_at, analysis FROM incident_reports WHERE incident_id=? AND source != 'tomtom'", (i,)):
        t = p.parse_time(r["posted_at"]) - p.timedelta(minutes=json.loads(r["analysis"] or "{}").get("minutes_ago") or 0)
        first, last = min(first or t, t), max(last or t, t)
    inc = con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone()
    if not first:                                       # merged into another one, so its reports moved there: only the quotes are left to remove
        con.execute("UPDATE incidents SET evidence='[]', verify_reason=NULL, status_note='' WHERE id=?", (i,))
        con.execute("DELETE FROM claim_checks WHERE incident_id=?", (i,))
        return
    if any(p.parse_time(r[0]) == p.parse_time(inc["first_seen"]) for r in con.execute("SELECT posted_at FROM incident_reports WHERE incident_id=? AND source != 'tomtom'", (i,))):
        first = p.parse_time(inc["first_seen"])         # the stored start is one of its own reports: an earlier notice may only have announced it
    g = next((x for x in p.GAZ.places if x["name"] == inc["place"]), None)       # TomTom may have placed it: use the place's own position
    con.execute("UPDATE incidents SET first_seen=?, last_seen=?, lat=?, lon=?, radius_m=?, peak_severity=0, evidence='[]', verify_reason=NULL, status_note='', "
                "verification='pending', verified_n=NULL, verify_confidence=NULL, completeness=NULL WHERE id=?",
                (first.isoformat(), last.isoformat(), g["lat"] if g else inc["lat"], g["lon"] if g else inc["lon"], g["radius_m"] if g else inc["radius_m"], i))
    con.execute("DELETE FROM claim_checks WHERE incident_id=?", (i,)); con.execute("DELETE FROM evidence_log WHERE incident_id=?", (i,))
    p.recount(con, i); p.refresh_status(con, i); p.rescore(con, i)


def delete(con, f, verify=True):
    con.execute("PRAGMA secure_delete=ON")
    for t in ("raw_posts", "incident_reports"):
        con.execute(f"DELETE FROM {t} WHERE source='tomtom'")
    con.executemany("DELETE FROM llm_cache WHERE key=?", [(k,) for k in f["cache"]])
    con.executemany("DELETE FROM status_log WHERE rowid=?", [(k,) for k in f["notes"]])
    for i in f["only"]:
        for t in DEPENDENT:
            con.execute(f"DELETE FROM {t} WHERE incident_id=?", (i,))
        con.execute("DELETE FROM incidents WHERE id=?", (i,))
    for i in f["recheck"]:
        rebuild(con, i)
    con.commit()
    for i in f["recheck"] if verify else ():
        inc = con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone()
        if inc["review_status"] == "merged":
            continue
        if con.execute("SELECT 1 FROM incident_reports WHERE incident_id=? AND source != 'railway'", (i,)).fetchone():
            p.verify(con, dict(inc))
        else:
            p.mark_feed_only(con, i)
        con.commit()
    con.execute("VACUUM")                               # deleted rows must not stay readable in the file
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def backup():
    os.makedirs(os.path.join(p.HERE, "backups"), exist_ok=True)
    path = os.path.join(p.HERE, "backups", f"pulse_{datetime.now():%Y-%m-%d_%H%M}_before_purge.db")
    a, b = sqlite3.connect(p.DB), sqlite3.connect(path)
    a.backup(b); ok = b.execute("PRAGMA integrity_check").fetchone()[0]; a.close(); b.close()
    assert ok == "ok", ok
    return path


if __name__ == "__main__":
    con = p.db(); f = find(con); show(con, f)
    if "--delete" not in sys.argv:
        print("Dry run: nothing was changed. Add --delete to do it.")
    else:
        print("Backup:", backup()); delete(con, f); f = find(con)
        print("Left over:", f["raw_posts"], f["incident_reports"], len(f["mixed"]), len(f["checks"]), len(f["fields"]), len(f["notes"]))
