"""
Repeated problems: the same kind of problem on the same road, place, line or route on different days of the last 30.

Counted are separate events, not articles. A closure or a stopped service that goes on, or that is written about again the next day, is one event.
"""
import json
from datetime import date, timedelta
import dates, publishers

DAYS = 30
GOES_ON = {"suburban_cancelled", "suburban_line_block", "suburban_low_frequency", "suburban_station", "metro_stopped", "metro_station", "road_closed", "road_work", "bus_route_change", "bus_low_frequency", "bus_stop", "footpath", "pothole"}


def since(con):
    """The first day of our own data: before it nothing was collected, so nothing can be counted."""
    r = con.execute("SELECT min(d.date) FROM incident_days d JOIN incidents i ON i.id=d.incident_id WHERE EXISTS (SELECT 1 FROM incident_reports r WHERE r.incident_id=i.id AND r.source NOT IN ('tomtom','railway','demo','citizen'))").fetchone()[0]
    return max(r, (dates.today() - timedelta(days=DAYS)).isoformat()) if r else None


def part_of_day(hours):
    """The part of the day most reports fall in, or None when there is no clear one."""
    names = [("early morning", range(4, 7)), ("morning", range(7, 12)), ("afternoon", range(12, 16)), ("evening", range(16, 21)), ("night", [21, 22, 23, 0, 1, 2, 3])]
    n = {k: sum(h in r for h in hours) for k, r in names}
    top = max(n, key=n.get) if hours else None
    return top if top and n[top] >= 2 and n[top] / len(hours) >= .6 else None


def groups(con, days=DAYS, upto=None):
    import days as days_, details, pipeline as p
    upto = upto or dates.today().isoformat()
    start = (date.fromisoformat(upto) - timedelta(days=days)).isoformat()
    by = {}
    for r in con.execute("SELECT * FROM incidents i WHERE verification != 'rejected' AND COALESCE(review_status, 'pending') NOT IN ('rejected', 'merged') AND COALESCE(long_distance, 0)=0 " + p.PEOPLE.replace("incidents.id", "i.id")
                         + " AND EXISTS (SELECT 1 FROM incident_days d WHERE d.incident_id=i.id AND d.date >= ? AND d.date <= ?)", (start, upto)).fetchall():
        inc = dict(r)
        reports = details.reports_of(con, inc["id"])
        counted = days_._counts(con, inc["id"])       # every day it went on, not only the days on which it was reported
        ds = [d.isoformat() for d in days_.active_dates(inc, counted, min(date.fromisoformat(upto), p.report_today()))]
        if not reports or not ds:
            continue
        v = details.view(con, inc, reports)
        where = f"MTC route {inc['route_no']}" if inc["route_no"] else inc["line_id"] and inc["scope"] == "line" and inc["place"] or v["road"] or v["landmark"] or inc["place"]
        by.setdefault((where, inc["sub_category"] or inc["category"]), []).append((ds, inc, reports))
    out = []
    for (where, sub), items in by.items():
        items.sort(key=lambda x: x[0][0])
        events, last = [], None
        for ds, inc, reports in items:
            if last and sub in GOES_ON and date.fromisoformat(ds[0]) - last <= timedelta(days=2):
                last = max(last, date.fromisoformat(ds[-1]))
                continue                                  # the same closure or stopped service, told again
            events.append(ds[0])
            last = date.fromisoformat(ds[-1])
        n_days = len(set(events))
        if n_days < 2:
            continue
        rep = [r for *_, reports in items for r in reports]
        out.append({"where": where, "sub_category": sub, "label": p.tx.label(sub), "main_category": items[0][1]["main_category"], "days": n_days, "incidents": len(events), "dates": sorted(set(events)),
                    "last": max(events), "listed": con.execute("SELECT max(date) FROM incident_days WHERE incident_id=? AND date <= ?", (items[-1][1]["id"], upto)).fetchone()[0], "time_of_day": part_of_day([p.parse_time(r["posted_at"]).astimezone(p.IST).hour for r in rep if r["posted_at"]]),
                    "sources": len({publishers.origin(r) for r in rep} - {None}), "ids": [i["id"] for _, i, _ in reversed(items)]})
    out.sort(key=lambda g: (-g["days"], -g["sources"], g["where"]))
    return {"since": since(con), "groups": out}
