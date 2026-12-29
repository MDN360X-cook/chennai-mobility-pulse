from datetime import datetime, timezone, timedelta
import collectors as c, pipeline as p

B = "https://sr.indianrailways.gov.in/sr-view/Chennai/General/"
html = f'''<div><a href="{B}30.11.2026 - CHANGES IN PATTERN OF EMU TRAIN SERVICES ON 01ST, 03RD &amp; 05TH DECEMBER 2026 - PRESS RELEASE.pdf">x</a></div>
<a href="{B}15.11.2026 CHANGES IN PATTERN OF EMU SERVICES ON 16 TH NOVEMBER 2026 - PRESS RELEASE.pdf">Hindi text is fine</a>
<a href="{B}10.12.2026- CHENNAI DIVISION CONDUCTS SPECIAL MASS TREE PLANTATION DRIVE TODAY -PRESS RELEASE.pdf">x</a>
<a href="{B}02.12.2026 - RAIL COACH RESTAURANT AT CHENNAI CENTRAL SUBURBAN - PRESS RELEASE.pdf">x</a>'''
r = c.parse_sr_list(html, c.SR_PAGE)
assert [x[0] for x in r] == ["CHANGES IN PATTERN OF EMU TRAIN SERVICES ON 01ST, 03RD & 05TH DECEMBER 2026", "CHANGES IN PATTERN OF EMU SERVICES ON 16 TH NOVEMBER 2026"], r
assert r[0][2] == datetime(2026, 11, 30, tzinfo=timezone.utc) and " " not in r[0][3]

intro = "According priority to passenger safety and safety of train operations, as a part of ongoing\nengineering works, Line Block/power Block is permitted "
def notice(ref, body, pre=""): return f"No.PUB/MAS/{ref} Date:30.11.2026\n{pre}{intro}{body} Consequently, the following are the changes.\n1. Train No. 40527, x\n2. Train No:42017, y\n3. Train No. 40527, x"
a = c.parse_sr_notice(notice("2026/11/25", "in Chennai Beach – Villupuram\nsection at Chengalpattu Yard from 11:00 hrs to 15:20 hrs on 01st, 03rd & 05th December\n2026 (04 Hours 20 Minutes)."), 2026)
assert (a["ref"], a["place"], a["start"], a["end"], a["trains"]) == ("PUB/MAS/2026/11/25", "Chengalpattu", "11:00", "15:20", 2), a
assert a["dates"] == ["2026-12-01", "2026-12-03", "2026-12-05"], a
old = c.parse_sr_notice(notice("2026/11/20", "in Chennai Beach – Villupuram section at Chengalpattu Yard from 11:40 hrs to 15:40 hrs on 26th , 28th, 30th November, 1st, 3rd &5th December 2026 (04 Hours)."), 2026)
assert old["dates"] == ["2026-11-26", "2026-11-28", "2026-11-30", "2026-12-01", "2026-12-03", "2026-12-05"], old
new = c.parse_sr_notice(notice("2026/11/22", "in Chennai Beach – Villupuram section at Chengalpattu Yard from 11:40 hrs to 15:10 hrs on 28th & 30th November 2026 (03 Hours 30 Minutes).",
    "The earlier issued Press Release No.PUB/MAS/2026/11/20 dated 23.11.2026 detailing changes in Chennai Beach – Villupuram section at Chengalpattu Yard on 28th, 30th, November, 1st, 3rd & 5th December 2026 “STANDS CANCELLED”. "), 2026)
assert new["revoked"]["PUB/MAS/2026/11/20"][0] == "2026-11-28" and len(new["revoked"]["PUB/MAS/2026/11/20"]) == 5, new
btw = c.parse_sr_notice(notice("2025/02/07", "in Chennai Central – Gudur section between Kavaraipettai and Ponneri Railway Stations from 09:50 hrs to 15:50 hrs of 24th February 2025 (06 Hours)."), 2025)
assert btw["place"] == "Kavaraipettai" and btw["dates"] == ["2025-02-24"], btw
far = c.parse_sr_notice(notice("2026/11/01", "at Villupuram Yard on 02nd & 04th November 2026."), 2026)
assert far["place"] is None                               # no hours given: never put on the map

ist = lambda *x: datetime(*x, tzinfo=c.IST)
N = {"a": a, "old": old, "new": new}
live = c.sr_active(N, ist(2026, 12, 1, 12, 0))
assert len(live) == 1 and "11:00 to 15:20" in live[0][1] and "Chengalpattu" in live[0][1], live     # the withdrawn 11:40 notice stays off
assert len(c.sr_active(N, ist(2026, 11, 26, 12, 0))) == 1                                             # its first day was not withdrawn
assert "15:10" in c.sr_active(N, ist(2026, 11, 28, 12, 0))[0][1]
assert not c.sr_active(N, ist(2026, 12, 1, 10, 0)) and not c.sr_active(N, ist(2026, 12, 1, 16, 0)) and not c.sr_active(N, ist(2026, 12, 2, 12, 0))
late = datetime.fromisoformat(c.sr_active(N, ist(2026, 12, 1, 15, 0))[0][2].replace("Z", "+00:00"))
assert late == ist(2026, 12, 1, 12, 20)                   # leaves the map when the block ends

for t in ("EMUs on Beach–Tambaram–Chengalpattu route cancelled on December 27", "Southern Railway announces partial and full cancellation of Beach–Chengalpattu EMUs"):
    assert c.MOBILITY.search(t) and p.MOBILITY_RE.search(t), t
assert not p.MOBILITY_RE.search("a demure museum")
assert p.rule_extract(live[0][1])["category"] == "train_disruption" and p.GAZ.match(live[0][1], fuzzy=False)["name"] == "Chengalpattu"
assert c.RAIL_CHENNAI.search("Moore Market Complex Tiruvallur")
print("southern railway ok")
