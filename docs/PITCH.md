# Pitch outline (≤ 5 minutes)

10 slides, about 30 seconds each. Numbers come from `outputs/` (see the README "Results at a glance"). Say them as written in `outputs/summary_metrics.csv`. Every exposure number is "potentially exposed", and every road number is "indicative".

Rubric weights and the slides that serve them:

| Rubric | Weight | Slides |
|---|---|---|
| Working solution and demo | 30 % | 5, 7 (+ live demo in Q&A, see `docs/DEMO_SCRIPT.md` B) |
| Data and methods | 20 % | 3, 4, 9 |
| Validation and quality of results | 20 % | 5, 6 |
| Reproducibility and documentation | 15 % | 8 |
| Independent technical contribution | 15 % | 4, 6, 8 (parameter justification, AI disclosure) |

---

### 1. Title (0:00–0:15)

**On slide:** "Sardoba dam breach, 1 May 2020: where did the water go, and what did it reach?" Challenge 1, Uzspace Hackathon. Zafarbek Soipov (analysis core) and Elyorbek Raxmatullaev (web demo, bot, deployment). https://uzspace.raxel.uz · @uzsp_h_bot · repo URL.

**Speaker notes:** One sentence: we map new flooding from Sentinel-1 radar and turn it into an inspection list and a lookup tool for responders.

### 2. Problem and users (0:15–0:45)

**On slide:** Map of the pilot area with the breach point. Three bullets: field reports are slow and partial; optical satellites are blocked by cloud; responders need *where* and *what* within days. Users: Ministry of Emergency Situations (MChS), regional khokimiyats (Sardoba, Akaltyn, Mirzaabad districts), water-management bodies, road and agriculture agencies, residents.

**Speaker notes:** Each user needs something different:

- MChS needs the extent and where to send teams first.
- Khokimiyats need exposed cropland and settlements for relief planning.
- Water management needs to tell reservoir drawdown apart from new flooding.
- Residents need "am I in it, where do I go".

*(Rubric: framing for demo 30 %.)*

### 3. Data (0:45–1:15)

**On slide:** Timeline: 19 Apr S2 · 23 Apr S1 (pre) · **1 May breach** · 4 May S2 · 5 May S1 (post). Data list:

- Copernicus Sentinel-1A IW GRD RTC (orbit 151, VV/VH, 10 m);
- JRC Global Surface Water + ESA WorldCover 2020 (permanent water);
- WorldCover 2020 class 40 (cropland);
- OpenStreetMap roads and points of interest.

All calculations in EPSG:32642.

**Speaker notes:** All of it is EU Copernicus or open data, and the core runs offline from the 88 MB pack. Mention the 4-day gap: the map shows 5 May, not the peak. Detection uses only Sentinel-1. Sentinel-2 is the organisers' validation reference, and we use it only in a report-only cross-check after the thresholds were frozen, so the sample check stays independent. *(Rubric: data and methods 20 %.)*

### 4. Method (1:15–1:50)

**On slide:** Flow diagram (`notebooks/media/method_diagram.png`): Lee 5×5 speckle filter → ΔVV < −3 dB AND post VV < −15 dB AND ΔVH < −1 dB → remove permanent water → remove patches < 0.2 ha (20 px) → clip to the pilot boundary → intersect cropland and roads. Side panel: change image of the reservoir, with decreases outside it and increases on the drained margins.

**Speaker notes:** The key point is the reservoir. The water level dropped, so backscatter went *up* on the drained margins. An absolute difference would count that as flooding. We count only a directional decrease and mask permanent water.

Each value has a reason, checked on the 10 development points only:

- Label-free thresholds on the histograms land at −3.13 dB for the change and −14.4 to −14.6 dB for water.
- −3 dB is the strictest change threshold that keeps dev point DEV-01.
- The VH condition removes 291 ha of likely wet soil and changes no dev point.

It is a transparent rule with no trained model, because 10 points are too few to train on. *(Rubric: data and methods 20 %, independent contribution 15 %.)*

### 5. Results (1:50–2:30)

