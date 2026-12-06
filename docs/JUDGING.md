# JUDGING.md: how we get scored, and what that means for the work

Source: UzSpace Hackathon 2026 pitch-training slides (slides 01, 05, 06, 07, 09, 20, 23, 24, 26, the "don'ts" slide,
and the Challenge 2 example pitch slides 02/10, 04/10, 10/10). Everything below is taken from those slides. Where a
line is our own reading of what a slide means for Challenge 1, it is marked **(our reading)**.

This file is for any agent (Claude Code, Codex, Cursor, …) and any human on the team. Read it together with
`AGENTS.md`, which holds the technical rules from the challenge brief. When the two overlap, both apply.

---

## 0. The one rule behind everything

> "Credible evidence, sound and reproducible methodology, practical usability for end users, and honest reporting of
> limitations outweigh purely visual polish." (Uzspace Challenge Book)

The slide title is **"Evidence beats hype."** Every decision in this repo should be judged against it: a plain map
with a correct number, a stated error count and an honest caveat beats a pretty dashboard with an unverified number.

---

## 1. The scoring rubric (same for all 4 challenges)

| Criterion | Weight | What the jury wants to see |
|---|---|---|
| **Working Solution & Live Demo** | **30%** | Runs live on real data; claimed features actually work, not mocked |
| **Data & Methods** | 20% | Right satellite sensors, justified GIS/AI method, documented provenance |
| **Validation & Quality of Results** | 20% | Quantitative accuracy/error vs a baseline or reference; stated limits |
| **Reproducibility & Documentation** | 15% | Complete public GitHub repo and a README.md anyone can run |
| **Independent Technical Contribution** | 15% | Your own engineering; clear code explanation and AI disclosure |

**CRITICAL GATE:** the average score on *Working Solution & Live Demo* must be **≥ 5 / 10** to advance to Stage 2
(Top 10). A great README does not rescue a demo that doesn't run.

### How each expert scores

There are 4 experts. Each scores independently, in whole numbers from 1 to 10. **A criterion without evidence is
scored only on what is shown.** Intentions, plans and "it would work if…" earn nothing.

| Band | Level | What the jury sees (verified evidence, not intention) |
|---|---|---|
| 9–10 | Excellent | Runs live on **new expert input**; quantitative accuracy **and honest failure cases**; reproducible **from the README alone**; team explains any code |
| 7–8 | Strong | Clearly met with minor gaps; working demo confirmed; solid GIS/AI methodology and strong team understanding |
| 5–6 | Adequate | Works only in part or partially verified; noticeable gaps in validation, reasoning or documentation |
| 1–4 | Weak | Incomplete or mocked demo; cannot run or reproduce; **unverified copied or AI-generated code the team cannot explain** |

---

## 2. What this means for the code (instructions for agents)

### 2.1 Working solution & live demo (30%, and the gate)

- **Nothing mocked, ever.** No hard-coded result numbers, no placeholder maps, no fake CSV rows, no "TODO: real
  data" paths that silently fall back to dummy data. If a step can't run yet, it must fail loudly, not pretend.
  (The `exposure` branch may build against a *test* `flood_mask.tif` during development, per `AGENTS.md`, but the
  demo and every reported number must come from the real mask.)
- **It must run on "new expert input".** The 9–10 band asks for this explicitly. **(our reading)** An expert may
  hand us different dates, a different threshold, a different boundary or new check points. So:
  - No absolute paths and no machine-specific paths in code. Paths come from one config (or CLI arguments) with
    sensible defaults pointing at `data/uzspace_ch1_sardoba_flood_pack/`.
  - Thresholds, speckle-filter size, minimum patch size, input rasters, AOI and point files are parameters, not
    constants buried in functions.
  - One command reproduces everything end to end (e.g. `python run_pipeline.py`), and the same command accepts
    overrides (e.g. `--threshold -3.0 --aoi path/to/other.gpkg --points path/to/points.gpkg`).
  - Inputs are validated up front (CRS, grid alignment, NoData) with a clear error message, so a new input fails
    with an explanation instead of a traceback mid-run.
