# Demo script

Three variants:

- **A.** Stage 1 video, at most 3 minutes. This is what the brief asks for.
- **B.** Stage 2 live demo path, at most 60 seconds, inside the 2-minute Q&A.
- **C.** Extended 7-minute outline, in case Stage 1 turns out to be a 7-minute live slot.

> **Open question.** The brief says Stage 1 is a video of up to 3 minutes with **no live demo**. The team heard "7-minute demo at Stage 1". Ask the organisers before recording. If no answer comes in time, submit the 3-minute video (A) and keep C ready.

All numbers below are copied from `outputs/summary_metrics.csv`, `outputs/exposed_roads_by_class.csv`, `outputs/validation_results.csv` and `outputs/priority_locations.csv`. If the pipeline is rerun, check them again before recording. Say "potentially exposed" for every exposure number and "indicative" for every road number.

Tab and layer names below are as in the app on 5 December. Check them against the live site before recording.

---

## A. Stage 1 video (≤ 3:00)

Record the web app at https://uzspace.raxel.uz at 1920×1080. If the server is slow, run `streamlit run app/streamlit_app.py` locally. Before recording, zoom the browser so the map and the KPI cards fit. Voice-over in English. Add on-screen captions for every number and date.

The brief requires the video to show:

1. pre/post SAR evidence;
2. acquisition dates;
3. the new-flood layer with permanent water removed;
4. the exposure totals;
5. at least one priority location with its reasoning.

The "Brief item" column below shows which row covers each.

| Time | Screen | Voice-over | Brief item |
|---|---|---|---|
| 0:00–0:15 | Title card: "Sardoba dam breach, 1 May 2020: flood extent and exposed assets from Sentinel-1". Team: Zafarbek Soipov (analysis), Elyorbek Raxmatullaev (product). Then the app header with the three dates. | "On 1 May 2020 the Sardoba dam in Syrdarya region failed. Water spread north across farmland and villages. Responders needed to know where it went and which roads and fields it reached. We answer that from free Copernicus radar data." | context |
| 0:15–0:45 | **Responders → Swipe compare** tab. Left: "Radar before: VV, 2020-04-23". Right: "Radar after: VV, 2020-05-05". Drag the divider slowly across the outflow plain. | "Two Sentinel-1A radar images from the same orbit: 23 April, before the breach, and 5 May, four days after it. Radar sees through cloud. Calm water reflects the signal away, so new water turns dark in the 'after' image." | 1, 2 |
| 0:45–1:05 | Right side: "VV change (after − before, dB)". Zoom to the reservoir. Left side: "Permanent water". | "This is the change. Where backscatter dropped, there may be new water. Inside the reservoir it went up, because the water level fell and the margins drained. So we count only a decrease, never an absolute difference, and we remove permanent water from JRC and WorldCover. Reservoir drawdown is never counted as new flooding." | 1, 3 |
| 1:05–1:25 | Left: "Radar after". Right: "Likely new flood". Drag across. Show the "How the flood boundary was found" tab for 3 seconds (histogram). | "A pixel is likely new flood when VV drops by more than 3 dB, ends below −15 dB like open water, and VH also drops. Before that, a Lee 5 by 5 speckle filter, and afterwards we drop patches under 0.2 hectares. We set these values with radar physics and the image histograms and checked them on the 10 development points only, never on the validation set." | 3 |
| 1:25–1:50 | KPI cards at the top, then the **Roads & validation** tab (Responders): road bars by class. | "Inside the pilot boundary: 10,230 hectares of likely new flooding and 5,307 hectares of potentially exposed cropland. 32.3 km of drivable roads and 75.8 km of all mapped roads are potentially exposed. Of that, 39 km are tracks, which is why drivable roads are reported separately. Road totals are indicative because OpenStreetMap is newer than 2020." | 4 |
| 1:50–2:15 | **Safe places & routes** tab, layers: Likely new flooding, Priority locations. Click marker **#1** and read the popup. | "Where should a team go first? We rank 15 locations. Number one: 1.88 km of trunk road A373a, the Tashkent–Jizzakh road, flooded, with the longest continuous stretch, 0.39 km, here. The note gives the evidence: backscatter fell 6.1 dB to −16.9 dB. Confidence medium. The list also includes large flooded cropland blocks, settlement edges, and one uncertain zone flagged for a field check." | 5 |
| 2:15–2:35 | **Validation** tab: 5 category cards. | "Sample check on all 36 validation points: 10 correctly detected, no false positives, 4 missed, 14 correctly dry, 8 uncertain. The misses are water under crops or too shallow for radar to see. This describes the sample, not area-wide accuracy. Across the whole area, 94 % of our flood is also new water in Sentinel-2." | validation |
| 2:35–2:50 | Type `40.56300, 68.49130` into "Check a place" and scroll to the point report (radar before/after, change, decision). Cut to a phone recording of the Telegram bot: tap "Check a point in the flood (demo)", then "Before / after radar". | "Click any place to see what the data says there and why it was or was not flagged. The same check is in our Telegram bot: one tap, and you get the flood status, the nearest safe place and a route on dry roads. It is a post-event lookup for this event, not a forecast." | product |
| 2:50–3:00 | End card: https://uzspace.raxel.uz, @uzsp_h_bot, repo URL. Attribution line: "Contains modified Copernicus Sentinel data [2020]; ESA WorldCover 2020 CC BY 4.0; EC JRC GSW; © OpenStreetMap contributors, ODbL". | "Everything runs locally from the data pack with one command. Code, outputs and method are in the repository." | reproducibility |