**On slide:** Flood map (`notebooks/media/hero_map.png`). Four big numbers:

- Likely newly flooded: **10,230 ha**
- Potentially exposed cropland: **5,307 ha**
- Potentially exposed drivable roads: **32.3 km** (indicative)
- Potentially exposed roads, all classes: **75.8 km** (indicative)

Small bar chart: exposed km by OSM `highway` class (track 39.0, unclassified 24.2, residential 4.8, service 4.1, trunk 1.9, secondary 1.1).

**Speaker notes:**

- Read the four numbers. Tracks make up 39 of the 76 km, which is why drivable roads are reported separately.
- Major roads under water: trunk A373a (about 1.9 km) and secondary D045 (about 1.0 km).
- Range: 5,085 ha high-confidence only, up to 11,827 ha including "possible". ±1 dB on the water threshold gives 9,000–10,985 ha.
- Road totals are indicative because OSM postdates 2020. "Potentially exposed" is not confirmed damage.

*(Rubric: working solution 30 %, quality of results 20 %.)*

### 6. Validation (2:30–3:05)

**On slide:** The 5-category table: 10 correctly detected · 0 false positives · 4 missed · 14 correctly non-flooded · 8 uncertain = 36. Small map of validation points coloured by category (`notebooks/media/validation_map.png`). One example per type:

- detected: VAL-12, VV −11.2 dB to −19.8 dB;
- missed: VAL-04, VV rose 5.0 dB, double bounce among crops;
- near miss: VAL-20, wet soil at −12.7 dB, rejected by the water threshold.

**Speaker notes:**

- Thresholds were never tuned on these 36 points.
- All four misses are water hidden by vegetation or too shallow and short-lived for radar, so the area is more likely an underestimate. Some disagreement may be the 1-day gap between Sentinel-2 (4 May) and the radar (5 May).
- Say plainly: 36 points describe the sample, not area-wide accuracy.
- Area-wide consistency checks:
  - 94 % of our flood is also new water in Sentinel-2 (IoU 0.64, 0.85 in the main body).
  - Copernicus EMS GFM on the same radar pass gives IoU 0.67, and we map 94 % of GFM's flood.

*(Rubric: validation 20 %, independent contribution 15 %.)*

### 7. Product: inspection list, web map, bot (3:05–3:45)

**On slide:** Screenshot of priority marker #1 with its popup. Screenshot of the swipe compare and the click-a-place report. Phone screenshot of the Telegram bot reply with its inline buttons.

**Speaker notes:**

- 15 ranked inspection locations, each with a reason: flooded drivable road stretches, large flooded cropland blocks, settlement edges, one uncertain high-impact zone.
- Read #1: 1.88 km of trunk road A373a flooded, longest stretch 0.39 km, medium confidence.
- Web demo: drag a divider between any two layers. Click any place to see its radar before and after and why it was or was not flagged. Share a place with a `?lat=..&lon=..` link.
- Bot: tap a button or send a location. The reply says inside or outside the mapped flood, the distance to the water, the nearest school or clinic outside the flood, and a route that avoids flooded road segments. Buttons show the before/after radar and open the place on the web map.
- Be honest: this is a **post-event lookup** on the 5 May snapshot, not a forecast. Routes are indicative and limited to the pilot area.

*(Rubric: working solution and demo 30 %.)*

### 8. Reproducibility (3:45–4:10)

**On slide:** Three commands:
```
python -m src.common.paths          # check the data pack
python -m src.flood.run_pipeline    # rebuild all outputs/ (~20–35 s)
streamlit run app/streamlit_app.py  # web demo
```
Repo tree with `outputs/` (all 7 required files plus extra checks). 19 automatic output checks, tests in GitHub Actions. Live site auto-deploys from git. Attribution line.

**Speaker notes:**

- A clean clone, the data pack and one command rebuild every required output in about 20–35 s on a laptop, with no Earth Engine.
- Parameters are in `config/params.yaml`, reasons in `docs/METHODS.md` (English, Russian, Uzbek).
- AI disclosure: both of us used AI coding assistants to draft code and documents. Zafarbek chose the method and every parameter and checked the numbers. Elyorbek defined the product and safety rules and tested the app and bot. Each of us reviewed and confirmed our own part. Details are in the README.

