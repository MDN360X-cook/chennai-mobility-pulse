from datetime import datetime, timezone
import collectors as c

cmrl = '''<a href="/wp-content/uploads/2026/10/Press-Release-21.10.2026-English.pdf">View - Chennai Metro Phase 2 Corridor-4 Stage 1A &amp; 1B Passenger Service: Revised Service Timings, PDF, opens in new tab</a>
<a href="/about">About the long organisation page link</a>'''
r = c.parse_cmrl_press(cmrl, "https://chennaimetrorail.org/press-release/")
assert len(r) == 1 and r[0][2] == datetime(2026, 10, 21, 0, 30, tzinfo=timezone.utc), r
assert r[0][0].startswith("Chennai Metro Phase 2") and "PDF" not in r[0][0] and r[0][3].startswith("https://chennaimetrorail.org/wp-content/")

mtc = '''<div class="col-sm-12"><h3>Broadway Bus Services Shifted Temporarily </h3><ul><li>Buses will run from Royapuram.<br/><h6>Date: 21/01/2026</h6></li></ul></div>
<div class="col-sm-12"><h3>No date here</h3><ul><li>skip me</li></ul></div>'''
m = c.parse_mtc(mtc, "https://mtcbus.tn.gov.in/Home/news")
assert len(m) == 1 and m[0][0] == "Broadway Bus Services Shifted Temporarily" and "Royapuram" in m[0][1] and m[0][2].month == 1, m
assert c.SERVICE_RE.search("Revised Service Timings") and not c.SERVICE_RE.search("Annual report released")
print("official ok")
