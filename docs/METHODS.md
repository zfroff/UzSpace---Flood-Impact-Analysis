# Methods: Sardoba Dam breach, likely new flooding and potential exposure

Everything here is reproduced by one command (about 20–35 s on a laptop):

```bash
python -m src.flood.run_pipeline
```

Parameters live in `config/params.yaml`. The tuning evidence is reproduced by `python notebooks/tuning_study.py`; its
figures are in `notebooks/figures/`.

## 1. Results (final configuration)

| Metric | Value | Note |
|---|---:|---|
| Likely newly flooded area | **10,230 ha** (921 patches) | range ≈ 9,000–11,000 ha for ±1 dB on the water threshold (§4) |
| Potentially exposed cropland | **5,307 ha** | 52 % of the flood; 8.3 % of all AOI cropland |
| Potentially exposed drivable roads | **32.3 km** | indicative: the OSM data postdates 2020 |
| Potentially exposed roads, all classes | **75.8 km** | indicative; 39.0 km of it is `track` |
| Built-up land inside the flood (bonus) | 41.9 ha | WorldCover class 50 |
| Confidence range (§7) | 5,085 ha high confidence · 10,230 headline · 11,827 incl. "possible" | cropland 2,718 / 5,307 / 6,229 ha |
| Validation sample (36 points) | 10 detected · 0 false positive · 4 missed · 14 correct non-flood · 8 uncertain | a sample check, not area-wide accuracy |
| Area-wide agreement with Sentinel-2 (§5b) | 94 % of SAR flood is also new water in S2; IoU 0.64 (0.85 in the main flood body) | over the 86 % of the AOI clear on both S2 dates |

One connected body of **7,445 ha (73 %)** covers the outflow plain in the north-east of the AOI. The rest is about
900 smaller patches, mostly single fields, scattered towards the south-west.

Major roads under water: trunk **A373a** (Tashkent–Jizzakh road, about 1.9 km including the carriageway pair),
secondary **D045** (about 1.0 km), secondary KZ13-02 (0.1 km) and primary D034b (< 0.01 km). Most of the rest is
unclassified farm roads and tracks.

## 2. Data

| Input | Date / source | Use |
|---|---|---|
| Sentinel-1A IW GRD, gamma0 RTC dB, VV + VH, relative orbit 151 descending | **pre 2020-04-23**, **post 2020-05-05** (both 01:30 UTC) | change detection |
| `permanent_water_mask.tif` (JRC GSW occurrence ≥ 80 % OR WorldCover class 80) | 2020 | excluded from new flood |
| `cropland_mask_2020.tif` (WorldCover 2020 class 40) | 2020 | cropland exposure |
| `osm_roads.gpkg` (OpenStreetMap) | extracted after 2020 | road exposure (**indicative**) |
| `worldcover_2020_10m.tif` | 2020 | land-cover breakdown, settlement edges |
| `dev_examples.gpkg` (10 points) | — | the **only** points used for tuning |
| `validation_points.gpkg` (36 points, Sentinel-2 L2A 2020-04-19 vs 2020-05-04 MNDWI) | — | final report only |
| Copernicus DEM GLO-30 (bonus, downloaded by `src/flood/terrain.py`) | — | plausibility check only, not a filter |

Detection uses **only Sentinel-1**. Sentinel-2 is never an input, so the validation stays independent of the map.

All areas and lengths are computed in **EPSG:32642 (UTM 42N)** on the pack's 10 m grid (2903 × 3018 px), clipped to
`01_aoi/pilot_boundary.gpkg` (87,612.54 ha). EPSG:4326 is used only for exported lat/lon.

### Timing gaps

- **4 days between breach and radar.** The dam failed on 1 May 2020 and the post-event pass is 5 May. The map
  shows water still standing on 5 May, **not the peak extent**. Areas that flooded and drained before 5 May are
  missed.
- **1 day between the optical reference and the radar.** The validation reference is Sentinel-2 on 4 May
  (06:16 UTC, 11:16 local), the radar is 5 May (01:30 UTC, 06:30 local), about 19 hours later. Water can spread, drain or soak in over a day, so some disagreements are timing, not method
  error.
- **12 days between the two radar images** (23 April vs 5 May). Crops grew and irrigation started in that window,
  which is why only decreases count (§3).

## 3. Method

`src/flood/detect.py`, in order:

1. **Speckle filter: Lee 5 × 5**, applied in linear power (ENL 4.4 for IW GRDH) and converted back to dB, on all
   four images.
2. **Change in VV: post − pre < −3 dB.** Only **decreases** count. Rough land turning into smooth water reflects
   the radar away from the satellite, so the image gets darker. An absolute difference would also count the
   *brightening* of the drained reservoir margins and of growing crops.
3. **Post VV < −15 dB**: on 5 May the pixel must look like open water.
4. **Change in VH: post − pre < −1 dB**: the cross-polarisation must agree. Real flooding darkens both
   polarisations.
5. **Exclude `permanent_water_mask == 1`.** Water that was already there is not new. Together with the
   decrease-only rule, this means reservoir drawdown can never count as new flood.
6. **Drop connected patches smaller than 20 pixels (0.2 ha)**, using 8-connectivity.
7. **Clip to the pilot boundary.** The result is written to `outputs/flood_mask.tif` (uint8: 1 flood, 0 no flood,
   255 outside the AOI).

Exposure (`src/flood/exposure.py`):

- **Flood polygons:** `new_flood_extent.gpkg`, one feature per patch (`patch_id`, `area_ha`). The polygon areas
  add up to exactly the pixel total.
- **Cropland:** pixels where the flood mask = 1 and `cropland_mask_2020 == 1`, written to `exposed_cropland.tif`.
- **Roads:** OSM geometry **clipped** to the flood polygons, so only the length under water counts. Counting every
  segment that merely touches the flood would give about 201 km for all roads instead of 76 km, so clipping matters a
  lot. Drivable means `is_drivable == True`. Track, service, path, footway and construction are not drivable.
  Totals and a per-`highway` table are in `exposed_roads_by_class.csv`. Road totals are labelled
  **indicative** because the OSM network postdates May 2020.

Everything inside the footprint is **potentially exposed**, not confirmed damaged.

## 4. How the parameters were chosen (10 dev points only)

Only the 10 development points (5 flooded, 4 non-flooded, 1 uncertain) and **unlabelled** image statistics were
used. The 36 validation points were not opened during tuning, and nothing was changed after looking at them. Ten
points are too few to fit thresholds statistically. So each value comes from radar physics and the image
histograms, and the dev points check that the choice behaves sensibly.

**Lee 5 × 5 speckle filter.** Without a filter the same rule finds 25,597 patches, mostly single-pixel speckle, and
misses DEV-01: its raw change is −2.3 dB, −3.3 dB after filtering. With Lee 5 × 5 the area barely moves (10,619 vs
10,572 ha, VV rule only and before the patch filter), which shows the filter removes noise, not flooding.

- Lee 7 × 7 gives nearly the same result but blurs field edges over 70 m.
- A 5 × 5 median filter adds about 320 ha by spreading dark pixels into field borders.

Lee is the standard adaptive SAR filter (also in ESA SNAP) and preserves edges.

**Post VV < −15 dB.** Permanent water in the AOI (2,270 ha) has a median post VV of −17.4 dB, and 88.5 % of it is
below −15 dB. Two automatic thresholds that need no labels land just above −15 dB:

- Kittler–Illingworth: −14.55 dB
- crossing point of a 2-component Gaussian mixture: −14.38 dB (water mean −17.1 dB, sd 1.3 dB)

Otsu gives −12.0 dB, but it is biased towards the larger class when water is only about 15 % of pixels. −15 dB is
slightly stricter than the statistical estimates, to keep false alarms down.

**ΔVV < −3 dB.** A 3 dB drop means the returned power halved, the usual minimum for "surface became water". The
unlabelled Kittler–Illingworth threshold on the ΔVV histogram is −3.13 dB.

- Over AOI land, backscatter mostly **rose** (median ΔVV +1.48 dB; 68 % of pixels increased, consistent with crop
  growth), so only decreases count.
