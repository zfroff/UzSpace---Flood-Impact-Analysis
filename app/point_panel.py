"""Point report: everything the data says about one clicked place.

Values come from src.safety.point_info.point_info (10 m rasters, read per pixel), the safety
result from SafetyIndex.query. This module only formats them and explains them in plain words.
"""
from __future__ import annotations

import math
import re

import streamlit as st
import yaml

from app import compare, safety_ui
from app.theme import GEO, OUTSIDE_TEXT, esc, md, sym
from src.common import paths

WATER_DB = -15.0   # fallback if config/params.yaml cannot be read
DROP_DB = -3.0
DB_LO, DB_HI = -25.0, 0.0
CROP_HALF_M = 1250.0  # mini swipe shows 2.5 km x 2.5 km


def _thresholds() -> tuple[float, float]:
    try:
        cd = yaml.safe_load(paths.CONFIG_PATH.read_text(encoding="utf-8"))["change_detection"]
        return float(cd["vv_diff_max_db"]), float(cd["post_vv_max_db"])
    except Exception:  # noqa: BLE001
        return DROP_DB, WATER_DB


@st.cache_data(show_spinner=False, max_entries=256)
def cached_point_info(lat: float, lon: float, mask_key: float) -> dict:
    from src.safety.point_info import point_info
    return point_info(lon, lat)


def _minus_signs(text: str) -> str:
    """-11.4 -> −11.4 in running text and cells (a real minus sign, as in the rest of the app)."""
    return re.sub(r"(?<![\w&#;])-(?=\d)", "\u2212", text)


def _minus(v: float) -> str:
    return f"{v:.0f}".replace("-", "−")


