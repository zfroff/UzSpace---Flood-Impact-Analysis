# Pitch outline (≤ 5 minutes)

10 slides, about 30 seconds each. Numbers in `[TODO core: ...]` come from `outputs/` after the final pipeline run. Say them exactly as in `outputs/summary_metrics.csv`. Every exposure number is "potentially exposed", and every road number is "indicative".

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

**On slide:** "Sardoba dam breach, 1 May 2020: where did the water go, and what did it reach?" Team name `[TODO]`, members `[TODO]`, Challenge 1, Uzspace Hackathon. Live URL and repo URL.

**Speaker notes:** One sentence: we map new flooding from Sentinel-1 radar and turn it into an inspection list and a lookup tool for responders.

### 2. Problem and users (0:15–0:45)

**On slide:** Map of the pilot area with the breach point. Three bullets: field reports are slow and partial; optical satellites are blocked by cloud; responders need *where* and *what* within days. Users: Ministry of Emergency Situations (MChS), regional khokimiyats (Sardoba, Akaltyn, Mirzaabad districts), water-management bodies, road and agriculture agencies, residents.

**Speaker notes:** Each user needs something different. MChS needs the extent and where to send teams first. Khokimiyats need exposed cropland and settlements for relief planning. Water management needs to tell reservoir drawdown apart from new flooding. Residents need "am I in it, where do I go". *(Rubric: framing for demo 30 %.)*

### 3. Data (0:45–1:15)

**On slide:** Timeline: 19 Apr S2 · 23 Apr S1 (pre) · **1 May breach** · 4 May S2 · 5 May S1 (post). Data list: Copernicus Sentinel-1A IW GRD RTC (orbit 151, VV/VH, 10 m); JRC Global Surface Water + ESA WorldCover 2020 (permanent water); WorldCover 2020 class 40 (cropland); OpenStreetMap roads and POIs. All in EPSG:32642.

**Speaker notes:** All of it is EU Copernicus or open data, and everything runs offline from the 88 MB pack. Mention the 4-day gap: the map shows 5 May, not the peak. Sentinel-2 is used only as the organisers' validation reference, not in detection `[TODO core: confirm]`. *(Rubric: data and methods 20 %.)*

### 4. Method (1:15–1:50)

**On slide:** Flow diagram: speckle filter → post − pre VV < `[TODO core: X dB]` AND post VV < `[TODO core: X dB]` → remove permanent water → remove patches < `[TODO core: X ha]` → clip to pilot boundary → intersect cropland and roads. Side panel: change image of the reservoir, red (decrease) outside, blue (increase) on the drained margins.

**Speaker notes:** The key point is the reservoir. The water level dropped, so backscatter went *up* on the drained margins. An absolute difference would count that as flooding. We count only a directional decrease and mask permanent water. Parameters were tuned on the 10 development points only `[TODO core: one line on what was tried, e.g. VH condition rejected/kept and why]`. It is a transparent rule, with no trained model: 10 points are too few to train on. *(Rubric: data and methods 20 %, independent contribution 15 %.)*

### 5. Results (1:50–2:30)

**On slide:** Flood map (new flood light blue, permanent water dark blue). Four big numbers:
- Likely newly flooded: `[TODO core: X ha]`
- Potentially exposed cropland: `[TODO core: X ha]`
- Potentially exposed drivable roads: `[TODO core: X km]` (indicative)
- Potentially exposed roads, all classes: `[TODO core: X km]` (indicative)

Small bar chart: exposed km by OSM `highway` class.

**Speaker notes:** Read the four numbers. Point out that `[TODO core: e.g. tracks]` make up most of the all-roads length, which is why drivable roads are reported separately. Road totals are indicative because OSM postdates 2020. "Potentially exposed" is not confirmed damage. *(Rubric: working solution 30 %, quality of results 20 %.)*

### 6. Validation (2:30–3:05)

**On slide:** The 5-category table (counts `[TODO core]`, sum 36, uncertain = 8), plus a small map of validation points coloured by category. One example per error type: `[TODO core: point_id and cause]`.

