"""
Once, on 30 December 2026: a daily report now runs from 6 AM to 6 AM, so what was posted between midnight and 6 AM belongs to the day before.
This moves the reports collected under the old rule. It only shows them unless --apply is given; --apply makes a backup first, writes every move
into day_log and can be run twice.

    python move_days.py            show
    python move_days.py --apply    move (stop the server first)
"""
import os, sqlite3, sys
from datetime import datetime
import pipeline as p, days, taxonomy as tx


def plan(con):
    """-> [(incident, date, row now, row wanted)] for the incidents that hold a report posted between midnight and DAY_START."""
    out, today = [], p.report_today()
    for inc in con.execute("SELECT * FROM incidents ORDER BY id").fetchall():
        early = [r for r in days._counts(con, inc["id"]) if r["posted_at"] and p.parse_time(r["posted_at"]).astimezone(p.IST).date() != p.report_day(r["posted_at"])]
        if not early:
            continue
        want = days.rows_for(con, inc, today)
        have = {r["date"]: dict(r) for r in con.execute("SELECT * FROM incident_days WHERE incident_id=?", (inc["id"],))}
        for d in sorted(set(want) | set(have)):
            a, b = have.get(d), want.get(d)
            if not a or not b or any(a[k] != b[k] for k in ("state", "n_reports", "day_no")):
                out.append((inc, d, a, b))
    return out


def apply(con):
    n = 0
    for inc, d, a, b in plan(con):
        name = f"{tx.label(inc['sub_category'])}, {inc['place']}"
        if b is None:
            con.execute("DELETE FROM incident_days WHERE incident_id=? AND date=?", (inc["id"], d))
            note = f"{name}: moved to the day before, it was posted before 6 AM"
        elif a is None:
            days._put(con, inc["id"], d, b, None)
            note = f"{name}: moved here from the day after, it was posted before 6 AM"
        else:                                            # how it looked on that day stays; only the counting changes
            days._put(con, inc["id"], d, {**{k: a[k] for k in b}, **{k: b[k] for k in ("state", "day_no", "n_reports", "first_report", "last_report")}}, a["added_at"])
            note = f"{name}: {a['n_reports']} -> {b['n_reports']} reports of this day, the day now starts at 6 AM"
        con.execute("INSERT OR IGNORE INTO day_records(date) VALUES(?)", (d,))
        days._log(con, d, inc["id"], "moved", note)
        days.retotal(con, d)
        n += 1
    con.commit()
    return n


if __name__ == "__main__":
    con = p.db(); days.init(con)
    for inc, d, a, b in plan(con):
        say = lambda r: "not listed" if not r else f"{r['state']}, {r['n_reports']} report(s)"
        print(f"#{inc['id']} {inc['place'][:32]:32} {d}: {say(a)} -> {say(b)}")
    if "--apply" in sys.argv:
        to = os.path.join(os.path.dirname(p.DB), "backups", f"pulse_{datetime.now():%Y-%m-%d_%H%M%S}_before_move_days.db")
        copy = sqlite3.connect(to); con.backup(copy); copy.close(); print("backup:", to)
        print("rows changed:", apply(con))
