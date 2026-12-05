"""Offline check of the bot, no Telegram needed (never talks to the Telegram API).

Run from the repository root:
    python bot/test_offline.py [output_dir]

1. Pure functions: coordinate parser, callback data, impact text.
2. Builds the safety index once, answers sample points: prints the reply and "all data" texts,
   writes the map and before/after radar PNGs to output_dir (default: bot/_test_output).
3. Feeds fake Telegram updates through the real dispatcher with a fake session that records
   every API call instead of sending it: /start, every menu button, location, typed
   coordinates, junk, and every result button. Checks that each callback is answered,
   callback data fits 64 bytes and every text is valid Telegram HTML.
"""
import asyncio
import sys
import time
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import geo_env  # noqa: E402,F401  (must be imported before rasterio/geopandas)

from aiogram import Bot  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage, SendPhoto  # noqa: E402
from aiogram.types import (  # noqa: E402
    CallbackQuery,
    Chat,
    InlineKeyboardMarkup,
    Location,
    Message,
    MessageEntity,
    PhotoSize,
    Update,
    User,
)

from bot import bot as botmod  # noqa: E402
from bot.messages import (  # noqa: E402
    DEMO_POINTS,
    format_impact,
    format_point_info,
    format_reply,
    make_cb,
    parse_cb,
    parse_coords,
)
from bot.render import render_before_after, render_map  # noqa: E402
from src.common import paths  # noqa: E402
from src.safety.point_info import point_info  # noqa: E402

SAMPLES = [  # (name, lon, lat)
    ("in_flood", DEMO_POINTS["flood"][1], DEMO_POINTS["flood"][0]),
    ("flood_edge", 68.50, 40.58),
    ("dry", 68.30, 40.45),
    ("outside", 68.10, 40.30),
]


# ---------- 1. pure functions ----------

def check_parser() -> None:
    cases = {
        "40.58, 68.50": (40.58, 68.50, False),
        "40.58 68.50": (40.58, 68.50, False),
        "40,58; 68,50": (40.58, 68.50, False),
        "68.50, 40.58": (40.58, 68.50, True),
        "hello": None,
        "100, 200": None,
    }
    for text, expected in cases.items():
        got = parse_coords(text)
        assert got == expected, f"parse_coords({text!r}) = {got}, expected {expected}"
    print("parse_coords: ok")


def check_callback_data() -> None:
    for action in ("ba", "info"):
        for lat, lon in ((40.563, 68.4913), (-89.99999, -179.99999)):
            data = make_cb(action, lat, lon)
            assert len(data.encode()) <= 64, data
            a, la, lo = parse_cb(data)
            assert a == action and abs(la - lat) < 1e-5 and abs(lo - lon) < 1e-5, data
    for bad in (None, "", "ba", "ba:x:y", "ba:1:2:3", "ba:95:10"):
        assert parse_cb(bad) is None, bad
    print("callback data: ok")


def check_impact() -> None:
    pending = format_impact(None)
    assert "pending" in pending
    rows = [
        {"metric": "likely_newly_flooded_area", "value": "12345.6", "unit": "ha"},
        {"metric": "potentially_exposed_cropland", "value": "8000", "unit": "ha"},
        {"metric": "potentially_exposed_drivable_roads", "value": "52.31", "unit": "km"},
        {"metric": "potentially_exposed_all_roads", "value": "140.2", "unit": "km"},
        {"metric": "diag_correctly_detected_flooding", "value": "10", "unit": "count"},
        {"metric": "diag_uncertain_cases", "value": "8", "unit": "count"},
    ]
    roads = [{"highway": "track", "is_drivable": "False", "exposed_km": "60.5"},
             {"highway": "residential", "is_drivable": "True", "exposed_km": "20.1"}]
    text = format_impact(rows, roads)
    assert "12,346" in text and "52.3" in text and "indicative" in text, text
    assert_html(text)
    assert_html(pending)
    print("impact text: ok\n")
    print(text, "\n")


# ---------- Telegram HTML check ----------

_ALLOWED_TAGS = {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "code", "pre", "a",
                 "tg-spoiler", "span", "blockquote"}