- Among pixels dark on 5 May, ΔVV peaks at −6 dB, and only 3.4 % were already that dark on 23 April.
- Dev check: −2 to −3 dB give identical dev results. At −3.5 dB DEV-01 is lost, so −3 dB is the strictest value that
  keeps it.

**ΔVH < −1 dB.** The pack README asks teams to check both polarisations, because May irrigation darkens unflooded
fields.

- Among VV-flagged pixels the median ΔVH is −5.0 dB, and only 0.7 % brightened.
- The weak cross-pol response is concentrated in small patches: median ΔVH −3.35 dB below 10 ha, against −5.2 dB
  for larger patches.
- Requiring a 1 dB VH drop removes 291 ha (2.8 %), 183 ha of it on cropland. No dev point changes, since the four mapped
  flooded dev points have ΔVH of −4.1 to −6.5 dB.
- Stricter values remove real flood fast (−2 dB: −5.4 %; −3 dB: −16 %, against the final 10,230 ha).

It is a consistency check. Without field data we cannot prove that the removed pixels were wet soil.

**Minimum patch of 20 px (0.2 ha).** Patch count falls fast up to about 20 px (3,016 → 956 with the VV rule alone; 921 in the final
mask) and slowly after, while
area falls almost linearly. 0.2 ha is two Lee windows across and well below a typical irrigated field (1–5 ha).
Anything from 10 to 50 px changes the total by only +0.4 % / −1.0 %.

### Sensitivity (one parameter moved at a time)

| Change | Area (ha) | vs. final | Dev outcome |
|---|---:|---:|---|
| **Final** | **10,230** | — | 4/5 flooded, 4/4 non-flooded |
| ΔVV −2 dB | 10,569 | +3.3 % | same |
| ΔVV −4 dB | 9,413 | −8.0 % | DEV-01 lost |
| post VV −14 dB | 10,985 | +7.4 % | same |
| post VV −16 dB | 9,000 | −12.0 % | same |
| ΔVH 0 dB | 10,438 | +2.0 % | same |
| ΔVH −2 dB | 9,680 | −5.4 % | same |
| min patch 10 px | 10,276 | +0.4 % | same |
| min patch 50 px | 10,127 | −1.0 % | same |

The water threshold (post VV) matters most, about ±10 % per dB, because many flooded pixels are shallow or
vegetated water at −14 to −16 dB. The area should be read as **about 10,200 ha (roughly 9,000–11,000 ha)**, not as
an exact figure.

### Dev points (values in dB after Lee 5 × 5)

| Point | Label | ΔVV | post VV | ΔVH | Mapped | Note |
|---|---|---:|---:|---:|---|---|
| DEV-01 | flooded | −3.3 | −17.0 | −6.0 | flooded | only 0.3 dB inside the threshold; missed without the filter |
| DEV-02 | flooded | +0.7 | −10.3 | −0.6 | **not flooded** | no radar change at all (see §6) |
| DEV-03 | flooded | −5.5 | −16.4 | −6.2 | flooded | |
| DEV-04 | flooded | −5.7 | −16.8 | −6.5 | flooded | |
| DEV-05 | flooded | −7.7 | −19.0 | −4.1 | flooded | bare / sparse vegetation |
| DEV-06 | non_flooded | +3.7 | −6.9 | 0.0 | not flooded | crop growth |
| DEV-07 | non_flooded | −1.5 | −6.9 | +1.3 | not flooded | small drop, far from water level |
| DEV-08 | non_flooded | +4.6 | −7.6 | +3.9 | not flooded | |
| DEV-09 | non_flooded | +4.2 | −7.5 | +0.5 | not flooded | |
| DEV-10 | uncertain | +0.6 | −8.7 | +3.4 | not flooded | |

## 5. Validation (36 points, report only)

`src/flood/validate.py` samples the final mask at each point. It writes `outputs/validation_results.csv` and a
per-point evidence table, `outputs/validation_details.csv`.

| Category | Count |
|---|---:|
| Correctly detected flooding | 10 |
| False positives | 0 |
| Missed flooding | 4 |
| Correctly non-flooded | 14 |
| Uncertain cases (`suggested_label == uncertain`) | 8 |
| **Total** | **36** |

On the 28 labelled points: precision 1.00, recall 0.71, F1 0.83. **36 points cannot estimate area-wide accuracy.**
The reference is optical, from one day earlier, and the points are stratified, not random.

Wilson 95 % intervals (`outputs/validation_wilson.csv`): detection rate 10/14 = 0.71 (0.45–0.88), false-alarm rate
0/14 = 0.00 (0.00–0.22). The intervals are wide because the sample is small.

### Examples

- **Correctly detected: VAL-12** (other land cover). VV fell 11.2 dB to −19.8 dB, a clean switch from rough land
  to smooth water. Sentinel-2 MNDWI went from −0.24 to +0.69.
- **Correctly detected: VAL-01** (cropland). VV fell 9.9 dB and VH 6.0 dB, so both polarisations agree.
- **Missed: VAL-04** (cropland, post MNDWI only 0.27). VV *rose* by 5.0 dB. This fits shallow water among
  emerging crops: double bounce between the water and the stems brightens the return, and a darkening rule cannot
  see it.
- **Missed: VAL-06 and VAL-07** (MNDWI 0.36 and 0.19, ΔVV +1.1 and +0.1 dB). The optical water signal is weak too.
  These are probably saturated soil or thin films that showed on 4 May but had drained or soaked in by 5 May.
- **Missed: VAL-13** (ΔVV −1.5 dB, ΔVH −3.1 dB, post −12.7 dB). Partly dark, probably a flood edge or water under
  vegetation. It fails both VV thresholds (its VH drop alone would pass).
- **No false positives, but one near miss: VAL-20** (cropland). VV dropped 5.1 dB but stayed at −12.7 dB, not dark
  enough for open water. This is the wet-irrigated-soil case the brief warns about, and the water threshold
  rejected it.
- **Correctly non-flooded: VAL-17 and VAL-22.** Backscatter rose by +4.4 and +5.1 dB in both polarisations, the
  crop-growth signal seen across the AOI.
- **Uncertain: VAL-31** (cropland, −3.5 dB to −13.1 dB, MNDWI −0.29). Wet or ponded soil just short of open-water
  darkness; mapped non-flooded.

All four misses follow one pattern: water hidden by vegetation, or water too shallow or short-lived for radar
darkening to show. That is a known limit of single-pair C-band change detection, and it means the area is more
likely an **under**estimate than an overestimate.

## 5b. Area-wide cross-check with Sentinel-2 (report only)

36 points cannot measure area-wide accuracy, so `src/flood/s2_crosscheck.py` compares the whole SAR map with
Sentinel-2. It uses L2A MNDWI new water: MNDWI > 0 on 4 May and ≤ 0 on 19 April, permanent water excluded, and
patches under 20 px removed.

- **Images:** tile 42TVK, relative orbit R034, the same scenes that labelled the validation points. Read from
  Microsoft Planetary Computer and resampled to our 10 m grid.
- **Comparison area:** pixels that the S2 scene classification marks clear on **both** dates. That is 75,338 ha,
  86 % of the AOI.
- **Not used for tuning:** the thresholds were frozen before this was computed, and none was changed afterwards.

| Region | S2 new water (ha) | SAR flood (ha) | IoU | S2 water also mapped by SAR | SAR flood confirmed by S2 |
|---|---:|---:|---:|---:|---:|
| Whole clear AOI | 11,784 | 8,386 | **0.64** | 67 % | **94 %** |
| Cropland | 6,174 | 4,286 | 0.60 | 63 % | 91 % |
| Other land | 5,610 | 4,099 | 0.69 | 70 % | 96 % |
| Main flood body (+500 m) | 7,586 | 6,595 | **0.85** | 86 % | 99 % |
| Rest of the AOI | 4,199 | 1,791 | 0.29 | 32 % | 76 % |

MNDWI thresholds of 0.1 and 0.2 give IoU 0.66 and 0.67, and the share of SAR flood confirmed stays about 94 %.

**By confidence extent** (same reference and comparison area; `extent_*` rows):