*(Rubric: reproducibility 15 %, independent contribution 15 %.)*

### 9. Limitations (4:10–4:35)

**On slide:** Six short bullets:
- 4-day gap after the breach; 1-day gap between optical reference and radar
- Wet irrigated fields → possible false positives
- Double bounce in crops, trees, villages → missed flooding (only 1.8 % of built-up land mapped as flooded)
- Smooth surfaces (asphalt, levelled fields)
- OSM postdates 2020 → road totals and routes indicative
- "Potentially exposed" ≠ damage; 36 points ≠ area-wide accuracy

**Speaker notes:** Do not rush this slide. Experts reward knowing where the method fails. Point to priority FL-015, the uncertain zone beside road D045, as an example of flagging doubt instead of hiding it. *(Rubric: data and methods 20 %.)*

### 10. Next steps (4:35–5:00)

**On slide:**
- Run on any new event: pull Sentinel-1 from the Copernicus Data Space Ecosystem, same pipeline
- Terrain: the Copernicus DEM GLO-30 check is already in (0 ha of flood more than 10 m above local water). Next is a HAND filter for hillier areas.
- Keep comparing with CEMS Global Flood Monitoring (done for this event: IoU 0.67)
- Field verification with Galileo HAS / OSNMA geotagged photos
- Hand the bot and map to MChS and khokimiyats as a post-event tool

**Speaker notes:** Close with the one-line value: within hours of a radar pass, a responder gets the flood extent, the exposed assets and a ranked list of where to look first, all from free EU data. Then move to the live demo (60 s path in `docs/DEMO_SCRIPT.md`).

---

## Likely Q&A (prepare short answers)

- **Why −15 dB and not Otsu?** Otsu gives −12.0 dB but is biased towards the larger class when water is only about 15 % of the pixels. Two label-free methods suited to unbalanced classes give −14.55 dB (Kittler–Illingworth) and −14.38 dB (Gaussian mixture). We took −15 dB, slightly stricter, to keep false alarms down. Permanent water has a median of −17.4 dB after filtering.
- **Why −3 dB on the change?** A 3 dB drop means the returned power halved. The label-free Kittler–Illingworth threshold on the change histogram is −3.13 dB. On the dev points, −2 to −3 dB give the same result, and −3.5 dB loses DEV-01.
- **Did VH help against wet soil?** We kept a ΔVH < −1 dB condition. It removes 291 ha (2.8 %), 183 ha of it cropland, mostly small patches with weak cross-pol response, and changes no dev point. Stricter values remove real flood quickly (−3 dB: −18 %). Without field data we cannot prove the removed pixels were wet soil.
- **How do you know the reservoir is excluded?** The permanent-water mask plus the decrease-only rule. The automatic check confirms 0 flood pixels on permanent water and that every flood pixel is a decrease. Show the change layer over the reservoir.
- **Which points did you miss and why?** VAL-04, VAL-06, VAL-07, VAL-13. VAL-04: VV rose 5.0 dB, shallow water among crops (double bounce). VAL-06/07: weak signal in optical too, probably soil that drained by 5 May. VAL-13: −1.5 dB, a flood edge or water under vegetation. None passes even the loosened "possible" rule, so these are not borderline cases.
- **How big is the error on the area?** About ±10 % per dB on the water threshold: 9,000–10,985 ha for ±1 dB. The confidence layer gives 5,085–11,827 ha.
- **What did AI write, and what did you do?** See the README AI disclosure. AI assistants drafted code and text. Zafarbek chose every parameter on the dev points. Elyorbek set the product and safety rules. Each of us reviewed and tested our part.
- **Could this run in near-real time?** The pipeline takes about 20–35 s. The limit is the next Sentinel-1 pass: over this area only Sentinel-1A acquired in 2020, every 12 days on this orbit. S1B failed in December 2021 and S1C launched in December 2024. We do not claim real-time warning.