class _TagChecker(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []

    def handle_starttag(self, tag, attrs):
        assert tag in _ALLOWED_TAGS, f"tag <{tag}> is not allowed in Telegram HTML"
        self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack and self.stack[-1] == tag, f"unbalanced </{tag}>, open: {self.stack}"
        self.stack.pop()


def assert_html(text: str) -> None:
    p = _TagChecker()
    p.feed(text)
    p.close()
    assert not p.stack, f"unclosed tags {p.stack} in:\n{text}"
    # a bare '<' or '&' that is not an entity would also break Telegram's parser
    stripped = text
    for tag in _ALLOWED_TAGS:
        stripped = stripped.replace(f"<{tag}>", "").replace(f"</{tag}>", "")
    assert "<" not in stripped and ">" not in stripped, f"unescaped angle bracket in:\n{text}"


# ---------- 2. sample points ----------

def check_points(index, out_dir: Path) -> None:
    for name, lon, lat in SAMPLES:
        t = time.time()
        result = index.query(lon, lat)
        t_query = time.time() - t
        t = time.time()
        png = render_map(index, result)
        t_render = time.time() - t
        (out_dir / f"{name}.png").write_bytes(png)
        t = time.time()
        ba = render_before_after(lon, lat, paths.PRE_VV, paths.POST_VV, paths.CRS)
        t_ba = time.time() - t
        if ba:
            (out_dir / f"{name}_before_after.png").write_bytes(ba)
        assert (ba is None) == (not result["in_area"]), f"{name}: before/after vs in_area mismatch"
        t = time.time()
        info_text = format_point_info(point_info(lon, lat))
        t_info = time.time() - t
        reply = format_reply(result)
        assert_html(reply)
        assert_html(info_text)
        assert len(reply) <= 1024, f"{name}: caption too long ({len(reply)})"
        print(f"=== {name} ({lat}, {lon}): query {t_query:.2f}s, map {t_render:.2f}s, "
              f"before/after {t_ba:.2f}s, all data {t_info:.2f}s -> {out_dir}")
        print(reply)
        print("--- all data ---")
        print(info_text)
        print()


# ---------- 3. dispatcher with a fake session ----------

class FakeSession(BaseSession):
    """Records API calls instead of sending them; returns plausible results."""

    def __init__(self):
        super().__init__()
        self.calls = []
        self._next_id = 1000

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, (SendMessage, SendPhoto)):
            self._next_id += 1
            kw = dict(message_id=self._next_id, date=datetime.now(),
                      chat=Chat(id=method.chat_id, type="private"))
            if isinstance(method, SendPhoto):
                kw.update(photo=[PhotoSize(file_id="f", file_unique_id="u", width=640, height=725)],
                          caption=method.caption)
            else:
                kw.update(text=method.text)
            return Message(**kw)
        return True  # answerCallbackQuery, sendChatAction, editMessageText

    async def close(self):
        pass

    async def stream_content(self, url, headers=None, timeout=30, chunk_size=65536, raise_for_status=True):
        raise NotImplementedError
        yield b""  # pragma: no cover


CHAT = Chat(id=42, type="private")
USER = User(id=42, is_bot=False, first_name="Tester")
_uid = [0]


def _next():
    _uid[0] += 1
    return _uid[0]


def msg_update(**kw) -> Update:
    m = Message(message_id=_next(), date=datetime.now(), chat=CHAT, from_user=USER, **kw)
    return Update(update_id=_next(), message=m)


def cb_update(data: str, on_photo: bool = False) -> Update:
    if on_photo:
        src = Message(message_id=_next(), date=datetime.now(), chat=CHAT, caption="result",
                      photo=[PhotoSize(file_id="f", file_unique_id="u", width=1, height=1)])
    else:
        src = Message(message_id=500, date=datetime.now(), chat=CHAT, text="menu")
    cq = CallbackQuery(id=str(_next()), from_user=USER, chat_instance="ci", data=data, message=src)
    return Update(update_id=_next(), callback_query=cq)


def _kb_buttons(markup):
    if not isinstance(markup, InlineKeyboardMarkup):
        return []
    return [b for row in markup.inline_keyboard for b in row]