| Our extent | SAR area in comparison (ha) | Precision | Recall | F1 | IoU |
|---|---:|---:|---:|---:|---:|
| High confidence only (class 3) | 4,279 | 0.97 | 0.35 | 0.52 | 0.35 |
| Headline (classes 2+3 = `flood_mask.tif`) | 8,386 | 0.94 | 0.67 | **0.78** | 0.64 |
| Incl. "possible" (classes 1+2+3) | 9,500 | 0.91 | 0.73 | **0.81** | 0.68 |

Adding the "possible" band raises recall more than it lowers precision, so against Sentinel-2 the upper estimate
scores slightly better than the headline.

**How to read it:**

- **The SAR map is reliable where it says "flood".** 94 % of it is also new water optically. In the main body the
  two independent sensors nearly coincide (IoU 0.85).
- **SAR flood that S2 does not confirm (519 ha, 72 % on cropland) is not random noise.**
  - On 4 May its S2 MNDWI is just below zero (median −0.10) and has risen since April (+0.12).
  - Its radar values look like water: VV −17.4 dB, a 7.2 dB drop.
  - So it is most likely saturated soil, mixed pixels at flood edges, or water that arrived in the 19 hours between
    the S2 and S1 passes.
- **SAR misses about a third of the S2 new water (3,917 ha), mostly outside the main body.**
  - It lies along the two NW–SE canal corridors and the eastern edge; 52 % of it is within 50 m of the SAR flood
    edge.
  - Radar barely changed there (median ΔVV −0.7 dB unfiltered, −1.0 dB after Lee 5 × 5; post VV −11.4 dB).
    `outputs/s2_misses.csv` breaks it down: 50 % has no VV drop of even 1 dB, 86 % is brighter than −15 dB, 77 %
    fails the ΔVV rule, and only 0.7 % passes every pixel rule. S2 still sees clear water there (median MNDWI 0.62).
    So the radar saw no open water on 5 May. That fits water that drained in those 19 hours, shallow water among
    standing crops (double bounce; 58 % is cropland), and possibly irrigation water already present: S2's "before"
    image is 4 days earlier than S1's. 20 % of the misses (777 ha) is in our "possible" band.
  - This agrees with the four missed validation points, and it means **our totals outside the main body are
    conservative**.
- **18 % of the SAR flood (1,844 ha) could not be checked.** It was under cloud on 4 May, or classed by S2 as
    "dark/shadow" (about 310 ha, probably dark, muddy floodwater).

**Caveats:**

- It is the same optical source that labelled the validation points, so it is a consistency check, not ground
  truth.
- MNDWI is effectively 20 m (band B11).
- It cannot see water under a canopy, and it sometimes flags wet soil.

Figure: `notebooks/figures/05_s2_crosscheck.png`.

## 5c. Benchmark against Copernicus EMS Global Flood Monitoring (report only)

No official vector flood map exists for the Sardoba breach. We found no UNOSAT product, and no activation of
Copernicus EMS Rapid Mapping, Sentinel Asia or the International Charter. The only UN-affiliated analysis (CSSTEAP)
consists of non-georeferenced MODIS and Landsat pictures.

So `src/flood/benchmark.py` compares our mask with the **Copernicus EMS Global Flood Monitoring (GFM v3.1)** ensemble
flood extent:

- **Image:** the **same Sentinel-1A pass** (5 May 2020, 01:29 UTC), at 20 m.
- **Preparation:** resampled with nearest neighbour to our 10 m grid, with permanent water removed as in our map.
- **What it tests:** our algorithm, not the imagery.

| Region | Ours (ha) | GFM (ha) | IoU | GFM flood we also map | Our flood inside GFM |
|---|---:|---:|---:|---:|---:|
| Whole AOI | 10,230 | 7,611 | **0.67** | **94 %** | 70 % |
| Main NE body (+500 m) | 7,754 | 6,964 | 0.81 | 95 % | 85 % |
| Rest | 2,476 | 647 | 0.22 | 86 % | 22 % |

**By confidence extent** (`extent_vs_gfm` rows; precision = share of ours in GFM, recall = share of GFM in ours):

| Our extent | Area (ha) | Precision | Recall | F1 | IoU |
|---|---:|---:|---:|---:|---:|
| High confidence only | 5,085 | 0.83 | 0.55 | 0.66 | 0.50 |
| Headline | 10,230 | 0.70 | 0.94 | **0.80** | 0.67 |
| Incl. "possible" | 11,827 | 0.63 | 0.98 | 0.77 | 0.62 |

GFM maps less than our headline, so against GFM the headline scores best; the upper estimate adds area that GFM
mostly does not map.

**Findings:**

- 99 % of GFM flood lies within 20 m of ours.
- GFM also maps 83 % of our high-confidence pixels, 57 % of "likely" and 19 % of "possible".
- Our extra ~3,070 ha are mostly scattered field-scale patches with low GFM flood likelihood. That is consistent
  with our "likely" class rather than "high", and with the wet-soil caveat.

Not used to choose any threshold. Figure: `notebooks/figures/09_benchmark.png`.

GFM attribution: generated using Copernicus Emergency Management Service information 2020; contains modified
Copernicus Sentinel data 2020.

## 5d. People and buildings (indicative, bonus)

`src/flood/people.py` estimates potentially exposed population from **JRC GHSL GHS-POP R2023A 2020** (3 arcsec,
© European Union, CC BY 4.0), cross-checked with WorldPop 2020 (constrained).

- **Moving the grid:** population is resampled to the 10 m grid without changing totals (density × pixel area). The
  AOI total of 56,657 is within 0.2 % of the source.
- **Buildings:** Microsoft ML building footprints have no coverage here, so building counts use OpenStreetMap
  (ODbL, current extract).

| Extent | Population, GHSL | Population, WorldPop | OSM buildings touching the flood |
|---|---:|---:|---:|
| Conservative (high) | 184 | 608 | 14 |
| **Headline** | **512** | **1,715** | **32** |
| Liberal (+ possible) | 718 | 2,266 | 54 |

Within 100 m of the headline flood edge: about 2,900 (GHSL) to 5,000 (WorldPop) people. Most of the flood is on
fields, so the people numbers are small.

**Caveats:**

- They are **lower bounds**: radar under-detects water among buildings (double bounce), and OSM building mapping is
  incomplete (157 ha of OSM footprints against 846 ha of GHSL built-up surface).
- The 3× gap between GHSL and WorldPop shows how rough small-area modelled population is.
- All of it means *potentially exposed*, not affected.

## 5e. Flood recession (report only)

The headline map is one snapshot, 4 days after the breach. `src/flood/recession.py` downloads every later
Sentinel-1 pass of the **same geometry** (relative orbit 151 descending, gamma0 RTC from Microsoft Planetary
Computer `sentinel-1-rtc`, reprojected onto the pack grid) and runs the **exact frozen rule** (Lee 5 × 5,
ΔVV < −3 dB, post VV < −15 dB, ΔVH < −1 dB, permanent water excluded, patches < 20 px removed) against the pack's
**23 April** baseline. No threshold was changed or tuned for this.

- **Download check:** the downloaded 23 April and 5 May images are identical to the pack's `02_sar` files (median
  |diff| 0.00 dB, r = 1.00000, 100 % of pixels within 0.01 dB). The rule on the downloaded pair reproduces
  `outputs/flood_mask.tif` exactly (IoU 1.0000, 0 pixels different).
- **Control (both images before the breach):** 11 April → 23 April through the same rule flags **105 ha** (49 ha of
  cropland). That is the false-alarm floor from irrigation, wet soil and crop change over a 12-day gap: about **1 %**
  of the 5 May area.

| Date | Days after breach | Flagged (ha) | Cropland (ha) | Share of the 5 May mask still flagged | Flagged outside the 5 May mask (ha) |
|---|---:|---:|---:|---:|---:|
| Control 11 → 23 Apr | — | 105 | 49 | — | 105 |
| **5 May** | 4 | **10,230** | **5,307** | 100 % | 0 |
| 17 May | 16 | 2,543 | 1,279 | 22.1 % | 277 |
| 29 May | 28 | 1,128 | 636 | 7.4 % | 368 |

