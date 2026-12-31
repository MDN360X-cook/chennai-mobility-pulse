"""
Works out the severity of the stored incidents again with the B4 rule: damage and frequency, no longer how sure we are.
    python rescore_severity.py            shows what would change, and changes nothing
    python rescore_severity.py --apply    makes a backup, then changes it
Final dates keep the level they were closed with: a closed date never changes silently. Safe to run twice. No AI call.
"""
import json, os, sqlite3, sys
os.environ["NO_COLLECTORS"] = "1"
import pipeline as p, days, severity, action


def plan(con):
    out = []
    for i in con.execute("SELECT * FROM incidents WHERE COALESCE(review_status, 'pending') != 'merged' AND EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=incidents.id AND r.source != 'tomtom') ORDER BY id").fetchall():
        w = severity.work_out(con, i)
        if (i["severity"], i["severity_band"], i["peak_severity"]) != (w["now"], w["band"], w["score"]) and not action.level(con, i["id"]):
            out.append((i, w))
    return out


def main():
    con = p.db()
    if "--apply" in sys.argv:
        path = os.path.join(os.path.dirname(os.path.abspath(p.DB)), "backups", f"pulse_{p.datetime.now(p.IST):%Y-%m-%d_%H%M%S}_before_rescore_severity.db")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        b = sqlite3.connect(path); con.backup(b); b.close()
        print("Backup:", path)
    todo = plan(con)
    today = {r[0] for r in con.execute("SELECT incident_id FROM incident_days WHERE date >= date(?, '-8 days')", (p.report_today().isoformat(),))}
    moved = [(i, w) for i, w in todo if i["severity_band"] != w["band"]]
    print(f"{len(todo)} incidents get another number, {len(moved)} of them another level.")
    for i, w in moved:
        if i["id"] in today or "--all" in sys.argv:
            print(f"#{i['id']} {i['place']}: {i['severity_band']} {i['severity']} ({i['verification']}) -> {w['now']} {w['text']}")
    if "--apply" in sys.argv:
        for i, _ in todo:
            con.execute("UPDATE incidents SET peak_severity=NULL WHERE id=?", (i["id"],))
            p.rescore(con, i["id"])
            days.update_incident(con, i["id"])
        con.commit()
        print("Changed.")


if __name__ == "__main__":
    main()