async def run_dispatcher(out_dir: Path) -> None:
    session = FakeSession()
    bot = Bot(token="123456:TEST-offline-not-a-real-token", session=session,
              default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = botmod.build_dispatcher()
    flood, dry = DEMO_POINTS["flood"], DEMO_POINTS["dry"]
    outside = (40.30, 68.10)

    cases = [
        ("/start", msg_update(text="/start", entities=[MessageEntity(type="bot_command", offset=0, length=6)])),
        ("menu: about", cb_update("menu:about")),
        ("menu: impact", cb_update("menu:impact")),
        ("menu: check my location", cb_update("menu:loc")),
        ("menu: main (on text, edits)", cb_update("menu:main")),
        ("menu: main (on photo, new msg)", cb_update("menu:main", on_photo=True)),
        ("menu: demo flood", cb_update("demo:flood")),
        ("menu: demo dry", cb_update("demo:dry")),
        ("location (flood)", msg_update(location=Location(latitude=flood[0], longitude=flood[1]))),
        ("typed coords (dry)", msg_update(text="40.45, 68.30")),
        ("typed coords lon-first (outside)", msg_update(text="68.10 40.30")),
        ("legacy reply button", msg_update(text="Demo: dry point")),
        ("junk text", msg_update(text="hello, is anyone there?")),
        ("photo message", msg_update(photo=[PhotoSize(file_id="p", file_unique_id="q", width=1, height=1)])),
        ("result: before/after flood", cb_update(make_cb("ba", *flood), on_photo=True)),
        ("result: all data flood", cb_update(make_cb("info", *flood), on_photo=True)),
        ("result: before/after dry", cb_update(make_cb("ba", *dry), on_photo=True)),
        ("result: all data dry", cb_update(make_cb("info", *dry), on_photo=True)),
        ("result: before/after outside", cb_update(make_cb("ba", *outside), on_photo=True)),
        ("result: all data outside", cb_update(make_cb("info", *outside), on_photo=True)),
        ("result: malformed", cb_update("ba:not:numbers", on_photo=True)),
        ("old/unknown button", cb_update("something-old")),
    ]
    # the same result message tapped twice must not send the image twice
    dup = cb_update(make_cb("ba", *flood), on_photo=True)
    cases += [("result: before/after (1st tap)", dup), ("result: before/after (double tap)", dup)]

    print("=== dispatcher (fake session, nothing sent) ===")
    for label, update in cases:
        start = len(session.calls)
        await dp.feed_update(bot, update)
        calls = session.calls[start:]
        names = [type(c).__name__ for c in calls]
        if update.callback_query is not None:
            n = sum(isinstance(c, AnswerCallbackQuery) for c in calls)
            assert n == 1, f"{label}: callback answered {n} times"
            assert isinstance(calls[0], AnswerCallbackQuery), f"{label}: answer the callback first"
        sends = [c for c in calls if isinstance(c, (SendMessage, SendPhoto, EditMessageText))]
        if label.endswith("(double tap)") or label == "result: malformed":
            assert not sends, f"{label}: should only answer the callback (toast), got {names}"
        else:
            assert sends, f"{label}: nothing sent"
        for c in sends:
            text = c.caption if isinstance(c, SendPhoto) else c.text
            if text:
                assert_html(text)
            for b in _kb_buttons(c.reply_markup):
                if b.callback_data:
                    assert len(b.callback_data.encode()) <= 64, b.callback_data
        for i, c in enumerate(c for c in calls if isinstance(c, SendPhoto)):
            safe = "".join(ch if ch.isalnum() else "_" for ch in label).strip("_")
            (out_dir / f"dispatch_{safe}_{i}.png").write_bytes(c.photo.data)
        detail = []
        for c in sends:
            btns = [b.text for b in _kb_buttons(c.reply_markup)]
            if c.reply_markup is not None and not btns:
                btns = ["<reply keyboard>"]
            first = ((c.caption if isinstance(c, SendPhoto) else c.text) or "").split("\n")[0][:60]
            detail.append(f"{type(c).__name__}[{first!r}] buttons={btns}")
        print(f"- {label}: {names}")
        for d in detail:
            print(f"    {d}")
    await bot.session.close()
    print("dispatcher: ok")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # OSM names are Uzbek / Russian
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "bot" / "_test_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    check_parser()
    check_callback_data()
    check_impact()

    t = time.time()
    botmod.warm_up()
    index = botmod.INDEX
    print(f"index built in {time.time() - t:.1f}s, provisional mask: {index.mask.provisional}\n")
    check_points(index, out_dir)
    asyncio.run(run_dispatcher(out_dir))


if __name__ == "__main__":
    main()