**Duration** (`outputs/flood_duration.tif`: for each 5 May flood pixel, the number of consecutive passes from 5 May
on which it stayed flagged, 1–3; 0 elsewhere; 255 outside the AOI):

| Still flagged on every pass up to | Days after 5 May | Days after breach | Flood (ha) | Cropland (ha) |
|---|---:|---:|---:|---:|
| 17 May | ≥ 12 | ≥ 16 | 2,266 | **1,103** |
| 29 May | ≥ 24 | ≥ 28 | 487 | **264** |

So about **1,100 ha of cropland stayed under water for at least 12 more days** after 5 May (16 days after the
breach), and about **260 ha for at least 24 more days** (4 weeks after the breach). Most of the flood had drained or
soaked in by 17 May. Files: `outputs/flood_recession.csv`, `outputs/flood_duration.tif`; figures
`notebooks/figures/07_recession.png` and `07_recession.gif`.

**Caveats:**

- Every date is compared with the **same 23 April baseline**, so the gap grows to 24 and 36 days. Crop growth and
  the timing of irrigation affect the later dates more than 5 May. The 368 ha flagged on 29 May outside the 5 May
  footprint are more likely irrigation or wet soil than flood water; the 12-day control (105 ha) understates the
  floor for those longer gaps.
- Same frozen thresholds, no tuning; nothing here changes the headline map or any graded number.
- Only Sentinel-1A covers this orbit in 2020 (no Sentinel-1B in the catalogue), so the revisit is 12 days. A pixel
  flagged on consecutive passes is assumed to have stayed wet in between; durations are only resolved to 12 days.
- The same radar limitations as the main map apply (water under vegetation and among buildings is missed).

## 6. Uncertainty and limitations

- **Missed flooding under vegetation and near buildings.** Double bounce between the water and stems or walls
  raises backscatter, as at DEV-02, VAL-04 and VAL-06. Settlements are the weakest part of the map: only 1.8 % of
  built-up land is mapped as flooded, which is probably an underestimate.
- **Wet irrigated soil (May cotton and wheat irrigation).** Darkens fields without open water. The −15 dB water
  threshold and the VH check reduce it, but rectangular single-field patches on the higher south-western plain
  could still be irrigation rather than flood water. DEV-01 shows that some of them are real flood.
- **Smooth dry surfaces (asphalt, runways, calm bare soil).** They are dark on both dates, so the decrease rule
  rejects them.
- **Permanent water mask is conservative.** 279 ha inside `permanent_water_mask == 1`, mostly small water bodies
  in the north-east plain, would pass the full flood rule. By the brief's rule it is excluded, so the total leaves it out.
- **Radar shadow and layover.** Negligible on this flat plain: the flooded land spans only about 14 m of elevation.
- **Shallow or rough water near −15 dB.** The main source of area uncertainty, about ±10 % per dB (§4).
- **Timing.** The flood is mapped on 5 May, 4 days after the breach, so it is not the peak. The 1-day S2/S1 gap
  affects the validation (§2).
- **Roads.** OSM is newer than 2020: some roads may not have existed in May 2020, and others may be missing.
  Tracks dominate the total. Road figures are indicative.
- **Exposure is not damage.** Pixels in the footprint are *potentially* exposed.

## 7. Extra checks (bonus)

**Confidence layer** (`src/flood/confidence.py`, `outputs/flood_confidence.tif`, `outputs/flood_area_range.csv`,
figure `06_confidence_map.png`). Alongside the yes/no mask we publish three levels:

- **High confidence:** in the final mask and also passing stricter physical cut-offs:
  - ΔVV < −5 dB, i.e. power fell to about a third;
  - post VV < −17 dB, about the median of permanent water after filtering;
  - ΔVH < −3 dB.

  These pixels are as dark as open reservoir water in both polarisations.
- **Likely:** the rest of the final mask.
- **Possible:** pixels that fail the final rule but pass it loosened by one step on each threshold (ΔVV < −2,
  post VV < −14, ΔVH < 0 dB, same 0.2 ha minimum). These may be wet soil, shallow water or flood edges.

| Estimate | Flooded (ha) | Cropland (ha) |
|---|---:|---:|
| Conservative (high only) | 5,085 | 2,718 |
| **Headline (final mask)** | **10,230** | **5,307** |
| Liberal (+ possible) | 11,827 | 6,229 |

Report-only, computed after the thresholds were frozen:

- 4 of the 10 detected validation floods are "high", and 6 are "likely".
- None of the 14 non-flooded points reaches even "possible".
- The 4 missed floods also fail the loosened rule, so they are not borderline cases.

**Flooded area by land cover** (`outputs/flooded_by_landcover.csv`):

| Class | Flooded ha | Share of class |
|---|---:|---:|
| Cropland | 5,307 | 8.3 % |
| Bare/sparse vegetation | 3,501 | 22.3 % |
| Grassland | 1,362 | 46.2 % |
| Built-up | 42 | 1.8 % |
| Permanent water | 0 | 0 % |

Cropland from WorldCover equals the cropland-mask figure exactly.

**Terrain plausibility, Copernicus DEM GLO-30** (`src/flood/terrain.py`, `outputs/terrain_check.csv`):

- **Elevation:** flooded land has a median of 264.6 m, about 8 m below the median of the other land (272.9 m).
- **Slope:** 95 % of flooded pixels are on slopes of 1.65° or less. Only 0.9 % sits on slopes over 5°, most of it DEM
  noise from canal banks and trees.
- **Height above local water:** 0 ha of the flood is more than 10 m above the local flood water level.

A terrain filter would remove only about 1 % of the area and change no dev point, so it is reported as evidence the
map is physically plausible, not applied.

**Priority locations** (`outputs/priority_locations.csv` / `.geojson`, `src/flood/priority.py`): 15 ranked sites.

- **Asset types:** trunk and secondary road crossings, settlement edges (WorldCover 50 within 100 m of flood), large
  flooded cropland blocks, and one deliberately included uncertain zone. The uncertain zone is a marginal −2 to
  −3 dB drop beside road D045, worth a field check.
- **Scoring:** asset weight × √(value / largest value of that type). Roads are weighted by class.
- **Selection:** sites at least 500 m apart, with a cap per asset type.
- **Confidence:** "high" means the nearby flood pixels average below −18 dB after the event and fell by more than
  5 dB.

## 8. Reproducibility

- **Automatic check.** The pipeline ends with `src/flood/check_outputs.py`, which runs 23 checks recomputed
  directly from the files:
  - template columns, metric order and units;
  - area = flood pixels × 0.01 ha, and cropland and road totals consistent across the summary, the CSV, the GPKG
    and the TIF;
  - roads clipped (0 m outside the flood);
  - 36 validation rows with uncertain = 8, and `model_output` re-sampled from the mask;
  - priority points inside the AOI in EPSG:4326;
  - 0 flood pixels on permanent water or outside the AOI;
  - every flood pixel a backscatter decrease;
  - Wilson intervals match the validation counts; Sentinel-2 and GFM extent scores are in [0, 1], F1 = 2PR/(P+R),
    and areas grow from high confidence to "possible" (these two are skipped if the optional step did not run).

  Run it alone with `python -m src.flood.check_outputs`. It exits 1 on any failure.
- **Notebooks.** `notebooks/01_explore.ipynb` covers the data checks and the before/after SAR images, and
  `notebooks/02_flood_pipeline_walkthrough.ipynb` reruns the pipeline and lets you inspect the evidence, with maps
  and tables. Both are committed with their outputs.
- **Clean clone.** A fresh clone of `dev` rebuilt byte-identical CSV outputs.

- Python 3.11. Dependencies are in `requirements.txt`.
- Unzip the data pack into `data/uzspace_ch1_sardoba_flood_pack/`, or set `FLOOD_DATA_DIR`.
- Then run `python -m src.flood.run_pipeline`.
- The pipeline is deterministic: no random seeds and no cloud services. Only the optional terrain check downloads
  the public GLO-30 tile once.
- `import geo_env` runs first in every module. It clears system `PROJ_LIB`/`GDAL_DATA` variables that some
  PostgreSQL/PostGIS installs set, which otherwise break EPSG lookups.

## 9. Attribution

