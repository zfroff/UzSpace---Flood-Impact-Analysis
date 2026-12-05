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
  - Radar barely changed there (median ΔVV −0.7 dB). That fits shallow water among standing crops (double bounce),
    water that drained in those 19 hours, and possibly irrigation water already present: S2's "before" image is
    4 days earlier than S1's.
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

- **Automatic check.** The pipeline ends with `src/flood/check_outputs.py`, which runs 19 checks recomputed
  directly from the files:
  - template columns, metric order and units;
  - area = flood pixels × 0.01 ha, and cropland and road totals consistent across the summary, the CSV, the GPKG
    and the TIF;
  - roads clipped (0 m outside the flood);
  - 36 validation rows with uncertain = 8, and `model_output` re-sampled from the mask;
  - priority points inside the AOI in EPSG:4326;
  - 0 flood pixels on permanent water or outside the AOI;
  - every flood pixel a backscatter decrease.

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
