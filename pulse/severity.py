"""
Severity = damage + frequency (B4). Damage: deaths and injuries, a closed road or stopped service, how long, how many people. Frequency: different
people, and different days. How sure we are is not in here: that is the verification level (trust.py), shown beside it.

The points are a proposal, not calibrated against real incidents. `work_out` gives the number and the reason in words.
"""
import json, math
from datetime import date
import pipeline as p
import publishers, same
import taxonomy as tx

CLOSED = ("road_closed",)
STOPPED = ("metro_stopped", "suburban_line_block")
CRASH = ("accident", "bus_accident", "suburban_derailment")        # over in minutes: a week of news about it is not a week of damage
RANGE = {"Critical": (75, 100), "High": (55, 74), "Medium": (30, 54), "Low": (0, 29)}

many = lambda n, one, more=None: f"{n} {one if n == 1 else more or one + 's'}"


def _reports(con, inc_id, until=None):
    rows = [dict(r) for r in con.execute("SELECT source, author_hash, text, url, relation, posted_at, COALESCE(is_test, 0) AS is_test FROM incident_reports WHERE incident_id=? "
                                         "AND (posted_at IS NULL OR posted_at <= ?)", (inc_id, until or "9999"))]
    rows = [r for r in rows if r["source"] != "tomtom"] or rows
    return [r for r in rows if not r["is_test"]] or rows


def work_out(con, inc, until=None):
    """-> {"score" while it lasts, "now" (lower once it is over), "band", "text", "damage": [...], "frequency": [...]}. `until`: only what was reported by then."""
    flags = inc["flags"] if isinstance(inc["flags"], dict) else json.loads(inc["flags"] or "{}")
    rows, sub = _reports(con, inc["id"], until), inc["sub_category"] or tx.FROM_OLD.get(inc["category"])
    crash = sub in CRASH
    score, damage = p.base_severity(inc["sub_category"] or inc["category"]), []
    said = same.facts([r["text"] for r in rows]) if crash or flags.get("injury") else {"dead": (), "hurt": ()}
    dead, hurt = max(said["dead"], default=0), max(said["hurt"], default=0)
    if dead or flags.get("injury"):
        score += 15
        damage += [many(dead, "death")] if dead else []
        damage += [f"{hurt} hurt"] if hurt else [] if dead else ["people hurt"]
    if dead:
        score += 15
    if flags.get("road_blocked"):
        score += 15
    if flags.get("road_blocked") or sub in CLOSED:
        damage.append("road closed" if sub in CLOSED else "road blocked")
    if sub in STOPPED:
        damage.append("service stopped")
    if flags.get("vehicles_stuck"):
        score += 5; damage.append("vehicles stuck")
    wide = {"line": "a stretch of the line", "network": "the whole network"}.get(inc["scope"] or "point")
    if wide and inc["kind"] != "service_issue" and not inc["long_distance"]:
        score += 5; damage.append(wide)
    if not damage:
        damage.append(tx.SUBS[sub]["label"].lower() if sub in tx.SUBS else (inc["category"] or "problem").replace("_", " "))

    local = lambda iso: p.parse_time(iso).astimezone(p.IST).date()
    told = {local(r["posted_at"]) for r in rows if r["posted_at"]}
    lasted = None
    if not crash:
        first = min(told, default=local(inc["first_seen"]))
        if inc["start_date"]:
            first = min(first, date.fromisoformat(inc["start_date"][:10]))
        lasted = (max(told, default=first) - first).days + 1
        score += min(15, 4 * math.log2(lasted)) + min(10, 3 * (max(len(told), 1) - 1))
        damage.append(many(lasted, "day"))
    voices = len({publishers.origin(r) for r in rows if r["relation"] == "original" and r["source"] not in p.TYPED} - {None})
    voices = max(voices, 1) if rows else inc["n_independent"] or inc["n_sources"] or 0
    if not until and inc["n_independent"]:
        voices = inc["n_independent"]                                  # the stored count, the same one the pages show
    score += min(35, 10 * math.log2(1 + voices))
    n = len(rows) or inc["n_reports"] or 0
    frequency = [many(n, "report")]
    if voices > 1:
        frequency[0] += f" from {voices} different people or publishers"
    if len(told) > 1 and not crash:
        frequency.append(f"on {len(told)} different days")
    score = int(max(0, min(100, score)))
    over = inc["status"] == "resolved"
    now = max(0, score - 40 * over - 15 * (inc["status"] == "potentially_resolved"))
    band = p.band(now)
    words = f"{band}: {', '.join(damage + frequency[:1])}" + (f", {frequency[1]}" if len(frequency) > 1 else "") + (". Cleared, so it counts less" if over else "")
    return {"score": score, "now": now, "band": band, "text": words, "damage": damage, "frequency": frequency}
