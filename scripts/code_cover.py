#!/usr/bin/env python3
"""代码出封面：最后兜底的封面引擎（只用 Pillow 画，不调用任何生图模型）。

什么时候用：只有 Codex image_gen 和生图 API 都用不了（没额度、没网、被拒）时才用它；
正常流程仍然走 AI 生图。它出的是一张「印刷纸面」风格的封面：

- 米白纸底：纸纤维、轻微斑驳、一块柔和的窗格投影；
- 标题：黑色印刷粗体大字带斑驳，强调行（默认最后一行）最大、用强调色，下面一道红蜡笔波浪线；
- 第 1 行上方一个小印章（方框 + 小字）；
- 真人照片抠图贴纸：粗白色模切边 + 柔和投影，脸放得够大，照片原来的切边推到画面外；
- 可选的截图 / 成果卡片：白边、微斜、投影，可用红蜡笔圈出重点并写一句手写批注 + 箭头。

用法（文案只是占位）：
    python3 scripts/code_cover.py --ratio 3:4 --out out/cover_3x4.png \\
        --line "三分钟" --line "搭好工作流" --stamp "系列名" \\
        --photo me.jpg --hero result.png --hero-mark 0.42,0.55,0.18,0.12 --hero-note "就是这里"
    python3 scripts/code_cover.py --ratio 4:3 --layout person-left --out out/cover_4x3.png \\
        --line "三分钟" --line "搭好工作流" --series-file ~/.video-cover/series/my-series/series.json

参数：
    --ratio 3:4|4:3          3:4 = 1536x2048，4:3 = 2048x1536
    --line（可重复 1–4 次）   标题，一行一个；--accent-line N（从 1 数，默认最后一行）是最大、强调色、带红线的那行
    --stamp                  印章小字；不给就用 --series-file 里的 stamp_text，都没有就不画
    --photo                  人像：已抠好的透明 PNG 直接用；普通照片在 macOS 上自动调用
                             scripts/cutout.swift 抠图（缓存在输出旁边 <输出名>_cutout.png）
    --layout                 person-right（默认）/ person-left：人在右 / 左，卡片在另一侧
    --hero                   截图 / 成果图，做成卡片；--hero-mark x,y,w,h（占原图的 0–1 比例）画红圈；
                             --hero-note 批注，尽量写在卡片外、红圈上方，不压在截图自己的字上
    --series-file            系列 JSON（cover_series.py 那份），读 palette.paper/ink/accent/mark 和 stamp_text；
                             命令行里的 --paper/--ink/--accent/--mark/--stamp 优先
    --font                   中文字体（越粗越好）；不给就读环境变量 COVER_FONT，再自动找系统里的中文字体
    --seed                   随机种子；同样的参数和种子出完全一样的图

已知短板（交付前要跟用户说清楚）：
- 人物没有动作：只是一张抠图贴纸，不能拿着、指着成果物，和画面没有互动；
- 截图做主体时，在 240px 宽的缩略图里基本看不清，只能当「有证据」的氛围；
- 质感比生图平：纸纹、墨点、蜡笔都是程序噪声，没有真实光影和景深；
- 批注放在别的数字旁边会被连读（例如「9」挨着「4」读成「49」），所以默认先放在卡片外面；
- 只会按固定版式摆放；脸和卡片抢位置时卡片让路，竖版里卡片偏小、标题和卡片之间会留一块空纸；
  又高又窄的截图做卡片会很小，先裁成横向的一块再传 --hero；
- 人像照片两侧切得太高时，为了藏住切边人会被放大或下移，实在藏不住会打印提示。

代码结构：build_cover(CoverOptions) -> PIL.Image；main(argv) 解析命令行并保存。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from statistics import NormalDist, median
from typing import List, Optional, Sequence, Tuple

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
except ImportError:  # pragma: no cover - 环境问题直接说清楚
    raise SystemExit("需要 Pillow：pip install Pillow（或用本 skill 的 .venv/bin/python 运行）")

_RS = getattr(Image, "Resampling", Image)
BICUBIC, BILINEAR, LANCZOS = _RS.BICUBIC, _RS.BILINEAR, _RS.LANCZOS

HERE = Path(__file__).resolve().parent
CUTOUT_SWIFT = HERE / "cutout.swift"

CANVAS = {"3:4": (1536, 2048), "4:3": (2048, 1536)}
LAYOUTS = ("person-right", "person-left")
DEFAULT_PALETTE = {"paper": "#EEE9DE", "ink": "#161618", "accent": "#1C3ED6", "mark": "#E23422"}
ACCENT_SCALE = 1.1          # 强调行比其他行大多少
SHADOW_RGB = (60, 50, 40)   # 暖色投影
CARD_RGB = (252, 251, 248)  # 卡片白边
STICKER_RGB = (253, 252, 249)  # 人像模切白边

# 越靠前越优先：先找粗的，再找系统自带的。
FONT_CANDIDATES = (
    "~/Library/Fonts/NotoSansSC-Black.otf",
    "~/Library/Fonts/SourceHanSansSC-Heavy.otf",
    "~/Library/Fonts/SourceHanSansCN-Heavy.otf",
    "/Library/Fonts/NotoSansSC-Black.otf",
    "/Library/Fonts/SourceHanSansSC-Heavy.otf",
    "~/Library/Fonts/NotoSansSC-VF.ttf",
    "~/Library/Fonts/NotoSansSC[wght].ttf",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/Library/Fonts/Hiragino Sans GB.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Black.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Black.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
)

Box = Tuple[float, float, float, float]


# ---------------------------------------------------------------- 参数

@dataclass
class CoverOptions:
    lines: List[str]
    ratio: str = "3:4"
    accent_line: Optional[int] = None          # 从 1 数；None = 最后一行
    stamp: str = ""
    photo: Optional[str] = None
    layout: str = "person-right"
    hero: Optional[str] = None
    hero_mark: Optional[Tuple[float, float, float, float]] = None
    hero_note: str = ""
    paper: str = DEFAULT_PALETTE["paper"]
    ink: str = DEFAULT_PALETTE["ink"]
    accent: str = DEFAULT_PALETTE["accent"]
    mark: str = DEFAULT_PALETTE["mark"]
    font: Optional[str] = None
    seed: int = 7
    cutout_cache: Optional[str] = None         # 普通照片自动抠图的缓存路径
    warnings: List[str] = field(default_factory=list)


def parse_color(value: str, name: str) -> Tuple[int, int, int]:
    v = str(value).strip().lstrip("#")
    if len(v) == 3:
        v = "".join(c * 2 for c in v)
    if len(v) != 6 or any(c not in "0123456789abcdefABCDEF" for c in v):
        raise SystemExit(f"颜色格式不对：{name}={value!r}，请写成 #RRGGBB，例如 #1C3ED6")
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def parse_mark(value: str) -> Tuple[float, float, float, float]:
    try:
        parts = [float(p) for p in value.split(",")]
    except ValueError:
        parts = []
    if len(parts) != 4 or not all(0 <= p <= 1 for p in parts) or parts[2] <= 0 or parts[3] <= 0:
        raise SystemExit(f"--hero-mark 要写成 x,y,w,h（都是 0–1 的比例，相对截图本身），例如 0.4,0.55,0.2,0.12；收到 {value!r}")
    return parts[0], parts[1], parts[2], parts[3]


# ---------------------------------------------------------------- 字体

def find_font(explicit: Optional[str] = None) -> str:
    """--font > 环境变量 COVER_FONT > 自动找系统中文字体；都没有就退出并说明。"""
    if explicit:
        return _check_font(explicit, "--font")
    env = os.environ.get("COVER_FONT", "").strip()
    if env:
        return _check_font(env, "环境变量 COVER_FONT")
    for cand in FONT_CANDIDATES:
        p = Path(cand).expanduser()
        if p.is_file():
            return str(p)
    raise SystemExit(
        "没找到可用的中文字体。请加 --font /路径/中文粗体.ttf（推荐 Noto Sans SC Black、思源黑体 Heavy），"
        "或设置环境变量 COVER_FONT=/路径/字体.ttf。"
    )


def _check_font(path: str, source: str) -> str:
    p = Path(path).expanduser()
    if not p.is_file():
        raise SystemExit(f"找不到字体文件：{path}（来自 {source}）。请用 --font 指向一个能显示中文的 .ttf/.otf/.ttc 字体。")
    try:
        ImageFont.truetype(str(p), 24)
    except OSError:
        raise SystemExit(f"字体文件读不了：{path}（来自 {source}）。请换一个 .ttf/.otf/.ttc 中文字体，用 --font 传入。")
    return str(p)


def _style_weight(style: str) -> int:
    s = (style or "").lower().replace(" ", "").replace("-", "")
    for words, w in (
        (("black", "heavy", "w9", "w8"), 9),
        (("extrabold", "ultrabold", "w7"), 8),
        (("semibold", "demibold"), 6),
        (("bold", "w6"), 7),
        (("medium", "w5"), 5),
        (("extralight", "ultralight", "light", "thin", "w0", "w1", "w2"), 3),
    ):
        if any(x in s for x in words):
            return w
    return 4


@lru_cache(maxsize=None)
def _pick_face(path: str) -> int:
    """.ttc 里挑最粗的简体字面（跳过以点开头的系统界面字体）。"""
    best_score, best_index = -1, 0
    for index in range(32):
        try:
            f = ImageFont.truetype(path, 24, index=index)
        except Exception:
            break
        family, style = f.getname()
        if family and family.startswith("."):
            continue
        score = _style_weight(style) * 10
        if any(tag in (family or "") for tag in ("SC", "GB", "CN", "Simplified")):
            score += 2
        if score > best_score:
            best_score, best_index = score, index
    return best_index


@lru_cache(maxsize=256)
def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(path, max(8, int(size)), index=_pick_face(path))
    try:  # 可变字体：字重拉到最粗（最多 900）
        axes = f.get_variation_axes()
        values = []
        for ax in axes:
            name = ax.get("name", b"")
            name = name.decode("utf-8", "ignore") if isinstance(name, bytes) else str(name)
            if "weight" in name.lower() or name.lower() == "wght":
                values.append(min(ax.get("maximum", 900), 900))
            else:
                values.append(ax.get("default", ax.get("minimum", 0)))
        f.set_variation_by_axes(values)
    except Exception:
        pass
    return f


# ---------------------------------------------------------------- 质感

@lru_cache(maxsize=None)
def _gauss_lut(sigma: float) -> Tuple[int, ...]:
    nd = NormalDist()
    return tuple(max(0, min(255, int(round(128 + sigma * nd.inv_cdf((i + 0.5) / 256))))) for i in range(256))


def noise(size: Tuple[int, int], sigma: float, scale: int = 1, seed: int = 0) -> Image.Image:
    """以 128 为中心的高斯噪声（自己播种，同样的 seed 出同样的图；不用 Image.effect_noise，它的随机数不受控）。"""
    w, h = max(1, int(size[0]) // scale), max(1, int(size[1]) // scale)
    n = Image.frombytes("L", (w, h), random.Random(seed).randbytes(w * h)).point(list(_gauss_lut(float(sigma))))
    return n if (w, h) == (int(size[0]), int(size[1])) else n.resize((int(size[0]), int(size[1])), BICUBIC)


def speckle(size: Tuple[int, int], seed: int, density: float = 0.10, grain: int = 2) -> Image.Image:
    """印刷斑驳：大部分 255，零星小浅点（墨没印满）+ 大块轻微深浅。"""
    n = noise(size, 60, grain, seed)
    thr = int(255 - density * 255 * 1.1)
    hard = n.point(lambda v: 110 if v > thr else 255)
    soft = noise(size, 30, 18, seed + 1).point(lambda v: max(215, min(255, 255 - (v - 128) // 3)))
    return ImageChops.multiply(hard.filter(ImageFilter.GaussianBlur(0.7)), soft)


def _shade(rgb: Sequence[int], k: Sequence[float]) -> Tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * f))) for c, f in zip(rgb, k))  # type: ignore[return-value]


def paper_bg(W: int, H: int, paper: Tuple[int, int, int], seed: int, window: Optional[str] = "right") -> Image.Image:
    bg = Image.new("RGB", (W, H), paper)
    mott = noise((W, H), 26, 22, seed).filter(ImageFilter.GaussianBlur(10)).convert("RGB")
    bg = Image.blend(bg, ImageChops.soft_light(bg, mott), 0.9)
    fine = noise((W, H), 22, 1, seed + 2).convert("RGB")
    bg = Image.blend(bg, ImageChops.soft_light(bg, fine), 0.55)
    # 纸纤维
    fib = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(fib)
    rnd = random.Random(seed)
    for _ in range(int(W * H / 2600)):
        x, y = rnd.uniform(0, W), rnd.uniform(0, H)
        L, ang = rnd.uniform(6, 26), rnd.uniform(0, math.pi)
        x2, y2 = x + L * math.cos(ang), y + L * math.sin(ang)
        mid = ((x + x2) / 2 + rnd.uniform(-3, 3), (y + y2) / 2 + rnd.uniform(-3, 3))
        d.line([(x, y), mid, (x2, y2)], fill=rnd.randint(40, 110), width=1)
    fib = fib.filter(ImageFilter.GaussianBlur(0.6))
    bg = Image.composite(Image.new("RGB", (W, H), _shade(paper, (0.84, 0.824, 0.793))), bg, fib.point(lambda v: v // 2))
    if window:  # 窗格投影：暗一点的区域里留出亮窗格，整体大模糊
        sh = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(sh)
        s = W / 1536
        x0 = W * 0.62
        d.polygon([(x0, 0), (W, 0), (W, H * 0.42), (x0 + 120 * s, H * 0.30)], fill=60)
        for px, py in ((0, 0), (1, 0), (0, 1), (1, 1)):
            ax, ay = x0 + 70 * s + px * 210 * s + py * 40 * s, 40 * s + py * 250 * s + px * 30 * s
            d.polygon([(ax, ay), (ax + 180 * s, ay + 26 * s), (ax + 200 * s, ay + 236 * s), (ax + 18 * s, ay + 212 * s)], fill=0)
        sh = sh.filter(ImageFilter.GaussianBlur(38 * s))
        if window == "left":
            sh = ImageOps.mirror(sh)
        bg = Image.composite(Image.new("RGB", (W, H), _shade(paper, (0.861, 0.85, 0.829))), bg, sh)
    return bg


def ink_text(img: Image.Image, xy: Tuple[float, float], text: str, font, color, seed: int,
             density: float = 0.09, rot: float = 0.0) -> Box:
    """在 xy（PIL 文字原点）印一行带斑驳的字；返回画布上的实际范围。"""
    bb = font.getbbox(text)
    pad = int(font.size * 0.3) + 6
    x0, y0 = int(math.floor(xy[0] + bb[0])) - pad, int(math.floor(xy[1] + bb[1])) - pad
    x1, y1 = int(math.ceil(xy[0] + bb[2])) + pad, int(math.ceil(xy[1] + bb[3])) + pad
    m = Image.new("L", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(m).text((xy[0] - x0, xy[1] - y0), text, font=font, fill=255)
    if rot:
        mb = m.getbbox() or (0, 0, m.width, m.height)
        m = m.rotate(rot, resample=BICUBIC, center=((mb[0] + mb[2]) / 2, (mb[1] + mb[3]) / 2))
    m = ImageChops.multiply(m.filter(ImageFilter.GaussianBlur(0.6)), speckle(m.size, seed, density))
    img.paste(Image.new("RGB", m.size, tuple(color)), (x0, y0), m)
    mb = m.getbbox() or (0, 0, 0, 0)
    return (x0 + mb[0], y0 + mb[1], x0 + mb[2], y0 + mb[3])


def crayon_mask(size: Tuple[int, int], pts, width: float, seed: int, passes: int = 16) -> Image.Image:
    """蜡笔：沿路径画多道抖动细线，再乘一层横向拉长的颗粒，出断续感。返回 L 遮罩。"""
    W, H = int(size[0]), int(size[1])
    rnd = random.Random(seed)
    m = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(m)
    pts = [(float(x), float(y)) for x, y in pts]
    d.line(pts, fill=225, width=max(2, int(width * 0.72)), joint="curve")
    normals = []
    for i in range(len(pts)):
        a, b = pts[max(0, i - 1)], pts[min(len(pts) - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        n = math.hypot(tx, ty) or 1.0
        normals.append((-ty / n, tx / n))
    for _ in range(passes):
        off = rnd.uniform(-width / 2, width / 2)
        jit = [(x + nx * off + rnd.uniform(-2, 2), y + ny * off + rnd.uniform(-1.5, 1.5))
               for (x, y), (nx, ny) in zip(pts, normals)]
        d.line(jit, fill=rnd.randint(170, 255), width=max(2, int(width / passes * 3)), joint="curve")
    m = m.filter(ImageFilter.GaussianBlur(0.9))
    gr = noise((max(1, W // 7), max(1, H // 2)), 60, 1, seed).resize((W, H), BICUBIC)
    gr = gr.point(lambda v: 255 if v < 180 else max(60, int(255 - (v - 180) * 3)))
    return ImageChops.multiply(m, gr)


def crayon(img: Image.Image, pts, width: float, color, seed: int, passes: int = 16, alpha: float = 1.0) -> None:
    pad = width * 1.5 + 8
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, y0 = int(math.floor(min(xs) - pad)), int(math.floor(min(ys) - pad))
    x1, y1 = int(math.ceil(max(xs) + pad)), int(math.ceil(max(ys) + pad))
    m = crayon_mask((x1 - x0, y1 - y0), [(x - x0, y - y0) for x, y in pts], width, seed, passes)
    if alpha < 1:
        m = m.point(lambda v: int(v * alpha))
    img.paste(Image.new("RGB", m.size, tuple(color)), (x0, y0), m)


def wavy(x0, y0, x1, y1, n=40, amp=4.0, seed=0):
    rnd = random.Random(seed)
    return [(x0 + (x1 - x0) * i / n,
             y0 + (y1 - y0) * i / n + amp * math.sin(i / n * math.pi * 2.3 + seed) + rnd.uniform(-1, 1))
            for i in range(n + 1)]


def ellipse_pts(cx, cy, rx, ry, start=-0.3, turns=1.12, n=90, seed=0):
    rnd = random.Random(seed)
    out = []
    for i in range(n + 1):
        a = start + turns * 2 * math.pi * i / n
        k = 1 + 0.05 * math.sin(a * 2 + seed) + 0.04 * i / n
        out.append((cx + rx * k * math.cos(a) + rnd.uniform(-1, 1), cy + ry * k * math.sin(a) + rnd.uniform(-1, 1)))
    return out


def shadow_of(alpha: Image.Image, blur: float, opacity: float) -> Image.Image:
    return alpha.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * opacity))


def paste_with_shadow(img: Image.Image, layer: Image.Image, xy, blur=16, off=(10, 14), opacity=0.32) -> None:
    a = layer.getchannel("A")
    sh = shadow_of(a, blur, opacity)
    x, y = int(round(xy[0])), int(round(xy[1]))
    img.paste(Image.new("RGB", layer.size, SHADOW_RGB), (x + int(off[0]), y + int(off[1])), sh)
    img.paste(layer.convert("RGB"), (x, y), a)


def stamp(img: Image.Image, x: float, y: float, text: str, font, color, seed: int) -> Box:
    """方框小印章，左上角在 (x, y)；返回范围。"""
    size = font.size
    bb = font.getbbox(text)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    pad = int(size * 0.32)
    bw = max(3, int(size * 0.1))
    box_w, box_h = w + pad * 2, h + pad * 2
    m = Image.new("L", (box_w + 8, box_h + 8), 0)
    d = ImageDraw.Draw(m)
    d.rectangle([4, 4, 4 + box_w, 4 + box_h], outline=255, width=bw)
    d.text((4 + pad - bb[0], 4 + pad - bb[1]), text, font=font, fill=255)
    m = ImageChops.multiply(m.filter(ImageFilter.GaussianBlur(0.6)), speckle(m.size, seed, 0.14))
    img.paste(Image.new("RGB", m.size, tuple(color)), (int(x) - 4, int(y) - 4), m)
    return (x, y, x + box_w, y + box_h)


def stamp_size(font, text: str) -> Tuple[int, int]:
    bb = font.getbbox(text)
    pad = int(font.size * 0.32)
    return bb[2] - bb[0] + pad * 2, bb[3] - bb[1] + pad * 2


def hand_mask(text: str, font, seed: int, tilt: float = 3.0) -> Image.Image:
    """像手写的一句批注：逐字轻微歪斜、上下错落，整体再斜一点；返回裁好的 L 遮罩。"""
    rnd = random.Random(seed)
    fs = font.size
    total = sum(font.getlength(ch) for ch in text)
    m = Image.new("L", (int(total + fs * 1.6), int(fs * 2.2)), 0)
    x = fs * 0.6
    for ch in text:
        adv = font.getlength(ch)
        if ch.strip():
            cell = int(fs * 1.8)
            cm = Image.new("L", (cell, cell), 0)
            ImageDraw.Draw(cm).text((fs * 0.4, fs * 0.25), ch, font=font, fill=255)
            cm = cm.rotate(rnd.uniform(-6, 6), resample=BICUBIC, center=(fs * 0.4 + adv / 2, fs * 0.8))
            px, py = int(x - fs * 0.4), int(fs * 0.2 + rnd.uniform(-0.05, 0.05) * fs)
            region = (px, py, px + cell, py + cell)
            m.paste(ImageChops.lighter(m.crop(region), cm), region[:2])
        x += adv * rnd.uniform(0.96, 1.02)
    if tilt:
        m = m.rotate(tilt, resample=BICUBIC, expand=True)
    m = ImageChops.multiply(m.filter(ImageFilter.GaussianBlur(0.6)), speckle(m.size, seed + 1, 0.05))
    bb = m.getbbox()
    return m.crop(bb) if bb else m


# ---------------------------------------------------------------- 人像

@dataclass
class Cutout:
    image: Image.Image
    small: Image.Image      # 二值化的小尺寸 alpha，用来做碰撞判断
    k: float                # small = 原图 * k
    top: float
    bottom: float
    head_cx: float
    head_w: float
    head_bottom: float
    touch_left: Optional[float]    # 原图左边被切到的起始行（原图像素），没切到为 None
    touch_right: Optional[float]
    touch_bottom: bool
    touch_top: bool

    @property
    def size(self) -> Tuple[int, int]:
        return self.image.size


def _has_real_alpha(im: Image.Image) -> bool:
    if "A" not in im.getbands() and not (im.mode == "P" and "transparency" in im.info):
        return False
    a = im.convert("RGBA").getchannel("A")
    if a.getextrema()[0] >= 250:
        return False
    hist = a.histogram()
    return sum(hist[:16]) / float(a.width * a.height) >= 0.02


def load_person(photo: str, cache_path: Optional[str] = None) -> Image.Image:
    """透明 PNG 直接用；普通照片在 macOS 上用 cutout.swift 抠（有缓存）。"""
    src = Path(photo).expanduser()
    if not src.is_file():
        raise SystemExit(f"找不到人像照片：{photo}")
    im = Image.open(src)
    im.load()
    if _has_real_alpha(im):
        return ImageOps.exif_transpose(im).convert("RGBA")
    cache = Path(cache_path).expanduser() if cache_path else Path(tempfile.gettempdir()) / f"{src.stem}_cutout.png"
    if cache.is_file() and cache.stat().st_mtime >= src.stat().st_mtime:
        cached = Image.open(cache)
        cached.load()
        if _has_real_alpha(cached):
            return cached.convert("RGBA")
    if sys.platform != "darwin" or not shutil.which("swift") or not CUTOUT_SWIFT.is_file():
        raise SystemExit(
            "这张照片没有透明背景，而这台机器不能自动抠图（需要 macOS 自带的 swift + Vision）。"
            "请提供已抠好的透明 PNG：--photo person_cutout.png"
        )
    cache.parent.mkdir(parents=True, exist_ok=True)
    feed = src
    tmpdir = None
    try:
        if im.getexif().get(0x0112, 1) not in (None, 1):  # 手机照片的 EXIF 方向：先转正再抠
            tmpdir = tempfile.mkdtemp(prefix="code_cover_")
            feed = Path(tmpdir) / "upright.png"
            ImageOps.exif_transpose(im).convert("RGB").save(feed)
        try:
            run = subprocess.run(["swift", str(CUTOUT_SWIFT), str(feed), str(cache)],
                                 capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SystemExit(f"自动抠图失败（{exc}）。请提供已抠好的透明 PNG：--photo person_cutout.png")
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)
    if run.returncode != 0 or not cache.is_file():
        detail = (run.stdout + run.stderr).strip().splitlines()[-1:] or ["没有输出"]
        raise SystemExit(f"自动抠图失败（{detail[0]}）。请提供已抠好的透明 PNG：--photo person_cutout.png")
    out = Image.open(cache)
    out.load()
    if not _has_real_alpha(out):
        raise SystemExit("自动抠图没抠出人来。请提供已抠好的透明 PNG：--photo person_cutout.png")
    print(f"抠图：{cache}")
    return out.convert("RGBA")


def _touch_start(rows: List[int], total: int) -> Optional[int]:
    if len(rows) < max(2, int(total * 0.02)):
        return None
    rows = sorted(rows)
    return rows[int(len(rows) * 0.05)]


def analyze_cutout(im: Image.Image) -> Cutout:
    """找头：从头顶往下看每行的宽度，脖子变窄或肩膀变宽的地方就是头的下沿。"""
    w, h = im.size
    k = min(1.0, 600.0 / max(w, h))
    sw, sh = max(1, int(round(w * k))), max(1, int(round(h * k)))
    small = im.getchannel("A").resize((sw, sh), BILINEAR).point(lambda v: 255 if v >= 128 else 0)
    bb = small.getbbox()
    if not bb:
        raise SystemExit("人像图是全透明的，请换一张抠好的人像 PNG。")
    spans = []
    for y in range(bb[1], bb[3]):
        r = small.crop((0, y, sw, y + 1)).getbbox()
        if r:
            spans.append((y, r[0], r[2]))
    top = bb[1]
    fig_w = bb[2] - bb[0]
    hm, centers, stop = 0.0, [], len(spans)
    for i, (y, x0, x1) in enumerate(spans):
        wd = x1 - x0
        dy = y - top
        if hm > 0 and dy > max(4, 0.12 * fig_w, 0.55 * hm):
            if wd < 0.8 * hm or wd > 1.6 * hm or dy > 1.4 * hm:
                stop = i
                break
        hm = max(hm, float(wd))
        centers.append((x0 + x1) / 2.0)
    head_cx = median(centers) if centers else (bb[0] + bb[2]) / 2.0
    # 变窄的地方一般在耳朵下面（嘴附近），下巴还要再往下：头高按「头顶 → 下巴 ≈ 1.28 × 头宽」估，
    # 但不超过肩膀开始变宽的那一行。
    head_bottom = min(float(bb[3]), top + 1.28 * hm)
    for y, x0, x1 in spans[stop:]:
        if x1 - x0 > 1.5 * hm:
            head_bottom = min(head_bottom, float(y))
            break
    left_rows = [y for y in range(sh) if small.getpixel((0, y))]
    right_rows = [y for y in range(sh) if small.getpixel((sw - 1, y))]
    tl, tr = _touch_start(left_rows, sh), _touch_start(right_rows, sh)
    touch_bottom = small.crop((0, sh - 1, sw, sh)).getbbox() is not None
    touch_top = small.crop((0, 0, sw, 1)).getbbox() is not None
    return Cutout(
        image=im, small=small, k=k, top=top / k, bottom=bb[3] / k,
        head_cx=head_cx / k, head_w=max(hm, 1.0) / k, head_bottom=head_bottom / k,
        touch_left=None if tl is None else tl / k, touch_right=None if tr is None else tr / k,
        touch_bottom=touch_bottom, touch_top=touch_top,
    )


@dataclass
class PersonPlan:
    s: float
    ox: float
    oy: float

    def head_box(self, c: Cutout) -> Box:
        return (self.ox + self.s * (c.head_cx - c.head_w / 2), self.oy + self.s * c.top,
                self.ox + self.s * (c.head_cx + c.head_w / 2), self.oy + self.s * c.head_bottom)

    def face_box(self, c: Cutout) -> Box:
        """五官区域（眉毛到嘴下沿），卡片和批注绝不能压上去；耳朵、下颌角可以被卡片角轻轻压住。"""
        x0, y0, x1, y1 = self.head_box(c)
        w, h = x1 - x0, y1 - y0
        return (x0 + 0.18 * w, y0 + 0.2 * h, x1 - 0.18 * w, y0 + 0.95 * h)

    def keep_out(self, c: Cutout) -> List[Box]:
        """卡片要躲开的区域：五官 + 头发和耳朵上半（下颌角、脖子、肩膀可以压）。"""
        x0, y0, x1, y1 = self.head_box(c)
        w, h = x1 - x0, y1 - y0
        return [self.face_box(c), (x0 + 0.03 * w, y0, x1 - 0.03 * w, y0 + 0.75 * h)]


def person_hits(c: Cutout, p: PersonPlan, rect: Box) -> bool:
    sw, sh = c.small.size
    f = c.k / p.s
    x0 = max(0, int(math.floor((rect[0] - p.ox) * f)))
    y0 = max(0, int(math.floor((rect[1] - p.oy) * f)))
    x1 = min(sw, int(math.ceil((rect[2] - p.ox) * f)))
    y1 = min(sh, int(math.ceil((rect[3] - p.oy) * f)))
    if x1 <= x0 or y1 <= y0:
        return False
    return c.small.crop((x0, y0, x1, y1)).getbbox() is not None


def visible_cut_edges(c: Cutout, p: PersonPlan, W: int, H: int, cover: Optional[Box] = None) -> List[str]:
    """照片原来的硬切边有哪些露在画面里（被卡片 cover 挡住的不算）。"""
    w, h = c.size
    out = []
    if c.touch_bottom and p.oy + h * p.s < H - 1:
        out.append("下边")
    for name, start, x in (("左边", c.touch_left, p.ox), ("右边", c.touch_right, p.ox + w * p.s)):
        if start is None:
            continue
        y_start = p.oy + start * p.s
        if y_start >= H - 1 or not (1 < x < W - 1):
            continue
        if cover and cover[0] <= x <= cover[2] and cover[1] <= y_start:
            continue
        out.append(name)
    if c.touch_top and p.oy > 1:
        out.append("上边")
    return out


def plan_person(c: Cutout, W: int, H: int, head_w: float, head_cx: float, head_top: float, side: str,
                title_box: Box, cover: Optional[Box], ratio: str) -> PersonPlan:
    s0 = head_w / c.head_w
    s, cx, top = s0, head_cx, head_top
    outward = 1 if side == "right" else -1

    def make(s_, cx_, top_):
        return PersonPlan(s_, cx_ - c.head_cx * s_, top_ - c.top * s_)

    shift = 0.0
    for _ in range(80):
        p = make(s, cx, top)
        issues = [e for e in visible_cut_edges(c, p, W, H, cover) if e != "上边"]  # 头顶被切救不回来，只提示
        if not issues:
            break
        outer = "右边" if side == "right" else "左边"
        if "下边" in issues or (len(issues) == 1 and issues[0] != outer):
            # 先稍微放大，再往下挪，最后才继续放大：别为了藏切边把脸放得过大
            if s < s0 * 1.2:
                s *= 1.03
            elif top < H * (0.62 if ratio == "3:4" else 0.42):
                top += H * 0.01
            elif s < s0 * 1.45:
                s *= 1.03
            else:
                break
        elif outer in issues:
            if shift < W * 0.1:
                cx += outward * W * 0.01
                shift += W * 0.01
            elif s < s0 * 1.45:
                s *= 1.03
            else:
                break
        else:
            break
    # 放大以后头（含耳朵）别被画布外侧切掉
    half = c.head_w * s / 2
    cx = max(cx, half + W * 0.005) if side == "left" else min(cx, W - half - W * 0.005)
    # 标题绝不能被人挡：往下（竖版）或往外（横版）让开
    gap = max(W, H) * 0.012 + W * 0.011
    guard = (title_box[0] - gap, title_box[1] - gap, title_box[2] + gap, title_box[3] + gap)
    for _ in range(60):
        p = make(s, cx, top)
        if not person_hits(c, p, guard):
            break
        if ratio == "3:4":
            top += H * 0.01
        else:
            cx += outward * W * 0.01
    return make(s, cx, top)


def render_person(img: Image.Image, c: Cutout, p: PersonPlan, seed: int) -> Image.Image:
    """贴人像贴纸（白色模切边 + 投影）；返回模切后的 alpha（画布大小），后面躲人用。"""
    W, H = img.size
    w, h = c.size
    bd = max(8, int(W * 0.011))
    m = bd * 3 / p.s
    sx0, sy0 = max(0.0, -p.ox / p.s - m), max(0.0, -p.oy / p.s - m)
    sx1, sy1 = min(float(w), (W - p.ox) / p.s + m), min(float(h), (H - p.oy) / p.s + m)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if sx1 > sx0 and sy1 > sy0:
        tw, th = max(1, int(round((sx1 - sx0) * p.s))), max(1, int(round((sy1 - sy0) * p.s)))
        part = c.image.resize((tw, th), LANCZOS, box=(sx0, sy0, sx1, sy1))
        lay.paste(part, (int(round(p.ox + sx0 * p.s)), int(round(p.oy + sy0 * p.s))), part)
    a = lay.getchannel("A")
    edge = a.filter(ImageFilter.GaussianBlur(bd * 0.75)).point(lambda v: 255 if v > 10 else 0)
    edge = edge.filter(ImageFilter.GaussianBlur(1.2))
    sh = shadow_of(edge, bd * 1.8, 0.30)
    img.paste(Image.new("RGB", (W, H), SHADOW_RGB), (int(bd * 0.6), int(bd * 1.0)), sh)
    img.paste(Image.new("RGB", (W, H), STICKER_RGB), (0, 0), edge)
    img.paste(lay.convert("RGB"), (0, 0), a)
    return edge


# ---------------------------------------------------------------- 标题

@dataclass
class TitlePlan:
    base: float
    stamp: Optional[dict]
    lines: List[dict]
    underline: Optional[dict]
    bbox: Box


def plan_title(lines: List[str], accent_idx: int, stamp_text: str, font_path: str, box: Box,
               valign: str, max_size: float, W: int) -> TitlePlan:
    REF = 200
    f = load_font(font_path, REF)
    ref = f.getbbox("国")
    cap_h = (ref[3] - ref[1]) / REF
    mult = [ACCENT_SCALE if i == accent_idx else 1.0 for i in range(len(lines))]
    widths = []
    for t in lines:
        b = f.getbbox(t)
        widths.append(max(1, b[2] - b[0]) / REF)
    st_k, st_gap = 0.175, 0.30
    if stamp_text:
        sw, shh = stamp_size(f, stamp_text)
        stamp_h, stamp_w = shh / REF * st_k, sw / REF * st_k
    else:
        stamp_h = stamp_w = 0.0
    gap, under_gap, tail = 0.15, 0.44, 0.30
    T = (stamp_h + st_gap) if stamp_text else 0.0
    for i, m in enumerate(mult):
        T += cap_h * m
        if i < len(lines) - 1:
            T += under_gap * m if i == accent_idx else gap
    if accent_idx == len(lines) - 1:
        T += tail * mult[accent_idx]
    bw, bh = box[2] - box[0], box[3] - box[1]
    s = min(bw / max(w * m for w, m in zip(widths, mult)), bh / T, max_size, bw / max(stamp_w, 1e-6))
    y = box[1] + ((bh - T * s) / 2 if valign == "center" else 0.0)
    x = box[0]
    bbox = [x, y, x, y]
    plan_stamp = None
    if stamp_text:
        sf = load_font(font_path, max(24, round(st_k * s)))
        w_, h_ = stamp_size(sf, stamp_text)
        plan_stamp = {"text": stamp_text, "x": x + s * 0.01, "y": y, "size": sf.size}
        bbox[2] = max(bbox[2], x + w_)
        y += h_ + st_gap * s
    out_lines, underline = [], None
    for i, t in enumerate(lines):
        fs = int(round(s * mult[i]))
        lf = load_font(font_path, fs)
        b = lf.getbbox(t)
        rt = lf.getbbox("国")
        ox, oy = x - b[0], y - rt[1]
        gb = (ox + b[0], oy + b[1], ox + b[2], oy + b[3])
        line_bottom = oy + rt[3]
        out_lines.append({"text": t, "size": fs, "xy": (ox, oy), "accent": i == accent_idx, "bbox": gb})
        bbox = [min(bbox[0], gb[0]), min(bbox[1], gb[1]), max(bbox[2], gb[2]), max(bbox[3], gb[3])]
        if i == accent_idx:
            a = fs
            ux0, ux1 = gb[0] - a * 0.03, min(gb[2] + a * 0.07, W * 0.985)
            uy = max(line_bottom, gb[3]) + a * 0.13
            underline = {"x0": ux0, "x1": ux1, "y": uy, "a": a}
            bbox[3] = max(bbox[3], uy + a * 0.16)
            bbox[2] = max(bbox[2], ux1)
        y = line_bottom + ((under_gap * mult[i]) if i == accent_idx else gap) * s
    return TitlePlan(base=s, stamp=plan_stamp, lines=out_lines, underline=underline, bbox=tuple(bbox))  # type: ignore[arg-type]


def shift_title(tp: TitlePlan, dy: float) -> TitlePlan:
    stamp_ = dict(tp.stamp, y=tp.stamp["y"] + dy) if tp.stamp else None
    lines_ = []
    for ln in tp.lines:
        b = ln["bbox"]
        lines_.append(dict(ln, xy=(ln["xy"][0], ln["xy"][1] + dy), bbox=(b[0], b[1] + dy, b[2], b[3] + dy)))
    under = dict(tp.underline, y=tp.underline["y"] + dy) if tp.underline else None
    b = tp.bbox
    return TitlePlan(base=tp.base, stamp=stamp_, lines=lines_, underline=under, bbox=(b[0], b[1] + dy, b[2], b[3] + dy))


def render_title(img: Image.Image, tp: TitlePlan, font_path: str, ink, accent, mark, seed: int) -> None:
    if tp.stamp:
        stamp(img, tp.stamp["x"], tp.stamp["y"], tp.stamp["text"], load_font(font_path, tp.stamp["size"]), ink, seed + 1)
    for i, ln in enumerate(tp.lines):
        ink_text(img, ln["xy"], ln["text"], load_font(font_path, ln["size"]), accent if ln["accent"] else ink, seed + 10 + i)
    u = tp.underline
    if u:
        a = u["a"]
        crayon(img, wavy(u["x0"], u["y"] + a * 0.035, u["x1"], u["y"] - a * 0.03, amp=a * 0.012, seed=seed % 7),
               a * 0.15, mark, seed + 30, passes=14)


# ---------------------------------------------------------------- 卡片

def load_hero(path: str) -> Image.Image:
    p = Path(path).expanduser()
    if not p.is_file():
        raise SystemExit(f"找不到 --hero 图片：{path}")
    im = ImageOps.exif_transpose(Image.open(p))
    if "A" in im.getbands() or im.mode == "P":
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, (0, 0), rgba.getchannel("A"))
        return bg
    return im.convert("RGB")


PAD_R = 0.026   # 卡片白边占内宽
MARGIN_R = 0.14  # 卡片图层四周透明边（给红圈和投影）


def card_outer(iw: float, r: float, deg: float) -> Tuple[float, float]:
    """内宽 iw、高宽比 r 的卡片，旋转 deg 后外接框的宽高。"""
    w, h = iw * (1 + 2 * PAD_R), iw * (r + 2 * PAD_R)
    c, s = abs(math.cos(math.radians(deg))), abs(math.sin(math.radians(deg)))
    return w * c + h * s, w * s + h * c


def card_polygon(iw: float, r: float, deg: float, center: Tuple[float, float]) -> List[Tuple[float, float]]:
    """旋转后卡片四角（左上、右上、右下、左下），和 PIL rotate 的方向一致（正角度 = 逆时针）。"""
    w, h = iw * (1 + 2 * PAD_R), iw * (r + 2 * PAD_R)
    a = math.radians(deg)
    out = []
    for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
        out.append((center[0] + dx * math.cos(a) + dy * math.sin(a), center[1] - dx * math.sin(a) + dy * math.cos(a)))
    return out


def plan_card(hero_size: Tuple[int, int], box: Box, anchor: str, deg: float, avoid: List[Box], min_w: float):
    """在 box 里放最大的卡片（按 anchor 贴边），碰到 avoid 里的区域就一点点缩小。"""
    r = hero_size[1] / float(hero_size[0])
    bw, bh = box[2] - box[0], box[3] - box[1]
    ow1, oh1 = card_outer(1.0, r, deg)
    iw = min(bw / ow1, bh / oh1)
    rect = box
    for _ in range(40):
        ow, oh = card_outer(iw, r, deg)
        if anchor == "bottom-left":
            x0, y0 = box[0], box[3] - oh
        elif anchor == "bottom-right":
            x0, y0 = box[2] - ow, box[3] - oh
        elif anchor == "top":
            x0, y0 = box[0] + (bw - ow) / 2, box[1]
        else:
            x0, y0 = box[0] + (bw - ow) / 2, box[1] + (bh - oh) / 2
        rect = (x0, y0, x0 + ow, y0 + oh)
        poly = card_polygon(iw, r, deg, (x0 + ow / 2, y0 + oh / 2))
        if not any(_poly_hits_rect(poly, b) for b in avoid) or iw * 0.94 < min_w:
            break
        iw *= 0.94
    return iw, rect


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _poly_hits_rect(poly: List[Tuple[float, float]], rect: Box) -> bool:
    """凸四边形和矩形是否相交（分离轴）。"""
    rp = [(rect[0], rect[1]), (rect[2], rect[1]), (rect[2], rect[3]), (rect[0], rect[3])]
    for shape in (poly, rp):
        for i in range(len(shape)):
            (x1, y1), (x2, y2) = shape[i], shape[(i + 1) % len(shape)]
            ax, ay = -(y2 - y1), x2 - x1
            p1 = [px * ax + py * ay for px, py in poly]
            p2 = [px * ax + py * ay for px, py in rp]
            if max(p1) <= min(p2) or max(p2) <= min(p1):
                return False
    return True


def _rot_point(pt, before, after, deg):
    cx, cy = before[0] / 2.0, before[1] / 2.0
    dx, dy = pt[0] - cx, pt[1] - cy
    a = math.radians(deg)
    return (after[0] / 2.0 + dx * math.cos(a) + dy * math.sin(a),
            after[1] / 2.0 - dx * math.sin(a) + dy * math.cos(a))


@dataclass
class CardResult:
    corners: List[Tuple[float, float]]  # 画布上卡片四角：左上、右上、右下、左下
    mark: Optional[Tuple[float, float, float, float]]  # 红圈中心和半径（画布坐标）
    inner_w: float


def render_card(img: Image.Image, hero: Image.Image, iw: float, rect: Box, deg: float,
                mark_frac, mark_rgb, seed: int) -> CardResult:
    iw = int(round(iw))
    ih = max(1, int(round(iw * hero.height / float(hero.width))))
    pic = hero.resize((iw, ih), LANCZOS)
    pad = max(8, int(round(iw * PAD_R)))
    M = int(round(iw * MARGIN_R))
    cw, ch = iw + pad * 2, ih + pad * 2
    layer = Image.new("RGBA", (cw + M * 2, ch + M * 2), (0, 0, 0, 0))
    card = Image.new("RGBA", (cw, ch), CARD_RGB + (255,))
    card.paste(pic, (pad, pad))
    layer.paste(card, (M, M))
    mark = None
    if mark_frac:
        fx, fy, fw, fh = mark_frac
        mx, my = M + pad + (fx + fw / 2) * iw, M + pad + (fy + fh / 2) * ih
        rx = fw * iw / 2 * 1.25 + iw * 0.012
        ry = fh * ih / 2 * 1.5 + iw * 0.012
        ring = crayon_mask(layer.size, ellipse_pts(mx, my, rx, ry, seed=seed % 11), max(6, iw * 0.013), seed, passes=8)
        rgb = layer.convert("RGB")
        rgb.paste(Image.new("RGB", layer.size, tuple(mark_rgb)), (0, 0), ring)
        a = ImageChops.lighter(layer.getchannel("A"), ring)
        layer = rgb.convert("RGBA")
        layer.putalpha(a)
        mark = (mx, my, rx, ry)
    before = layer.size
    rot = layer.rotate(deg, resample=BICUBIC, expand=True)
    cxr, cyr = (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0
    px, py = cxr - rot.width / 2.0, cyr - rot.height / 2.0
    u = min(img.size) / 1536.0
    paste_with_shadow(img, rot, (px, py), blur=20 * u, off=(12 * u, 18 * u), opacity=0.34)
    pts = [(M, M), (M + cw, M), (M + cw, M + ch), (M, M + ch)]
    corners = [tuple(v + o for v, o in zip(_rot_point(q, before, rot.size, deg), (px, py))) for q in pts]
    mk = None
    if mark:
        c = _rot_point(mark[:2], before, rot.size, deg)
        mk = (c[0] + px, c[1] + py, mark[2], mark[3])
    return CardResult(corners=corners, mark=mk, inner_w=iw)  # type: ignore[arg-type]


def _edge_y(p, q, x):
    if abs(q[0] - p[0]) < 1e-6:
        return min(p[1], q[1])
    t = max(0.0, min(1.0, (x - p[0]) / (q[0] - p[0])))
    return p[1] + (q[1] - p[1]) * t


def render_note(img: Image.Image, card: CardResult, text: str, font_path: str, color, seed: int,
                blocked: List[Box], person_alpha: Optional[Image.Image]) -> Optional[Box]:
    """手写批注 + 蜡笔箭头。先试卡片外、红圈上方；放不下才写进卡片里。"""
    W, H = img.size
    u = min(W, H)
    fs = int(round(max(card.inner_w * 0.058, u * 0.034)))
    m = hand_mask(text, load_font(font_path, fs), seed)
    nw, nh = m.size
    tl, tr, br, bl = card.corners
    if card.mark:
        mx, my, rx, ry = card.mark
    else:  # 没圈：批注当卡片的标签，写在卡片外，箭头短短地指到卡片上沿
        mx = tl[0] + (tr[0] - tl[0]) * 0.35
        my = _edge_y(tl, tr, mx) + fs * 0.6
        rx = ry = fs * 0.15
    card_box = (min(p[0] for p in card.corners), min(p[1] for p in card.corners),
                max(p[0] for p in card.corners), max(p[1] for p in card.corners))

    def clamp_x(x):
        return max(W * 0.03, min(W * 0.97 - nw, x))

    x_pref = clamp_x(mx - nw * 0.55)
    top_y = min(_edge_y(tl, tr, x_pref), _edge_y(tl, tr, x_pref + nw))
    bot_y = max(_edge_y(bl, br, x_pref), _edge_y(bl, br, x_pref + nw))
    if card.mark:
        cands = [
            ("outside", x_pref, top_y - fs * 0.45 - nh),                 # 卡片外、红圈上方（首选）
            ("inside", x_pref, my - ry * 1.15 - fs * 0.7 - nh),          # 卡片里、红圈上方
            ("inside", x_pref, my + ry * 1.15 + fs * 0.7),               # 卡片里、红圈下方
            ("outside", x_pref, bot_y + fs * 0.45),                      # 卡片外、下方
            ("outside", clamp_x(card_box[0] - fs * 0.5 - nw), my - nh / 2),
            ("outside", clamp_x(card_box[2] + fs * 0.5), my - nh / 2),
        ]
    else:
        right_x = clamp_x(tl[0] + (tr[0] - tl[0]) * 0.55)
        cands = [("outside", x_pref, top_y - fs * 0.6 - nh),
                 ("outside", right_x, min(_edge_y(tl, tr, right_x), _edge_y(tl, tr, right_x + nw)) - fs * 0.6 - nh),
                 ("outside", x_pref, bot_y + fs * 0.45)]
    chosen = None
    for kind, x, y in cands:
        nb = (x, y, x + nw, y + nh)
        if nb[1] < H * 0.02 or nb[3] > H * 0.98 or nb[0] < 0 or nb[2] > W:
            continue
        if any(_overlap(nb, b) for b in blocked):
            continue
        if kind == "outside":
            if person_alpha is not None and person_alpha.crop(tuple(int(v) for v in nb)).getbbox():
                continue
            if _overlap(nb, card_box) and not (nb[3] <= top_y + 2 or nb[1] >= bot_y - 2):
                continue
            if math.hypot((nb[0] + nb[2]) / 2 - mx, (nb[1] + nb[3]) / 2 - my) > u * 0.3:
                continue
        else:
            if not (card_box[0] <= nb[0] and nb[2] <= card_box[2] and top_y + fs * 0.3 <= nb[1] and nb[3] <= bot_y - fs * 0.3):
                continue
        chosen = nb
        break
    arrow = True
    if chosen is None and not card.mark:  # 卡片外放不下：贴在卡片左上角，不画箭头
        x = tl[0] + card.inner_w * 0.05
        y = _edge_y(tl, tr, x + nw) + card.inner_w * 0.05
        chosen, arrow = (x, y, x + nw, y + nh), False
    if chosen is None:
        chosen = (x_pref, my - ry * 1.15 - fs * 0.7 - nh, x_pref + nw, my - ry * 1.15 - fs * 0.7)
    x0, y0 = int(round(chosen[0])), int(round(chosen[1]))
    img.paste(Image.new("RGB", m.size, tuple(color)), (x0, y0), m)
    if not arrow:
        return chosen
    # 箭头：从字的下沿（或上沿）中间偏右，弯一点指到红圈边上
    above = chosen[3] <= my
    sx = min(max(mx, chosen[0] + nw * 0.25), chosen[0] + nw * 0.75)
    sy = chosen[3] + fs * 0.15 if above else chosen[1] - fs * 0.15
    ang = math.atan2((sy - my) / max(ry, 1), (sx - mx) / max(rx, 1))
    ex, ey = mx + rx * 1.12 * math.cos(ang), my + ry * 1.12 * math.sin(ang)
    L = math.hypot(ex - sx, ey - sy)
    if L > fs * 0.35:
        nx, ny = -(ey - sy) / L, (ex - sx) / L
        bend = L * 0.12
        path = []
        for i in range(13):
            t = i / 12.0
            cx, cy = (sx + ex) / 2 + nx * bend, (sy + ey) / 2 + ny * bend
            path.append(((1 - t) ** 2 * sx + 2 * (1 - t) * t * cx + t * t * ex,
                         (1 - t) ** 2 * sy + 2 * (1 - t) * t * cy + t * t * ey))
        lw = max(5, card.inner_w * 0.01)
        crayon(img, path, lw, color, seed + 1, passes=6)
        dx, dy = path[-1][0] - path[-3][0], path[-1][1] - path[-3][1]
        dl = math.hypot(dx, dy) or 1.0
        dx, dy = dx / dl, dy / dl
        hl = fs * 0.42
        head = []
        for sgn in (1, -1):
            a = math.radians(150 * sgn)
            head.append((ex + hl * (dx * math.cos(a) - dy * math.sin(a)), ey + hl * (dx * math.sin(a) + dy * math.cos(a))))
        crayon(img, [head[0], (ex, ey), head[1]], lw, color, seed + 2, passes=6)
    return chosen


# ---------------------------------------------------------------- 版式

def _layout(ratio: str, W: int, H: int, side: Optional[str], has_hero: bool) -> dict:
    """各种组合下：标题框、人像目标（头宽、头中心 x）、卡片框。数字都是画布比例。"""
    L: dict = {}
    right = side != "left"
    if ratio == "3:4":
        mx = 0.065 * W
        if side or has_hero:
            L["title"] = (mx, 0.055 * H, W - mx, 0.44 * H)
            L["valign"] = "top"
        else:
            L["title"] = (mx, 0.08 * H, W - mx, 0.92 * H)
            L["valign"] = "center"
        if side:
            if has_hero:
                # 有卡片时脸稍小一点，把位置让给证据卡（缩略图里脸仍有 ~80px 宽）
                L["head_w"], L["head_cx"] = 0.34 * W, (0.76 if right else 0.24) * W
            else:
                L["head_w"], L["head_cx"] = 0.46 * W, (0.6 if right else 0.4) * W
            L["head_gap"] = 0.035 * H
            if has_hero:
                L["card"] = (0.03 * W, None, 0.73 * W, 0.975 * H) if right else (0.27 * W, None, 0.97 * W, 0.975 * H)
                # 卡片往人那边低一点：靠近脸的那个角不翘起来
                L["anchor"], L["deg"] = ("bottom-left", -3.5) if right else ("bottom-right", 3.5)
        elif has_hero:
            L["card"] = (0.07 * W, None, 0.93 * W, 0.95 * H)
            L["anchor"], L["deg"] = "top", 2.5
            L["center_group"] = True
        L["card_gap"] = 0.03 * H
    else:
        if side:
            x0, x1 = (0.05 * W, 0.665 * W) if right else (0.37 * W, 0.955 * W)
            L["title"] = (x0, 0.065 * H, x1, (0.56 if has_hero else 0.935) * H)
            L["valign"] = "top" if has_hero else "center"
            L["head_w"] = (0.29 if has_hero else 0.31) * W
            L["head_cx"] = (0.835 if right else 0.175) * W
            L["head_top"] = (0.20 if has_hero else 0.18) * H
            if has_hero:
                L["card"] = (0.03 * W, None, 0.63 * W, 0.975 * H) if right else (0.37 * W, None, 0.97 * W, 0.975 * H)
                L["anchor"], L["deg"] = ("bottom-left", -3.0) if right else ("bottom-right", 3.0)
        elif has_hero:
            L["title"] = (0.06 * W, 0.07 * H, 0.94 * W, 0.52 * H)
            L["valign"] = "top"
            L["card"] = (0.22 * W, None, 0.95 * W, 0.96 * H)
            L["anchor"], L["deg"] = "center", -2.5
        else:
            L["title"] = (0.065 * W, 0.08 * H, 0.935 * W, 0.92 * H)
            L["valign"] = "center"
        L["card_gap"] = 0.035 * H
    return L


def resolve_options(opts: CoverOptions) -> None:
    if opts.ratio not in CANVAS:
        raise SystemExit(f"--ratio 只支持 3:4 或 4:3，收到 {opts.ratio!r}")
    if opts.layout not in LAYOUTS:
        raise SystemExit(f"--layout 只支持 person-right 或 person-left，收到 {opts.layout!r}")
    lines = [str(t).strip() for t in (opts.lines or []) if str(t).strip()]
    if not 1 <= len(lines) <= 4:
        raise SystemExit("标题要 1–4 行：每行用一个 --line 传入。")
    opts.lines = lines
    if opts.accent_line is not None and not 1 <= opts.accent_line <= len(lines):
        raise SystemExit(f"--accent-line 要在 1 到 {len(lines)} 之间（从 1 数）。")
    if (opts.hero_mark or opts.hero_note) and not opts.hero:
        raise SystemExit("--hero-mark / --hero-note 要和 --hero 一起用。")


def build_cover(opts: CoverOptions) -> Image.Image:
    """按参数画一张封面；提示（比如人像切边露出来了）写进 opts.warnings。"""
    resolve_options(opts)
    opts.warnings = []
    font_path = find_font(opts.font)
    paper, ink = parse_color(opts.paper, "paper"), parse_color(opts.ink, "ink")
    accent, mark = parse_color(opts.accent, "accent"), parse_color(opts.mark, "mark")
    W, H = CANVAS[opts.ratio]
    seed = int(opts.seed) * 101
    side = None
    cut = None
    if opts.photo:
        cut = analyze_cutout(load_person(opts.photo, opts.cutout_cache))
        side = "left" if opts.layout == "person-left" else "right"
    hero = load_hero(opts.hero) if opts.hero else None
    L = _layout(opts.ratio, W, H, side, hero is not None)
    accent_idx = (opts.accent_line - 1) if opts.accent_line else len(opts.lines) - 1

    # 1. 标题先定位（最后才画，保证在最上层）
    tp = plan_title(opts.lines, accent_idx, opts.stamp, font_path, L["title"], L["valign"], 0.21 * min(W, H), W)
    tb = tp.bbox
    title_guard = (tb[0] - 0.01 * W, tb[1] - 0.01 * H, tb[2] + 0.01 * W, tb[3] + 0.012 * H)

    img = paper_bg(W, H, paper, seed + 1, window="left" if side == "left" else "right")

    # 2. 卡片框（先按只躲标题估一次，人像据此判断切边能不能被卡片挡住）
    card_box = None
    card_est = None
    if hero is not None:
        cb = L["card"]
        card_box = (cb[0], tb[3] + L["card_gap"], cb[2], cb[3])
        iw, card_est = plan_card(hero.size, card_box, L["anchor"], L["deg"], [title_guard], 0.3 * W)

    if card_est is not None and L.get("center_group"):
        # 只有标题 + 卡片：整组在画面里上下居中（略偏上），不让卡片下面空一大块
        dy = max(0.0, (H * 0.955 - card_est[3]) * 0.45)
        tp = shift_title(tp, dy)
        tb = tp.bbox
        title_guard = (title_guard[0], title_guard[1] + dy, title_guard[2], title_guard[3] + dy)
        card_box = (card_box[0], card_box[1] + dy, card_box[2], card_box[3])
        iw, card_est = plan_card(hero.size, card_box, L["anchor"], L["deg"], [title_guard], 0.3 * W)

    # 3. 人像
    pp = None
    person_alpha = None
    head_box = None
    if cut is not None:
        if opts.ratio == "3:4":
            head_top = tb[3] + L["head_gap"]
        else:
            head_top = L["head_top"]
        pp = plan_person(cut, W, H, L["head_w"], L["head_cx"], head_top, side or "right", title_guard,
                         card_est, opts.ratio)
        head_box = pp.head_box(cut)
        person_alpha = render_person(img, cut, pp, seed + 50)

    # 4. 卡片：躲开标题和脸
    card = None
    if hero is not None:
        avoid = [title_guard]
        if pp is not None and cut is not None:
            avoid.extend(pp.keep_out(cut))
        iw, rect = plan_card(hero.size, card_box, L["anchor"], L["deg"], avoid, 0.3 * W)
        poly = card_polygon(iw, hero.height / float(hero.width), L["deg"], ((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2))
        if pp is not None and cut is not None and _poly_hits_rect(poly, pp.face_box(cut)):
            opts.warnings.append("卡片缩到最小还是碰到了脸：截图太高太窄，建议先把 --hero 裁成横向的一块。")
        card = render_card(img, hero, iw, rect, L["deg"], opts.hero_mark, mark, seed + 60)
        if opts.hero_note:
            blocked = [title_guard] + ([head_box] if head_box else [])
            render_note(img, card, opts.hero_note, font_path, mark, seed + 70, blocked, person_alpha)
    if cut is not None and pp is not None:
        cover = None
        if card is not None:
            xs, ys = [p[0] for p in card.corners], [p[1] for p in card.corners]
            cover = (min(xs), min(ys), max(xs), max(ys))
        edges = visible_cut_edges(cut, pp, W, H, cover)
        if edges:
            opts.warnings.append(f"人像照片的切边露在画面里（{'、'.join(edges)}）：换一张人物四周留白更多的照片会更干净。")

    # 5. 标题、印章、红线
    render_title(img, tp, font_path, ink, accent, mark, seed + 10)
    return img


# ---------------------------------------------------------------- 命令行

def _load_series(path: Optional[str]) -> dict:
    if not path:
        return {}
    p = Path(path).expanduser()
    if not p.is_file():
        raise SystemExit(f"找不到 --series-file：{path}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"--series-file 读不了（{exc}）：{path}")
    return data if isinstance(data, dict) else {}


def parse_args(argv: Optional[Sequence[str]] = None) -> Tuple[CoverOptions, str]:
    ap = argparse.ArgumentParser(
        description="代码出封面（最后兜底：Codex image_gen 和生图 API 都不可用时才用）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--ratio", default="3:4", choices=sorted(CANVAS), help="3:4=1536x2048，4:3=2048x1536")
    ap.add_argument("--out", required=True, help="输出 PNG 路径")
    ap.add_argument("--line", dest="lines", action="append", required=True, help="标题一行；可重复 1–4 次")
    ap.add_argument("--accent-line", type=int, default=None, help="强调行（从 1 数，默认最后一行）")
    ap.add_argument("--stamp", default=None, help="印章小字（默认用系列的 stamp_text）")
    ap.add_argument("--photo", default=None, help="人像：透明 PNG，或普通照片（macOS 自动抠图）")
    ap.add_argument("--layout", default="person-right", choices=LAYOUTS)
    ap.add_argument("--hero", default=None, help="截图 / 成果图，做成卡片")
    ap.add_argument("--hero-mark", default=None, help="x,y,w,h：红圈圈住截图里的这块（0–1 比例）")
    ap.add_argument("--hero-note", default=None, help="红圈旁边的手写批注")
    ap.add_argument("--series-file", default=None, help="系列 JSON：palette.paper/ink/accent/mark、stamp_text")
    for key in ("paper", "ink", "accent", "mark"):
        ap.add_argument(f"--{key}", default=None, help=f"颜色 #RRGGBB（默认 {DEFAULT_PALETTE[key]}）")
    ap.add_argument("--font", default=None, help="中文字体路径（默认读 COVER_FONT，再自动找）")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    series = _load_series(a.series_file)
    palette = series.get("palette") if isinstance(series.get("palette"), dict) else {}
    colors = {k: getattr(a, k) or palette.get(k) or DEFAULT_PALETTE[k] for k in DEFAULT_PALETTE}
    stamp_text = a.stamp if a.stamp is not None else str(series.get("stamp_text") or "")
    out = Path(a.out).expanduser()
    opts = CoverOptions(
        lines=a.lines, ratio=a.ratio, accent_line=a.accent_line, stamp=stamp_text.strip(),
        photo=a.photo, layout=a.layout, hero=a.hero,
        hero_mark=parse_mark(a.hero_mark) if a.hero_mark else None, hero_note=(a.hero_note or "").strip(),
        font=a.font, seed=a.seed, cutout_cache=str(out.with_name(out.stem + "_cutout.png")), **colors,
    )
    return opts, str(out)


def main(argv: Optional[Sequence[str]] = None) -> int:
    opts, out = parse_args(argv)
    img = build_cover(opts)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    for w in opts.warnings:
        print(f"提示：{w}")
    print(f"✓ {out} {img.width}x{img.height}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
