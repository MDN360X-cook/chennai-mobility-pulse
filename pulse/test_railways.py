"""Offline checks for the Indian Railways (RailRadar) collector and its path into an incident."""
import os, tempfile
from datetime import datetime, timezone
import collectors as c
import pipeline as p

# shapes copied from RailRadar's docs (station board and exceptions)
board = {"success": True, "data": {
    "station": {"code": "MAS", "name": "Chennai Central"},
    "trains": [
        {"train": {"number": "12622", "name": "Tamil Nadu SF Express"}, "stop": {}, "live": {"type": "upcoming", "startDate": "2026-11-05", "delayMinutes": 95}},
        {"train": {"number": "12676", "name": "Kovai SF Express"}, "stop": {}, "live": {"type": "upcoming", "startDate": "2026-11-05", "delayMinutes": 10}},
        {"train": {"number": "22160", "name": "Chennai Mysuru SF"}, "stop": {}, "live": {"type": "cancelled", "startDate": "2026-11-05"}}]}}
b = c.parse_rail_board(board, 60)
assert len(b) == 2, b                                                    # 95 min late and cancelled; 10 min late is ignored
assert "95 minutes late" in b[0][1] and "Chennai Central" in b[0][1] and "cancelled" in b[1][1]

exc = {"summary": {}, "trains": [
    {"trainNumber": "12622", "trainName": "Tamil Nadu SF Express", "startDate": "2026-11-05", "sourceStationName": "MGR Chennai Central",
     "destinationStationName": "New Delhi", "status": "cancelled", "exceptions": [{"type": "CANCELLED", "message": "This train service has been cancelled/discontinued."}]},
    {"trainNumber": "12919", "trainName": "Malwa SF", "startDate": "2026-11-05", "sourceStationName": "Indore", "destinationStationName": "Katra",
     "status": "diverted", "exceptions": [{"type": "DIVERTED", "message": "Diverted"}]}]}
e = c.parse_rail_exceptions(exc)
assert len(e) == 1 and e[0][0].startswith("exc:12622") and "cancelled" in e[0][1] and "cancelled/discontinued" in e[0][1], e   # only trains touching Chennai
assert c.parse_rail_exceptions({"data": exc}) == e                                                             # also accepts the {"data": ...} wrapper
assert c.parse_rail_exceptions({}) == [] and c.parse_rail_board(None) == []

# without a key it does nothing
os.environ.pop("RAILRADAR_API_KEY", None)
assert c.poll_railways() is None

# a saved railway record becomes a train_disruption incident at the station, as a data-feed incident
p.DB = os.path.join(tempfile.mkdtemp(), "t.db")
con = p.db()
now = datetime.now(timezone.utc).isoformat()
con.execute("INSERT INTO raw_posts(source, source_id, text, author_hash, posted_at, url, fetched_at) VALUES('railway','exc:1',?,'railradar',?,'https://railradar.in/',?)",
            (e[0][1], now, now))
con.commit()
p.process_batch(con)
i = con.execute("SELECT category, place, verification, verify_reason FROM incidents").fetchone()
assert i["category"] == "train_disruption" and i["place"] == "Chennai Central" and i["verification"] == "unverified", dict(i)
assert "data feed" in i["verify_reason"]
# the keyword rules (used when no AI model is available) know about trains too
assert p.rule_extract("Chennai Egmore train delayed 2 hours")["category"] == "train_disruption"
print("railways ok")