def _num(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def _db(v, signed: bool = False) -> str:
    if not _num(v):
        return "n/a"
    return f"{v:+.1f} dB" if signed else f"{v:.1f} dB"


def _txt(v) -> str:
    """Road names etc. may be None, NaN or empty."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return str(v).strip()


def explain(info: dict) -> str:
    """One or two plain sentences about what the radar change means here."""
    drop_db, water_db = _thresholds()
    sar = info["sar"]
    change = sar.get("vv_change_db_median_5x5")
    after = sar["post_vv"].get("db_median_5x5")
    before = sar["pre_vv"].get("db_median_5x5")
    if not _num(change) or not _num(after):
        return ("No radar data here: the Sentinel-1 images in the data pack cover only the challenge "
                "pilot area, so this place was not analysed.")
    perm = (info.get("water") or {}).get("permanent_water")
    if perm:
        return ("This is permanent water (reservoir, river or canal). It is excluded from the new-flood "
                "map, so a drop or rise in backscatter here is never counted as new flooding.")
    if change <= drop_db and after <= water_db:
        return (f"The radar return dropped by <b>{abs(change):.1f} dB</b> (from {before:.1f} to {after:.1f} dB, "
                f"50 m median). Very dark, smooth surfaces like this are typical of <b>standing water</b>: "
                f"calm water reflects the radar pulse away from the satellite.")
    if change <= drop_db:
        return (f"The return dropped by <b>{abs(change):.1f} dB</b>, but the surface is still fairly bright "
                f"({after:.1f} dB, open water is usually below {water_db:.0f} dB). This fits wet soil, "
                f"shallow water among vegetation, or a crop change rather than clear open water.")
    if change >= abs(drop_db):
        return (f"The return <b>increased</b> by {change:.1f} dB. Rougher or drier surfaces, growing crops, or "
                f"exposed ground (for example drained reservoir margins) do this. A rise is never counted "
                f"as new flooding.")
    if after <= water_db:
        return (f"Little change ({change:+.1f} dB), and dark on both dates ({before:.1f} → {after:.1f} dB): "
                f"probably water or very smooth ground before the breach as well, so it is not new flooding.")
    return (f"Little change ({change:+.1f} dB): the surface looks about the same on both dates, "
            f"so the radar shows no sign of new water here.")


def _status_chips(info: dict, result: dict | None) -> str:
    flood = (info.get("flood") or {}).get("likely_new_flood")
    prov = (info.get("flood") or {}).get("provisional_mask")
    perm = (info.get("water") or {}).get("permanent_water")
    chips = []
    if not info.get("in_area") or flood is None:
        chips.append(f'<span class="chip out">{OUTSIDE_TEXT}</span>')
    elif perm:
        chips.append('<span class="chip perm">Permanent water, excluded</span>')
    elif flood:
        chips.append('<span class="chip flood">Likely new flooding</span>')
    else:
        chips.append('<span class="chip dry">No new flooding detected</span>')
    if flood is not None and prov:
        chips.append('<span class="chip prov">Provisional mask</span>')
    if flood and (info.get("land") or {}).get("cropland"):
        chips.append('<span class="chip warn">Cropland potentially exposed</span>')
    return " ".join(chips)


def _db_scale(before, after) -> str:
    if not (_num(before) and _num(after)):
        return ""
    _, water_db = _thresholds()

    def pct(v):
        return max(0.0, min(100.0, (v - DB_LO) / (DB_HI - DB_LO) * 100))
    return (
        '<div class="dbscale">'
        '<div class="track">' + "".join(f'<i style="background:rgb({g},{g},{g})"></i>' for g in range(0, 256, 32)) + '</div>' + f'<div class="water" style="width:{pct(water_db):.1f}%"></div>'
        f'<div class="mk b" style="left:{pct(before):.1f}%">Before<i></i></div>'
        f'<div class="mk a" style="left:{pct(after):.1f}%"><i></i>After</div>'
        '</div>'
        f'<div class="dbends"><span>{_minus(DB_LO)} dB, dark and smooth; open water below {_minus(water_db)} dB</span>'
        f'<span>bright and rough, {DB_HI:.0f} dB</span></div>'
    )


def _readings_table(sar: dict) -> str:
    def cell(d):
        if not _num(d.get("db")):
            return "<td>n/a</td>"
        med = d.get("db_median_5x5")
        med_txt = f"<small>median {med:.1f}</small>" if _num(med) else ""
        return f'<td>{d["db"]:.1f}{med_txt}</td>'

    def change_cell(px, med):
        if not _num(px):
            return "<td>n/a</td>"
        cls = "neg" if px < 0 else "pos"
        med_txt = f"<small>median {med:+.1f}</small>" if _num(med) else ""
        return f'<td class="{cls}">{px:+.1f}{med_txt}</td>'

    pre_vh, post_vh = sar["pre_vh"], sar["post_vh"]
    vh_med = (post_vh["db_median_5x5"] - pre_vh["db_median_5x5"]
              if _num(pre_vh.get("db_median_5x5")) and _num(post_vh.get("db_median_5x5")) else None)
    return (
        '<table class="readings">'
        f'<tr><th>dB</th><th>Before<br>{esc(compare.PRE)}</th><th>After<br>{esc(compare.POST)}</th><th>Change</th></tr>'
        f'<tr><td>VV</td>{cell(sar["pre_vv"])}{cell(sar["post_vv"])}'
        f'{change_cell(sar.get("vv_change_db"), sar.get("vv_change_db_median_5x5"))}</tr>'
        f'<tr><td>VH</td>{cell(pre_vh)}{cell(post_vh)}{change_cell(sar.get("vh_change_db"), vh_med)}</tr>'
        '</table>'
    )


def _facts(info: dict) -> str:
    land, water, road = info.get("land") or {}, info.get("water") or {}, info.get("nearest_road") or {}
    rows = []
    wc = land.get("worldcover_class")
    code = land.get("worldcover_code")
    if wc:
        from app.previews import WORLDCOVER_COLORS
        rgb = WORLDCOVER_COLORS.get(code, (128, 128, 128))
        rows.append(("Land cover 2020", f'<span class="swatch" style="background:rgb{tuple(int(c) for c in rgb)}"></span>{esc(wc)}'
                                        f' <small>ESA WorldCover</small>'))
    crop = land.get("cropland")
    if crop is not None:
        rows.append(("Cropland", "Yes" if crop else "No"))
    perm = water.get("permanent_water")
    occ = water.get("jrc_occurrence_pct")
    if perm is not None:
        occ_txt = f"<br><small>water seen {occ} % of the time since 1984 (JRC)</small>" if occ is not None else ""
        rows.append(("Permanent water", ("Yes, excluded" if perm else "No") + occ_txt))
    if road:
        name = _txt(road.get("name"))
        kind = _txt(road.get("highway")).replace("_", " ") or "road"
        drive = "drivable" if road.get("is_drivable") else "not for cars"
        flooded = road.get("nearest_point_flooded")
        fl = (f', {sym(GEO["flood"])} nearest point in the mapped flood' if flooded
              else (", nearest point outside the mapped flood" if flooded is False else ""))
        rows.append(("Nearest road", f'{esc(name) + ", " if name else ""}{esc(kind)} ({drive})'
                                     f'<br><small>{safety_ui.fmt_distance(road.get("distance_m"))} away{fl}</small>'))
    pr = info.get("nearest_priority")
    if pr:
        rows.append(("Nearest priority site",
                     f'#{esc(pr.get("priority_rank"))} {esc(pr.get("location_id"))}, {esc(str(pr.get("asset_type")).replace("_", " "))}'
                     f'<br><small>{safety_ui.fmt_distance(pr.get("distance_m"))} away, confidence {esc(pr.get("confidence"))}</small>'))
    else:
        rows.append(("Nearest priority site", '<small>priority list not published yet</small>'))
    val = info.get("nearest_validation")
    if val:
        extra = ""
        if val.get("model_output"):
            extra = f', map says {esc(val["model_output"]).replace("_", "-")}'
        rows.append(("Nearest check point",
                     f'{esc(val.get("point_id"))}<br><small>reference: {esc(str(val.get("suggested_label")).replace("_", "-"))}'
                     f'{extra}, {safety_ui.fmt_distance(val.get("distance_m"))} away</small>'))
    return '<dl class="facts">' + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows) + "</dl>"


def render(lat: float, lon: float, result: dict | None, error: str | None, mask_key: float,
           key: str, show_safety: bool = True, on_clear=None, compact: bool = False) -> None:
    """The full report for one point. compact: one column, for a side panel next to the map."""
    try:
        info = cached_point_info(round(lat, 6), round(lon, 6), mask_key)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not read the data at this point: {type(exc).__name__}: {exc}")
        return

    head_l, head_r = st.columns([3, 1.3] if compact else [5, 1], vertical_alignment="center")
    with head_l:
        md(f'<div class="pt-head"><span class="lbl">Checked place</span>'
           f'<span class="coords">{lat:.5f}, {lon:.5f}</span>{_status_chips(info, result)}</div>')
    with head_r:
        st.button("Clear point", key=f"clear_{key}", on_click=on_clear, disabled=on_clear is None)

    if compact:  # stacked: radar evidence first, then what is on the ground, then the image
        c2, c3, c1 = st.container(), st.container(), st.container()
    else:
        c1, c2, c3 = st.columns([1.05, 1.2, 1.1], gap="medium")
    span_km = int(2 * CROP_HALF_M / 1000 * 10) / 10
    with c1:
        md(f'<div class="card" style="margin-bottom:8px;padding:12px 16px">'
           f'<h4 style="margin:0">Radar before and after here <small>{span_km:g} km square</small></h4></div>')
        if not compare.render_mini_swipe(lat, lon, CROP_HALF_M, height=300 if compact else 330):
            md('<div class="empty-state">No radar image at this location.</div>')
        md('<div class="fine" style="margin-top:6px">Sentinel-1 VV at 10 m, centred on the place. '
           'Drag across the image to compare the two dates.</div>')
    with c2:
        sar = info["sar"]
        md('<div class="card"><h4>Radar evidence</h4>'
           + _minus_signs(_readings_table(sar))
           + _db_scale(sar["pre_vv"].get("db_median_5x5"), sar["post_vv"].get("db_median_5x5"))
           + f'<div class="explain">{_minus_signs(explain(info))}</div></div>')
    with c3:
        flood = (info.get("flood") or {}).get("likely_new_flood")
        verdict = ("Inside the likely new flood" if flood else
                   ("Outside the likely new flood" if flood is False else OUTSIDE_TEXT))
        prov = " (provisional mask)" if (info.get("flood") or {}).get("provisional_mask") and flood is not None else ""
        md('<div class="card"><h4>On the ground</h4>'
           f'<div class="headline" style="margin-bottom:14px">{verdict}<span class="muted small">{prov}</span></div>'
           + _facts(info) +
           '<div class="fine">Anything inside the flood footprint is '
           '<b>potentially exposed</b>, not confirmed damaged. Roads are current OpenStreetMap (indicative).</div>'
           '</div>')

    if show_safety:
        safety_ui.render_result_card(lat, lon, result, error)
