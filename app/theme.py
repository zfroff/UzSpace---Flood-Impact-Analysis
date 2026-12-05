"""Look and feel: dark navy and white, one sky-blue accent.

The base colours live in .streamlit/config.toml; this module adds the fonts, the hero
header, KPI cards and small HTML building blocks used by the panels.
"""
from __future__ import annotations

import html

import streamlit as st

NAVY = "#0a1628"
NAVY_2 = "#10223f"
CARD = "#12284a"
LINE = "rgba(255,255,255,0.10)"
TEXT = "#f5f8ff"
MUTED = "#9fb3cf"
ACCENT = "#38bdf8"
DANGER = "#f87171"
WARN = "#fbbf24"
OK = "#34d399"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');

:root {{
  --navy: {NAVY}; --navy-2: {NAVY_2}; --card: {CARD}; --line: {LINE};
  --text: {TEXT}; --muted: {MUTED}; --accent: {ACCENT};
  --danger: {DANGER}; --warn: {WARN}; --ok: {OK};
  --mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
}}
html, body, .stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea,
.stApp button, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stMarkdown, [data-baseweb="select"],
[data-baseweb="tab"], [data-baseweb="popover"] li {{
  font-family: "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
}}
/* never override the icon font (icons are ligatures: the wrong font prints their names) */
[data-testid="stIconMaterial"], .material-symbols-rounded {{
  font-family: "Material Symbols Rounded" !important;
}}
.stApp {{
  background:
    radial-gradient(1100px 520px at 85% -10%, rgba(56,189,248,0.10), transparent 60%),
    radial-gradient(900px 500px at -10% 10%, rgba(37,99,235,0.10), transparent 60%),
    var(--navy);
}}
header[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stDecoration"], footer, #MainMenu {{ display: none !important; }}
.block-container {{ padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1480px; }}
h1, h2, h3, h4 {{ letter-spacing: -0.01em; color: var(--text); }}
a {{ color: var(--accent); }}
code {{ color: #bae6fd; background: rgba(56,189,248,0.10); }}

/* sidebar */
section[data-testid="stSidebar"] {{
  background: linear-gradient(180deg, #0d1d36 0%, #0a1628 100%);
  border-right: 1px solid var(--line);
}}
section[data-testid="stSidebar"] .sb-title {{ font: 600 0.72rem/1 var(--mono); letter-spacing: .14em;
  text-transform: uppercase; color: var(--accent); margin: 1.1rem 0 .5rem; }}

/* tabs */
.stTabs [data-baseweb="tab-list"] {{ gap: .35rem; border-bottom: 1px solid var(--line); }}
.stTabs [data-baseweb="tab"] {{ height: 2.6rem; padding: 0 1rem; border-radius: 10px 10px 0 0;
  color: var(--muted); font-weight: 500; background: transparent; }}
.stTabs [data-baseweb="tab"]:hover {{ color: var(--text); background: rgba(255,255,255,0.03); }}
.stTabs [aria-selected="true"] {{ color: #fff !important; background: rgba(56,189,248,0.10) !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: var(--accent); height: 2px; }}
.stTabs [data-baseweb="tab-border"] {{ display: none; }}

/* inputs and buttons */
.stButton > button, .stFormSubmitButton > button, .stLinkButton > a {{
  border-radius: 10px; border: 1px solid rgba(56,189,248,0.45); font-weight: 600;
}}
.stFormSubmitButton > button[kind="primaryFormSubmit"], .stButton > button[kind="primary"] {{
  background: var(--accent); color: var(--navy); border-color: var(--accent);
}}
[data-baseweb="select"] > div, .stTextInput input {{ border-radius: 10px !important; }}
[data-testid="stMetric"] {{ background: var(--navy-2); border: 1px solid var(--line); border-radius: 12px; padding: .7rem .9rem; }}
[data-testid="stMetricValue"] {{ font-family: var(--mono); }}
[data-testid="stDataFrame"] {{ border: 1px solid var(--line); border-radius: 12px; overflow: hidden; }}
[data-testid="stExpander"] details {{ border-color: var(--line) !important; border-radius: 12px !important; }}
iframe {{ border-radius: 14px; }}

/* hero */
.hero {{ display: flex; justify-content: space-between; align-items: flex-end; gap: 2rem; flex-wrap: wrap;
  padding: .2rem 0 1.1rem; border-bottom: 1px solid var(--line); margin-bottom: 1.1rem; }}
.hero .kicker {{ font: 500 .74rem/1 var(--mono); letter-spacing: .16em; text-transform: uppercase; color: var(--accent); }}
.hero h1 {{ font-size: 2.35rem; line-height: 1.08; font-weight: 700; margin: .55rem 0 .5rem; padding: 0; color: #fff !important; }}
.hero h1 .loc {{ color: var(--muted); font-weight: 500; }}
.hero p {{ margin: 0; max-width: 760px; color: #c9d6ea; font-size: 1.02rem; line-height: 1.5; }}
.timeline {{ display: flex; align-items: stretch; gap: 0; border: 1px solid var(--line); border-radius: 14px;
  background: rgba(16,34,63,0.7); overflow: hidden; }}
.timeline .step {{ padding: .7rem 1rem; min-width: 118px; border-right: 1px solid var(--line); }}
.timeline .step:last-child {{ border-right: 0; }}
.timeline .step .lbl {{ font: 500 .66rem/1 var(--mono); letter-spacing: .12em; text-transform: uppercase; color: var(--muted); }}
.timeline .step .val {{ font: 600 1.02rem/1.2 var(--mono); color: #fff; margin-top: .4rem; white-space: nowrap; }}
.timeline .step .note {{ font-size: .74rem; color: var(--muted); margin-top: .2rem; white-space: nowrap; }}
.timeline .step.breach .val {{ color: var(--danger); }}
.timeline .step.post .val {{ color: var(--accent); }}

/* KPI cards */
.kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: .8rem; margin: 0 0 1rem; }}
.kpi {{ background: linear-gradient(180deg, rgba(18,40,74,0.95), rgba(16,34,63,0.95)); border: 1px solid var(--line);
  border-radius: 14px; padding: .95rem 1.1rem 1rem; position: relative; overflow: hidden; }}
.kpi::before {{ content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--c, var(--accent)); }}
.kpi .lbl {{ font-size: .8rem; color: var(--muted); font-weight: 500; }}
.kpi .val {{ font: 600 1.9rem/1.1 var(--mono); color: #fff; margin-top: .35rem; letter-spacing: -0.02em; }}
.kpi .val small {{ font-size: .95rem; color: var(--muted); font-weight: 500; margin-left: .25rem; }}
.kpi .note {{ font-size: .74rem; color: var(--muted); margin-top: .25rem; }}
.kpi.pending .val {{ color: #5d7393; }}

/* banners, cards, chips */
.banner {{ display: flex; gap: .75rem; align-items: flex-start; border: 1px solid rgba(192,96,255,0.45);
  background: rgba(192,96,255,0.08); border-radius: 12px; padding: .7rem 1rem; margin: 0 0 1rem; color: #e9dcff; font-size: .9rem; }}
.banner b {{ color: #fff; }}
.banner .dot {{ width: 10px; height: 10px; border-radius: 3px; background: #c060ff; margin-top: .35rem; flex: none; }}
.card {{ background: rgba(16,34,63,0.85); border: 1px solid var(--line); border-radius: 14px; padding: 1rem 1.1rem; margin-bottom: .8rem; }}
.card h4 {{ font: 600 .72rem/1 var(--mono); letter-spacing: .14em; text-transform: uppercase; color: var(--accent);
  margin: 0 0 .8rem; padding: 0; }}
.chip {{ display: inline-flex; align-items: center; gap: .4rem; border-radius: 999px; padding: .28rem .7rem;
  font: 600 .74rem/1 var(--mono); letter-spacing: .06em; text-transform: uppercase; border: 1px solid; }}
.chip.flood {{ color: #fecaca; border-color: rgba(248,113,113,.55); background: rgba(248,113,113,.12); }}
.chip.dry {{ color: #bbf7d0; border-color: rgba(52,211,153,.5); background: rgba(52,211,153,.10); }}
.chip.perm {{ color: #bfdbfe; border-color: rgba(37,99,235,.7); background: rgba(37,99,235,.18); }}
.chip.out {{ color: #d1d9e6; border-color: rgba(255,255,255,.25); background: rgba(255,255,255,.05); }}
.chip.prov {{ color: #e9d5ff; border-color: rgba(192,96,255,.55); background: rgba(192,96,255,.12); }}
.chip.warn {{ color: #fde68a; border-color: rgba(251,191,36,.55); background: rgba(251,191,36,.10); }}

/* point report */
.pt-head {{ display: flex; align-items: center; gap: .7rem; flex-wrap: wrap; margin: .2rem 0 .8rem; }}
.pt-head .coords {{ font: 600 1.15rem/1 var(--mono); color: #fff; }}
.pt-head .lbl {{ font: 500 .7rem/1 var(--mono); letter-spacing: .14em; text-transform: uppercase; color: var(--muted); }}
.readings {{ width: 100%; border-collapse: collapse; font-size: .86rem; }}
.readings th {{ font: 500 .68rem/1.2 var(--mono); letter-spacing: .1em; text-transform: uppercase; color: var(--muted);
  text-align: right; padding: 0 .4rem .5rem; font-weight: 500; }}
.readings th:first-child, .readings td:first-child {{ text-align: left; }}
.readings td {{ padding: .45rem .4rem; border-top: 1px solid var(--line); text-align: right; font-family: var(--mono); color: #fff; }}
.readings td small {{ display: block; color: var(--muted); font-size: .72rem; }}
.readings td.neg {{ color: #fca5a5; }} .readings td.pos {{ color: #93c5fd; }}
.dbscale {{ position: relative; height: 34px; margin: .9rem 0 .2rem; }}
.dbscale .track {{ position: absolute; left: 0; right: 0; top: 14px; height: 8px; border-radius: 4px;
  background: linear-gradient(90deg, #000, #fff); border: 1px solid rgba(255,255,255,.2); }}
.dbscale .water {{ position: absolute; top: 10px; height: 16px; left: 0; border-right: 1px dashed rgba(56,189,248,.8); }}
.dbscale .mk {{ position: absolute; top: 0; transform: translateX(-50%); font: 600 .62rem/1 var(--mono); text-align: center; }}
.dbscale .mk i {{ display: block; width: 3px; height: 18px; margin: 3px auto 0; border-radius: 2px; }}
.dbscale .mk.b {{ color: #e2e8f0; }} .dbscale .mk.b i {{ background: #e2e8f0; }}
.dbscale .mk.a {{ color: var(--accent); }} .dbscale .mk.a i {{ background: var(--accent); }}
.dbends {{ display: flex; justify-content: space-between; font: 500 .66rem/1 var(--mono); color: var(--muted); }}
.explain {{ margin-top: .8rem; padding: .7rem .85rem; border-radius: 10px; background: rgba(56,189,248,0.07);
  border: 1px solid rgba(56,189,248,0.22); color: #dbeafe; font-size: .88rem; line-height: 1.45; }}
.facts {{ display: grid; grid-template-columns: auto 1fr; gap: .5rem .9rem; font-size: .86rem; }}
.facts dt {{ color: var(--muted); }}
.facts dd {{ margin: 0; color: #fff; }}
.facts dd small {{ color: var(--muted); }}
.swatch {{ display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: .35rem; border: 1px solid rgba(255,255,255,.35); }}
.muted {{ color: var(--muted); }}
.small {{ font-size: .8rem; }}
.big {{ font: 600 1.35rem/1.15 var(--mono); color: #fff; }}
.headline {{ font-size: 1.3rem; line-height: 1.25; font-weight: 600; color: #fff; }}
.headline .small {{ font-size: .8rem; font-weight: 400; margin-left: .35rem; }}
.legend-row {{ display: flex; flex-wrap: wrap; gap: .4rem 1.1rem; font-size: .8rem; color: var(--muted); margin-top: .6rem; }}
.legend-row i {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: .35rem; border: 1px solid rgba(255,255,255,.4); vertical-align: -1px; }}
.empty-state {{ border: 1px dashed rgba(255,255,255,0.18); border-radius: 14px; padding: 1.2rem 1.3rem; color: var(--muted); }}
.empty-state b {{ color: #fff; }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def md(markup: str) -> None:
    """Render raw HTML. Lines are stripped so Markdown never turns indented HTML into a code block."""
    st.markdown(" ".join(line.strip() for line in markup.splitlines() if line.strip()), unsafe_allow_html=True)


def hero(breach: str, pre: str, post: str) -> None:
    md(f"""
    <div class="hero">
      <div>
        <div class="kicker">UzSpace Challenge 1 · Flood impact analysis</div>
        <h1>Sardoba Dam breach <span class="loc">· Syrdarya, Uzbekistan</span></h1>
        <p>Sentinel-1 radar from before and after the 1 May 2020 breach shows where water newly spread
        across the plain. Compare the two passes, click any place to see the evidence, and find the
        nearest dry, safe place.</p>
      </div>
      <div class="timeline">
        <div class="step"><div class="lbl">Radar before</div><div class="val">{esc(pre)}</div><div class="note">Sentinel-1A</div></div>
        <div class="step breach"><div class="lbl">Dam breach</div><div class="val">{esc(breach)}</div><div class="note">Sardoba reservoir</div></div>
        <div class="step post"><div class="lbl">Radar after</div><div class="val">{esc(post)}</div><div class="note">+4 days after breach</div></div>
      </div>
    </div>
    """)


def kpi_cards(cards: list[dict]) -> None:
    """cards: {label, value (str or None), unit, note, color}."""
    parts = []
    for c in cards:
        pending = c.get("value") is None
        val = "—" if pending else esc(c["value"])
        unit = "" if pending else f"<small>{esc(c.get('unit', ''))}</small>"
        parts.append(
            f'<div class="kpi{" pending" if pending else ""}" style="--c:{c.get("color", ACCENT)}">'
            f'<div class="lbl">{esc(c["label"])}</div><div class="val">{val}{unit}</div>'
            f'<div class="note">{esc(c.get("note", ""))}</div></div>'
        )
    md('<div class="kpis">' + "".join(parts) + "</div>")


def banner(text_html: str) -> None:
    md(f'<div class="banner"><div class="dot"></div><div>{text_html}</div></div>')


def sidebar_title(text: str) -> None:
    st.sidebar.markdown(f'<div class="sb-title">{esc(text)}</div>', unsafe_allow_html=True)
