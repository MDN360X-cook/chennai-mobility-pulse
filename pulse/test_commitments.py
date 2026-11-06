from datetime import datetime, timezone
import commitments as c
P = datetime(2026, 11, 5, tzinfo=timezone.utc)
assert c._deadline("Line Targets March 2027 Opening; Trial Runs Likely in January", P) == "2027-03-31"
assert c._deadline("Relief Expected by January 2027", P) == "2027-01-31"
assert c._deadline("Repair within 10 days", P) == "2026-11-15"
assert c._deadline("Relief expected by March", P) == "2027-03-31"       # bare month in the past -> next year
assert c._deadline("Work to begin soon", P) is None
assert c.PROMISE.search("Padi ROB nears completion")
assert not c.PROMISE.search("Man arrested for rash driving")
print("commitments ok")
