"""Flood alerts: subscribers, role-specific alert texts, broadcast and the new-mask trigger.

How it works
- People subscribe in the bot (main menu -> "Alerts") as a resident, an emergency service or
  safe-place staff (school / clinic). Subscribers live in bot/data/subscribers.json (git-ignored).
- build_alert(role) writes the alert from the current outputs/: summary_metrics.csv,
  priority_locations.csv, people_buildings_exposure.csv and the safe-place status from the
  safety index (src/safety/safety.py).
- Trigger: the running bot checks outputs/flood_mask.tif every 10 minutes. When its mtime differs
  from the value stored in bot/data/last_alert.json (and its content really changed), the bot
  broadcasts once. In production, every new Sentinel-1 pass processed by the pipeline writes a new
  flood mask, and that triggers the alert. Sentinel-1 revisits this area every 12 days, so alerts
  follow the latest radar pass after an event: they are not real-time and do not predict floods.
  The first check after a fresh install only records the current mask (no alert).
- This prototype sends only to subscribers of this bot.

CLI, from the repository root:
    python -m bot.alerts --preview            print the three role texts
    python -m bot.alerts --send --dry-run     print what would be sent to each subscriber
    python -m bot.alerts --send               send to all subscribers (token from .env)
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import geo_env  # noqa: E402,F401  (must be imported before rasterio/geopandas)

import argparse  # noqa: E402
import asyncio  # noqa: E402
import csv  # noqa: E402
import hashlib  # noqa: E402
import html  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
from datetime import date, datetime, timezone  # noqa: E402

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions  # noqa: E402

from bot.messages import WEB_MAP_URL  # noqa: E402
from src.common import paths  # noqa: E402

log = logging.getLogger("uzspace.alerts")

# Where subscribers and the trigger state live. BOT_DATA_DIR overrides it (tests use a temp dir).
DATA_DIR = Path(os.environ.get("BOT_DATA_DIR", ROOT / "bot" / "data"))
CHECK_INTERVAL_S = 600  # the running bot looks at the flood mask every 10 minutes
SEND_PAUSE_S = 0.05  # about 20 messages a second, under Telegram's broadcast limit
MIN_FLOOD_PX = 100  # a new mask with less flooding than this (1 ha) does not raise an alert
PEOPLE_CSV = paths.OUTPUT_DIR / "people_buildings_exposure.csv"

ROLES = {  # key (used in callback data and the JSON file) -> label
    "resident": "Resident",
    "emergency": "Emergency service",
    "safe_place": "Safe place (school/clinic staff)",
}
ROLE_ICONS = {"resident": "🏠", "emergency": "🚑", "safe_place": "🏫"}

ALERT_FOOTER = (
    "<i>From the latest Sentinel-1 radar pass after the event (every 12 days here), so not "
    "real-time. Areas in the flood are potentially exposed, not confirmed damaged. Prototype: "
    "sent only to subscribers of this bot.</i>"
)
DEMO_HEAD = "<b>DEMO</b>: replay of the 2020 Sardoba event, not a real alert.\n\n"

NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def _esc(value) -> str:
    return html.escape(str(value), quote=False)


# ---------- subscribers (bot/data/subscribers.json) ----------

def subscribers_path() -> Path:
    return DATA_DIR / "subscribers.json"


def last_alert_path() -> Path:
    return DATA_DIR / "last_alert.json"


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        log.exception("could not read %s, starting empty", path)
        return default


def _write_json(path: Path, data) -> None:
    """Write via a temp file + rename, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def load_subscribers() -> dict[str, dict]:
    """{chat_id as str: {"chat_id", "role", "since"}}"""
    data = _read_json(subscribers_path(), {})
    return {k: v for k, v in data.items() if isinstance(v, dict) and v.get("role") in ROLES}


def get_role(chat_id: int) -> str | None:
    sub = load_subscribers().get(str(chat_id))
    return sub["role"] if sub else None


