"""Telegram bot: check a point against the Sardoba flood map, driven by inline buttons.

Run from the repository root:
    python bot/bot.py          (or: python -m bot.bot)

Needs TELEGRAM_BOT_TOKEN in the environment or in .env at the repo root (.env is git-ignored).
The safety index (flood mask, road graph, safe places) is built once at startup (~3 s).
Long polling, so no public URL or webhook is needed.

Flow: /start (sent by Telegram when a user opens the bot) or any unexpected message shows the
main menu. Everything else is inline buttons; a location or typed "lat, lon" also works.
A point result (map + caption) carries buttons for the before/after radar image, all data for
the point and the web map. Callback data: "demo:flood", "menu:about", "ba:<lat>:<lon>", ...
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import geo_env  # noqa: E402,F401  (must be imported before rasterio/geopandas)

import asyncio  # noqa: E402
import csv  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402
from collections import OrderedDict  # noqa: E402

from aiogram import Bot, Dispatcher, F, Router  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.enums import ChatAction, ParseMode  # noqa: E402
from aiogram.exceptions import TelegramBadRequest  # noqa: E402
from aiogram.filters import CommandStart  # noqa: E402
from aiogram.types import (  # noqa: E402
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from dotenv import load_dotenv  # noqa: E402

from bot.messages import (  # noqa: E402
    BEFORE_AFTER_CAPTION,
    DEMO_POINTS,
    LOCATION_HELP_TEXT,
    UNKNOWN_TEXT,
    WELCOME_TEXT,
    format_about,
    format_impact,
    format_point_info,
    format_reply,
    make_cb,
    parse_cb,
    parse_coords,
    web_map_url,
)
from src.common import paths  # noqa: E402

log = logging.getLogger("uzspace.bot")

CAPTION_LIMIT = 1024  # Telegram photo caption limit
# Texts of the old reply keyboard: users who opened the bot before the inline menu still have it.
LEGACY_DEMO_TEXTS = {"Demo: point in the flood": "flood", "Demo: dry point": "dry"}
BTN_SEND_LOCATION = "Send my location"

router = Router()
INDEX = None  # SafetyIndex, built once in main()

# (chat_id, message_id, action) of result buttons already answered, so a double tap does not
# send the same image twice. Bounded, oldest entries dropped.
_SENT: "OrderedDict[tuple, None]" = OrderedDict()
_SENT_MAX = 2000


# ---------- keyboards ----------

def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Check a point in the flood (demo)", callback_data="demo:flood")],
        [InlineKeyboardButton(text="Check a dry point (demo)", callback_data="demo:dry")],
        [InlineKeyboardButton(text="Check my location", callback_data="menu:loc")],
        [InlineKeyboardButton(text="Overall impact", callback_data="menu:impact"),
         InlineKeyboardButton(text="About the data", callback_data="menu:about")],
        [InlineKeyboardButton(text="Open the web map", url=web_map_url())],
    ])


def back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Main menu", callback_data="menu:main")],
    ])


def result_kb(lat: float, lon: float, in_area: bool = True, skip: str = "") -> InlineKeyboardMarkup:
    """Buttons under a point result. skip: the action this message already shows."""
    rows = []
    if in_area:
        first = []
        if skip != "ba":
            first.append(InlineKeyboardButton(text="Before / after radar", callback_data=make_cb("ba", lat, lon)))
        if skip != "info":
            first.append(InlineKeyboardButton(text="All data for this point",
                                              callback_data=make_cb("info", lat, lon)))
        if first:
            rows.append(first)
    rows.append([InlineKeyboardButton(text="Open on the web map", url=web_map_url(lat, lon))])
    rows.append([InlineKeyboardButton(text="Main menu", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


LOCATION_KB = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text=BTN_SEND_LOCATION, request_location=True)]],
    resize_keyboard=True,
    one_time_keyboard=True,
    input_field_placeholder="Send a location or type: 40.58, 68.50",
)


# ---------- blocking work (runs in worker threads) ----------

def _answer_point(lat: float, lon: float) -> tuple[str, bytes | None, bool]:
    """Query + map for one point."""
    from bot.render import render_map

    result = INDEX.query(lon, lat)
    text = format_reply(result)
    try:
        png = render_map(INDEX, result)
    except Exception:  # a map failure must not cost the user the text answer
        log.exception("map rendering failed")
        png = None
    return text, png, bool(result.get("in_area"))


def _before_after_png(lat: float, lon: float) -> bytes | None:
    from bot.render import render_before_after

    return render_before_after(lon, lat, paths.PRE_VV, paths.POST_VV, paths.CRS)


def _point_info_text(lat: float, lon: float) -> str:
    from src.safety.point_info import point_info

    return format_point_info(point_info(lon, lat))


def _read_csv(path) -> list[dict] | None:
    if not path.exists():
        return None
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    except Exception:
        log.exception("could not read %s", path)
        return None


def _impact_text() -> str:
    return format_impact(_read_csv(paths.OUT_SUMMARY), _read_csv(paths.OUT_ROADS_BY_CLASS))


def _about_text() -> str:
    params = None
    provisional = bool(INDEX is not None and INDEX.mask.provisional)
    if provisional:
        try:
            import yaml

            params = yaml.safe_load(paths.CONFIG_PATH.read_text(encoding="utf-8"))["change_detection"]
        except Exception:
            params = None
    return format_about(params, provisional)


# ---------- sending helpers ----------

async def send_menu(bot: Bot, chat_id: int, text: str = WELCOME_TEXT) -> None:
    await bot.send_message(chat_id, text, reply_markup=main_menu_kb())


async def send_point(bot: Bot, chat_id: int, lat: float, lon: float, note: str = "") -> None:
    t = time.time()
    await bot.send_chat_action(chat_id, ChatAction.UPLOAD_PHOTO)
    text, png, in_area = await asyncio.to_thread(_answer_point, lat, lon)
    if note:
        text = f"{note}\n{text}"
    kb = result_kb(lat, lon, in_area)
    if png and len(text) <= CAPTION_LIMIT:
        await bot.send_photo(chat_id, BufferedInputFile(png, "sardoba_flood.png"), caption=text, reply_markup=kb)
    elif png:
        await bot.send_message(chat_id, text)
        await bot.send_photo(chat_id, BufferedInputFile(png, "sardoba_flood.png"), reply_markup=kb)
    else:
        await bot.send_message(chat_id, text, reply_markup=kb)
    log.info("answered a point in %.2fs", time.time() - t)


async def _show_text(callback: CallbackQuery, text: str, kb: InlineKeyboardMarkup) -> None:
    """Edit the tapped text message in place (keeps the chat short); send a new one otherwise."""
    msg = callback.message
    if isinstance(msg, Message) and msg.text is not None:
        try:
            await msg.edit_text(text, reply_markup=kb)
            return
        except TelegramBadRequest as e:
            if "not modified" in str(e).lower():
                return
            log.warning("edit failed, sending a new message: %s", e)
    await callback.bot.send_message(_chat_id(callback), text, reply_markup=kb)


def _chat_id(callback: CallbackQuery) -> int:
    msg = callback.message
    return msg.chat.id if msg is not None else callback.from_user.id


def _first_time(callback: CallbackQuery, action: str) -> bool:
    msg = callback.message
    if msg is None:
        return True
    key = (msg.chat.id, msg.message_id, action)
    if key in _SENT:
        return False
    _SENT[key] = None
    while len(_SENT) > _SENT_MAX:
        _SENT.popitem(last=False)
    return True


# ---------- message handlers ----------

@router.message(CommandStart())
async def on_start(message: Message) -> None:
    await send_menu(message.bot, message.chat.id)


@router.message(F.location)
async def on_location(message: Message) -> None:
    loc = message.location
    await send_point(message.bot, message.chat.id, loc.latitude, loc.longitude)


@router.message(F.text.in_(LEGACY_DEMO_TEXTS))
async def on_legacy_demo(message: Message) -> None:
    await _send_demo(message.bot, message.chat.id, LEGACY_DEMO_TEXTS[message.text])


@router.message(F.text)
async def on_text(message: Message) -> None:
    parsed = parse_coords(message.text)
    if parsed is None:
        await send_menu(message.bot, message.chat.id, UNKNOWN_TEXT)
        return
    lat, lon, swapped = parsed
    note = "<i>Read as latitude, longitude (you typed longitude first).</i>" if swapped else ""
    await send_point(message.bot, message.chat.id, lat, lon, note=note)


@router.message()
async def on_other(message: Message) -> None:
    await send_menu(message.bot, message.chat.id, UNKNOWN_TEXT)


# ---------- callback handlers ----------

async def _send_demo(bot: Bot, chat_id: int, which: str) -> None:
    lat, lon = DEMO_POINTS[which]
    note = ("<i>Demo point inside the mapped flood.</i>" if which == "flood"
            else "<i>Demo point outside the main flood.</i>")
    await send_point(bot, chat_id, lat, lon, note=note)


@router.callback_query(F.data.in_({"demo:flood", "demo:dry"}))
async def cb_demo(callback: CallbackQuery) -> None:
    await callback.answer("Checking the demo point...")
    await _send_demo(callback.bot, _chat_id(callback), callback.data.split(":")[1])


@router.callback_query(F.data == "menu:main")
async def cb_main(callback: CallbackQuery) -> None:
    await callback.answer()
    await _show_text(callback, WELCOME_TEXT, main_menu_kb())


@router.callback_query(F.data == "menu:about")
async def cb_about(callback: CallbackQuery) -> None:
    await callback.answer()
    await _show_text(callback, _about_text(), back_kb())


@router.callback_query(F.data == "menu:impact")
async def cb_impact(callback: CallbackQuery) -> None:
    await callback.answer()
    text = await asyncio.to_thread(_impact_text)
    await _show_text(callback, text, back_kb())


@router.callback_query(F.data == "menu:loc")
async def cb_location_help(callback: CallbackQuery) -> None:
    await callback.answer()
    # a reply keyboard cannot sit on an inline-keyboard message, so this is a new message
    await callback.bot.send_message(_chat_id(callback), LOCATION_HELP_TEXT, reply_markup=LOCATION_KB)


@router.callback_query(F.data.startswith("ba:"))
async def cb_before_after(callback: CallbackQuery) -> None:
    parsed = parse_cb(callback.data)
    if parsed is None:
        await callback.answer("This button has expired.")
        return
    _, lat, lon = parsed
    if not _first_time(callback, "ba"):
        await callback.answer("Already sent below.")
        return
    await callback.answer("Preparing the radar images...")
    chat_id = _chat_id(callback)
    await callback.bot.send_chat_action(chat_id, ChatAction.UPLOAD_PHOTO)
    try:
        png = await asyncio.to_thread(_before_after_png, lat, lon)
    except Exception:
        log.exception("before/after rendering failed")
        png = None
    kb = result_kb(lat, lon, in_area=True, skip="ba")
    if png is None:
        await callback.bot.send_message(chat_id, "No radar images are available around this point "
                                                 "(it is outside the analysed area).", reply_markup=kb)
        return
    await callback.bot.send_photo(chat_id, BufferedInputFile(png, "sardoba_radar_before_after.png"),
                                  caption=BEFORE_AFTER_CAPTION, reply_markup=kb)


@router.callback_query(F.data.startswith("info:"))
async def cb_point_info(callback: CallbackQuery) -> None:
    parsed = parse_cb(callback.data)
    if parsed is None:
        await callback.answer("This button has expired.")
        return
    _, lat, lon = parsed
    if not _first_time(callback, "info"):
        await callback.answer("Already sent below.")
        return
    await callback.answer()
    chat_id = _chat_id(callback)
    try:
        text = await asyncio.to_thread(_point_info_text, lat, lon)
    except Exception:
        log.exception("point_info failed")
        text = "Sorry, the data for this point could not be read right now."
    await callback.bot.send_message(chat_id, text, reply_markup=result_kb(lat, lon, True, skip="info"))


@router.callback_query()
async def cb_unknown(callback: CallbackQuery) -> None:
    """Buttons from an older version of the bot, or anything unexpected: stop the spinner, show the menu."""
    await callback.answer()
    await callback.bot.send_message(_chat_id(callback), WELCOME_TEXT, reply_markup=main_menu_kb())


# ---------- startup ----------

def _get_token() -> str:
    load_dotenv(ROOT / ".env")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        sys.exit(
            "TELEGRAM_BOT_TOKEN is not set. Put TELEGRAM_BOT_TOKEN=<token from @BotFather> into "
            f"{ROOT / '.env'} (git-ignored) or export it, then run python bot/bot.py again."
        )
    return token


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher()
    dp.include_router(router)
    return dp


def warm_up() -> None:
    """Build the safety index and load the road layer used by point_info, once."""
    global INDEX
    from src.safety.point_info import point_info
    from src.safety.safety import build_index

    t = time.time()
    INDEX = build_index()
    lat, lon = DEMO_POINTS["flood"]
    point_info(lon, lat)  # caches the OSM roads, so the first "All data" tap is fast
    log.info("safety index ready in %.1fs (provisional mask: %s)", time.time() - t, INDEX.mask.provisional)


async def _run(token: str) -> None:
    bot = Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher()
    try:  # no command menu: everything is inline buttons (/start still works)
        await bot.delete_my_commands()
    except Exception:  # not fatal, e.g. network hiccup at startup
        log.warning("could not clear the command menu")
    await bot.delete_webhook(drop_pending_updates=True)
    log.info("polling Telegram")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    token = _get_token()  # fail fast, before the slow index build; never logged
    warm_up()
    asyncio.run(_run(token))


if __name__ == "__main__":
    main()
