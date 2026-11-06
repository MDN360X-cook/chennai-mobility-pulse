import assess

def inc(cat, **kw):
    return {"category": cat, "flags": kw.pop("flags", {}), "verification": kw.pop("verification", "unverified"),
            "verify_confidence": kw.pop("vc", None), **kw}

# congestion: speed 80% down, TomTom FRC1, 2 h, 4 separate reports -> Critical
ctx = {"flow": {"current": 8, "free": 40, "frc": "FRC1", "closed": False}, "delay_s": 900, "independent": 4, "reports": 4, "minutes": 120}
a = assess.assess(inc("congestion", verification="corroborated", vc=0.8, flags={"road_blocked": True}), ctx)
assert a["level"] == 5 and a["group"] == "Traffic congestion" and not a["provisional"], a

# missing data is unknown, not zero: waterlogging with no depth, no flow, no rain -> low coverage, provisional
b = assess.assess(inc("waterlogging"), {"flow": None, "rain": None, "independent": 1, "reports": 1, "minutes": 5})
unk = {f["name"] for f in b["factors"] if f["score"] is None}
assert {"Water depth", "Rainfall (last 6 h)", "Road importance", "Duration"} <= unk and b["provisional"], b
assert b["coverage"] == 5                                      # only "reports from different sources" is known

# waterlogging with rain and a blocked road: known factors raise the level; unverified level >= 4 is flagged for a person
c = assess.assess(inc("waterlogging", flags={"road_blocked": True}),
                  {"flow": {"current": 5, "free": 40, "frc": "FRC2", "closed": False}, "rain": {"mm_6h": 40}, "independent": 3, "reports": 3, "minutes": 90})
assert c["level"] >= 4 and c["needs_review"], c

# accident: injury is never assumed. Without it the factor is unknown and the level stays low
d = assess.assess(inc("accident"), {"flow": None, "independent": 1, "reports": 1, "minutes": 30})
assert next(f for f in d["factors"] if f["name"] == "Injuries or deaths")["score"] is None
assert d["level"] <= 2, d
for g, f in assess.WEIGHTS.items():
    assert sum(w for _, w in f) == 100, g
print("assess ok")
