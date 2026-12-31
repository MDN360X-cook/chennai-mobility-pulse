"""
Stored incidents that look like the same event, by the rules of same.py. No AI, nothing is changed without --apply.
    python repair_duplicates.py                        the list: what would be joined, and what is only possibly the same
    python repair_duplicates.py --apply 351+346 ...    join these pairs (the first number stays); back up pulse.db first
    python repair_duplicates.py --undo 346             take a joined incident out again
The list ends with the reports that look wrongly joined. They are taken out with "Not this incident" on the page, or by split.take_out.
"""
import sys
import days, pipeline as p, review, same, split, story, taxonomy as tx


def plan(con):
    """-> [(points, incident that stays, incident that joins it, reasons, blocked by a reviewer), ...], the surest first"""
    rows, out = {}, []
    for sub in tx.SUBS:
        for r in con.execute("SELECT id FROM incidents WHERE sub_category=?", (sub,)):
            rows[r["id"]] = None
    seen = set()
    for i in sorted(rows):
        inc = con.execute("SELECT * FROM incidents WHERE id=?", (i,)).fetchone()
        if inc["review_status"] in ("rejected", "merged") or inc["verification"] == "rejected" or inc["long_distance"]:
            continue
        if not con.execute(f"SELECT 1 FROM incidents i WHERE id=? AND {same.NEVER} AND EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id AND r.source != 'tomtom')", (i,)).fetchone():
            continue
        me = same.of_incident(con, inc)
        for other in same.candidates(con, me):
            pair = tuple(sorted((i, other["id"])))
            if pair in seen:
                continue
            seen.add(pair)
            if con.execute("SELECT 1 FROM maybe_same WHERE a=? AND b=? AND answer='different'", pair).fetchone():
                continue
            n, why = same.compare(me, same.of_incident(con, other))
            if n >= same.ASK:
                keep, gone = same.pick(inc, other)
                out.append((n, keep, gone, why, [x["id"] for x in (keep, gone) if x["reviewed_by"]]))
    return sorted(out, key=lambda x: (-x[0], x[1]["id"]))


def main(args):
    con = p.db()
    if "--undo" in args:
        for i in args[args.index("--undo") + 1:]:
            into = review.undo_join(con, int(i), "System", "Undone by repair_duplicates.py")
            for x in (int(i), into):
                days.update_incident(con, x)
            print(f"#{i} is out of #{into} again")
        return con.commit()
    if "--apply" in args:
        for pair in args[args.index("--apply") + 1:]:
            keep, gone = map(int, pair.split("+"))
            d = review.join(con, gone, keep, "System", "Same event (repair_duplicates.py, approved by the owner)")
            for x in (keep, gone):
                days.update_incident(con, x)
            print(f"#{gone} joined #{keep}: {d['reports_moved']} report(s) moved")
        return con.commit()
    for n, keep, gone, why, touched in plan(con):
        print(f"{'JOIN ' if n >= same.JOIN else 'MAYBE'} {n:4}  #{keep['id']} + #{gone['id']}: {'; '.join(why)}" + (f"  [reviewed: {touched}]" if touched else ""))
        for x in (keep, gone):
            print(f"        #{x['id']} {tx.label(x['sub_category'])}, {x['place']}, {p._day(x['first_seen'])}: {(x['summary'] or '')[:90]}")
    print("\nReports that may be in the wrong incident:")
    for inc, r, why in split.suspects(con):
        print(f"OUT?  #{inc['id']} {tx.label(inc['sub_category'])}, {inc['place']}: {why}\n        {(r['posted_at'] or '')[:10]} {story.own_words(r['text'] or '').strip()[:110]}")
    con.rollback()


if __name__ == "__main__":
    main(sys.argv[1:])