- Contains modified **Copernicus Sentinel-1 and Sentinel-2** data (2020), processed via Microsoft Planetary
  Computer for the data pack.
- **ESA WorldCover 2020** © ESA, CC BY 4.0.
- **JRC Global Surface Water**: Pekel et al. (2016), *Nature* 540, 418–422.
- **OpenStreetMap** © OpenStreetMap contributors, ODbL.
- **Copernicus EMS Global Flood Monitoring**: generated using Copernicus Emergency Management Service information 2020.
- **JRC GHSL** GHS-POP / GHS-BUILT-S R2023A © European Union, CC BY 4.0; **WorldPop** 2020 (CC BY 4.0).
- **Copernicus DEM GLO-30** © DLR/Airbus, provided under COPERNICUS by the European Union and ESA.

## 10. AI-use disclosure

The team used AI coding assistants (Claude Code) to draft and refactor Python modules, run the parameter-sensitivity
study and draft this document. The team chose every method and parameter, checked every number against the
pipeline output, and confirmed the tuning used only the 10 dev points. The AI did not label data or produce any
validation reference.

## 11. Details moved from the README

The README was shortened to about 180 lines. Everything it used to say that is not repeated there is kept here.
Paths are relative to the repository root unless they are links.

### Results notes

- All numbers were computed inside `01_aoi/pilot_boundary.gpkg` (87,612.54 ha) in EPSG:32642.
- Likely newly flooded area: 10,230.30 ha in 921 patches. Permanent water and Sardoba reservoir drawdown excluded.
- Potentially exposed cropland: 5,306.99 ha (`cropland_mask_2020 == 1`, WorldCover 2020 class 40). This is 52 % of the
  flood and 8.3 % of all cropland in the pilot area.
- Roads: 32.34 km drivable, 75.77 km all classes, of which 39.01 km is `track`. Both indicative.
- Priority locations: 15, ranked, each with a reason and a confidence level.
- Moving the water threshold by ±1 dB gives 9,000 to 10,985 ha. The confidence layer gives 5,085 ha (high confidence
  only) to 11,827 ha (including "possible"), see `outputs/flood_area_range.csv`.
- "Potentially exposed" means the asset lies inside the mapped flood footprint. It does not mean confirmed damage, road
  closure, or that people were present.

### Team: detailed contributions

- **Zafarbek Soipov (Dev A, analysis core).** SAR change detection and the flood mask (Lee 5 × 5 filter, ΔVV < −3 dB,
  post VV < −15 dB, ΔVH < −1 dB, permanent water excluded, patches < 20 px removed, tuned on the 10 dev points only).
  Exposure (cropland, roads by class), validation on the 36 points, priority locations, confidence range, Sentinel-2
  cross-check, Copernicus EMS GFM benchmark, people and buildings exposure, terrain check, flood recession time series,
  tests and GitHub Actions CI, METHODS in English, Russian and Uzbek. Code: `src/flood/`, `config/`, `outputs/`,
  `tests/`, `notebooks/`, `docs/METHODS*.md`.
- **Elyorbek Raxmatullaev (Dev B, product).** Web demo: swipe comparison of before/after radar and other layers, a
  click-a-place evidence report, safe places and evacuation routes on dry roads, deep links. Telegram bot. Server
  deployment (nginx, HTTPS, systemd, auto-update). README, demo video script, pitch. Code: `app/`, `bot/`,
  `src/safety/`, `deploy/`, `README.md`, `docs/DEMO_SCRIPT.md`, `docs/PITCH.md`.

### What the web demo and bot do

1. **Flood mapping.** Smooth open water reflects radar away from the satellite, so new water makes backscatter
   **drop**. A pixel counts as likely new flood when VV and VH both darken between 23 April and 5 May and the 5 May
   image is dark enough to be open water. Permanent water is removed. Because only decreases count, drained reservoir
   margins (where backscatter went *up*) are never counted.
2. **Exposure.** The flood extent is intersected with WorldCover 2020 cropland and OpenStreetMap roads. Road length is
   the geometry clipped to the flood, reported for drivable roads, all roads, and per `highway` class.
3. **Priority locations.** 15 ranked places to inspect first: flooded drivable road stretches, large flooded cropland
   blocks, settlements at the flood edge, and one high-impact uncertain zone.
4. **Checks.** The 36-point sample check in the brief's 5 categories. Report-only comparisons with Sentinel-2 and with
   Copernicus EMS GFM. A confidence range, a terrain plausibility check, and people and buildings exposure (indicative).
