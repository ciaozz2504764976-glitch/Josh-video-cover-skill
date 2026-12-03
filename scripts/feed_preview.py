#!/usr/bin/env python3
"""Put candidate covers where viewers will actually meet them.

One PNG per call:
1. small-size checks: 3:4 at 180x240 and 240x320, 4:3 at 320x240 and 240x180;
2. a profile-grid mock (dark background, 3 columns for 3:4, 2 columns for 4:3):
   the candidate sits first, next to the account's recent covers, with a
   play-count overlay in the bottom-left corner like a real profile grid.

Look at it to answer three questions: is the hero still recognizable at 240px
wide, does the title survive, and does it stand out yet still look like the
same series as the covers around it?

    python3 scripts/feed_preview.py --candidate A.png --candidate B.png --out preview.png \
        [--series my-series] [--recent old1.png --recent old2.png] [--ledger 5]
"""

import argparse
import hashlib
import json
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


BACKGROUND = (22, 24, 35)
PANEL = (245, 244, 240)
FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
]


def label_font(size):
    for path in [os.environ.get("COVER_FONT", ""), *FONT_CANDIDATES]:
        if path and Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def ratio_of(image):
    return "4:3" if image.width > image.height else "3:4"


def fit(image, size):
    """Center-crop to the cell ratio, then resize (covers are already near the ratio)."""
    target = size[0] / size[1]
    current = image.width / image.height
    if current > target:
        width = round(image.height * target)
        left = (image.width - width) // 2
        image = image.crop((left, 0, left + width, image.height))
    elif current < target:
        height = round(image.width / target)
        top = (image.height - height) // 2
        image = image.crop((0, top, image.width, top + height))
    return image.convert("RGB").resize(size, Image.LANCZOS)


def play_overlay(cell, text="1.2万"):
    draw = ImageDraw.Draw(cell, "RGBA")
    height = cell.height
    for row in range(int(height * 0.22)):
        alpha = int(150 * row / (height * 0.22))
        draw.line([(0, height - int(height * 0.22) + row), (cell.width, height - int(height * 0.22) + row)], fill=(0, 0, 0, alpha))
    size = max(12, cell.width // 14)
    font = label_font(size)
    top = height - size - 10
    draw.polygon([(8, top + 2), (8, top + size - 1), (8 + size * 0.8, top + size / 2 + 0.5)], fill=(255, 255, 255, 235))
    draw.text((8 + size, top), text, font=font, fill=(255, 255, 255, 235))
    return cell


def recent_covers(args, ratio, exclude):
    paths = [Path(item).expanduser() for item in args.recent]
    home = Path(os.environ.get("VIDEO_COVER_HOME", "~/.video-cover")).expanduser()
    if args.series:
        series_file = home / "series" / args.series / "series.json"
        if series_file.exists():
            data = json.loads(series_file.read_text(encoding="utf-8"))
            paths += [series_file.parent / item for item in (data.get("references") or {}).get(ratio, [])]
    ledger = home / "ledger.jsonl"
    if args.ledger and ledger.exists():
        rows = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines() if line.strip()]
        for row in reversed(rows):
            paths += [Path(item) for item in row.get("images", [])]
    images = []
    seen = {hashlib.md5(Path(item).read_bytes()).hexdigest() for item in exclude}
    for path in paths:
        resolved = str(path.resolve()) if path.exists() else ""
        if not resolved:
            continue
        digest = hashlib.md5(Path(resolved).read_bytes()).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        with Image.open(resolved) as image:
            if ratio_of(image) == ratio:
                images.append(image.copy())
        if len(images) >= (5 if ratio == "3:4" else 3):
            break
    return images


def grid(candidate, recent, ratio):
    columns, cell = (3, (240, 320)) if ratio == "3:4" else (2, (320, 240))
    tiles = [candidate] + recent
    rows = max(1, -(-len(tiles) // columns))
    gap = 4
    board = Image.new("RGB", (columns * cell[0] + (columns - 1) * gap, rows * cell[1] + (rows - 1) * gap), BACKGROUND)
    for index, image in enumerate(tiles):
        tile = play_overlay(fit(image, cell))
        x = (index % columns) * (cell[0] + gap)
        y = (index // columns) * (cell[1] + gap)
        board.paste(tile, (x, y))
        if index == 0:
            ImageDraw.Draw(board).rectangle([x, y, x + cell[0] - 1, y + cell[1] - 1], outline=(255, 214, 0), width=3)
    return board


def build_preview(args):
    candidates = []
    for item in args.candidate:
        path = Path(item).expanduser().resolve()
        if not path.exists():
            raise SystemExit(f"Candidate not found: {path}")
        with Image.open(path) as image:
            candidates.append((path, image.convert("RGB")))
    blocks = []
    title_font = label_font(22)
    for path, image in candidates:
        ratio = ratio_of(image)
        sizes = [(180, 240), (240, 320)] if ratio == "3:4" else [(320, 240), (240, 180)]
        smalls = [fit(image, size) for size in sizes]
        board = grid(image, recent_covers(args, ratio, {str(path)}), ratio)
        width = max(sum(s.width for s in smalls) + 24 * len(smalls), board.width) + 48
        height = 40 + max(s.height for s in smalls) + 36 + 30 + board.height + 32
        block = Image.new("RGB", (width, height), PANEL)
        draw = ImageDraw.Draw(block)
        draw.text((24, 10), f"{path.name}  ({ratio}, {image.width}x{image.height})", font=title_font, fill=(30, 30, 30))
        x = 24
        for small, size in zip(smalls, sizes):
            block.paste(small, (x, 44))
            draw.text((x, 48 + small.height), f"{size[0]}x{size[1]}", font=label_font(16), fill=(90, 90, 90))
            x += small.width + 24
        top = 44 + max(s.height for s in smalls) + 36
        draw.text((24, top), "主页格子（黄框 = 新封面）", font=label_font(18), fill=(30, 30, 30))
        block.paste(board, (24, top + 30))
        blocks.append(block)
    out = Image.new("RGB", (sum(b.width for b in blocks), max(b.height for b in blocks)), PANEL)
    x = 0
    for block in blocks:
        out.paste(block, (x, 0))
        x += block.width
    target = Path(args.out).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    out.save(target)
    print(target)
    return target


def main():
    parser = argparse.ArgumentParser(description="Preview covers at feed size and inside a profile grid.")
    parser.add_argument("--candidate", action="append", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--series", default="", help="Use this series' reference covers as the neighbours.")
    parser.add_argument("--recent", action="append", default=[], help="Recent published covers to sit beside the candidate.")
    parser.add_argument("--ledger", type=int, default=5, help="Also use up to N recent ledger covers (0 to skip).")
    build_preview(parser.parse_args())


if __name__ == "__main__":
    main()
