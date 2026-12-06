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
4. Alerts (bot/alerts.py), with subscribers and trigger state in a temp dir: alert texts for
   each role, subscribe / switch / unsubscribe and the demo alert for each role through the
   dispatcher, the dry-run and the stubbed real broadcast, and the new-flood-mask trigger
   (simulated mtime and content changes). Nothing is sent to Telegram.
"""
import asyncio
import json
import os
import re
import sys
import tempfile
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
from aiogram.exceptions import TelegramForbiddenError  # noqa: E402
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

from bot import alerts  # noqa: E402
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


_TAG_RE = re.compile(r"</?(?:%s)(?:\s+[a-z-]+=\"[^\"<>]*\")*>" % "|".join(map(re.escape, _ALLOWED_TAGS)))


def assert_html(text: str) -> None:
    p = _TagChecker()
    p.feed(text)
    p.close()
    assert not p.stack, f"unclosed tags {p.stack} in:\n{text}"
    # a bare '<' that is not part of an allowed tag would also break Telegram's parser
    stripped = _TAG_RE.sub("", text)
    assert "<" not in stripped and ">" not in stripped, f"unescaped angle bracket in:\n{text}"
    assert not re.search(r"&(?!(?:amp|lt|gt|quot|#\d+);)", stripped), f"bare & in:\n{text}"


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
        self.blocked = set()  # chat ids that "blocked the bot" (sendMessage raises Forbidden)

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, SendMessage) and method.chat_id in self.blocked:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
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


_DP = []


def get_dp():
    """One dispatcher for all checks (the bot's router can be attached only once)."""
    if not _DP:
        _DP.append(botmod.build_dispatcher())
    return _DP[0]


async def run_dispatcher(out_dir: Path) -> None:
    session = FakeSession()
    bot = Bot(token="123456:TEST-offline-not-a-real-token", session=session,
              default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = get_dp()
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
        quiet = label.endswith("(double tap)") or label == "result: malformed"
        await feed(dp, bot, session, label, update, out_dir, expect_send=not quiet)
    await bot.session.close()
    print("dispatcher: ok")


async def feed(dp, bot, session, label, update, out_dir, expect_send=True) -> list:
    """Feed one update; check answers, HTML and callback data. Returns the sends."""
    start = len(session.calls)
    await dp.feed_update(bot, update)
    calls = session.calls[start:]
    names = [type(c).__name__ for c in calls]
    if update.callback_query is not None:
        n = sum(isinstance(c, AnswerCallbackQuery) for c in calls)
        assert n == 1, f"{label}: callback answered {n} times"
        assert isinstance(calls[0], AnswerCallbackQuery), f"{label}: answer the callback first"
    sends = [c for c in calls if isinstance(c, (SendMessage, SendPhoto, EditMessageText))]
    if expect_send:
        assert sends, f"{label}: nothing sent"
    else:
        assert not sends, f"{label}: should only answer the callback (toast), got {names}"
    for c in sends:
        text = c.caption if isinstance(c, SendPhoto) else c.text
        if text:
            assert_html(text)
            assert len(text) <= (1024 if isinstance(c, SendPhoto) else 4096), f"{label}: text too long"
        for b in _kb_buttons(c.reply_markup):
            if b.callback_data:
                assert len(b.callback_data.encode()) <= 64, b.callback_data
    for i, c in enumerate(c for c in calls if isinstance(c, SendPhoto)):
        safe = "".join(ch if ch.isalnum() else "_" for ch in label).strip("_")
        (out_dir / f"dispatch_{safe}_{i}.png").write_bytes(c.photo.data)
    print(f"- {label}: {names}")
    for c in sends:
        btns = [b.text for b in _kb_buttons(c.reply_markup)]
        if c.reply_markup is not None and not btns:
            btns = ["<reply keyboard>"]
        first = ((c.caption if isinstance(c, SendPhoto) else c.text) or "").split("\n")[0][:60]
        print(f"    {type(c).__name__}[{first!r}] buttons={btns}")
    return sends


# ---------- 4. alerts ----------

def check_alert_texts(index) -> None:
    for role in alerts.ROLES:
        for demo in (False, True):
            text = alerts.build_alert(role, index, demo=demo)
            assert_html(text)
            assert len(text) <= 4096, f"{role}: alert too long ({len(text)})"
            assert "predict" not in text.lower(), f"{role}: never say predict"
            assert "not real-time" in text and "subscribers of this bot" in text, role
            assert text.startswith("<b>DEMO</b>") == demo, role
    em = alerts.build_alert("emergency", index)
    assert "10,230 ha" in em and "5,307 ha" in em and "indicative" in em, em
    assert "5 May 2020" in em and "maps.google.com/?q=40.50833,68.55378" in em, em
    assert "People living inside the flood" in em and "Priority locations" in em, em
    assert em.count("maps.google.com") == 5, "emergency: top 5 priority locations"
    sp = alerts.build_alert("safe_place", index)
    assert "may receive evacuees" in sp and "Open safe places" in sp, sp
    c = alerts.place_counts(index)
    assert f"{c['open']} open" in sp and f"{c['near']} near" in sp and f"{c['inside']} inside" in sp, sp
    res = alerts.build_alert("resident", index)
    assert "Send your location" in res and len(res) < 700, res
    kb = [b.text for row in alerts.alert_kb("resident").inline_keyboard for b in row]
    assert kb == ["📍 Send my location", "Open the web map", "Main menu"], kb
    kb = [b for row in alerts.alert_kb("emergency").inline_keyboard for b in row]
    assert [b.text for b in kb] == ["Check my location", "Open the web map", "Main menu"], kb
    assert kb[1].url == "https://uzspace.raxel.uz", kb[1].url
    try:
        alerts.build_alert("nobody", index)
        raise AssertionError("unknown role accepted")
    except ValueError:
        pass
    print("alert texts: ok\n")
    for role, label in alerts.ROLES.items():
        print(f"--- {label} ---\n{alerts.build_alert(role, index)}\n")


def _alert_sends(sends) -> list:
    return [c for c in sends if isinstance(c, SendMessage) and "Flood alert" in (c.text or "")]


async def run_alerts(out_dir: Path) -> None:
    session = FakeSession()
    bot = Bot(token="123456:TEST-offline-not-a-real-token", session=session,
              default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = get_dp()
    me = CHAT.id

    async def tap(label, data, expect_send=True, on_photo=False):
        return await feed(dp, bot, session, label, cb_update(data, on_photo=on_photo), out_dir, expect_send)

    print("=== alerts through the dispatcher (fake session, nothing sent) ===")
    assert alerts.get_role(me) is None
    # main menu shows the two new buttons
    sends = await tap("menu: main", "menu:main")
    btns = {b.callback_data for b in _kb_buttons(sends[0].reply_markup)}
    assert {"menu:alerts", "alert:demo"} <= btns, btns

    # demo alert while not subscribed: role picker, then each role's demo alert to this chat only
    sends = await tap("demo alert (not subscribed): picker", "alert:demo")
    assert isinstance(sends[0], EditMessageText) and "Which alert" in sends[0].text
    for role in alerts.ROLES:
        sends = await tap(f"demo alert pick: {role}", f"dalert:{role}")
        al = _alert_sends(sends)
        assert len(al) == 1 and al[0].chat_id == me and al[0].text.startswith("<b>DEMO</b>"), role
        assert al[0].text == alerts.build_alert(role, botmod.INDEX, demo=True), role
    await tap("demo alert pick: bogus role", "dalert:nobody", expect_send=False)
    assert not alerts.subscribers_path().exists(), "a demo alert must not subscribe anyone"

    # subscribe as each role (switching), demo alert follows the stored role
    sends = await tap("alerts menu (not subscribed)", "menu:alerts")
    assert "not subscribed" in sends[0].text
    for role, label in alerts.ROLES.items():
        sends = await tap(f"subscribe: {role}", f"sub:{role}")
        assert f"Subscribed as {label}" in sends[0].text.replace("&amp;", "&"), sends[0].text
        assert alerts.get_role(me) == role
        subs = json.loads(alerts.subscribers_path().read_text(encoding="utf-8"))
        assert list(subs) == [str(me)] and subs[str(me)]["role"] == role and subs[str(me)]["since"], subs
        sends = await tap(f"alerts menu (as {role})", "menu:alerts")
        marked = [b.text for b in _kb_buttons(sends[0].reply_markup) if b.text.startswith("✅")]
        assert len(marked) == 1 and label in marked[0], marked
        sends = await tap(f"demo alert (as {role})", "alert:demo")
        al = _alert_sends(sends)
        assert len(al) == 1 and al[0].text == alerts.build_alert(role, botmod.INDEX, demo=True), role
    await tap("subscribe: bogus role", "sub:nobody", expect_send=False)
    # buttons under an alert: location help and a new main menu (the alert is not overwritten)
    sends = await tap("alert button: send my location", "menu:loc")
    assert sends[0].reply_markup.keyboard[0][0].request_location
    sends = await tap("alert button: main menu (new message)", "menu:new")
    assert isinstance(sends[0], SendMessage), "menu under an alert must be a new message"

    # unsubscribe
    sends = await tap("unsubscribe", "unsub")
    assert alerts.get_role(me) is None and "unsubscribed" in sends[0].text
    await tap("unsubscribe again", "unsub")
    assert json.loads(alerts.subscribers_path().read_text(encoding="utf-8")) == {}

    # ---------- broadcast ----------
    print("\n=== broadcast ===")
    subscribers = {101: "resident", 102: "emergency", 103: "safe_place", 104: "resident"}
    for chat_id, role in subscribers.items():
        alerts.subscribe(chat_id, role)
    printed = []
    start = len(session.calls)
    stats = await alerts.broadcast(None, index=botmod.INDEX, dry_run=True, out=printed.append)
    assert len(session.calls) == start, "dry run must not call the API"
    assert stats["subscribers"] == 4 and stats["sent"] == 0, stats
    joined = "\n".join(printed)
    for role in alerts.ROLES:
        assert alerts.build_alert(role, botmod.INDEX) in joined, role
    print(f"dry run: ok ({len(printed)} lines printed, {stats})")

    session.blocked = {104}  # this user blocked the bot: must be unsubscribed, the rest still sent
    start = len(session.calls)
    stats = await alerts.broadcast(bot, index=botmod.INDEX)
    sent = [c for c in session.calls[start:] if isinstance(c, SendMessage)]
    assert stats == {"subscribers": 4, "sent": 3, "failed": 0, "removed": 1, "dry_run": False}, stats
    for c in sent:
        assert_html(c.text)
        if c.chat_id != 104:
            assert c.text == alerts.build_alert(subscribers[c.chat_id], botmod.INDEX), c.chat_id
            assert not c.text.startswith("<b>DEMO</b>")
    assert alerts.get_role(104) is None and alerts.get_role(101) == "resident"
    session.blocked = set()
    print(f"stubbed broadcast: ok {stats}")

    # ---------- trigger: new flood mask ----------
    print("\n=== new-mask trigger ===")
    mask = alerts.DATA_DIR / "fake_flood_mask.tif"
    mask.write_bytes(b"mask v1")
    alerts.last_alert_path().unlink(missing_ok=True)

    async def check(expect_alert: bool, label: str):
        start = len(session.calls)
        res = await botmod.check_mask_and_alert(bot, mask_path=mask)
        sent = [c for c in session.calls[start:] if isinstance(c, SendMessage)]
        if expect_alert:
            assert res and res["sent"] == 3 and len(sent) == 3, (label, res)
            assert sorted(c.chat_id for c in sent) == [101, 102, 103], label
        else:
            assert res is None and not sent, (label, res)
        print(f"- {label}: {'broadcast ' + str(res) if res else 'no alert'}")

    await check(False, "first check (fresh install): baseline only")
    state = json.loads(alerts.last_alert_path().read_text(encoding="utf-8"))
    assert state["alerted_at"] is None and state["mask_sha256"], state
    await check(False, "same mask again")
    st = mask.stat()
    os.utime(mask, (st.st_atime, st.st_mtime + 60))
    await check(False, "mtime changed, same bytes (copied/touched)")
    mask.write_bytes(b"mask v2: new Sentinel-1 pass")
    os.utime(mask, (st.st_atime, st.st_mtime + 120))
    await check(True, "new mask (mtime and content changed)")
    assert json.loads(alerts.last_alert_path().read_text(encoding="utf-8"))["alerted_at"]
    await check(False, "next 10-minute check, same mask")
    mask.unlink()
    await check(False, "mask missing")

    # the watcher task checks the real mask right away (fresh state: baseline, no alert), then sleeps
    alerts.last_alert_path().unlink(missing_ok=True)
    start = len(session.calls)
    task = asyncio.create_task(botmod.alert_watcher(bot, interval_s=3600))
    for _ in range(100):
        await asyncio.sleep(0.1)
        if alerts.last_alert_path().exists() or not paths.OUT_FLOOD_MASK.exists():
            break
    assert not [c for c in session.calls[start:] if isinstance(c, SendMessage)], "watcher baseline sent"
    assert not task.done(), "watcher stopped"
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    await bot.session.close()
    print("alerts: ok")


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

    # alerts: subscribers and trigger state go to a temp dir, never to bot/data
    real_data = ROOT / "bot" / "data"
    had_real_data = real_data.exists()
    with tempfile.TemporaryDirectory() as tmp:
        alerts.DATA_DIR = Path(tmp) / "data"
        check_alert_texts(index)
        asyncio.run(run_alerts(out_dir))
    assert had_real_data or not real_data.exists(), "the test wrote into bot/data"
    print("\nall offline checks passed")


if __name__ == "__main__":
    main()