def subscribe(chat_id: int, role: str) -> None:
    """One role per chat; choosing another role replaces the old one."""
    if role not in ROLES:
        raise ValueError(role)
    subs = load_subscribers()
    subs[str(chat_id)] = {"chat_id": int(chat_id), "role": role,
                          "since": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _write_json(subscribers_path(), subs)


def unsubscribe(chat_id: int) -> bool:
    subs = load_subscribers()
    if subs.pop(str(chat_id), None) is None:
        return False
    _write_json(subscribers_path(), subs)
    return True


# ---------- reading the outputs ----------

def _read_csv(path: Path) -> list[dict]:
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []
    except Exception:
        log.exception("could not read %s", path)
        return []


def _metrics(path: Path) -> dict[str, float]:
    out = {}
    for r in _read_csv(path):
        try:
            out[(r.get("metric") or "").strip()] = float(r.get("value"))
        except (TypeError, ValueError):
            continue
    return out


def _n(v: float) -> str:
    return f"{v:,.0f}"


def _round_people(v: float) -> str:
    step = 10 if v < 1000 else 100
    return f"{round(v / step) * step:,.0f}"


def _maps_link(lat: float, lon: float, text: str = "map") -> str:
    return f'<a href="https://maps.google.com/?q={lat:.5f},{lon:.5f}">{text}</a>'


_NOISE = re.compile(r"\s*\((?:OSM way \d+|WorldCover[^)]*|drivable)\)")


def _short(text: str, limit: int = 95) -> str:
    """First clause of a priority reason, without OSM ids and class codes, at most ~limit chars."""
    text = _NOISE.sub("", str(text)).split(";")[0]
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "..."


def _date_words(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b %Y')}"


def priority_rows(n: int = 5) -> list[dict]:
    rows = []
    for r in _read_csv(paths.OUT_PRIORITY):
        try:
            rows.append({**r, "lat": float(r["lat"]), "lon": float(r["lon"]),
                         "rank": int(float(r.get("priority_rank") or 9999))})
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(rows, key=lambda r: r["rank"])[:n]


def place_counts(index) -> dict[str, int]:
    """Safe places by status: open (outside the flood), near (< 500 m), inside, not assessed."""
    if index is None:
        return {}
    vc = index.places["status"].value_counts().to_dict()
    return {"open": int(vc.get("safe", 0)), "near": int(vc.get("near_flood", 0)),
            "inside": int(vc.get("flooded", 0)), "not_assessed": int(vc.get("outside_area", 0))}


def open_places(index, n: int = 6) -> list[dict]:
    """Open safe places closest to the flood first: they are the likeliest to receive people."""
    if index is None:
        return []
    places = index.places_latlon()
    safe = places[places["status"] == "safe"].sort_values("dist_to_flood_m")
    out = []
    for _, p in safe.head(n).iterrows():
        kind = str(p["kind"] or "place").replace("_", " ")
        name = (p["name"] or "").strip()
        out.append({"name": name or kind.title(), "kind": kind if name else "",
                    "lat": p.geometry.y, "lon": p.geometry.x,
                    "dist_m": float(p["dist_to_flood_m"])})
    return out


def has_flooding(index) -> bool:
    return index is not None and int((index.mask.data == 1).sum()) >= MIN_FLOOD_PX


_INDEX = None


def _default_index():
    """The safety index for the CLI (the bot passes its own). Built once, about 3 s."""
    global _INDEX
    if _INDEX is None:
        from src.safety.safety import build_index

        _INDEX = build_index()
    return _INDEX


# ---------- alert texts ----------

def _places_line(c: dict) -> str:
    if not c:
        return ""
    return (f"<b>Safe places:</b> {c['open']} open (outside the flood), {c['near']} near the flood "
            f"(under 500 m), {c['inside']} inside the flood.")


def build_alert(role: str, index=None, demo: bool = False) -> str:
    """HTML alert for one role from the current outputs. index: SafetyIndex (built if None)."""
    if role not in ROLES:
        raise ValueError(role)
    if index is None:
        index = _default_index()
    m = _metrics(paths.OUT_SUMMARY)
    people = _metrics(PEOPLE_CSV)
    counts = place_counts(index)
    breach, post = _date_words(paths.BREACH_DATE), _date_words(paths.POST_DATE)
    area = m.get("likely_newly_flooded_area")
    area_txt = f"about <b>{_n(area)} ha</b>" if area is not None else "an area"

    lines = []
    if role == "resident":
        lines += [
            "⚠️ <b>Flood alert: Sardoba dam area</b>",
            "",
            f"Satellite radar shows likely new flooding near you (Syrdarya region, after the "
            f"Sardoba dam breach on {breach}).",
            "",
            "Send your location: I will tell you whether you are in the flooded area and show a "
            "route to the nearest safe place.",
            "Keep away from flood water and follow the instructions of emergency services.",
        ]
    elif role == "safe_place":
        lines += [
            "🏫 <b>Flood alert for safe places: Sardoba dam breach</b>",
            "",
            f"<b>Your area may receive evacuees.</b> The Sentinel-1 radar pass of {post} shows "
            f"{area_txt} of likely new flooding after the breach on {breach}.",
        ]
        if counts:
            lines += ["", _places_line(counts)]
        op = open_places(index)
        if op:
            lines += ["", "<b>Open safe places closest to the flood</b> (likely to receive people first):"]
            for p in op:
                kind = f" ({_esc(p['kind'])})" if p["kind"] else ""
                lines.append(f"- {_esc(p['name'])}{kind}, {p['dist_m'] / 1000:.1f} km from flood water, "
                             f"{_maps_link(p['lat'], p['lon'])}")
    else:  # emergency
        lines += [
            "🚨 <b>Flood alert: Sardoba dam breach</b>",
            "",
            f"<b>Event:</b> dam breach, {breach}, Syrdarya region.",
            f"<b>Satellite pass:</b> Sentinel-1, {post} (4 days after the breach).",
        ]
        if area is not None:
            lines.append(f"<b>Likely newly flooded:</b> {_n(area)} ha")
        if m.get("potentially_exposed_cropland") is not None:
            lines.append(f"<b>Cropland potentially exposed:</b> {_n(m['potentially_exposed_cropland'])} ha")
        roads = [(m.get("potentially_exposed_drivable_roads"), "drivable"),
                 (m.get("potentially_exposed_all_roads"), "all classes")]
        roads = [f"{v:,.0f} km {lbl}" for v, lbl in roads if v is not None]
        if roads:
            lines.append(f"<b>Roads potentially exposed</b> (indicative): {', '.join(roads)}")
        lo, hi = (people.get("population_exposed_headline_ghsl"),
                  people.get("population_exposed_headline_worldpop"))
        vals = sorted(v for v in (lo, hi) if v is not None)
        if vals:
            rng = (_round_people(vals[0]) if len(vals) == 1 or _round_people(vals[0]) == _round_people(vals[-1])
                   else f"{_round_people(vals[0])}-{_round_people(vals[-1])}")
            lines.append(f"<b>People living inside the flood</b> (modelled, indicative): about {rng}")
        if counts:
            lines.append(_places_line(counts))
        pri = priority_rows(5)
        if pri:
            lines += ["", "<b>Priority locations</b>"]
            lines += [f"{p['rank']}. {_esc(_short(p.get('priority_reason') or p.get('asset_type') or ''))} "
                      f"{_maps_link(p['lat'], p['lon'])}" for p in pri]
    lines += ["", ALERT_FOOTER]
    text = "\n".join(lines)
    return DEMO_HEAD + text if demo else text


def alert_kb(role: str) -> InlineKeyboardMarkup:
    """Buttons under every alert. Residents get the location button first and labelled for them."""
    loc_text = "📍 Send my location" if role == "resident" else "Check my location"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=loc_text, callback_data="menu:loc")],
        [InlineKeyboardButton(text="Open the web map", url=WEB_MAP_URL)],
        # menu:new sends the menu as a new message, so the alert is not overwritten
        [InlineKeyboardButton(text="Main menu", callback_data="menu:new")],
    ])


