# Benchmark results (64 synthetic posts)

Dataset is synthetic and team-labelled; numbers show relative improvement over baselines on this set, not city-wide accuracy.

WARNING: only 4/7 extraction batches came from the LLM; the rest silently fell back to rules. Check GROQ_API_KEY / GROQ_MODEL before trusting the 'llm' column.

## Mobility relevance
| System | Precision | Recall | F1 | False-positive rate |
|---|---|---|---|---|
| keyword | 84.9% | 100.0% | 91.8% | 42.1% |
| rules | 90.2% | 82.2% | 86.0% | 21.1% |
| llm | 91.8% | 100.0% | 95.7% | 21.1% |

## Other metrics
| Metric | rules (no LLM) | llm (ours) |
|---|---|---|
| Category macro-F1 | 66.2% | 75.5% |
| Language accuracy (all) | 96.9% | 98.4% |
| Location accuracy (mobility posts, incl. vague) | 100.0% | 97.8% |
| Status accuracy | 26.7% | 77.8% |
| Event-time accuracy (+-5 min, n=6) | 16.7% | 33.3% |

Language per class (llm): english 100.0%, tanglish 92.3%, tamil 100.0%, mixed 100.0%
Category F1 per class (llm): accident 90.0%, bus_breakdown 50.0%, bus_delay 88.9%, congestion 76.9%, metro_disruption 100.0%, overcrowding 66.7%, pedestrian 40.0%, road_blocked 57.1%, road_damage 100.0%, waterlogging 85.7%

## Duplicates and source independence
- Duplicate detection (similarity >= 85): precision 100.0%, recall 100.0%, F1 100.0% (2 predicted pairs, 2 gold)
- F1 by threshold: 60: 28.6%, 70: 100.0%, 75: 100.0%, 80: 100.0%, 85: 100.0%, 90: 100.0%, 95: 100.0%
- Source independence accuracy (original/copy/update): 100.0%

## Processing latency (LLM extraction)
- 32.9s for 64 posts in 7 batches => 0.51s per post, 4.7s per batch of 10

Not measured here: claim-verification agreement, evidence traceability (Phase B).

## LLM errors

- #3 `Water logged on OMR near Sholinganallur, knee deep, cars stalling` -> place gold=Sholinganallur pred=Thoraipakkam
- #6 `Huge pothole on Velachery Main Road near Vijayanagar, two bikers fell ` -> status gold=unknown pred=ongoing
- #12 `The earlier accident at Guindy flyover has been cleared, traffic is mo` -> category gold=accident pred=road_blocked
- #15 `Signal is not working at Chromepet junction, total chaos with vehicles` -> category gold=congestion pred=pedestrian
- #16 `Velachery la thanni nikkudhu, bus varala, romba kashtam` -> category gold=waterlogging pred=bus_delay
- #18 `Guindy la accident aayiduchu, road block aagiduchu` -> category gold=accident pred=road_blocked
- #20 `T Nagar Pondy Bazaar la romba crowded, footpath la nadakave mudiyala` -> category gold=pedestrian pred=overcrowding
- #22 `Porur flyover la lorry breakdown aagiduchu, traffic semma jam` -> category gold=road_blocked pred=bus_breakdown
- #24 `Sholinganallur la road romba mosama irukku, pothula bike slip aachu` -> status gold=unknown pred=ongoing
- #29 `அடையாறு பாலம் அருகே சாலையில் பெரிய குழி, பைக் விழுந்தது` -> status gold=unknown pred=ongoing
- #31 `Porur la heavy traffic, அரை மணி நேரமாக நகரவே இல்லை` -> status gold=ongoing pred=unknown
- #32 `Saidapet bridge அருகே accident, ambulance வந்துருச்சு` -> status gold=ongoing pred=unknown
- #33 `Marina beach road la தண்ணீர் தேங்கி இருக்கு, vehicles மெதுவா போகுது` -> status gold=ongoing pred=unknown
- #34 `Haha chennai traffic memes are the best, rate this one` -> relevance gold=False pred=True
- #37 `Remember the 2015 floods? Those were terrible days for Chennai` -> relevance gold=False pred=True
- #43 `Traffic in Bangalore is worse than Chennai, change my mind` -> relevance gold=False pred=True
- #48 `Weekend plan: Marina beach la sunday evening poganum, yaaravathu varin` -> language gold=tanglish pred=english
- #50 `Please sign this petition for better footpaths across Chennai` -> relevance gold=False pred=True
- #60 `Flooded stretch outside Velachery bus stand, two autos broke down` -> category gold=waterlogging pred=bus_breakdown
- #61 `Accident at Kathipara flyover, a truck hit a car, one lane blocked` -> status gold=ongoing pred=unknown
- #62 `accident at kathipara flyover a truck hit a car one lane blocked` -> status gold=ongoing pred=unknown
- #63 `Saw a lorry and car collision under Kathipara bridge, police have arri` -> status gold=ongoing pred=unknown
- #64 `Kathipara accident: cars being towed now, one lane open` -> status gold=ongoing pred=unknown

## Independence errors (id, predicted, gold)
