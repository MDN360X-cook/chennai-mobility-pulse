# Benchmark results (64 synthetic posts)

Dataset is synthetic and team-labelled; numbers show relative improvement over baselines on this set, not city-wide accuracy.

## Mobility relevance
| System | Precision | Recall | F1 | False-positive rate |
|---|---|---|---|---|
| keyword | 84.9% | 100.0% | 91.8% | 42.1% |
| rules | 90.2% | 82.2% | 86.0% | 21.1% |
| llm | 100.0% | 100.0% | 100.0% | 0.0% |

## Other metrics
| Metric | rules (no LLM) | llm (ours) |
|---|---|---|
| Category macro-F1 | 66.2% | 84.7% |
| Language accuracy (all) | 96.9% | 90.6% |
| Location accuracy (mobility posts, incl. vague) | 100.0% | 97.8% |
| Status accuracy | 26.7% | 93.3% |
| Event-time accuracy (+-5 min, n=6) | 16.7% | 50.0% |

Language per class (llm): english 92.7%, tanglish 100.0%, tamil 100.0%, mixed 0.0%
Category F1 per class (llm): accident 90.0%, bus_breakdown 66.7%, bus_delay 100.0%, congestion 100.0%, metro_disruption 100.0%, overcrowding 66.7%, pedestrian 66.7%, road_blocked 57.1%, road_damage 100.0%, waterlogging 100.0%

## Duplicates and source independence
- Duplicate detection (similarity >= 85): precision 100.0%, recall 100.0%, F1 100.0% (2 predicted pairs, 2 gold)
- F1 by threshold: 60: 28.6%, 70: 100.0%, 75: 100.0%, 80: 100.0%, 85: 100.0%, 90: 100.0%, 95: 100.0%
- Source independence accuracy (original/copy/update): 100.0%

## Processing latency (LLM extraction)
- 71.7s for 64 posts in 7 batches => 1.12s per post, 10.2s per batch of 10

Not measured here: claim-verification agreement, evidence traceability (Phase B).

## LLM errors

- #3 `Water logged on OMR near Sholinganallur, knee deep, cars stalling` -> place gold=Sholinganallur pred=Thoraipakkam
- #6 `Huge pothole on Velachery Main Road near Vijayanagar, two bikers fell ` -> status gold=unknown pred=ongoing
- #12 `The earlier accident at Guindy flyover has been cleared, traffic is mo` -> category gold=accident pred=road_blocked
- #18 `Guindy la accident aayiduchu, road block aagiduchu` -> category gold=accident pred=road_blocked
- #20 `T Nagar Pondy Bazaar la romba crowded, footpath la nadakave mudiyala` -> category gold=pedestrian pred=overcrowding
- #22 `Porur flyover la lorry breakdown aagiduchu, traffic semma jam` -> category gold=road_blocked pred=bus_breakdown
- #24 `Sholinganallur la road romba mosama irukku, pothula bike slip aachu` -> status gold=unknown pred=ongoing
- #29 `அடையாறு பாலம் அருகே சாலையில் பெரிய குழி, பைக் விழுந்தது` -> status gold=unknown pred=ongoing
- #31 `Porur la heavy traffic, அரை மணி நேரமாக நகரவே இல்லை` -> language gold=mixed pred=tamil
- #32 `Saidapet bridge அருகே accident, ambulance வந்துருச்சு` -> language gold=mixed pred=tamil
- #33 `Marina beach road la தண்ணீர் தேங்கி இருக்கு, vehicles மெதுவா போகுது` -> language gold=mixed pred=tamil
- #34 `Haha chennai traffic memes are the best, rate this one` -> language gold=english pred=tanglish
- #45 `Selling my old scooter in Tambaram, message me for details` -> language gold=english pred=tanglish
- #46 `Throwback to the 2023 Michaung cyclone, Velachery was underwater for d` -> language gold=english pred=tanglish

## Independence errors (id, predicted, gold)
