"""Offline check of the bot logic, no Telegram needed.

Run from the repository root:
    python bot/test_offline.py [output_dir]

Builds the safety index once, answers a few sample points, prints the reply texts
and writes the map PNGs to output_dir (default: bot/_test_output, git-ignored by name).
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import geo_env  # noqa: E402,F401  (must be imported before rasterio/geopandas)

from bot.messages import DEMO_POINTS, format_reply, parse_coords  # noqa: E402
from bot.render import render_map  # noqa: E402
from src.safety.safety import build_index  # noqa: E402

SAMPLES = [  # (name, lon, lat)
    ("in_flood", DEMO_POINTS["flood"][1], DEMO_POINTS["flood"][0]),
    ("flood_edge", 68.50, 40.58),
    ("dry", 68.30, 40.45),
    ("outside", 68.10, 40.30),
]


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


def main() -> None:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "bot" / "_test_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    check_parser()

    t = time.time()
    index = build_index()
    print(f"index built in {time.time() - t:.1f}s, provisional mask: {index.mask.provisional}\n")

    for name, lon, lat in SAMPLES:
        t = time.time()
        result = index.query(lon, lat)
        t_query = time.time() - t
        t = time.time()
        png = render_map(index, result)
        t_render = time.time() - t
        path = out_dir / f"{name}.png"
        path.write_bytes(png)
        print(f"=== {name} ({lat}, {lon}): query {t_query:.2f}s, render {t_render:.2f}s, "
              f"PNG {len(png) / 1024:.0f} KB -> {path}")
        print(format_reply(result))
        print()


if __name__ == "__main__":
    main()