# ---------- broadcast ----------

async def send_alert(bot, chat_id: int, role: str, index=None, demo: bool = False) -> None:
    await bot.send_message(chat_id, build_alert(role, index, demo=demo), reply_markup=alert_kb(role),
                           link_preview_options=NO_PREVIEW)


async def broadcast(bot=None, index=None, dry_run: bool = False, out=print) -> dict:
    """Send each subscriber the alert for their role. dry_run: print instead (bot may be None).

    Chats that blocked the bot are unsubscribed. Returns counts.
    """
    from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

    if index is None:
        index = _default_index()
    subs = load_subscribers()
    texts = {role: build_alert(role, index) for role in ROLES}
    stats = {"subscribers": len(subs), "sent": 0, "failed": 0, "removed": 0, "dry_run": dry_run}
    if dry_run:
        out(f"[dry run] would send to {len(subs)} subscriber(s)")
        for sub in subs.values():
            out(f"--- to chat {sub['chat_id']} ({ROLES[sub['role']]}) ---")
            out(texts[sub["role"]])
            out(f"buttons: {[b.text for row in alert_kb(sub['role']).inline_keyboard for b in row]}")
        return stats
    for sub in subs.values():
        chat_id, role = sub["chat_id"], sub["role"]
        for attempt in (1, 2):
            try:
                await bot.send_message(chat_id, texts[role], reply_markup=alert_kb(role),
                                       link_preview_options=NO_PREVIEW)
                stats["sent"] += 1
                break
            except TelegramRetryAfter as e:
                if attempt == 2:
                    stats["failed"] += 1
                    break
                await asyncio.sleep(e.retry_after)
            except TelegramForbiddenError:  # the user blocked the bot
                unsubscribe(chat_id)
                stats["removed"] += 1
                break
            except Exception:
                log.exception("alert to chat %s failed", chat_id)
                stats["failed"] += 1
                break
        await asyncio.sleep(SEND_PAUSE_S)
    log.info("alert broadcast: %s", stats)
    return stats


