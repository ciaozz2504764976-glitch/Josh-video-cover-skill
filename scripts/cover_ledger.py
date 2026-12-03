#!/usr/bin/env python3
"""Cover ledger: learn what *your* audience clicks.

Every delivered cover gets one line: title type, hero kind, presenter action,
series and, a few days after publishing, the platform's cover click-through
rate (封面点击率). With enough rows, `summary` shows which choices tend to win
for this account. It is a direction, not proof: topic, timing and distribution
also move the number, so small groups are flagged.

The ledger lives in ``$VIDEO_COVER_HOME/ledger.jsonl`` (default
``~/.video-cover``), outside the public skill folder.

    python3 scripts/cover_ledger.py add --title '复杂概念 一条指令做成 科普视频' --title-type opening \
        --hero-kind metaphor --action hold --series my-series --image final-3x4.png --published 2026-11-23
    python3 scripts/cover_ledger.py update --id <id> --ctr 12.4 --views 18000
    python3 scripts/cover_ledger.py pending | list | summary
"""

import argparse
import json
import os
import re
import shutil
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path


TITLE_TYPES = ["opening", "benefit", "question", "result", "verdict", "contrast", "topic", "other"]
HERO_KINDS = ["metaphor", "result", "product", "brand", "screenshot", "person-only", "none", "other"]
ACTIONS = ["hold", "point", "hand-over", "react", "none", "other"]
SMALL_GROUP = 3


def home():
    return Path(os.environ.get("VIDEO_COVER_HOME", "~/.video-cover")).expanduser()


def ledger_path():
    return home() / "ledger.jsonl"


def load():
    path = ledger_path()
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def save(rows):
    path = ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def slug(text):
    cleaned = re.sub(r"\s+", "", text)
    return re.sub(r"[^\w一-鿿-]", "", cleaned)[:16] or "cover"


def parse_percent(value):
    if value in (None, ""):
        return None
    text = str(value).strip().rstrip("%")
    number = float(text)
    if not 0 <= number <= 100:
        raise SystemExit("--ctr is a percentage between 0 and 100, e.g. 12.4")
    return number


def command_add(args):
    rows = load()
    published = args.published or ""
    row_id = args.id or f"{(published or date.today().isoformat())}-{slug(args.title)}"
    if any(row["id"] == row_id for row in rows):
        raise SystemExit(f"Ledger already has {row_id}. Use update, or pass a different --id.")
    images = []
    for item in args.image:
        source = Path(item).expanduser().resolve()
        if not source.exists():
            raise SystemExit(f"Image not found: {source}")
        target_dir = home() / "covers"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{row_id}-{len(images) + 1}{source.suffix.lower()}"
        shutil.copy2(source, target)
        images.append(str(target))
    row = {
        "id": row_id,
        "added_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "published": published,
        "platform": args.platform,
        "title": args.title,
        "title_type": args.title_type,
        "hero": args.hero,
        "hero_kind": args.hero_kind,
        "action": args.action,
        "series": args.series,
        "images": images,
        "ctr": parse_percent(args.ctr),
        "views": args.views,
        "note": args.note,
    }
    rows.append(row)
    save(rows)
    print(row_id)


def command_update(args):
    rows = load()
    for row in rows:
        if row["id"] == args.id:
            if args.ctr is not None:
                row["ctr"] = parse_percent(args.ctr)
            if args.views is not None:
                row["views"] = args.views
            if args.published:
                row["published"] = args.published
            if args.note:
                row["note"] = (row.get("note", "") + " " + args.note).strip()
            save(rows)
            print(f"{row['id']}: ctr={row.get('ctr')} views={row.get('views')}")
            return
    raise SystemExit(f"No ledger row {args.id}. Run list to see ids.")


def fmt_ctr(value):
    return "-" if value is None else f"{value:.2f}%"


def command_list(args):
    rows = load()
    if not rows:
        print("(ledger is empty)")
        return
    for row in rows:
        print("\t".join([
            row["id"], row.get("published") or "未发布", row.get("title_type", ""), row.get("hero_kind", ""),
            row.get("action", ""), row.get("series") or "-", fmt_ctr(row.get("ctr")), row.get("title", ""),
        ]))


def command_pending(args):
    rows = [row for row in load() if row.get("ctr") is None]
    if not rows:
        print("(every cover has a click-through rate)")
        return
    print("这些封面还没记封面点击率（发布 3 天后去后台看一眼再 update）：")
    for row in rows:
        print(f"- {row['id']}  {row.get('title', '')}  发布：{row.get('published') or '未发布'}")


def summary_rows(rows):
    scored = [row for row in rows if row.get("ctr") is not None]
    groups = {}
    for field in ("title_type", "hero_kind", "action", "series"):
        buckets = defaultdict(list)
        for row in scored:
            buckets[row.get(field) or "-"].append(row["ctr"])
        groups[field] = sorted(
            ({"value": key, "count": len(values), "mean_ctr": round(sum(values) / len(values), 2)} for key, values in buckets.items()),
            key=lambda item: item["mean_ctr"], reverse=True,
        )
    return {"scored": len(scored), "total": len(rows), "groups": groups}


def command_summary(args):
    result = summary_rows(load())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"有点击率的封面：{result['scored']} / {result['total']}")
    names = {"title_type": "标题类型", "hero_kind": "主物类型", "action": "人物动作", "series": "系列"}
    for field, items in result["groups"].items():
        if not items:
            continue
        print(f"\n{names[field]}：")
        for item in items:
            flag = "（样本少，只作参考）" if item["count"] < SMALL_GROUP else ""
            print(f"  {item['value']}: 平均 {item['mean_ctr']}%，{item['count']} 张{flag}")
    print("\n点击率也受选题、发布时间和推荐影响；把它当方向，不当定论。")


def build_parser():
    parser = argparse.ArgumentParser(description="Record covers and their click-through rate to learn what the audience clicks.")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add")
    add.add_argument("--title", required=True, help="Cover text as shown, lines separated by spaces.")
    add.add_argument("--id", default="")
    add.add_argument("--published", default="", help="YYYY-MM-DD")
    add.add_argument("--platform", default="douyin")
    add.add_argument("--title-type", default="other", choices=TITLE_TYPES)
    add.add_argument("--hero", default="", help="The one hero object in words.")
    add.add_argument("--hero-kind", default="other", choices=HERO_KINDS)
    add.add_argument("--action", default="none", choices=ACTIONS)
    add.add_argument("--series", default="")
    add.add_argument("--image", action="append", default=[], help="Final cover image(s); copied into the ledger folder.")
    add.add_argument("--ctr", default=None, help="Cover click-through rate in percent, e.g. 12.43")
    add.add_argument("--views", type=int, default=None)
    add.add_argument("--note", default="")
    add.set_defaults(func=command_add)
    update = sub.add_parser("update")
    update.add_argument("--id", required=True)
    update.add_argument("--ctr", default=None)
    update.add_argument("--views", type=int, default=None)
    update.add_argument("--published", default="")
    update.add_argument("--note", default="")
    update.set_defaults(func=command_update)
    for name, func in (("list", command_list), ("pending", command_pending)):
        sub.add_parser(name).set_defaults(func=func)
    summary = sub.add_parser("summary")
    summary.add_argument("--json", action="store_true")
    summary.set_defaults(func=command_summary)
    return parser


if __name__ == "__main__":
    parsed = build_parser().parse_args()
    parsed.func(parsed)
