"""
Once, on 31 December 2026 (step B2b): a day's main list holds only what was reported that day. This takes the other days out of the stored lists.
It touches only incident_days, never an incident or a report, and writes every change into day_log. Safe to run twice.

    python move_to_reported.py 2026-12-23 2026-12-31            show
    python move_to_reported.py 2026-12-23 2026-12-31 --apply    change (stop the server first; makes a backup)
"""
import os, sqlite3, sys
from datetime import datetime
import pipeline as p, days, taxonomy as tx

ENDS = ("reopened", "cleared")


def plan(con, first, last):
    """-> [(incident, date, row now, row wanted)] where the list changes, or the day is the one on which it ended or began again."""
    out, today = [], p.report_today()
    for inc in con.execute("SELECT * FROM incidents ORDER BY id").fetchall():
        have = {r["date"]: dict(r) for r in con.execute("SELECT * FROM incident_days WHERE incident_id=?", (inc["id"],))}
        want = days.rows_for(con, inc, today)
        if not want:
            continue                                     # rejected or merged: a reviewer's decision, not this rule
        for d in sorted(x for x in set(want) | set(have) if first <= x <= last):
            a, b = have.get(d), want.get(d)
            if not a or not b or a["state"] != b["state"] and b["state"] in ENDS + ("new",) or a["day_no"] != b["day_no"]:
                out.append((inc, d, a, b))
    return out


def apply(con, first, last):
    n = 0
    for inc, d, a, b in plan(con, first, last):
        name = f"{tx.label(inc['sub_category'])}, {inc['place']}"
        if b is None:
            con.execute("DELETE FROM incident_days WHERE incident_id=? AND date=?", (inc["id"], d))
            note = f"{name}: taken out of this day's list, nobody reported it on this day"
        elif a is None:
            days._put(con, inc["id"], d, b, None)
            note = f"{name}: listed on this day, when it was reported"
        else:                                            # how it looked on that day stays
            keep = ("state", "day_no") + (("status",) if b["state"] in ENDS else ())
            days._put(con, inc["id"], d, {**{k: a[k] for k in b}, **{k: b[k] for k in keep}}, a["added_at"])
            note = f"{name}: {a['state']} -> {b['state']}"
        days._log(con, d, inc["id"], "day_rule", note)
        days.retotal(con, d)
        n += 1
    con.commit()
    return n


if __name__ == "__main__":
    first, last = sys.argv[1:3]
    con = p.db(); days.init(con)
    counted = {r[0] for r in con.execute("SELECT i.id FROM incidents i WHERE " + days.COUNTED)}
    for inc, d, a, b in plan(con, first, last):
        say = lambda r: "not listed" if not r else f"{r['state']}, day {r['day_no']}"
        print(f"{d} #{inc['id']} {(inc['place'] or '')[:34]:34} {say(a)} -> {say(b)}{'' if inc['id'] in counted else '   (long-distance railway record, not counted)'}")
    if "--apply" in sys.argv:
        to = os.path.join(os.path.dirname(p.DB), "backups", f"pulse_{datetime.now():%Y-%m-%d_%H%M%S}_before_move_to_reported.db")
        copy = sqlite3.connect(to); con.backup(copy); copy.close(); print("backup:", to)
        print("rows changed:", apply(con, first, last))
