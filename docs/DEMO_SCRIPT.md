# Demo script

Three variants:

- **A.** Stage 1 video, at most 3 minutes. This is what the brief asks for.
- **B.** Stage 2 live demo path, at most 60 seconds, inside the 2-minute Q&A.
- **C.** Extended 7-minute outline, in case Stage 1 turns out to be a 7-minute live slot.

> **Open question.** The brief says Stage 1 is a video of up to 3 minutes with **no live demo**. The team heard "7-minute demo at Stage 1". Ask the organisers before recording. If no answer comes in time, submit the 3-minute video (A) and keep C ready.

Numbers in `[TODO core: ...]` come from `outputs/summary_metrics.csv` and `outputs/priority_locations.csv`. Copy them in only after the final pipeline run, and say them exactly as written there.

---

## A. Stage 1 video (≤ 3:00)

Record the web app at https://uzspace.raxel.uz (or `streamlit run app/streamlit_app.py` locally if the server is slow) at 1920×1080. Before recording, zoom the browser so the map and sidebar fit. Voice-over in English. Add on-screen captions for every number and date.

The brief requires the video to show: (1) pre/post SAR evidence, (2) acquisition dates, (3) the new-flood layer with permanent water removed, (4) the exposure totals, (5) at least one priority location with its reasoning. The marked rows below cover these.

| Time | Screen | Voice-over (draft) | Brief item |
|---|---|---|---|
| 0:00–0:15 | Title card: "Sardoba dam breach, 1 May 2020: flood extent and exposed assets from Sentinel-1". Then the map with the pilot boundary. | "On 1 May 2020 the Sardoba dam in Syrdarya region failed. Water spread north across farmland and villages. Responders needed to know where the water went and which roads and fields were affected. We answer that from free Copernicus radar data." | context |
| 0:15–0:40 | Sidebar shows dates. Radar evidence: **Before (2020-04-23)**, then **After (2020-05-05)**. | "Two Sentinel-1A radar images from the same orbit: 23 April, before the breach, and 5 May, four days after. Radar sees through cloud. Calm water reflects the signal away, so new water shows up dark in the 'after' image." | 1, 2 |
| 0:40–1:05 | Radar evidence: **Change (after − before)**. Zoom to the reservoir. Toggle **Permanent water (excluded)** on. | "This is the change. Red means backscatter dropped, a candidate for new water. Inside the reservoir it went up, because the water level fell and the margins drained. That is why we only count a decrease, never an absolute difference, and we remove permanent water from JRC and WorldCover. Reservoir drawdown is never counted as new flooding." | 1, 3 |
| 1:05–1:25 | Turn on **Likely new flooding**. Switch radar evidence to None. Briefly show the "How the flood boundary was found" tab with the histogram. | "Likely new flooding after a speckle filter, a [TODO core: X dB] decrease threshold, a darkness test, and removal of patches under [TODO core: X ha]. We tuned these only on the 10 development points, never on the validation set." | 3 |
| 1:25–1:50 | **Impact numbers** tab: the 4 metric tiles, then the bar chart by road class. | "Inside the pilot boundary: [TODO core: X] hectares of likely new flooding, [TODO core: X] hectares of potentially exposed cropland, [TODO core: X] km of drivable roads and [TODO core: X] km of all mapped roads. The breakdown shows that most of the length is [TODO core: e.g. tracks], so they do not inflate road totals. Road totals are indicative, because OpenStreetMap is newer than 2020." | 4 |
| 1:50–2:15 | Back to Map. Turn on **Priority locations**. Click marker **#1** and read the popup. | "Where should a team go first? We rank [TODO core: N] locations. Number one: [TODO core: priority_reason of FL-001, e.g. a flooded stretch of a trunk road]. Confidence: [TODO core]. The note gives the radar evidence behind it." | 5 |
| 2:15–2:30 | **Validation** tab: 5-category table. Optionally map with validation points on. | "Sample check on all 36 validation points: [TODO core: a] correctly detected, [b] false positives, [c] missed, [d] correctly dry, 8 uncertain. This describes the sample, not area-wide accuracy. Misses are mostly [TODO core: reason]." | validation |
| 2:30–2:50 | Safe places and a route on the map `[TODO Dev B: final UI]`, then a phone screen recording of the Telegram bot replying to a shared location. | "For people on the ground, the same map works as a lookup: am I inside the mapped flood, where is the nearest school or clinic outside it, and which road avoids flooded sections. The Telegram bot gives the same answer when you send it a location. It is a post-event lookup for this event, not a forecast." | product |
| 2:50–3:00 | End card: repo URL, live URL, data attribution line ("Contains modified Copernicus Sentinel data [2020]; ESA WorldCover 2020 CC BY 4.0; EC JRC GSW; © OpenStreetMap contributors, ODbL"). | "Everything runs locally from the data pack with one command. Code, outputs and method are in the repository." | reproducibility |