- **Fast enough to run live.** The example pitch bragged "< 15 sec on CPU · zero GPU". Aim for the full pipeline to
  run in well under a minute on a laptop CPU. No GPU, no cloud account, no Earth Engine, no Colab (also required
  by `AGENTS.md`). Print how long each step took.
- **One end-to-end user flow** has to work, because that's what the demo video shows (section 5): pick date/region →
  toggle satellite and method layers → inspect priority sites → show summary metrics → export CSV/GeoJSON. Build an
  interactive map (folium is already in `requirements.txt`) or a notebook that executes on real data. Static slides
  don't count as a demo.

### 2.2 Data & methods (20%)

- Use and **name the right sensor**: Sentinel-1A SAR (C-band, gamma0 RTC, dB) for flood change, because radar sees
  through cloud and water is dark (specular) in SAR. Sentinel-2 is only a reference / sanity check.
- **Justify the method over alternatives.** For each choice, the README and slide 04 say what was chosen and why,
  e.g. a log-ratio / dB-difference threshold over an absolute difference (the brief forbids absolute difference
  because it would count reservoir drawdown and other increases), a simple threshold over a trained model
  (fast, auditable, only 10 dev points to tune on).
- **Every step has a number.** The example pipeline slide listed exact thresholds per step (ΔNDVI < −0.10,
  ΔNDBI > +0.12, ≥ 1,000 m² patches). Our equivalent **(our reading)**:
  1. **Mask:** exclude permanent water (`permanent_water_mask.tif == 1`) and NoData.
  2. **SAR change:** post − pre < *T* dB (state *T*), after a named speckle filter with a stated window size.
  3. **Minimum mapping unit:** drop patches smaller than *N* m² (state *N*); this removes speckle noise.
  4. **Exposure + rank + tag:** overlay cropland and roads, rank locations, tag every result
     **"potentially exposed"**.
- **Every flagged pixel must be auditable**: someone should be able to pick any pixel and see pre dB, post dB, the
  difference, and which rule kept or dropped it. Keep intermediate rasters (or make them reproducible on demand).
- **Documented provenance:** for every dataset, record sensor/source, acquisition date(s), resolution, CRS, license
  and known gaps (section 7, item 4).

### 2.3 Validation & quality of results (20%)

- Report **quantitative** accuracy against the reference: the 36 validation points, with counts per category, not
  just a percentage. Error counts (false positives, false negatives) are what the jury expects to see on slide 07.
- Compare against a **baseline** as well **(our reading)**: e.g. a naive rule (any backscatter drop, no water mask,
  no speckle filter, no minimum patch size) scored on the same 36 points, so the jury can see what each step adds.
- **No tuning on validation** (from `AGENTS.md`): thresholds are tuned only on the 10 dev points. Say so explicitly.
- **Show honest failure cases.** The 9–10 band asks for them. Pick the actual misclassified validation points,
  show the SAR before/after for each, and explain why it failed (wet irrigated soil, double-bounce near vegetation
  or buildings, smooth asphalt looking like water, the 4-day gap after the breach, etc.).
- **State the limits of the check:** 36 points are a sample. Never claim they prove area-wide accuracy (section 8).

### 2.4 Reproducibility & documentation (15%)

- The benchmark for 9–10: **"An Expert can install and run your solution from README.md alone, without help from
  your team."** Write the README for a stranger on a fresh laptop. Test it that way: fresh clone, fresh venv, follow
  the README literally, copy-paste every command.
