"""Telegram bot: send a location (or "lat, lon") and get the Sardoba flood status for that point.

Run from the repository root:
    python bot/bot.py          (or: python -m bot.bot)

Needs TELEGRAM_BOT_TOKEN in the environment or in .env at the repo root (.env is git-ignored).
The safety index (flood mask, road graph, safe places) is built once at startup (~3 s).
Long polling, so no public URL or webhook is needed.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import geo_env  # noqa: E402,F401  (must be imported before rasterio/geopandas)

import asyncio  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402

from aiogram import Bot, Dispatcher, F, Router  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.filters import Command, CommandStart  # noqa: E402
from aiogram.types import (  # noqa: E402
    BotCommand,
    BufferedInputFile,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from dotenv import load_dotenv  # noqa: E402

from bot.messages import DEMO_POINTS, HELP_TEXT, format_reply, parse_coords  # noqa: E402

log = logging.getLogger("uzspace.bot")

BTN_LOCATION = "Send my location"
BTN_DEMO_FLOOD = "Demo: point in the flood"
BTN_DEMO_DRY = "Demo: dry point"
CAPTION_LIMIT = 1024  # Telegram photo caption limit

KEYBOARD = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=BTN_LOCATION, request_location=True)],
        [KeyboardButton(text=BTN_DEMO_FLOOD), KeyboardButton(text=BTN_DEMO_DRY)],
    ],
    resize_keyboard=True,
    input_field_placeholder="Send a location or type: 40.58, 68.50",
)

router = Router()
INDEX = None  # SafetyIndex, built once in main()


def _answer_point(lat: float, lon: float) -> tuple[str, bytes | None]:
    """Blocking work (query + map); runs in a worker thread."""
    from bot.render import render_map

    result = INDEX.query(lon, lat)
    text = format_reply(result)
    try:
        png = render_map(INDEX, result)
    except Exception:  # a map failure must not cost the user the text answer
        log.exception("map rendering failed")
        png = None
    return text, png


async def _reply_point(message: Message, lat: float, lon: float, note: str = "") -> None:
    t = time.time()
    text, png = await asyncio.to_thread(_answer_point, lat, lon)
    if note:
        text = f"{note}\n{text}"
    if png and len(text) <= CAPTION_LIMIT:
        await message.answer_photo(BufferedInputFile(png, "sardoba_flood.png"), caption=text,
                                   reply_markup=KEYBOARD)
    else:
        await message.answer(text, reply_markup=KEYBOARD)
        if png:
            await message.answer_photo(BufferedInputFile(png, "sardoba_flood.png"))
    log.info("answered a point in %.2fs", time.time() - t)


@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT, reply_markup=KEYBOARD)


@router.message(Command("demo"))
async def cmd_demo(message: Message) -> None:
    lat, lon = DEMO_POINTS["flood"]
    await _reply_point(message, lat, lon, note="<i>Demo point inside the mapped flood.</i>")


@router.message(F.location)
async def on_location(message: Message) -> None:
    loc = message.location
    await _reply_point(message, loc.latitude, loc.longitude)


@router.message(F.text == BTN_DEMO_FLOOD)
async def on_demo_flood(message: Message) -> None:
    await cmd_demo(message)


@router.message(F.text == BTN_DEMO_DRY)
async def on_demo_dry(message: Message) -> None:
    lat, lon = DEMO_POINTS["dry"]
    await _reply_point(message, lat, lon, note="<i>Demo point outside the main flood.</i>")


@router.message(F.text)
async def on_text(message: Message) -> None:
    parsed = parse_coords(message.text)
    if parsed is None:
        await message.answer(
            "Send your location with the button below, or type coordinates as "
            "<code>lat, lon</code>, for example <code>40.58, 68.50</code>. /help explains more.",
            reply_markup=KEYBOARD,
        )
        return
    lat, lon, swapped = parsed
    note = "<i>Read as latitude, longitude (you typed longitude first).</i>" if swapped else ""
    await _reply_point(message, lat, lon, note=note)


@router.message()
async def on_other(message: Message) -> None:
    await message.answer("Please send a location or coordinates as <code>lat, lon</code>.",
                         reply_markup=KEYBOARD)


def _get_token() -> str:
    load_dotenv(ROOT / ".env")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        sys.exit(
            "TELEGRAM_BOT_TOKEN is not set. Put TELEGRAM_BOT_TOKEN=<token from @BotFather> into "
            f"{ROOT / '.env'} (git-ignored) or export it, then run python bot/bot.py again."
        )
    return token


async def _run(token: str) -> None:
    bot = Bot(token=token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="What this bot does"),
            BotCommand(command="help", description="How to use it and its limits"),
            BotCommand(command="demo", description="Sample point inside the flood"),
        ])
    except Exception:  # not fatal, e.g. network hiccup at startup
        log.warning("could not set the command menu")
    await bot.delete_webhook(drop_pending_updates=True)
    log.info("polling Telegram")
    await dp.start_polling(bot)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    token = _get_token()  # fail fast, before the slow index build; never logged

    global INDEX
    from src.safety.safety import build_index

    t = time.time()
    INDEX = build_index()
    log.info("safety index ready in %.1fs (provisional mask: %s)", time.time() - t, INDEX.mask.provisional)
    asyncio.run(_run(token))


if __name__ == "__main__":
    main()