# ---------- trigger: a new flood mask ----------

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def mask_changed(mask_path: Path | None = None) -> bool:
    """True once per new flood mask; records the new mask so it never fires twice for it.

    No stored state yet (fresh install): store the current mask as the baseline, no alert.
    mtime changed but identical bytes (file copied or touched): update the mtime, no alert.
    """
    mask_path = Path(mask_path or paths.OUT_FLOOD_MASK)
    if not mask_path.exists():
        return False
    mtime = mask_path.stat().st_mtime
    state = _read_json(last_alert_path(), None)
    if isinstance(state, dict) and state.get("mask_mtime") == mtime:
        return False
    digest = _sha256(mask_path)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    new_state = {"mask": str(mask_path), "mask_mtime": mtime, "mask_sha256": digest, "checked_at": now}
    if not isinstance(state, dict):
        _write_json(last_alert_path(), {**new_state, "alerted_at": None, "note": "baseline, no alert"})
        return False
    if state.get("mask_sha256") == digest:
        _write_json(last_alert_path(), {**state, **new_state})
        return False
    # recorded before sending, so a crash during the broadcast never sends the same alert twice
    _write_json(last_alert_path(), {**new_state, "alerted_at": now})
    return True


# ---------- CLI ----------

def _get_token() -> str:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        sys.exit(f"TELEGRAM_BOT_TOKEN is not set (put it into {ROOT / '.env'}).")
    return token


async def _send_real() -> dict:
    from aiogram import Bot
    from aiogram.client.default import DefaultBotProperties
    from aiogram.enums import ParseMode

    bot = Bot(token=_get_token(), default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        return await broadcast(bot)
    finally:
        await bot.session.close()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Sardoba flood alerts for bot subscribers.")
    ap.add_argument("--send", action="store_true", help="send the alert to all subscribers")
    ap.add_argument("--dry-run", action="store_true", help="with --send: print instead of sending")
    ap.add_argument("--preview", action="store_true", help="print the alert text for each role")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.preview:
        for role, label in ROLES.items():
            print(f"===== {label} =====\n{build_alert(role)}\n")
    if args.send:
        stats = asyncio.run(broadcast(dry_run=True) if args.dry_run else _send_real())
        print(stats)
    if not (args.preview or args.send):
        ap.print_help()


if __name__ == "__main__":
    main()
