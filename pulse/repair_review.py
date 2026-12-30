"""
Corrects the mistakes a person found in the stored incidents before the CUMTA review of 30 December 2026.

    python repair_review.py            dry run: applies the list to a temporary copy and shows before and after
    python repair_review.py --apply    backs up the database, then applies the list
    python repair_review.py --undo     puts the incidents back as they were before --apply

Every change goes through the normal review actions, so it is in the review history. An incident a person has already decided is skipped, and
running it twice changes nothing. No AI is called here; the changed incidents are marked as not checked.
"""
import json, os, sqlite3, sys, tempfile
import pipeline as p
import days, review

WHO = "Data repair, approved by the project owner"
STEPS = [
    (329, "merge", "Same closure of the Adyar flyover", dict(merge_into=36)),
    (338, "merge", "Same crash of two government buses; the video title says MTC, the text does not", dict(merge_into=287)),
    (352, "merge", "Same stopped Central to Arakkonam AC train", dict(merge_into=351)),
    (295, "merge", "The derailment was on 24 December; Google News gave the Dinamalar page a new date", dict(merge_into=348)),
    (334, "reject", "Old news: the LiveChennai article is about the Vinayagar Chaturthi holidays, 15 September 2026", {}),
    (243, "reject", "Progress of metro construction, not a problem", {}),
    (339, "reject", "A comment about how bus drivers drive, not a report of a delay", {}),
    (160, "reject", "A comment that expects more traffic, not a report of it", {}),
    (382, "correct", "The headline says heavy drunkenness, not a head injury", dict(facts={"cause": "drunk driving", "summary": "Accident in Tambaram caused by drunk driving", "injury": False})),
    (371, "correct", "Yard work that changes night trains, not a signal fault", dict(category="suburban_line_block")),
]
IDS = sorted({s[0] for s in STEPS} | {s[3]["merge_into"] for s in STEPS if "merge_into" in s[3]})
UNDO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backups", "repair_review_undo.json")
KEYED = {"incidents": "id", "incident_days": "incident_id", "claim_checks": "incident_id", "planned_events": "incident_id"}
IN = "(" + ",".join(map(str, IDS)) + ")"

def show(con):
    for r in con.execute(f"SELECT * FROM incidents WHERE id IN {IN} ORDER BY id"):
        dates = [x[0][5:] for x in con.execute("SELECT date FROM incident_days WHERE incident_id=? ORDER BY date", (r["id"],))]
        yield r["id"], (f"{r['sub_category']}, {r['place']}, {r['n_reports']} reports, {r['severity_band']} {r['severity']}, {r['verification']}, "
                        f"cause: {r['cause'] or '-'}, dates: {' '.join(dates) or 'none'}, {r['review_status']}" + (f" into #{r['merged_into']}" if r["merged_into"] else ""))

def snapshot(con):
    snap = {t: [dict(r) for r in con.execute(f"SELECT * FROM {t} WHERE {k} IN {IN}")] for t, k in KEYED.items()}
    snap["reports"] = [list(r) for r in con.execute(f"SELECT incident_id, relation, source, source_id FROM incident_reports WHERE incident_id IN {IN}")]
    return snap

def ready(con, step):
    """Only an incident as the AI left it: nothing a person has decided is changed."""
    ids = [step[0]] + ([step[3]["merge_into"]] if "merge_into" in step[3] else [])
    for i in ids:
        r = con.execute("SELECT review_status, reviewed_by FROM incidents WHERE id=?", (i,)).fetchone()
        if not r or r["review_status"] not in (None, "pending") or r["reviewed_by"] not in (None, WHO):
            return False
    done = con.execute("SELECT 1 FROM review_actions a WHERE incident_id=? AND actor=? AND id > COALESCE((SELECT max(id) FROM review_actions WHERE actor=? AND action='undo'), 0)",
                       (step[0], WHO, WHO)).fetchone()
    return not done

def run(con):
    n = 0
    for step in STEPS:
        inc_id, action, reason, more = step
        if not ready(con, step):
            print(f"  skipped #{inc_id}: already done, or decided by a person")
            continue
        review.act(con, inc_id, action, WHO, reason, **more)
        n += 1
        for i in (inc_id, more.get("merge_into")):
            if i:
                days.update_incident(con, i)
    con.commit()
    return n

def undo(con, snap):
    for t, k in KEYED.items():
        con.execute(f"DELETE FROM {t} WHERE {k} IN {IN}")
        for r in snap[t]:
            con.execute(f"INSERT OR REPLACE INTO {t}({', '.join(r)}) VALUES({','.join('?' * len(r))})", tuple(r.values()))
    con.executemany("UPDATE incident_reports SET incident_id=?, relation=? WHERE source=? AND source_id=?", snap["reports"])
    for i in IDS:
        p.recount(con, i)                       # a report that arrived in between stays and is counted
        review._log(con, i, WHO, "undo", None, None, "The repair before the review was undone")
    for (d,) in con.execute("SELECT date FROM day_records").fetchall():
        days.retotal(con, d)
    con.commit()

def copy_to(con, path):
    dst = sqlite3.connect(path)
    con.backup(dst); dst.close()

def main(arg=""):
    live = p.DB
    con = p.db()
    if arg == "--undo":
        with open(UNDO, encoding="utf-8") as f:
            undo(con, json.load(f))
        os.replace(UNDO, UNDO + ".done")
        return print("Undone.")
    if arg == "--apply":
        os.makedirs(os.path.dirname(UNDO), exist_ok=True)
        name = os.path.join(os.path.dirname(UNDO), f"pulse_{p.now_iso()[:19].replace(':', '')}_before_review_repair.db")
        copy_to(con, name)
        print("Backup:", name)
        if not os.path.exists(UNDO):
            with open(UNDO, "w", encoding="utf-8") as f:
                json.dump(snapshot(con), f, ensure_ascii=False)
    else:
        path = os.path.join(tempfile.mkdtemp(), "copy.db")
        copy_to(con, path); con.close()
        p.DB = path; con = p.db(); p.DB = live
        print("DRY RUN on a copy. Nothing in the real database changes.")
    before = dict(show(con))
    n = run(con)
    for i, now in show(con):
        print(f"#{i}\n   before: {before[i]}" + (f"\n   after:  {now}" if now != before[i] else "\n   no change"))
        for s in STEPS:
            if s[0] == i: print("   why:    " + s[2])
    print(f"{n} of {len(STEPS)} changes")
    return con

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
