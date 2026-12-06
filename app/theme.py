"""Look and feel: a slate-navy analysis screen whose one accent is the flood colour.

UI palette (dark to light): #0A1018 ground, #1D2B3A panels and rules, #38506A controls,
#71859A meta text on the ground, #B8C4CF secondary text, #F2F5F6 primary text.
The only hue in the chrome is the likely-new-flood colour of the map, so the interface and
the map tell one story. Map symbology (GEO) is colour-blind safe (Okabe-Ito, ColorBrewer).

The base colours and the font also live in .streamlit/config.toml; this module adds the
CSS and small HTML building blocks shared by the panels.
"""
from __future__ import annotations

import html

import streamlit as st

# ---------- UI palette ----------
GROUND = "#0A1018"
SURFACE = "#1D2B3A"
RAISED = "#38506A"
MUTED = "#71859A"      # meta text on the ground only (4.9:1); never on panels
SOFT = "#B8C4CF"       # secondary text, on the ground and on panels
TEXT = "#F2F5F6"
ACCENT = "#1E9BFF"     # = likely new flood on every map

# ---------- map symbology ("geo palette") ----------
GEO = {
    "flood": "#1E9BFF",          # likely new flooding
    "provisional": "#CC79A7",    # provisional mask (only before the analysis core has run)
    "perm": "#1F4E79",           # permanent water, excluded
    "cropland": "#E9A23B",       # cropland / exposed cropland
    "road_drivable": "#D55E00",  # exposed drivable road
    "road_other": "#E69F00",     # exposed other road classes (dashed)
    "safe": "#009E73",
    "near_flood": "#E69F00",
    "flooded": "#D55E00",
    "outside": "#71859A",
    "route": "#F0E442",
    "route_casing": "#0A1018",
    "boundary": "#F2F5F6",
    "val_detected": "#0072B2",
    "val_false_pos": "#D55E00",
    "val_missed": "#E69F00",
    "val_correct_dry": "#009E73",
    "val_uncertain": "#CC79A7",
}

OUTSIDE_TEXT = "Outside the analysed area"
FONT_CSS = "https://fonts.googleapis.com/css2?family=Public+Sans:wght@400;500;600;700&display=swap"