Recording checklist:

- [ ] The deployed branch has the final `outputs/`. The sidebar "Core outputs" list shows all files present.
- [ ] Map previews are cached (open the app once before recording), so no spinners appear.
- [ ] The priority #1 popup text is readable at the recording zoom.
- [ ] Bot clip recorded with the flooded demo point. Have the dry demo point ready as a spare take.
- [ ] Total length ≤ 3:00. If over time, cut the bot clip first.

---

## B. Stage 2 live demo path (≤ 60 s)

Start state:

- The app is open on **Swipe compare**, with "Radar before: VV" on the left and "Radar after: VV" on the right, previews cached.
- A second tab shows the bot chat with a demo reply already in it.
- Do not reload during the demo.

| Seconds | Click | Say |
|---|---|---|
| 0–10 | Drag the divider across the plain. | "Radar on 23 April and 5 May, same orbit. New water is dark." |
| 10–20 | Right side → "Likely new flood", left → "Permanent water". | "We count only a backscatter decrease and remove permanent water, so reservoir drawdown is excluded." |
| 20–30 | Point to the KPI cards. | "10,230 hectares flooded, 5,307 hectares of cropland, 32 km of drivable roads, indicative." |
| 30–42 | **Responders → Map & routes** tab, click priority marker **#1**. | "Ranked inspection list: number one is 1.9 km of the flooded Tashkent–Jizzakh trunk road." |
| 42–50 | **Validation** tab. | "36-point sample check: 10 detected, 0 false positives, 4 missed, 14 correct, 8 uncertain. Tuned on the dev points only." |
| 50–60 | Click a flooded spot on the map (route appears), or switch to the bot tab. | "And a post-event lookup: is this place flooded, where is the nearest safe place, and a route that avoids flooded roads." |

Fallbacks:

- Server down: run locally with `streamlit run app/streamlit_app.py`. Keep a laptop with the data pack ready.
- No network: use the screen recording from variant A.
- A deep link opens a prepared place directly: `https://uzspace.raxel.uz/?lat=40.563&lon=68.4913`.

---

## C. Extended 7-minute outline (only if confirmed)

| Time | Block | Content |
|---|---|---|
| 0:00–0:45 | Problem and users | The breach, and why fast extent maps matter. Users: Ministry of Emergency Situations (MChS), regional khokimiyats, water management, residents. Team: Zafarbek Soipov (analysis core), Elyorbek Raxmatullaev (web demo, bot, deployment). |
| 0:45–2:00 | Evidence | Swipe compare: before / after / change, with acquisition dates. The reservoir drawdown trap, and why a directional decrease plus the permanent-water mask solve it. |
| 2:00–3:00 | Method and parameters | Lee 5×5 filter (without it: 25,597 speckle patches and DEV-01 lost). ΔVV < −3 dB (Kittler–Illingworth on ΔVV: −3.13 dB). Post VV < −15 dB (KI −14.55, GMM −14.38, permanent water median −17.4 dB). ΔVH < −1 dB against wet soil (removes 291 ha). Minimum patch 0.2 ha. All checked on the 10 dev points. Sensitivity: ±1 dB on the water threshold gives 9,000–10,985 ha. |
| 3:00–4:00 | Results | The 4 numbers (10,230.30 ha; 5,306.99 ha; 32.34 km and 75.77 km, both indicative). Road breakdown: 39.0 km track, 24.2 km unclassified, 1.9 km trunk. Confidence range 5,085–11,827 ha. Everything labelled "potentially exposed". |
| 4:00–4:45 | Priorities | FL-001, trunk road A373a (1.88 km flooded). FL-004, a 328.3 ha flooded cropland block (high confidence). FL-002, a settlement edge with 86.1 ha of built-up land within 100 m of the flood. FL-015, an uncertain zone beside road D045 flagged for a field check. |
| 4:45–5:30 | Validation and errors | 10 / 0 / 4 / 14 / 8. VAL-04 missed: VV rose 5.0 dB, shallow water among crops (double bounce). VAL-20 near miss: wet irrigated soil, −12.7 dB, rejected by the water threshold. 1-day gap between S2 (4 May) and S1 (5 May). Not area-wide accuracy. Area-wide checks: 94 % of our flood is new water in Sentinel-2 (IoU 0.64). Against Copernicus EMS GFM on the same pass, IoU is 0.67 and we map 94 % of GFM's flood. |
| 5:30–6:30 | Product layer | Click-a-place report, safe places and routes, Telegram bot with inline buttons. Post-event lookup, not a forecast. Limits: OSM postdates 2020, and routes are clipped to the pilot area. |
| 6:30–7:00 | Reproducibility and next steps | One-command pipeline (about 20–35 s), 19 automatic output checks, tests in CI, live site with auto-deploy. Next: run on new events from the Copernicus Data Space Ecosystem, field checks with Galileo HAS/OSNMA. |