Recording checklist:

- [ ] Final `outputs/` are on the deployed branch, and the sidebar "Core outputs status" shows all files present.
- [ ] Map previews are cached (open the app once before recording), so no spinners appear.
- [ ] Priority #1 popup text is readable at the recording zoom.
- [ ] Bot clip recorded with a location inside the flood and one outside, but only one is shown in the video.
- [ ] Total length ≤ 3:00. Cut the bot clip first if over time.

---

## B. Stage 2 live demo path (≤ 60 s)

Start state: app already open on the **Map** tab, previews cached, radar evidence set to **Change**, all layers default. A second tab is open with the bot chat. Do not reload during the demo.

| Seconds | Click | Say |
|---|---|---|
| 0–10 | Sidebar: **Before**, then **After**. | "Radar on 23 April and 5 May, same orbit. New water is dark." |
| 10–20 | **Change**, then **Likely new flooding** on, permanent water visible. | "We count only a backscatter decrease and remove permanent water, so reservoir drawdown is excluded." |
| 20–32 | Click priority marker **#1**. | "Ranked inspection list: number one is [TODO core: short reason]." |
| 32–45 | **Impact numbers** tab. | "[TODO core: X] ha flooded, [X] ha cropland, [X] km drivable roads, indicative." |
| 45–52 | **Validation** tab. | "36-point sample check, 5 categories, tuned on dev points only." |
| 52–60 | Click a point on the map for safe place and route `[TODO Dev B]`, or show the bot reply already in chat. | "And a post-event lookup for responders: nearest safe place and a route that avoids flooded roads." |

Fallbacks:

- Server down: run locally with `streamlit run app/streamlit_app.py`. Keep a laptop with the data pack ready.
- No network: use the screen recording from variant A.

---

## C. Extended 7-minute outline (only if confirmed)

| Time | Block | Content |
|---|---|---|
| 0:00–0:45 | Problem and users | The breach, why fast extent maps matter. Users: Ministry of Emergency Situations (MChS), regional khokimiyats, water management, residents. |
| 0:45–2:00 | Evidence | Before / after / change, with acquisition dates. The reservoir drawdown trap and why a directional decrease plus the permanent-water mask solve it. |
| 2:00–3:00 | Method and parameters | Speckle filter, thresholds, min patch size, all tuned on the 10 dev points. Histogram tab. `[TODO core: what was tried and rejected, e.g. VH condition]`. |
| 3:00–4:00 | Results | 4 numbers, road breakdown by class (why tracks are separated), cropland share. Everything labelled "potentially exposed", roads "indicative". |
| 4:00–4:45 | Priorities | Walk through 2–3 priority locations: one road, one cropland block, one settlement edge or uncertain zone. |
| 4:45–5:30 | Validation and errors | 5-category table, one example per error type, causes (wet soil, double-bounce, 1-day gap). Not area-wide accuracy. |
| 5:30–6:30 | Product layer | Safe places, route, Telegram bot live. Post-event lookup, not a forecast. Limits (OSM postdates 2020, routes clipped to pilot area). |
| 6:30–7:00 | Reproducibility and next steps | One-command pipeline, README, live site. Next: run on new events from Copernicus Data Space, add HAND/DEM filter, field checks with Galileo HAS/OSNMA. |