CSS = f"""
<style>
@import url('{FONT_CSS}');

:root {{
  --ground: {GROUND}; --surface: {SURFACE}; --raised: {RAISED}; --muted: {MUTED};
  --soft: {SOFT}; --text: {TEXT}; --accent: {ACCENT};
  --rule: {SURFACE}; --font: "Public Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
  --pad: 32px;
}}
html, body, .stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea, .stApp td, .stApp th,
.stApp button, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp code, .stMarkdown, [data-baseweb="select"],
[data-baseweb="tab"], [data-baseweb="popover"] li {{
  font-family: var(--font);
}}
/* never override the icon font (icons are ligatures: the wrong font prints their names) */
[data-testid="stIconMaterial"], .material-symbols-rounded {{
  font-family: "Material Symbols Rounded" !important;
}}
.stApp {{ background: var(--ground); color: var(--text); }}
.stApp, .num, .kpi .val, table {{ font-variant-numeric: tabular-nums; }}
header[data-testid="stHeader"] {{ background: transparent; height: 0; }}
[data-testid="stDecoration"], footer, #MainMenu {{ display: none !important; }}
.block-container {{ padding: 20px var(--pad) 56px; max-width: 1520px; }}
h1, h2, h3, h4 {{ letter-spacing: -0.01em; color: var(--text); }}
a {{ color: #7cc4ff; }}
code {{ color: var(--text); background: var(--surface); font-family: var(--font); font-size: .92em;
  padding: 1px 5px; border-radius: 4px; }}

/* A Streamlit rerun marks old elements stale and fades them to 33%: on a map click the whole
   page turned grey. Keep everything at full strength while the next run streams in. */
[data-stale="true"], .stale-element {{
  opacity: 1 !important; transition: none !important; filter: none !important;
}}
[data-testid="stSkeleton"] {{ background: var(--surface) !important; }}

/* tabs: the only selection mark is a line in the flood colour, as wide as its label */
.stTabs [role="tablist"] {{ gap: 28px; border-bottom: 1px solid var(--rule); overflow-x: auto; scrollbar-width: none; }}
.stTabs [data-testid="stTab"] {{ height: 46px; padding: 0; color: var(--soft); font-weight: 500;
  background: transparent; flex: none; }}
.stTabs [data-testid="stTab"] p {{ font-size: 15px; font-weight: 500; color: inherit; white-space: nowrap; }}
.stTabs [data-testid="stTab"]:hover {{ color: var(--text); }}
.stTabs [data-testid="stTab"]:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 2px; }}
.stTabs [data-testid="stTab"][aria-selected="true"] {{ color: var(--text) !important; }}
.stTabs .react-aria-SelectionIndicator {{ background-color: var(--accent) !important; height: 2px !important; }}
.stTabs [data-testid="stTabPanel"] {{ padding-top: 18px; }}

/* controls: one height, slate fills, a stronger line than panels */
.stButton > button, .stFormSubmitButton > button, .stLinkButton > a, [data-testid="stPopover"] button {{
  border-radius: 8px; min-height: 44px; font-weight: 600; border: 1px solid var(--raised);
  background: var(--surface); color: var(--text); transition: background .12s ease, border-color .12s ease, transform .08s ease;
}}
.stButton > button:active, .stFormSubmitButton > button:active, .stLinkButton > a:active {{ transform: scale(.98); }}
.stLinkButton > a {{ display: flex; align-items: center; justify-content: center; text-decoration: none; }}
.stLinkButton > a[kind="primary"] {{ background: var(--accent); color: var(--ground) !important; border-color: var(--accent); }}
.stLinkButton > a[kind="primary"]:hover {{ background: #4fb2ff; border-color: #4fb2ff; }}
.stLinkButton > a[kind="primary"] p {{ color: var(--ground) !important; font-weight: 700; }}
.stButton > button:hover, [data-testid="stPopover"] button:hover {{ border-color: var(--soft); color: var(--text); }}
.stFormSubmitButton > button[kind="primaryFormSubmit"], .stButton > button[kind="primary"] {{
  background: var(--accent); color: var(--ground); border-color: var(--accent);
}}
.stFormSubmitButton > button[kind="primaryFormSubmit"]:hover {{ background: #4fb2ff; border-color: #4fb2ff; color: var(--ground); }}
.stButton > button:focus-visible, .stFormSubmitButton > button:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
[data-baseweb="select"] > div, .stTextInput [data-baseweb="input"] {{ border-radius: 6px !important;
  background: var(--surface) !important; border-color: var(--raised) !important; min-height: 44px; }}
.stTextInput input {{ background: transparent !important; }}
.stTextInput input::placeholder {{ color: var(--soft); opacity: .75; }}
[data-testid="stWidgetLabel"] p {{ font-size: 13px; color: var(--soft); font-weight: 500; }}
[data-testid="stSlider"] [role="slider"] {{ background: var(--text); box-shadow: none; }}
[data-testid="stDataFrame"] {{ border: 1px solid var(--rule); border-radius: 6px; overflow: hidden; }}
[data-testid="stExpander"] details {{ border-color: var(--rule) !important; border-radius: 6px !important; }}
iframe {{ border-radius: 6px; }}
[data-testid="stAlert"] {{ border-radius: 6px; }}

/* top bar: product mark, name and scope; the three dates on the right */
.topbar {{ display: flex; align-items: center; justify-content: space-between; gap: 16px 32px; flex-wrap: wrap;
  padding: 2px 0 14px; border-bottom: 1px solid var(--rule); margin-bottom: 22px; }}
.brand {{ display: flex; align-items: center; gap: 12px; min-width: 0; }}
.brand svg {{ flex: none; }}
.brand .name {{ font-size: 16px; font-weight: 700; color: var(--text); white-space: nowrap; }}
.brand .scope {{ font-size: 14px; color: var(--muted); white-space: nowrap; }}
.dates {{ display: flex; align-items: baseline; gap: 22px; flex-wrap: wrap; font-size: 13px; color: var(--muted); }}
.dates b {{ display: inline-block; margin-left: 6px; font-weight: 600; color: var(--text); font-size: 14px; }}
.dates .breach b {{ color: var(--text); }}
.dates .gap {{ color: var(--muted); }}

/* title block */
.title {{ margin-bottom: 18px; }}
.title h1 {{ font-size: 28px; line-height: 1.15; font-weight: 700; margin: 0; padding: 0; color: var(--text) !important; }}
.title p {{ margin: 10px 0 0; max-width: 620px; color: var(--soft); font-size: 15px; line-height: 1.5; }}
.title p b {{ color: var(--text); font-weight: 600; }}

/* KPI strip: one container split by rules; each label carries its map symbol */
.kpis {{ display: grid; grid-template-columns: 1.25fr 1fr 1fr 1fr; border: 1px solid var(--rule); border-radius: 6px; }}
.kpi {{ padding: 14px 18px 15px; border-left: 1px solid var(--rule); min-width: 0; }}
.kpi:first-child {{ border-left: 0; }}
.kpi .lbl {{ font-size: 13px; color: var(--soft); line-height: 1.3; display: flex; gap: 8px; align-items: baseline; }}
.kpi .val {{ font-size: 24px; font-weight: 600; color: var(--text); margin-top: 8px; line-height: 1.1; white-space: nowrap; }}
.kpi.lead .val {{ font-size: 34px; font-weight: 700; letter-spacing: -0.02em; }}
.kpi .val small {{ font-size: 14px; color: var(--soft); font-weight: 500; margin-left: 4px; letter-spacing: 0; }}
.kpi .note {{ font-size: 12px; color: var(--soft); margin-top: 6px; line-height: 1.35; }}
.kpi.pending .val {{ color: var(--muted); }}
.sym {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; flex: none; transform: translateY(1px); }}
.sym.line {{ height: 3px; width: 14px; border-radius: 0; transform: translateY(-3px); }}
.sym.dash {{ height: 0; width: 14px; border-top: 3px dashed; background: none !important; transform: translateY(-3px); }}
.sym.dot {{ border-radius: 50%; }}

/* layer key and the pilot-area sentence above a map */
.mapnote {{ display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 6px 24px;
  margin: 4px 0 10px; font-size: 13px; color: var(--soft); }}
.key {{ display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 13px; color: var(--soft); }}
.key span {{ display: inline-flex; align-items: baseline; gap: 7px; white-space: nowrap; }}
.below-map {{ font-size: 12px; color: var(--muted); margin-top: 8px; }}

/* banner (only while the mask is provisional) */
.banner {{ display: flex; gap: 12px; align-items: flex-start; border: 1px solid var(--raised);
  background: var(--surface); border-radius: 6px; padding: 10px 14px; margin: 0 0 16px; color: var(--soft); font-size: 14px; }}
.banner b {{ color: var(--text); }}
.banner .dot {{ width: 10px; height: 10px; border-radius: 2px; background: {GEO["provisional"]}; margin-top: 5px; flex: none; }}

/* panels: no fill, one quiet rule */
.card {{ border: 1px solid var(--rule); border-radius: 6px; padding: 16px 18px; margin-bottom: 12px; background: transparent; }}
.card h4 {{ font-size: 16px; font-weight: 600; color: var(--text); margin: 0 0 12px; padding: 0; line-height: 1.3; }}
.card h4 small {{ font-size: 13px; font-weight: 400; color: var(--soft); margin-left: 6px; }}

/* status pills: neutral pill, the map symbol as its dot */
.chip {{ display: inline-flex; align-items: center; gap: 7px; border-radius: 999px; padding: 4px 11px 4px 9px;
  font-size: 13px; font-weight: 500; line-height: 1.2; background: var(--surface); color: var(--text);
  white-space: nowrap; flex: none; }}
.chip::before {{ content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--c, var(--soft)); flex: none; }}
.chip.flood {{ --c: {GEO["flood"]}; }}
.chip.dry {{ --c: {GEO["safe"]}; }}
.chip.perm {{ --c: {GEO["perm"]}; box-shadow: inset 0 0 0 1px #2c6aa3; }}
.chip.out {{ --c: {GEO["outside"]}; color: var(--soft); }}
.chip.prov {{ --c: {GEO["provisional"]}; }}
.chip.warn {{ --c: {GEO["cropland"]}; }}

/* point report */
.pt-head {{ display: flex; align-items: center; gap: 10px 14px; flex-wrap: wrap; margin: 6px 0 14px; }}
.pt-head .lbl {{ font-size: 20px; font-weight: 400; color: var(--soft); }}
.pt-head .coords {{ font-size: 20px; font-weight: 600; color: var(--text); }}
.readings {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
.readings th {{ font-size: 12px; line-height: 1.3; color: var(--soft); text-align: right; padding: 0 6px 8px; font-weight: 500;
  white-space: nowrap; }}
.readings td {{ white-space: nowrap; }}
.readings-cap {{ font-size: 12px; color: var(--soft); line-height: 1.4; margin: 6px 0 14px; overflow-wrap: anywhere; }}
.readings th:first-child, .readings td:first-child {{ text-align: left; }}
.readings td {{ padding: 8px 6px; border-top: 1px solid var(--rule); text-align: right; color: var(--text); }}
.readings td small {{ display: block; color: var(--soft); font-size: 12px; }}
.readings td.neg, .readings td.pos {{ color: var(--text); font-weight: 600; }}
.dbscale {{ position: relative; height: 40px; margin: 16px 0 4px; }}
.dbscale .track {{ position: absolute; left: 0; right: 0; top: 18px; height: 8px; display: flex; border-radius: 2px; overflow: hidden; }}
.dbscale .track i {{ flex: 1; }}
.dbscale .water {{ position: absolute; top: 14px; height: 16px; left: 0; border-right: 2px solid var(--accent); }}
.dbscale .mk {{ position: absolute; top: 0; transform: translateX(-50%); font-size: 12px; font-weight: 600; text-align: center; white-space: nowrap; }}
.dbscale .mk i {{ display: block; width: 2px; height: 22px; margin: 2px auto 0; }}
.dbscale .mk.b {{ color: var(--soft); }} .dbscale .mk.b i {{ background: var(--soft); }}
.dbscale .mk.a {{ color: var(--text); }} .dbscale .mk.a i {{ background: var(--text); }}
.dbends {{ display: flex; justify-content: space-between; gap: 12px; font-size: 12px; color: var(--soft); }}
.explain {{ margin-top: 14px; padding: 12px 14px; border-radius: 6px; background: var(--surface);
  color: var(--text); font-size: 14px; line-height: 1.5; }}
.explain b {{ font-weight: 600; }}
.facts {{ display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 9px 16px; font-size: 14px; margin: 0; }}
.facts dt {{ color: var(--soft); white-space: nowrap; }}
.facts dd {{ margin: 0; color: var(--text); min-width: 0; overflow-wrap: anywhere; }}
.facts dd small {{ color: var(--soft); font-size: 13px; }}
.swatch {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 7px; }}
.muted {{ color: var(--soft); }}
.small {{ font-size: 13px; }}
.big {{ font-size: 22px; font-weight: 600; color: var(--text); line-height: 1.2; margin-top: 4px; }}
.headline {{ font-size: 18px; line-height: 1.3; font-weight: 600; color: var(--text); }}
.headline .small {{ font-size: 13px; font-weight: 400; margin-left: 6px; }}
.legend-row {{ display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 13px; color: var(--soft); margin-top: 10px; }}
.legend-row span {{ display: inline-flex; align-items: baseline; gap: 7px; }}
.legend-row b {{ color: var(--text); font-weight: 600; }}
.empty-state {{ border: 1px dashed var(--raised); border-radius: 6px; padding: 16px 18px; color: var(--soft); font-size: 15px; line-height: 1.5; }}
.empty-state b {{ color: var(--text); font-weight: 600; }}
.safe-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 14px; margin-top: 4px; }}
.safe-grid .lab {{ font-size: 13px; color: var(--soft); }}
.safe-grid .sub {{ font-size: 12px; color: var(--soft); margin-top: 2px; }}
.fine {{ font-size: 12px; color: var(--soft); margin-top: 12px; line-height: 1.45; }}

/* section headings inside tabs */
.sec {{ font-size: 20px; font-weight: 400; color: var(--soft); margin: 44px 0 14px; }}
.sec:first-child {{ margin-top: 4px; }}
.sec b {{ color: var(--text); font-weight: 600; }}
.lede {{ font-size: 15px; color: var(--soft); max-width: 760px; line-height: 1.5; margin: 0 0 18px; }}
.lede b {{ color: var(--text); font-weight: 600; }}

/* data tables */
.dt {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
.dt th {{ font-size: 12px; font-weight: 500; color: var(--soft); text-align: left; padding: 0 12px 10px 0; vertical-align: bottom; }}
.dt td {{ padding: 11px 12px 11px 0; border-top: 1px solid var(--rule); color: var(--soft); vertical-align: top; line-height: 1.4; }}
.dt td.id {{ color: var(--text); font-weight: 600; white-space: nowrap; }}
.dt td.v {{ color: var(--text); font-weight: 600; text-align: right; white-space: nowrap; }}
.dt th.r, .dt td.r {{ text-align: right; white-space: nowrap; }}
.dt td small {{ color: var(--soft); font-size: 12px; }}
.dt .tagc {{ display: inline-flex; align-items: center; gap: 7px; white-space: nowrap; color: var(--text); }}
.scroll-x {{ overflow-x: auto; }}
.dt.narrow {{ max-width: 820px; }}

/* bar list: road length by class */
.bars {{ display: grid; grid-template-columns: minmax(110px, 160px) 1fr; gap: 6px 14px; align-items: center; font-size: 14px; }}
.bars .nm {{ color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.bars .nm small {{ color: var(--soft); font-size: 12px; margin-left: 4px; }}
.bars .tr {{ display: flex; align-items: center; gap: 8px; min-width: 0; }}
.bars .b {{ height: 10px; border-radius: 1px; flex: 0 1 auto; min-width: 2px; max-width: calc(100% - 76px); }}
.bars .b.dash {{ background: none !important; box-shadow: inset 0 0 0 2px {GEO["road_other"]}; }}
.bars .vl {{ color: var(--text); white-space: nowrap; font-weight: 600; }}
.bars .vl small {{ color: var(--soft); font-weight: 400; }}

/* validation: the 36 points as one stacked bar */
.stack {{ display: flex; height: 18px; border-radius: 3px; overflow: hidden; gap: 2px; margin: 6px 0 16px; }}
.vcounts {{ display: grid; grid-template-columns: repeat(5, 1fr); border: 1px solid var(--rule); border-radius: 6px; }}
.vcounts > div {{ padding: 12px 16px; border-left: 1px solid var(--rule); }}
.vcounts > div:first-child {{ border-left: 0; }}
.vcounts .lbl {{ font-size: 13px; color: var(--soft); display: flex; gap: 8px; align-items: baseline; line-height: 1.3; }}
.vcounts .val {{ font-size: 24px; font-weight: 600; margin-top: 6px; }}
.vcounts .val small {{ font-size: 13px; color: var(--soft); font-weight: 400; margin-left: 4px; }}


/* mode switch: one big segmented control */
.st-key-mode [data-testid="stButtonGroup"] {{ width: 100%; }}
.st-key-mode [data-testid="stButtonGroup"] > div {{ width: 100%; display: flex; background: var(--surface);
  border-radius: 12px; padding: 4px; gap: 4px; }}
.st-key-mode button {{ flex: 1 1 0; min-height: 48px; border: 0 !important; border-radius: 9px !important;
  background: transparent !important; color: var(--soft) !important; font-weight: 600; font-size: 16px;
  transition: background .12s ease, color .12s ease, transform .08s ease; }}
.st-key-mode button p {{ font-size: 16px; font-weight: 600; }}
.st-key-mode button:hover {{ color: var(--text) !important; background: rgba(56,80,106,.45) !important; }}
.st-key-mode button:active {{ transform: scale(.98); }}
.st-key-mode button[kind="segmented_controlActive"], .st-key-mode button[aria-checked="true"],
.st-key-mode button[aria-pressed="true"] {{ background: var(--text) !important; color: var(--ground) !important; }}
.st-key-mode button[kind="segmented_controlActive"] p {{ color: var(--ground) !important; }}

/* the checked-place card */
[class*="st-key-pcard_"] {{ border-radius: 12px !important; border-color: var(--raised) !important; background: rgba(29,43,58,.35); }}
.pc-status {{ display: flex; align-items: center; gap: 12px; font-size: 26px; font-weight: 700; line-height: 1.15; color: var(--text); }}
.pc-status i {{ width: 16px; height: 16px; border-radius: 50%; background: var(--c); flex: none; box-shadow: 0 0 0 4px rgba(242,245,246,.08); }}
.pc-coords {{ font-size: 13px; color: var(--soft); margin: 4px 0 12px 28px; }}
.pc-line {{ font-size: 15px; line-height: 1.45; color: var(--text); margin: 4px 0; }}
.pc-line b {{ font-weight: 700; }}
.hero {{ font-size: 30px; font-weight: 700; line-height: 1.15; margin: 4px 0 4px; color: var(--text); }}
.hero-sub {{ font-size: 15px; color: var(--soft); margin: 0 0 16px; }}

/* responders: tappable priority list, info cards, lists */
[class*="st-key-pri_"] button, [class*="st-key-top_"] button {{ justify-content: flex-start; text-align: left; min-height: 52px;
  padding: 8px 14px; border-radius: 10px; }}
[class*="st-key-pri_"] button p, [class*="st-key-top_"] button p {{ font-size: 14.5px; text-align: left; }}
[class*="st-key-pri_"] button > div, [class*="st-key-top_"] button > div {{ justify-content: flex-start; width: 100%; }}
.panel-title {{ font-size: 15px; font-weight: 600; color: var(--text); margin: 2px 0 10px; }}
.tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin: 0 0 18px; }}
.tile {{ background: var(--surface); border-radius: 10px; padding: 12px 14px; }}
.tile .t {{ font-size: 13px; color: var(--soft); display: flex; gap: 8px; align-items: baseline; }}
.tile .n {{ font-size: 26px; font-weight: 700; color: var(--text); margin-top: 6px; line-height: 1.1; }}
.tile .n small {{ font-size: 13px; color: var(--soft); font-weight: 500; margin-left: 4px; }}
.tile .s {{ font-size: 12px; color: var(--soft); margin-top: 4px; }}
.plist {{ display: grid; gap: 6px; }}
.plist div {{ display: flex; align-items: baseline; gap: 10px; padding: 8px 12px; background: var(--surface); border-radius: 8px;
  font-size: 14px; color: var(--text); }}
.plist div {{ flex-wrap: wrap; overflow-wrap: anywhere; }}
.plist div small {{ color: var(--soft); margin-left: auto; white-space: nowrap; }}
.pchips {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.pchips span {{ display: inline-flex; align-items: center; gap: 7px; background: var(--surface); border-radius: 999px;
  padding: 5px 11px 5px 9px; font-size: 13px; color: var(--text); }}
.pchips span small {{ color: var(--soft); }}
.method {{ margin: 0 0 14px; padding-left: 20px; max-width: 760px; font-size: 15px; line-height: 1.55; color: var(--soft); }}
.method li {{ margin-bottom: 8px; }}
.method b {{ color: var(--text); font-weight: 600; }}
.footer {{ margin-top: 40px; padding-top: 14px; border-top: 1px solid var(--rule); font-size: 12px; color: var(--muted); }}
.footer a {{ color: var(--soft); }}

/* Streamlit boxes every markdown table cell; these tables use rules between rows only */
.stMarkdown table.readings, .stMarkdown table.dt {{ border: 0; margin: 0; }}
.stMarkdown table.readings tr, .stMarkdown table.dt tr {{ border: 0; background: transparent; }}
.stMarkdown table.readings th, .stMarkdown table.dt th {{ border: 0; background: transparent; }}
.stMarkdown table.readings td, .stMarkdown table.dt td {{ border: 0; border-top: 1px solid var(--rule); background: transparent; }}
.stMarkdown dl.facts dt, .stMarkdown dl.facts dd {{ font-size: 14px; line-height: 1.45; }}
.stMarkdown dl.facts dd small {{ font-size: 13px; }}

/* no horizontal overflow: flex/grid children may shrink below their content, long words wrap */
[data-testid="stColumn"], [data-testid="stVerticalBlock"], [data-testid="stHorizontalBlock"],
[data-testid="stElementContainer"], [data-testid="stMarkdownContainer"], [data-testid="stExpanderDetails"] {{ min-width: 0; }}
.block-container {{ overflow-x: clip; }}
.pc-line, .pc-coords, .fine, .empty-state, .explain, .tile .t, .tile .s, .kpi .lbl, .kpi .note, .title h1, .title p,
.hero, .hero-sub, .panel-title, .legend-row, .method li, .pchips span, .banner, .footer {{ overflow-wrap: anywhere; }}
.tile, .kpi, .card {{ min-width: 0; }}
.pc-status span {{ min-width: 0; overflow-wrap: anywhere; }}
[class*="st-key-pri_"] button p, [class*="st-key-top_"] button p {{ overflow-wrap: anywhere; white-space: normal; }}
.stLinkButton > a p, .stButton > button p {{ overflow-wrap: anywhere; }}

/* radar details: full width under the map, slider left, readings right */
[class*="st-key-radar_"] {{ margin-top: 14px; }}
[class*="st-key-radar_"] [data-testid="stExpander"] summary p {{ font-weight: 600; }}

/* tablet: the map row stacks (side panel under the map; in help mode the answer first) */
@media (max-width: 900px) {{
  .st-key-help_row [data-testid="stHorizontalBlock"], .st-key-map_row [data-testid="stHorizontalBlock"],
  .st-key-cmp_detail_row [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap !important; }}
  .st-key-help_row [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
  .st-key-map_row [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
  .st-key-cmp_detail_row [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
    flex: 1 1 100% !important; width: 100% !important; min-width: 100% !important; }}
  .st-key-help_row [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:nth-child(2) {{ order: -1; }}
  /* columns nested in the card (Share / Clear) and in the radar details stay side by side */
  .st-key-help_row [data-testid="stColumn"] [data-testid="stHorizontalBlock"],
  .st-key-map_row [data-testid="stColumn"] [data-testid="stHorizontalBlock"],
  .st-key-cmp_detail_row [data-testid="stColumn"] [data-testid="stHorizontalBlock"] {{ flex-wrap: nowrap !important; }}
  .st-key-help_row [data-testid="stColumn"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
  .st-key-map_row [data-testid="stColumn"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
  .st-key-cmp_detail_row [data-testid="stColumn"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
    flex: 1 1 0 !important; width: auto !important; min-width: 0 !important; order: 0; }}
}}

/* phone and tablet */
@media (max-width: 1100px) {{
  .kpis {{ grid-template-columns: 1fr 1fr; }}
  .kpi:nth-child(3) {{ border-left: 0; }}
  .kpi:nth-child(n+3) {{ border-top: 1px solid var(--rule); }}
  .vcounts {{ grid-template-columns: repeat(3, 1fr); }}
  .vcounts > div:nth-child(4) {{ border-left: 0; }}
  .vcounts > div:nth-child(n+4) {{ border-top: 1px solid var(--rule); }}
}}
@media (max-width: 640px) {{
  :root {{ --pad: 16px; }}
  .block-container {{ padding-top: 14px; }}
  .topbar {{ margin-bottom: 16px; }}
  .brand .scope {{ display: none; }}
  .dates {{ gap: 14px; font-size: 12px; }}
  .dates b {{ font-size: 13px; margin-left: 4px; }}
  .title h1 {{ font-size: 23px; }}
  .title p {{ font-size: 14px; }}
  .kpi {{ padding: 12px 14px; }}
  .kpi.lead .val {{ font-size: 28px; }}
  .kpi .val {{ font-size: 21px; }}
  .stTabs [data-baseweb="tab-list"] {{ gap: 20px; }}
  .pc-status {{ font-size: 23px; }}
  .hero {{ font-size: 24px; }}
  /* the folium maps: about 60 % of the screen height instead of a fixed desktop height */
  iframe[title="streamlit_folium.st_folium"] {{ height: 60vh !important; min-height: 340px; }}
  .stApp [class*="st-key-radar_"] [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap !important; }}
  .stApp [class*="st-key-radar_"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
    flex: 1 1 100% !important; width: 100% !important; min-width: 100% !important; }}
  .vcounts {{ grid-template-columns: 1fr 1fr; }}
  .vcounts > div:nth-child(n) {{ border-left: 0; border-top: 1px solid var(--rule); }}
  .vcounts > div:nth-child(even) {{ border-left: 1px solid var(--rule); }}
  .vcounts > div:nth-child(-n+2) {{ border-top: 0; }}
  .vcounts > div:last-child {{ grid-column: 1 / -1; border-left: 0; }}
  /* swipe controls: two rows (left, swap, right / basemap, opacity) instead of five stacked rows */
  .st-key-cmp_controls [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap !important; gap: 10px 8px !important; }}
  .st-key-cmp_controls [data-testid="stColumn"] {{ min-width: 0 !important; flex: 1 1 calc(50% - 30px) !important; width: auto !important; }}
  .st-key-cmp_controls [data-testid="stColumn"]:nth-child(2) {{ flex: 0 0 44px !important; }}
  .st-key-cmp_controls [data-testid="stColumn"]:nth-child(n+4) {{ flex: 1 1 calc(50% - 8px) !important; }}
  .st-key-cmp_controls [data-testid="stColumn"]:nth-child(2) [data-testid="stWidgetLabel"] {{ display: none; }}
}}
@media (prefers-reduced-motion: reduce) {{
  * {{ transition: none !important; animation: none !important; }}
}}
</style>
"""