- The repo **must be public** for submission (verify it in an incognito window).
- Pin dependencies in `requirements.txt`; state the Python version (3.11).
- The data pack is not committed (it's git-ignored and ~88 MB). The README must say exactly where to get it and where
  to unzip it so the paths work. **(our reading)** Because the expert won't have our data otherwise, this step is the
  most likely place for reproduction to break; make it impossible to get wrong (exact folder name, a check script
  that confirms the files are present and on the right grid).
- **Include exportable results in the repo** (GeoJSON / CSV / GeoTIFF). The data pack stays out, but the final
  `outputs/` files listed in `AGENTS.md` should be committed so the jury can open them without running anything.
  **(our reading)** Keep them small; if a GeoTIFF is large, compress it (LZW/DEFLATE) or commit a vector version.

### 2.5 Independent technical contribution (15%)

- The weak band explicitly lists **"unverified copied or AI-generated code the team cannot explain."** So any code an
  agent writes must be code the team can explain line by line under questioning:
  - Prefer short, plain functions over clever one-liners. One step = one function = one file section.
  - Comment the *why* (the physics or the brief's rule), not the *what*.
  - No unused abstractions, no frameworks the task doesn't need, no dependencies that aren't already in
    `requirements.txt` unless there's a clear reason.
  - After writing non-trivial code, give the human a short plain-language walkthrough of what it does and why, so
    they can answer jury questions about it.
- **AI disclosure is mandatory** and must be explicit about which significant components were AI-assisted
  (section 7, item 7). Be honest and specific. The disclosure lives in the README; it's not a reason to put tool
  attribution in commit metadata.
- The README and slide 10 say **who built what**: each person's name next to the concrete component they built
  (example from the slides: "GIS & Sentinel-2 grid", "Change math & 26-pt audit", "Web dashboard & CSV export",
  "Priority logic & pitch").

---

## 3. Challenge 1 specifics: "Tailor your proof to your challenge"

The slide for **Challenge 1 · Flood extent & exposed assets** says:

- Report **flooded area (ha)**, **exposed cropland (ha)** and **roads (km)**.
- **Separate permanent water**; mark results **indicative if dates differ** (e.g. OSM roads postdate 2020; the S2
  reference is 4 May while the SAR pass is 5 May; the breach was 1 May, 4 days before the SAR pass).
- **≥ 30-point check across 5 categories.** We have 36 validation points in 5 non-overlapping categories, which meets
  this.
- Label everything **"potentially exposed"**, never "damaged" or "destroyed".

Units are always exact and stated: hectares for area, kilometres for road length, decimal degrees (EPSG:4326) only
for exported lat/lon. All area/length math in EPSG:32642 (see `AGENTS.md`).

For reference, the other challenges' proof requirements (not ours, listed only so nobody mixes them up):
Challenge 2 (illegal construction) asks for candidate site counts, a review queue and a ≥ 20-point check labelled
"requires review"; Challenge 3 (urban heat, Tashkent) asks for Landsat 8/9 LST in °C with QA_PIXEL cloud masking
and persistence across summer dates; Challenge 4 (deforestation) asks for 2018 vs 2025 loss compared against Hansen
GFC with ≥ 50 points and precision/recall/F1.

---

## 4. The one-sentence core idea

**Formula:** [Prototype] helps [specific user] to [concrete decision] using [satellite data + method], verified by
[metric / check].

- **Name a real user** (the slides' examples: emergency planners, Tashkent hokimiyat). **(our reading)** For us:
  e.g. the Syrdarya regional hokimiyat / emergency services / agriculture department deciding where to send field
  teams and which roads to check first.
- **Name the sensor and the exact output** (the slides' own example: "Sentinel-1 flood map in ha").
- **Skip buzzwords** (no "revolutionary AI platform").

**Draft for us (our reading; fill in real numbers once results exist, never before):**
"Our prototype helps Syrdarya emergency planners decide which fields and roads to inspect first after the Sardoba dam
breach, using Sentinel-1 radar change detection (before 23 Apr vs after 5 May 2020) to map X ha of new flooding,
verified against 36 independent check points (Y of 28 non-uncertain points correct)."

**20-second reviewer test:**
1. Say the sentence to someone outside the team.
2. Ask them to repeat what data goes in and what decision comes out.
3. If they hesitate or sound vague, simplify and rewrite.
4. Judges must grasp what we built within the **first 45 seconds**.

---

## 5. The 3-minute MVP video

1. **Real prototype only.** Screen-record the actual interactive map, dashboard or notebook executing on real data.
   **Static slide walkthroughs are not accepted.**
2. **One end-to-end user flow:** select date/region → toggle satellite and method layers → inspect priority sites →
   display summary metrics → export CSV/GeoJSON.
3. **Narrate value, not clicks.** Clear English voiceover. Explain why each layer matters to the user, zoom into key
   zones, skip background music and long loading waits (cut them out).
4. **Local MP4, 3:00 hard cap.** Saved locally on the Team Leader's laptop **before 12:00**. Aim for **2:15–2:45**
   so it fits comfortably inside Stage 2.

Recording tools: OBS Studio (free), Loom, Windows: Win + G, Mac: Cmd + Shift + 5. **Test offline playback.**

**(our reading)** Agents building the demo should make sure each step of that flow is one click/one cell, loads
fast, and that the export buttons/cells write the real files in `outputs/`.

---

## 6. The deck: ten slides built for the rubric

**Max 10 slides** in the submitted presentation. Extra technical charts go to Q&A backup slides or into the README.

### Part 1 · Frame & build (slides 1–5)

| # | Slide | Content | For us (our reading) |
|---|---|---|---|
| 01 | Title & one-liner | Team, challenge, clear 1-sentence value | Team name, "Challenge 1: Flood extent & exposed assets", the sentence from section 4 |
| 02 | Problem & end user | Who needs this decision and why current tools fail | Who decides where to send help after a dam breach; clouds block optical, field surveys are slow |
| 03 | Data & provenance | Sensors, dates, resolution, CRS, licenses and gaps | S1A 2020-04-23 / 2020-05-05, 10 m, EPSG:32642, WorldCover, OSM (postdates 2020), licenses, gaps |
| 04 | Method & pipeline | GIS/AI workflow and why it was chosen over alternatives | The 4-step auditable pipeline (section 2.2) with every threshold on the slide |
| 05 | Working prototype | MVP demo video (≤ 3 min) or live tool walkthrough | The video from section 5 |

### Part 2 · Prove & deliver (slides 6–10)

| # | Slide | Content | For us (our reading) |
|---|---|---|---|
| 06 | Results & key metrics | Headline maps, priority ranking, exact units | Flood map; ha flooded, ha cropland, km roads (drivable / all); top-10 priority list |
| 07 | Quantitative validation | Baseline/reference comparison, error counts | 36-point results per category, error counts, baseline vs our method |
| 08 | Honest limitations | False positives, clouds/shadows, caveats | Wet soil, double-bounce, smooth asphalt, 4-day gap, OSM date mismatch, sample ≠ area-wide accuracy |
| 09 | Reproducibility & AI | Public GitHub, README steps and AI disclosure | Repo URL, the one command, AI-use disclosure |
| 10 | Team & next steps | Who built what + realistic pilot path in Uzbekistan | Name → component; a 3-month pilot plan |

### Patterns from the example pitch (Challenge 2, "OrbitCheck")

- **Lead with the headline number in the slide title.** Example: "527 km² Growing Faster Than Inspections".
  **(our reading)** e.g. "X ha of new flooding, Y ha of it cropland" once the numbers exist.
- **Problem slide in three blocks:** USER (e.g. "Tashkent urban & cadastral inspectors"), PAIN ("Manual patrols
  cover only a fraction"), GAP ("OSM lags · Never proves permits").
- **Before/after imagery side by side**, each panel labelled with what it is, date, sensor and resolution
  ("BEFORE · 2023-08-17 (Sentinel-2B, 10 m)", "AFTER · 2025-08-16 (New Construction Zone)"), a **scale bar**
  (500 m), a box around the change, and a caption with the **point ID, coordinates and date range**
  ("VAL-05 (41.29°N, 69.47°E) · Aug 2023 → Aug 2025").
- **Pipeline slide:** numbered steps, each with its exact rule and threshold, plus a one-line "why this method" bar
  ("Why spectral? < 15 sec on CPU · Zero GPU · Every flagged pixel auditable"). Tag output with a cautious label
  (theirs: `requires_review`; ours: `potentially exposed`).
- **Team slide:** "Who built what" (person → concrete component) on the left; a **3-month pilot** on the right,
  one concrete step per month (their example: M1 add Sentinel-1 SAR; M2 co-review the Top-50 with city inspectors;
  M3 quarterly runs + permit cross-check). **(our reading)** Ours might be: M1 run on other reservoirs/rivers in
  Uzbekistan; M2 co-review the priority list with regional emergency/agriculture staff; M3 automate a run after each
  new Sentinel-1 pass.

### Slide design rules

| Rule | Detail |
|---|---|
| **70 / 30** | 70% visuals (maps, charts, error tables), 30% text |
| **Readable** | Clear legends, exact units (ha, km, °C), 14 pt+ body text |
| **Consistent** | One font, clean dark contrast, zero visual clutter |
| **Sourced** | Label every map with sensor, date and CRS; never guess |

**(our reading)** Every figure an agent generates for the deck or README must have a legend, units, a scale bar
where it's a map, and a caption with sensor, date(s) and CRS.

### Stage delivery

| Rule | Detail |
|---|---|
| **1–2 voices** | One main presenter; clear English; slow down and pause |
| **Rehearse** | Practise out loud with a timer, 3+ times, under **5:00** |
| **Eye contact** | Face the jury, not the screen; point to proof on the map |
| **Split Q&A** | One teammate runs the live MVP while another speaks |

---

## 7. README.md: the 7 must-haves

1. **Team name and selected challenge.**
2. **All team members and their exact individual roles.**
3. **Project description and proposed solution.**
4. **Methodology and data sources** (dates, resolution, licenses).
5. **Software dependencies and installation / access steps.**
6. **Clear instructions to run the prototype and reproduce the results.**
7. **Explicit disclosure of significant AI-assisted components.**

On top of those, `AGENTS.md` requires the README to document: thresholds and how they were chosen (dev points only),
the speckle filter, minimum flood-patch size, data dates and coverage gaps, the 4-day gap between breach and SAR
pass, the 1-day gap between the S2 reference (4 May) and SAR (5 May), uncertainty sources (wet irrigated soil,
double-bounce near vegetation and buildings, smooth asphalt), data attribution and an AI-use disclosure.

**Suggested README outline (our reading)**, which covers both lists:
team & challenge → one-sentence summary → problem & user → quick start (install, get data, one command, expected
runtime and outputs) → data & provenance table (source, sensor, date, resolution, CRS, license, gaps) → method
(each step with its parameter and why) → results (the key numbers with units, a map) → validation (36-point table,
error counts, baseline, failure cases) → limitations → repo layout → team roles → AI disclosure → attribution &
licenses.

### Submission check

- Repo **must be public** (verify in incognito).
- Submit the URL on **hackathon.uzspace.uz before 12:00**.
- **Include exportable results** (GeoJSON / CSV / GeoTIFF).
- The MP4 is on the Team Leader's laptop before 12:00 (section 5).

---

## 8. Never do these

- ✗ **Claim sample checks prove area-wide accuracy.** 36 points tell you how the method did on 36 points. Say
  "on the 36 check points" every time.
- ✗ **Claim flood/change equals confirmed damage** (or illegality, for Challenge 2). It's always "potentially exposed".
- ✗ **Plagiarise or hide third-party data/model licenses.** Attribute every dataset (Copernicus Sentinel-1/-2, ESA
  WorldCover, OpenStreetMap / ODbL, the hackathon data pack) and every borrowed method or code snippet.

And from the rubric bands, by implication:

- ✗ Mock or hard-code anything shown in the demo or reported as a result.
- ✗ Report a number without its unit, or a map without sensor, date and CRS.
- ✗ Write code nobody on the team can explain.
- ✗ Hide failure cases; show them.

---

## 9. Checklist before calling anything "done"

- [ ] Fresh clone + README steps alone reproduce every output, on a laptop CPU, with no cloud services.
- [ ] One command runs the full pipeline; parameters and input paths can be overridden for new expert input.
- [ ] No mocked data, placeholder numbers or dummy fallbacks anywhere in the path to the demo or `outputs/`.
- [ ] Every required output from `AGENTS.md` exists, uses the right CRS, and is committed under `outputs/`.
- [ ] Flooded ha, exposed cropland ha and exposed road km (drivable, all, by class) are reported with units; roads
      are labelled indicative.
- [ ] Validation: 36-point results per category, error counts, a baseline comparison, and named failure cases with
      reasons; thresholds were tuned only on the 10 dev points.
- [ ] Every map/figure has legend, units, scale bar, sensor, date and CRS.
- [ ] README covers all 7 must-haves plus the `AGENTS.md` documentation list, including the AI disclosure and team
      roles.
- [ ] Wording everywhere says "potentially exposed", never "damaged"; no claim of area-wide accuracy.
- [ ] Repo is public (checked in incognito); URL submitted before 12:00; MP4 (2:15–2:45, hard cap 3:00) saved
      locally and tested offline.