**Speaker notes:** Thresholds were never tuned on these 36 points. Name the main error cause, for example misses near vegetation from double-bounce, or water that receded or spread in the 1 day between the Sentinel-2 reference (4 May) and the radar (5 May). Say plainly: 36 points describe the sample, not area-wide accuracy. *(Rubric: validation 20 %, independent contribution 15 %.)*

### 7. Product: inspection list, web map, bot (3:05–3:45)

**On slide:** Screenshot of priority marker #1 with its popup. Screenshot of a safe place and route. Phone screenshot of the Telegram bot reply.

**Speaker notes:** At least 10 ranked inspection locations, each with a reason: flooded drivable road stretches, large flooded cropland blocks, settlement edges, uncertain high-impact zones. Read #1: `[TODO core: reason]`. Then the lookup: send a location and get inside/outside the mapped flood, distance to water, the nearest school or clinic outside the flood, and a route that avoids flooded road segments. Be honest: this is a **post-event lookup** on the 5 May snapshot, not a forecast. Routes are indicative and limited to the pilot area. *(Rubric: working solution and demo 30 %.)*

### 8. Reproducibility (3:45–4:10)

**On slide:** Three commands:
```
python -m src.common.paths          # check the data pack
python -m src.flood.run_pipeline    # rebuild all outputs/
streamlit run app/streamlit_app.py  # web demo
```
Repo tree with `outputs/` (all 7 required files). Live site auto-deploys from git. Logos/attribution line.

**Speaker notes:** Clean clone + data pack + one command rebuilds every output in `[TODO core: N s]` on a laptop, with no Earth Engine. Parameters are in `config/params.yaml`, reasons in `docs/METHODS.md`. AI disclosure: code was drafted with AI coding assistants under our direction. We chose the method and parameters, and reviewed and tested everything. Details are in the README. *(Rubric: reproducibility 15 %, independent contribution 15 %.)*

### 9. Limitations (4:10–4:35)

**On slide:** Six short bullets:
- 4-day gap after the breach; 1-day gap between optical reference and radar
- Wet irrigated fields → false positives
- Double-bounce in crops, trees, villages → missed flooding
- Smooth surfaces (asphalt, levelled fields)
- OSM postdates 2020 → road totals and routes indicative
- "Potentially exposed" ≠ damage; 36 points ≠ area-wide accuracy

**Speaker notes:** Do not rush this slide. Experts reward knowing where the method fails. Point to the uncertain priority location as an example of flagging doubt instead of hiding it. *(Rubric: data and methods 20 %.)*

### 10. Next steps (4:35–5:00)

**On slide:**
- Run on any new event: pull Sentinel-1 from the Copernicus Data Space Ecosystem, same pipeline
- Add a HAND / Copernicus DEM filter against elevated false positives `[TODO core: mention the existing terrain check if kept]`
- Cross-check with CEMS Global Flood Monitoring
- Field verification with Galileo HAS / OSNMA geotagged photos
- Hand the bot and map to MChS and khokimiyats as a post-event tool

**Speaker notes:** Close with the one-line value: within hours of a radar pass, a responder gets the flood extent, the exposed assets and a ranked list of where to look first, all from free EU data. Then move to the live demo (60 s path in `docs/DEMO_SCRIPT.md`).

---

## Likely Q&A (prepare short answers)

- Why −X dB and not Otsu? → `[TODO core]`
- Why not VH? / Did VH help against wet soil? → `[TODO core]`
- How do you know the reservoir is excluded? → permanent-water mask plus decrease-only rule; show the change layer over the reservoir.
- Which points did you miss and why? → `[TODO core: examples from validation]`
- What did AI write, and what did you do? → see the README AI disclosure. Be specific about who chose the parameters.
- Could this run in near-real time? → The pipeline is fast `[TODO core: N s]`. The limit is the next Sentinel-1 pass (6–12 days in 2020 with S1A+S1B; S1B failed in Dec 2021, S1C launched Dec 2024). We do not claim real-time warning.
