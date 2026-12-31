"""
Offline tests for all 6 NLP upgrade rules in nlp_upgrade.py.
Works both with the full pipeline dependencies installed AND standalone (stdlib only).

Run:
    python test_nlp_upgrade.py
"""
import csv
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import nlp_upgrade as nlp

try:
    import pipeline as p
    GAZ = p.GAZ
    EXTRACT_PROMPT = p.EXTRACT_PROMPT
    SUB_GUIDE = getattr(p, "SUB_GUIDE", None) or p.tx.guide()
    USING_FULL_PIPELINE = True
except ImportError:
    USING_FULL_PIPELINE = False

    class _MiniGaz:
        """Minimal exact-match Gazetteer for standalone testing without rapidfuzz."""
        def __init__(self, path):
            self.places = []
            with open(path, encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    aliases = [a.strip().lower() for a in r["aliases"].split("|") if a.strip()] + [r["name"].lower()]
                    self.places.append({"name": r["name"], "aliases": aliases})

        def match(self, text, fuzzy=True):
            m = (text or "").lower()
            best = None
            for pl in self.places:
                for a in pl["aliases"]:
                    if re.search(rf"(?<![\w\u0b80-\u0bff]){re.escape(a)}(?![\w\u0b80-\u0bff])", m):
                        if best is None or len(a) > best[1]:
                            best = (pl, len(a))
            return best[0] if best else None

    GAZ = _MiniGaz(os.path.join(HERE, "gazetteer.csv"))
    with open(os.path.join(HERE, "pipeline.py"), encoding="utf-8") as _f:
        _src = _f.read()
    EXTRACT_PROMPT = re.search(r'EXTRACT_PROMPT = """(.*?)"""', _src, re.S).group(1)
    SUB_GUIDE = "waterlogging = General Issues: Waterlogging\naccident = General Issues: Accident"


def test_rule1_language_detection():
    # Mixed (Tamil Unicode + English words) — previously 0.0% in benchmark!
    assert nlp.detect_language_v2("Porur la heavy traffic, அரை மணி நேரமாக நகரவே இல்லை") == "mixed"
    assert nlp.detect_language_v2("Saidapet bridge அருகே accident, ambulance வந்துருச்சு") == "mixed"
    assert nlp.detect_language_v2("Marina beach road la தண்ணீர் தேங்கி இருக்கு, vehicles மெதுவா போகுது") == "mixed"
    # Pure Tamil (acronyms like MTC/CMRL shouldn't falsely flip to mixed)
    assert nlp.detect_language_v2("அடையாறு பாலம் அருகே சாலையில் பெரிய குழி") == "tamil"
    assert nlp.detect_language_v2("MTC பேருந்து தாமதம்") == "tamil"
    # Tanglish
    assert nlp.detect_language_v2("Velachery la thanni nikkudhu, bus varala") == "tanglish"
    assert nlp.detect_language_v2("Kathipara la semma traffic da") == "tanglish"
    # English jokes/ads that previously got mislabelled as tanglish
    assert nlp.detect_language_v2("Haha chennai traffic memes are the best, rate this one") == "english"
    assert nlp.detect_language_v2("Selling my old scooter in Tambaram, message me for details") == "english"
    assert nlp.detect_language_v2("Throwback to the 2023 Michaung cyclone, Velachery was underwater") == "english"
    print("  [PASS] Rule 1: deterministic language detection")


def test_rule2_relative_time():
    assert nlp.extract_minutes_ago("Accident at Perambur 20 mins ago") == 20
    assert nlp.extract_minutes_ago("Perambur la 20 nimisham munnadi accident aachu") == 20
    assert nlp.extract_minutes_ago("Porur la ara mani neram ah traffic nikkudhu") == 30
    assert nlp.extract_minutes_ago("அரை மணி நேரமாக நகரவே இல்லை") == 30
    assert nlp.extract_minutes_ago("Tambaram bus stand la 1 mani neram aachu") == 60
    assert nlp.extract_minutes_ago("2 hours ago near Guindy") == 120
    assert nlp.extract_minutes_ago("ippo thaan accident aachu at Adyar") == 5
    # Must ignore future phrasing
    assert nlp.extract_minutes_ago("Train will arrive in 20 mins") is None
    assert nlp.extract_minutes_ago("Heavy traffic on OMR") is None
    print("  [PASS] Rule 2: Tamil/Tanglish/English relative-time parser")


def test_rule3_tie_breakers():
    # Non-bus lorry breakdown must not stay bus_breakdown
    e1 = nlp.refine_extraction(
        {"sub_category": "bus_breakdown", "category": "bus_breakdown", "evidence": {}},
        "Porur flyover la lorry breakdown aagiduchu, traffic semma jam",
        GAZ,
    )
    assert e1["sub_category"] == "obstruction" and e1["category"] == "road_blocked", e1
    assert e1["evidence"]["road_blocked"] is True

    # Crash blocking a road -> accident wins + road_blocked flag kept
    e2 = nlp.refine_extraction(
        {"sub_category": "road_closed", "category": "road_blocked", "evidence": {}},
        "Guindy la accident aayiduchu, road block aagiduchu",
        GAZ,
    )
    assert e2["sub_category"] == "accident" and e2["category"] == "accident", e2
    assert e2["evidence"]["road_blocked"] is True

    # Footpath crowded -> pedestrian/footpath, not overcrowding
    e3 = nlp.refine_extraction(
        {"sub_category": "overcrowding", "category": "overcrowding", "evidence": {}},
        "T Nagar Pondy Bazaar la romba crowded, footpath la nadakave mudiyala",
        GAZ,
    )
    assert e3["sub_category"] == "footpath" and e3["category"] == "pedestrian", e3

    # Corridor vs specific spot after "near"
    e4 = nlp.refine_extraction(
        {"sub_category": "waterlogging", "category": "waterlogging", "location_mentions": ["Thoraipakkam"], "location_ambiguous": False},
        "Water logged on OMR near Sholinganallur, knee deep, cars stalling",
        GAZ,
    )
    assert e4["location_mentions"][0] == "Sholinganallur", e4
    print("  [PASS] Rule 3: category & place tie-breakers")


def test_rule4_prompt_caching_split():
    sys_p, usr_p = nlp.split_extract_prompt(EXTRACT_PROMPT, SUB_GUIDE, "[0] Test post at Adyar")
    assert "[0] Test post" not in sys_p
    assert usr_p.startswith("Posts:\n[0] Test post")
    assert len(sys_p) > 2000
    assert nlp.cache_key_for_split(sys_p, usr_p).startswith("SYS:")
    summary = nlp.groq_usage_summary({
        "usage": {"prompt_tokens": 2000, "completion_tokens": 500, "prompt_tokens_details": {"cached_tokens": 1200}}
    })
    assert "cached=1200, 60%" in summary, summary
    print("  [PASS] Rule 4: system/user prompt caching split")


def test_rule5_mtc_stops_and_routes():
    assert nlp.MTC.stops_count > 10000, f"expected >10k stops, got {nlp.MTC.stops_count}"
    hit = nlp.match_mtc_stop("Ayanavaram B.T", fuzzy=False)
    assert hit is not None and 12.5 <= hit["lat"] <= 13.6 and 79.6 <= hit["lon"] <= 80.5, hit
    assert nlp.match_mtc_stop("road", fuzzy=False) is None
    assert nlp.match_mtc_stop("school", fuzzy=False) is None
    print(f"  [PASS] Rule 5a: MTC stops index ({nlp.MTC.stops_count:,} stops)")

    assert nlp.MTC.routes_count > 100, f"expected >100 routes, got {nlp.MTC.routes_count}"
    r = nlp.lookup_mtc_route("23C")
    assert r is not None and r["tickets"] > 0 and r["depots"], r
    assert nlp.lookup_mtc_route("ZZZZ999") is None
    print(f"  [PASS] Rule 5b: MTC routes index ({nlp.MTC.routes_count:,} routes)")


def test_rule6_cross_language_dedup():
    en = "Waterlogging reported in Velachery after heavy rain"
    tg = "Velachery la mazhai peiju road la thanni nikkudhu"
    ta = "வேளச்சேரியில் மழை காரணமாக தண்ணீர் தேங்கி உள்ளது"
    unrelated = "Metro lift not working at Vadapalani station"
    resolved = "Waterlogging in Velachery is now cleared and back to normal"

    dup_en_tg, score1 = nlp.is_semantic_copy(en, tg, GAZ)
    assert dup_en_tg, f"expected EN~Tanglish match, got {score1}"
    dup_en_ta, score2 = nlp.is_semantic_copy(en, ta, GAZ)
    assert dup_en_ta, f"expected EN~Tamil match, got {score2}"
    dup_unrel, score3 = nlp.is_semantic_copy(en, unrelated, GAZ)
    assert not dup_unrel, f"expected unrelated False, got {score3}"
    dup_res, score4 = nlp.is_semantic_copy(en, resolved, GAZ)
    assert not dup_res, f"expected ongoing vs resolved False, got {score4}"
    print(f"  [PASS] Rule 6: cross-language dedup (EN~TG={score1}%, EN~TA={score2}%, backend={'embeddings' if nlp.semantic_available() else 'concept-fallback'})")


def test_trained_models_and_aksharantar():
    st = nlp.status_summary()
    assert st["translit_places"] > 100, st
    assert st["abuse_filter_loaded"] and st["foreign_filter_loaded"] and st["mobility_gate_loaded"], st

    # Aksharantar Tanglish place variant resolution
    hit = nlp.translit_place_match("adaiyaaru bridge la heavy traffic", GAZ)
    assert hit is not None and hit["name"] == "Adyar", hit
    hit2 = nlp.translit_place_match("aalanthur metro kitta water", GAZ)
    assert hit2 is not None and hit2["name"] == "Alandur", hit2
    words = nlp.translit_mobility_words("saalai la koottam and koolaaru")
    assert len(words) >= 2, words

    # Stage-1 mobility gate (trained zero-dependency JSON)
    is_mob, p_mob = nlp.mobility_score("Velachery la mazhai thanni nikkudhu, traffic jam")
    assert is_mob and p_mob >= 0.45, (is_mob, p_mob)
    is_junk, p_junk = nlp.mobility_score("movie vara level la Erika poguthu bro super trailer")
    assert not is_junk and p_junk < 0.45, (is_junk, p_junk)

    # Foreign language filter (non-Tamil script)
    is_for, p_for = nlp.is_foreign_language("في قناتي على اليوتيوب")
    assert is_for and p_for >= 0.5, (is_for, p_for)
    is_for_ta, _ = nlp.is_foreign_language("வேளச்சேரியில் போக்குவரத்து நெரிசல்")
    assert not is_for_ta

    # Abuse filter smoke test
    is_ab, p_ab = nlp.is_offensive_comment("Otha vaaya odachiruven")
    assert is_ab and p_ab >= 0.5, (is_ab, p_ab)
    is_clean, _ = nlp.is_offensive_comment("Guindy flyover traffic moving slowly after rain")
    assert not is_clean

    print(
        f"  [PASS] Trained models: Aksharantar ({st['translit_places']} place / {st['translit_words']} word aliases), "
        f"mobility_gate ({p_mob:.2f} vs {p_junk:.2f}), foreign_filter ({p_for:.2f}), abuse_filter ({p_ab:.2f})"
    )


def test_unknown_language_and_english_interpreter():
    # Non-Tamil / non-English / non-Tanglish -> "not known language"
    for foreign in (
        "في قناتي على اليوتيوب",                                # Arabic
        "यह सड़क बहुत खराब है और ट्रैफिक जाम है",                 # Hindi (Devanagari)
        "ഈ റോഡിൽ വലിയ ഗതാഗതക്കുരുക്കാണ്",                         # Malayalam
        "ఇక్కడ చాలా ట్రాఫిక్ ఉంది",                              # Telugu
        "ಇಲ್ಲಿ ತುಂಬಾ ಟ್ರಾಫಿಕ್ ಇದೆ",                             # Kannada
        "今天交通很堵",                                           # Chinese
        "сегодня сильные пробки на дороге",                      # Russian
        "kya bhai kaisa hai",                                    # Hindi in Latin (Hinglish)
        "je vous aime bravo pour clip de merde",                 # French (DravidianCodeMix)
    ):
        assert nlp.detect_language_v2(foreign) == "not known language", foreign
        out = nlp.interpret_to_english(foreign, GAZ)
        assert out["language"] == "not known language", out
        assert "Not known language" in out["english"], out
    assert nlp.detect_language_v2("Good morning everyone have a great day") == "english"

    # Tanglish -> clear English interpretation
    r1 = nlp.interpret_to_english("Velachery la mazhai thanni nikkudhu, bus varala", GAZ)
    assert r1["language"] == "tanglish" and r1["place"] == "Velachery", r1
    assert "waterlogging" in r1["english"].lower() and "rain" in r1["english"].lower(), r1
    assert r1["status"] == "ongoing", r1

    # Tamil script -> clear English interpretation
    r2 = nlp.interpret_to_english("வேளச்சேரியில் மழை காரணமாக தண்ணீர் தேங்கி உள்ளது", GAZ)
    assert r2["language"] == "tamil" and r2["place"] == "Velachery", r2
    assert "waterlogging" in r2["english"].lower() and "velachery" in r2["english"].lower(), r2

    # Aksharantar place + relative time in Tanglish -> English
    r3 = nlp.interpret_to_english("adaiyaaru bridge kitta 20 nimisham munnadi accident aachu", GAZ)
    assert r3["place"] == "Adyar" and r3["minutes_ago"] == 20, r3
    assert "accident" in r3["english"].lower() and "20 min ago" in r3["english"].lower(), r3

    # English stays English
    r4 = nlp.interpret_to_english("Heavy traffic near Guindy flyover", GAZ)
    assert r4["language"] == "english" and r4["english"] == "Heavy traffic near Guindy flyover", r4

    # Regression: "ரத்து" must NOT match inside "போக்குவரத்து" (traffic)!
    r5 = nlp.interpret_to_english("இங்கு மிகுந்த போக்குவரத்து நெரிசல் உள்ளது", GAZ)
    assert r5["language"] == "tamil" and "cancel" not in r5["issues"] and "traffic" in r5["issues"], r5
    assert "cancellation" not in r5["english"].lower(), r5

    # Regression: "road romba mosama irukku" -> pothole / road damage
    r6 = nlp.interpret_to_english("Intha road romba mosama irukku", GAZ)
    assert r6["language"] == "tanglish" and "pothole" in r6["issues"], r6

    print("  [PASS] Unknown language detection + Tamil/Tanglish -> English interpreter")


if __name__ == "__main__":
    mode = "full pipeline" if USING_FULL_PIPELINE else "standalone (no rapidfuzz)"
    print(f"Running NLP upgrade tests [{mode}]...")
    test_rule1_language_detection()
    test_rule2_relative_time()
    test_rule3_tie_breakers()
    test_rule4_prompt_caching_split()
    test_rule5_mtc_stops_and_routes()
    test_rule6_cross_language_dedup()
    test_trained_models_and_aksharantar()
    test_unknown_language_and_english_interpreter()
    print("ALL 6 NLP UPGRADE RULES + TRAINED MODELS + INTERPRETER PASSED!")