MARK_SVG = (
    '<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">'
    f'<rect x="0" y="0" width="26" height="26" rx="5" fill="{SURFACE}"/>'
    # the dam wall, breached, and the water spreading below it
    f'<path d="M5 8h6.5M14.5 8H21" stroke="{TEXT}" stroke-width="2.4" stroke-linecap="round"/>'
    f'<path d="M5 14.5c2.2 0 2.2 1.6 4.4 1.6s2.2-1.6 4.4-1.6 2.2 1.6 4.4 1.6 2.2-1.6 2.8-1.6" fill="none" '
    f'stroke="{ACCENT}" stroke-width="2" stroke-linecap="round"/>'
    f'<path d="M5 19.5c2.2 0 2.2 1.6 4.4 1.6s2.2-1.6 4.4-1.6 2.2 1.6 4.4 1.6 2.2-1.6 2.8-1.6" fill="none" '
    f'stroke="{ACCENT}" stroke-width="2" stroke-linecap="round" opacity=".55"/>'
    '</svg>'
)


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def md(markup: str) -> None:
    """Render raw HTML. Lines are stripped so Markdown never turns indented HTML into a code block."""
    st.markdown(" ".join(line.strip() for line in markup.splitlines() if line.strip()), unsafe_allow_html=True)


def sym(color: str, kind: str = "box") -> str:
    """A map symbol scaled down: box (area), line, dash (dashed line) or dot (point)."""
    style = f"border-color:{color}" if kind == "dash" else f"background:{color}"
    cls = "" if kind == "box" else f" {kind}"
    return f'<i class="sym{cls}" style="{style}"></i>'