5. **Web demo** (https://uzspace.raxel.uz):
   - **Swipe compare.** Drag a divider between any two layers: radar before and after (VV, VH), the VV change, likely
     new flood, permanent water, cropland, WorldCover, or a present-day basemap.
   - **Click-a-place report.** Click any point, or type coordinates, to see radar values before and after, the change,
     whether the rule flagged it and why, land cover, the nearest road and the nearest safe place.
   - **Safe places and routes.** Flood status of 110 schools, kindergartens, clinics, hospitals, community centres and
     public buildings from OSM, and an indicative route by dry road to the nearest safe one.
   - **Two modes.** "I need help": use your location or tap the map to see whether you are in the flood zone, the
     nearest safe place and a route by dry roads (with a Google Maps link). "Responders": alert panel with a
     ready-to-send summary for emergency services, map & routes, swipe compare, roads & validation, and a short method.
   - **Deep links.** `https://uzspace.raxel.uz/?lat=40.563&lon=68.4913` opens a place directly.
6. **Telegram bot** ([@uzsp_h_bot](https://t.me/uzsp_h_bot)). Inline buttons: demo points (one flooded, one dry),
   "check my location", overall impact, and about the data. You can also send a location or type `lat, lon`. The reply
   is a map and a short answer: inside or outside the mapped flood, distance to the water, the nearest safe place and a
   route. Buttons under the reply show the before/after radar, all data for the point, and a link to the web map.

The web map and the bot are a **post-event lookup** based on one flood snapshot (5 May 2020). They are not a forecast
or a live warning system.

### Method table

| Step | Choice | Why |
|---|---|---|
| Input | Sentinel-1A IW GRD gamma0 RTC, dB, VV and VH, 10 m. Pre 2020-04-23, post 2020-05-05, both 01:30 UTC, relative orbit 151 descending | Supplied pair, same orbit and geometry |
| Speckle filter | **Lee 5 × 5**, in linear power (ENL 4.4), on all four images | See below |
| Change in VV (post − pre) | **< −3 dB**, decreases only | A 3 dB drop means the returned power halved. An absolute difference would also count the brightening of drained reservoir margins and growing crops. |
| Post-event darkness | **post VV < −15 dB** | The pixel must look like open water on 5 May |
| Change in VH (post − pre) | **< −1 dB** | Both polarisations darken over real open water. Guards against wet irrigated soil. |
| Permanent water | `03_water/permanent_water_mask.tif == 1` excluded (JRC occurrence ≥ 80 % or WorldCover 2020 == 80) | The brief's default rule. With the decrease-only rule, reservoir drawdown cannot count. |
| Minimum flood patch | **20 pixels = 0.2 ha**, 8-connectivity | See below |
| Terrain filter | None. Copernicus DEM GLO-30 check is report-only. | A filter would remove only about 1 % of the area and change no dev point |
| CRS | All areas and lengths in EPSG:32642 (UTM 42N). EPSG:4326 only for exported lat/lon and web display. | Brief requirement |
| Model | Transparent threshold rule, no trained model | 10 dev points are too few to train on |

### Parameter choices (README summary)

Only the **10 development points** (`05_validation/dev_examples.gpkg`, column `label`: 5 flooded, 4 non-flooded,
1 uncertain) and **unlabelled** image histograms were used. The 36 validation points were not opened during tuning, and
nothing was changed after looking at them. Each value comes from radar physics and the image histograms; the dev points
check that the choice behaves sensibly.

- **Lee 5 × 5.** Without a filter the rule gives 25,597 patches, mostly single-pixel speckle, and misses DEV-01 (raw
  change −2.3 dB, −3.3 dB after filtering). With the filter the area barely changes (10,619 vs 10,572 ha). Lee 7 × 7
  blurs field edges over 70 m. A 5 × 5 median filter adds about 320 ha by spreading dark pixels into field borders.
- **Post VV < −15 dB.** Permanent water in the AOI has a median post VV of −17.4 dB, and 88.5 % of it is below −15 dB.
  Kittler–Illingworth gives −14.55 dB and the Gaussian-mixture crossing −14.38 dB. Otsu (−12.0 dB) is biased when water
  is only about 15 % of the pixels. −15 dB is slightly stricter, to keep false alarms down.
- **ΔVV < −3 dB.** Kittler–Illingworth on the ΔVV histogram gives −3.13 dB. Over land, backscatter mostly rose (median
  +1.48 dB, crop growth), so only decreases count. On the dev points −2 to −3 dB give identical results; at −3.5 dB
  DEV-01 is lost.
- **ΔVH < −1 dB.** The data pack README asks teams to check both polarisations because May irrigation darkens
  unflooded fields. The condition removes 291 ha (2.8 %), 183 ha of it cropland, and changes no dev point. Stricter
  values remove real flood quickly (−2 dB: −5.4 %, −3 dB: −18 %).
- **Minimum patch 20 px (0.2 ha).** Patch count falls steeply up to about 20 px (3,016 → 956) and slowly after. 0.2 ha
  is two filter windows across and well below a typical irrigated field (1–5 ha).

Dev outcome: 4 of 5 flooded dev points mapped and 4 of 4 non-flooded correct. DEV-02 (flooded) shows no radar change
(ΔVV +0.7 dB) and is missed.

| Change | Area (ha) | vs. final | Dev outcome |
|---|---:|---:|---|
| **Final** | **10,230** | – | 4/5 flooded, 4/4 non-flooded |
| ΔVV −2 dB | 10,569 | +3.3 % | same |
| ΔVV −4 dB | 9,413 | −8.0 % | DEV-01 lost |
| post VV −14 dB | 10,985 | +7.4 % | same |
| post VV −16 dB | 9,000 | −12.0 % | same |
| ΔVH 0 dB | 10,438 | +2.0 % | same |
| ΔVH −2 dB | 9,680 | −5.4 % | same |
| min patch 10 px | 10,276 | +0.4 % | same |
| min patch 50 px | 10,127 | −1.0 % | same |

The water threshold matters most, about ±10 % of the area per dB, because many flooded pixels are shallow or vegetated
water at −14 to −16 dB.

### Results in detail

One connected body of **7,445 ha (73 %)** covers the outflow plain in the north-east of the pilot area. The rest is
about 900 smaller patches, mostly single fields, towards the south-west.

**Exposed roads by OSM class (indicative)**, from `outputs/exposed_roads_by_class.csv`, length clipped to the flood:

| `highway` | Drivable | Exposed km |
|---|---|---:|
| unclassified | yes | 24.192 |
| residential | yes | 4.809 |
| trunk | yes | 1.873 |
| secondary | yes | 1.139 |
| living_street | yes | 0.180 |
| tertiary | yes | 0.134 |
| trunk_link | yes | 0.010 |
| primary | yes | 0.007 |
| primary_link, secondary_link | yes | 0.000 |
| **Drivable total** | | **32.34** |
| track | no | 39.012 |
| service | no | 4.058 |
| path | no | 0.359 |
| footway | no | 0.002 |
| construction | no | 0.000 |
| **All classes total** | | **75.77** |

Major roads under water: trunk **A373a** (Tashkent–Jizzakh road, about 1.9 km including both carriageways), secondary
**D045** (about 1.0 km), secondary KZ13-02 (0.1 km) and primary D034b (< 0.01 km). Most of the rest is unclassified farm
roads and tracks. Clipping matters: counting every segment that only touches the flood would give 202 km instead of
75.77 km.

**Flooded area by land cover** (`outputs/flooded_by_landcover.csv`, ESA WorldCover 2020):

| Class | Flooded ha | Share of the class in the AOI |
|---|---:|---:|
| Cropland (40) | 5,306.99 | 8.3 % |
| Bare / sparse vegetation (60) | 3,500.72 | 22.3 % |
| Grassland (30) | 1,362.26 | 46.2 % |
| Built-up (50) | 41.93 | 1.8 % |
| Herbaceous wetland (90) | 16.34 | 55.8 % |
| Tree cover (10) | 2.06 | 1.2 % |
| Permanent water (80) | 0.00 | 0 % |

**Confidence range** (`outputs/flood_confidence.tif`, `outputs/flood_area_range.csv`; report-only, computed after the
thresholds were frozen). High confidence: in the final mask and also ΔVV < −5 dB, post VV < −17 dB, ΔVH < −3 dB.
Likely: the rest of the final mask. Possible: outside the final mask but passing a rule loosened by one step
(ΔVV < −2, post VV < −14, ΔVH < 0 dB).

| Estimate | Flooded (ha) | Cropland (ha) |
|---|---:|---:|
| Conservative (high only) | 5,085.2 | 2,718.2 |
| **Headline (final mask)** | **10,230.3** | **5,307.0** |
| Liberal (+ possible) | 11,827.0 | 6,229.4 |

Of the 10 correctly detected validation floods, 4 are "high" and 6 are "likely". None of the 14 non-flooded points
reaches even "possible". The 4 missed floods also fail the loosened rule (`outputs/validation_by_confidence.csv`).

**People and buildings (indicative lower bound, bonus)** (`outputs/people_buildings_exposure.csv`,
`outputs/exposed_settlements.csv`, `outputs/exposed_buildings.gpkg`):

| Extent | Population, JRC GHSL 2020 | Population, WorldPop 2020 | OSM buildings touching the flood |
|---|---:|---:|---:|
| Conservative | 184 | 608 | 14 |
| **Headline** | **512** | **1,715** | **32** |
| Liberal | 718 | 2,266 | 54 |

Within 100 m of the headline flood edge there are 2,942 (GHSL) to 4,997 (WorldPop) people and 314 OSM buildings. These
are lower bounds and mean "potentially exposed": radar under-detects water among buildings (double bounce); OSM building
mapping is incomplete (157 ha of OSM footprints against 846 ha of GHSL built-up surface); and the 3× gap between the two
population models shows how rough small-area modelled population is.

### Priority locations (top 5)

All 15 are in `outputs/priority_locations.csv` (also GeoJSON), EPSG:4326. Score = asset weight × √(value / largest
value of that type), with sites at least 500 m apart and a cap per asset type (`src/flood/priority.py`). "High"
confidence means the nearby flood pixels average below −18 dB after the event and fell by more than 5 dB.

| Rank | ID | Lat, lon | Type | Reason (from the CSV) | Confidence |
|---:|---|---|---|---|---|
| 1 | FL-001 | 40.50833, 68.55378 | mixed | Flooded 1.88 km of trunk road A373a (Toshkent–Jizzax road), drivable. Longest continuous flooded stretch 0.39 km, centred here. | medium |
| 2 | FL-002 | 40.50647, 68.51709 | settlement_edge | Settlement at the flood margin: 86.1 ha of built-up area within 100 m of mapped flooding, 10.2 ha of it inside the flood | medium |
| 3 | FL-003 | 40.50907, 68.53442 | road | Flooded 5.62 km of an unclassified road (OSM way 201668279), drivable. Longest continuous flooded stretch 1.48 km. | medium |
| 4 | FL-004 | 40.61368, 68.51774 | cropland | Contiguous flooded cropland block of 328.3 ha. Nearest drivable road is 817 m away. | high |
| 5 | FL-005 | 40.61361, 68.48015 | cropland | Contiguous flooded cropland block of 315.1 ha. Nearest drivable road is 364 m away. | high |

Each row's `notes` gives the radar evidence. For FL-001: "Lee 5x5 filtered mean dVV −6.1 dB, post VV −16.9 dB (6.1 ha
flooded within 150 m); within 300 m: 0.71 km flooded drivable road, 10.2 ha flooded cropland". Rank 15 (FL-015) is a
deliberately included **uncertain** zone: a marginal −2 to −3 dB drop beside secondary road D045, where a field check
should tell wet road from flood.

### Validation examples by category

The map was sampled at each point by `src/flood/validate.py`. Per-point radar and MNDWI values are in
`outputs/validation_details.csv`.

| Category | Reference | Map | Count | Example location and notes |
|---|---|---|---:|---|
| Correctly detected flooding | flooded | flooded | 10 | **VAL-12** (bare/sparse land): VV fell 11.2 dB to −19.8 dB. S2 MNDWI −0.24 → +0.69. **VAL-01** (cropland): VV −9.9 dB and VH −6.0 dB, both polarisations agree. |
| False positives | non_flooded | flooded | 0 | None. Near miss **VAL-20** (cropland): VV dropped 5.1 dB but stayed at −12.7 dB. The wet-irrigated-soil case, rejected by the −15 dB threshold. |
| Missed flooding | flooded | non_flooded | 4 | **VAL-04** (cropland, post MNDWI only 0.27): VV *rose* 5.0 dB (double bounce among crops). **VAL-06**, **VAL-07** (MNDWI 0.36, 0.19; ΔVV +1.1, +0.1 dB). **VAL-13**: ΔVV −1.5 dB, post −12.7 dB. |
| Correctly non-flooded | non_flooded | non_flooded | 14 | **VAL-17**, **VAL-22**: backscatter rose +4.4 and +5.1 dB in both polarisations (crop growth). |
| Uncertain cases | uncertain | any (all 8 mapped non_flooded) | 8 | **VAL-31** (cropland): VV −3.5 dB to −13.1 dB, MNDWI −0.29. Wet or ponded soil just short of open-water darkness. |
| **Total** | | | **36** | |

On the 28 labelled points: precision 1.00, recall 0.71, F1 0.83. Diagnostic only: 36 stratified points cannot estimate
area-wide accuracy, and the reference is optical and one day earlier.

### Area-wide cross-checks (README summary)

**Sentinel-2 new water** (`outputs/s2_crosscheck.csv`, §5b): MNDWI > 0 on 4 May and ≤ 0 on 19 April, on pixels clear on
both dates (75,338 ha, 86 % of the AOI). 94 % of the SAR flood is also new water in Sentinel-2; 67 % of the Sentinel-2
new water is mapped by SAR. IoU 0.64 and F1 0.78, and IoU 0.85 in the main flood body. Including the "possible" band
(11,827 ha) gives F1 0.81 (precision 0.91, recall 0.73); high confidence only gives 0.52. 18 % of the SAR flood (1,844 ha) was under cloud
or shadow on 4 May. This uses the same optical scenes that labelled the validation points, so it is a consistency
check, not ground truth.

**Copernicus EMS GFM v3.1** (`outputs/benchmark_comparison.csv`, §5c): ensemble flood extent from the **same**
Sentinel-1A pass of 5 May, 20 m, permanent water removed. No official vector flood map exists for this event. GFM maps
7,611 ha. We map 94 % of the GFM flood, and 70 % of our flood lies inside GFM. IoU 0.67 and F1 0.80, and IoU 0.81 in
the main north-east body. F1 is 0.66 for high confidence only and 0.77 including "possible". Our extra ~3,070 ha are mostly scattered field-scale patches, which fits our "likely" class and the
wet-soil caveat.

**Terrain plausibility, Copernicus DEM GLO-30** (`outputs/terrain_check.csv`, §7; not a filter). Median elevation of
flooded land 264.6 m against 272.9 m for other land. 95 % of flooded pixels are on slopes ≤ 1.65°, only 0.87 % on
slopes > 5°. 0 ha of the flood is more than 10 m above the local flood water level.

**Flood recession** (`outputs/flood_recession.csv`, `outputs/flood_duration.tif`, §5e). The same frozen rule on later
Sentinel-1A passes of the same orbit (12-day repeat), always against the 23 April baseline:

| Pass | Days after breach | Flagged (ha) | Cropland (ha) | Share of the 5 May flood still flagged |
|---|---:|---:|---:|---:|
| Control: 11 → 23 Apr, both before the breach | – | 105 | 49 | – |
| 5 May | 4 | 10,230 | 5,307 | 100 % |
| 17 May | 16 | 2,543 | 1,279 | 22.1 % |
| 29 May | 28 | 1,128 | 636 | 7.4 % |

The control pair flags 105 ha (about 1 % of the 5 May area), the false-alarm floor from irrigation and wet soil.
1,103 ha of cropland stayed flagged on every pass up to 17 May, and 264 ha up to 29 May. Later dates share the 23 April
baseline, so crop growth and irrigation affect them more; on 29 May, 368 ha are flagged outside the 5 May footprint,
more likely irrigation than flood water. The downloaded 23 April and 5 May images match the pack exactly, and the rule
reproduces `outputs/flood_mask.tif` with 0 pixels different.

![Flood recession](../notebooks/figures/07_recession.png)

### Data, dates and coverage (full table)

| Data | Date | Coverage and condition at the event date |
|---|---|---|
| Sentinel-1A VV/VH, gamma0 RTC dB | 2020-04-23 01:30 UTC (pre), 2020-05-05 01:30 UTC (post) | Whole pilot boundary (87,612.54 ha valid) |
| Permanent-water mask (JRC GSW occurrence ≥ 80 % or WorldCover 2020 water) | 1984–2020 / 2020 | JRC occurrence alone misses most of the recently filled Sardoba reservoir. The WorldCover part covers it. |
| WorldCover 2020 cropland (class 40) | 2020 | Matches the event year, so cropland is not labelled indicative |
| OpenStreetMap roads (from the pack) | current extract | Postdates May 2020, so road totals are indicative |
| Sentinel-2 L2A (validation reference, report-only cross-check) | 2020-04-19, 2020-05-04 | 4 May cloudy over part of the AOI; 18 % of the SAR flood could not be compared |
| Copernicus EMS GFM (benchmark) | 2020-05-05, same S1 pass | 100 % of the AOI. GFM does not map floods over 2,019 ha (urban, dense vegetation, shadow). |
| JRC GHSL / WorldPop 2020, OSM buildings (bonus) | 2020 / current | WorldPop covers only the Uzbek part of the AOI (part lies in Kazakhstan). OSM buildings are current and incomplete. |
| Copernicus DEM GLO-30 (bonus) | static, pre-event | Terrain context only |

**Sentinel-2 independence.** Flood detection uses only Sentinel-1. The Sentinel-2 scenes are never an input to the mask;
they are used only in the report-only cross-check, computed after the thresholds were frozen.

### Limitations of the web map and bot

- Safe places come from current OSM points of interest and may be incomplete or out of date. A place counts as safe
  when it is outside the mapped flood and at least 500 m from flood patches of 1 ha or more. Smaller patches are
  ignored for safety and routing only, so single noisy pixels do not block roads.
- Routes use the OSM road graph clipped to the pilot boundary. A road piece is removed when more than 20 % of it lies in
  mapped flood. Routes are indicative, need confirming on the ground, and cannot leave the pilot area.
- The basemaps (Esri imagery, OSM) are present-day, not May 2020, and for display only.

Other limitations from the old README:

- Settlements: only 1.8 % of built-up land is mapped as flooded, probably an underestimate.
- Radar shadow and layover are negligible on this flat plain (the flooded land spans about 14 m of elevation), but not
  zero along canal banks.
- The permanent-water mask is conservative: 279 ha inside `permanent_water_mask == 1`, mostly small water bodies in the
  north-east plain, would pass the flood rule but is excluded by the brief's rule.
- Smooth surfaces (asphalt, runways, calm bare soil): the risk remains where a surface became smoother between the two
  dates, for example a freshly levelled field.
- Sample counts are not accuracy. No parameter was tuned on the 36 points.

### How to run: details

- Developed on Python 3.13; CI runs 3.11. If PostgreSQL/PostGIS is installed, it may set `PROJ_LIB`/`GDAL_DATA` to an
  old PROJ database. Every script imports `geo_env.py` first to fix this.
- Data pack: download from the Challenge 1 Local Data Pack folder on Google Drive (link in the brief) or from
  hackathon.uzspace.uz. Layout: `data/uzspace_ch1_sardoba_flood_pack/` with `01_aoi/ 02_sar/ 03_water/ 04_exposure/
  05_validation/ 06_templates/ README.md`. To keep it elsewhere, set `FLOOD_DATA_DIR` (PowerShell:
  `$env:FLOOD_DATA_DIR="D:\packs\sardoba"`; Linux/macOS: `export FLOOD_DATA_DIR=...`). `python -m src.common.paths`
  should print `All 13 input files found in <path>`.
- `python -m src.flood.run_pipeline` prints one line per step (`[speckle]`, `[detect]`, `[exposure]`, `[validate]`,
  `[priority]`, `[confidence]`, `[landcover]`, …), then 23 `[PASS]` lines and `[check] 23 checks passed, 0 failed`.
- Optional report-only steps download public data once into `data/extra/` (git-ignored): `terrain` (Copernicus DEM
  GLO-30), `s2_crosscheck` (Sentinel-2 from Microsoft Planetary Computer), `benchmark` (CEMS GFM from the EODC STAC)
  and `people` (GHSL, WorldPop, OSM buildings). Offline they print `skipped` and the committed CSVs stay unchanged.
  The required outputs need only the data pack.
- Output checks only: `python -m src.flood.check_outputs` (exits 1 on any failure).
- `python notebooks/tuning_study.py` reproduces the parameter study; `notebooks/02_flood_pipeline_walkthrough.ipynb`
  walks through the pipeline with maps.
- Tests marked `data` are skipped without the pack. GitHub Actions runs the rest on every push
  (`.github/workflows/ci.yml`).
- Web demo: the app only reads files (SAR evidence from the pack, numbers and layers from `outputs/`). On first start
  it renders previews into `app/cache/` (git-ignored).
- Bot: `.env` in the repository root (git-ignored) with `TELEGRAM_BOT_TOKEN=<token from @BotFather>`. Long polling, so
  no public URL is needed. `python bot/test_offline.py` exercises every button without contacting Telegram.
- Deployment: https://uzspace.raxel.uz and @uzsp_h_bot run the same app and bot on a small Ubuntu server behind nginx
  with HTTPS (certbot). `deploy/setup_server.sh <branch> <domain>` does the one-time setup (venv, systemd services,
  nginx reverse proxy with websockets, certificate); the data pack is copied separately.
  `deploy/uzspace-update.timer` runs `deploy/update.sh` every 2 minutes: it pulls `main` and restarts the app and bot
  only when there are new commits.

### Repository layout

```
src/common/paths.py    all input/output paths and event dates (single source of truth)
src/flood/             analysis core: detect, exposure, validate, priority, confidence, landcover,
                       terrain, s2_crosscheck, benchmark, people, report, check_outputs;
                       entry point run_pipeline.py
src/safety/            OSM POI fetch, safe places, flood-aware routing, per-point evidence
app/                   Streamlit web demo (streamlit_app.py, swipe compare, point report)
bot/                   Telegram bot (bot.py, offline test)
config/params.yaml     detection parameters (tuned on the 10 dev points only)
tests/                 pytest suite (unit tests + checks on committed outputs)
notebooks/             exploration, pipeline walkthrough, tuning study, figures
deploy/                server setup, nginx, systemd units, auto-update timer
docs/                  METHODS (en/ru/uz), CONTRACT, DEMO_SCRIPT, PITCH, BRIEF_COMPLIANCE
outputs/               deliverables (committed)
geo_env.py             PROJ/GDAL environment fix, imported before rasterio/geopandas
```

### Files in outputs

| File | Content | CRS |
|---|---|---|
| `summary_metrics.csv` | 4 required numbers + 5 sample-check counts, template format | – |
| `exposed_roads_by_class.csv` | `highway,is_drivable,exposed_km`, 15 rows | – |
| `validation_results.csv` | `point_id,suggested_label,model_output,category`, 36 rows | – |
| `priority_locations.csv`, `.geojson` | 15 ranked locations, template columns | EPSG:4326 |
| `new_flood_extent.gpkg` | 921 likely new flood polygons, `patch_id`, `area_ha` | EPSG:32642 |
| `exposed_roads.gpkg` | 734 road pieces clipped to the flood | EPSG:32642 |
| `exposed_cropland.tif` | 1 = cropland inside the flood, 0 = other, 255 = NoData | EPSG:32642 |
| `flood_mask.tif` | hand-off raster for the app and bot: 1 flood, 0 dry, 255 NoData | EPSG:32642 |
| `validation_details.csv` | per-point radar, MNDWI, land cover and a note | – |
| `validation_by_confidence.csv` | confidence class at each validation point | – |
| `validation_wilson.csv` | Wilson confidence intervals for the validation counts | – |
| `s2_misses.csv` | Sentinel-2 new water not in `flood_mask.tif`: land cover, radar values, distance to our edge | – |
| `flood_confidence.tif`, `flood_area_range.csv` | high / likely / possible classes and the area range | EPSG:32642 |
| `flooded_by_landcover.csv` | flooded ha per WorldCover class | – |
| `terrain_check.csv` | GLO-30 elevation and slope statistics of the flood | – |
| `s2_crosscheck.csv` | area-wide comparison with Sentinel-2 new water | – |
| `benchmark_comparison.csv` | comparison with Copernicus EMS GFM | – |
| `flood_recession.csv`, `flood_duration.tif` | later passes (17 and 29 May) with the frozen rule | EPSG:32642 |
| `people_buildings_exposure.csv`, `exposed_settlements.csv`, `exposed_buildings.gpkg` | population and building exposure (indicative) | EPSG:32642 |

### Data sources: full table

| Data | Use | Licence / attribution |
|---|---|---|
| Copernicus Sentinel-1A IW GRD, gamma0 RTC. Pre `S1A_IW_GRDH_1SDV_20200423T012955_20200423T013020_032248_03BAF3_rtc`, post `S1A_IW_GRDH_1SDV_20200505T012956_20200505T013021_032423_03C11E_rtc` | Flood detection | Contains modified Copernicus Sentinel data [2020], processed via Microsoft Planetary Computer. Copernicus data policy. |
| Copernicus Sentinel-2 L2A, tile 42TVK (`S2A_MSIL2A_20200419T061631_R034_T42TVK_20200924T031600`, `S2B_MSIL2A_20200504T061629_R034_T42TVK_20200920T121328`) | Organisers' validation labels; our report-only cross-check. Not used in detection. | Contains modified Copernicus Sentinel data [2020]. |
| ESA WorldCover 2020 v100 (`ESA_WorldCover_10m_2020_v100_N39E066`) and the derived cropland mask | Cropland exposure, land-cover breakdown, settlement edges | © ESA WorldCover project 2020 / Contains modified Copernicus Sentinel data (2020) processed by ESA WorldCover consortium. CC BY 4.0. |
| EC JRC Global Surface Water occurrence (`60E_50Nv1_3_2020`) | Permanent-water mask | EC JRC / Google, Pekel et al. (2016), *Nature* 540, 418–422. |
| OpenStreetMap roads (data pack), buildings and points of interest (Overpass API; `app/assets/osm_pois.geojson`, 110 places, via `python -m src.safety.fetch_pois`) | Road exposure, routing, building counts, safe places | © OpenStreetMap contributors, ODbL 1.0. Redistribution of `app/assets/osm_pois.geojson` is subject to ODbL. |
| Copernicus EMS Global Flood Monitoring, ensemble flood extent (`ENSEMBLE_FLOOD_20200505T012956_VV_AS020M_E021N042T3`) | Report-only benchmark | Generated using Copernicus Emergency Management Service information 2020 (GFM); contains modified Copernicus Sentinel data 2020. |
| JRC GHSL GHS-POP and GHS-BUILT-S R2023A, epoch 2020 | Population and built-up exposure (indicative) | © European Union, CC BY 4.0. |
| WorldPop 2020 constrained, Uzbekistan 100 m | Population cross-check | CC BY 4.0. |
| Copernicus DEM GLO-30 (`Copernicus_DSM_COG_10_N40_00_E068_00_DEM`) | Terrain plausibility check, report only | © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018, provided under COPERNICUS by the European Union and ESA. |
| Esri World Imagery | Web basemap only, present-day | © Esri and its data providers. Display only. |