def num(v: float, decimals: int = 0) -> str:
    """Thousands separators, fixed decimals, a real minus sign."""
    s = f"{v:,.{decimals}f}"
    return s.replace("-", "−")


def topbar(breach: str, pre: str, post: str) -> None:
    md(f"""
    <div class="topbar">
      <div class="brand">{MARK_SVG}<span class="name">Sardoba flood impact</span>
        <span class="scope">Syrdarya, Uzbekistan</span></div>
      <div class="dates">
        <span>Radar before<b>{esc(pre)}</b></span>
        <span class="breach">Dam breach<b>{esc(breach)}</b></span>
        <span>Radar after<b>{esc(post)}</b></span>
      </div>
    </div>
    """)


def title(h1: str, sub_html: str = "") -> None:
    md(f'<div class="title"><h1>{esc(h1)}</h1>' + (f"<p>{sub_html}</p>" if sub_html else "") + "</div>")


def kpi_strip(cards: list[dict]) -> None:
    """cards: {label, value (str or None), unit, note, color, kind, lead}."""
    parts = []
    for c in cards:
        pending = c.get("value") is None
        val = "—" if pending else esc(c["value"])
        unit = "" if pending else f"<small>{esc(c.get('unit', ''))}</small>"
        cls = "kpi" + (" lead" if c.get("lead") else "") + (" pending" if pending else "")
        mark = sym(c["color"], c.get("kind", "box")) if c.get("color") else ""
        parts.append(
            f'<div class="{cls}"><div class="lbl">{mark}<span>{esc(c["label"])}</span></div>'
            f'<div class="val">{val}{unit}</div><div class="note">{esc(c.get("note", ""))}</div></div>'
        )
    md('<div class="kpis">' + "".join(parts) + "</div>")


def banner(text_html: str) -> None:
    md(f'<div class="banner"><div class="dot"></div><div>{text_html}</div></div>')


def section(text_html: str) -> None:
    md(f'<div class="sec">{text_html}</div>')
