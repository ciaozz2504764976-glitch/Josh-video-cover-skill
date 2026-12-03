#!/usr/bin/env python3
"""Register a cover series once, then reuse its look on every new episode.

A series keeps what makes a creator's covers recognisable in the feed: the
latest approved covers as style references, palette, title line rules, a small
stamp, a fixed portrait and things to avoid. Series live outside the skill
folder, in ``$VIDEO_COVER_HOME`` (default ``~/.video-cover``), so private photos
and client covers never enter the public skill repository, and Codex and Claude
Code installs share the same series.

    python3 scripts/cover_series.py register --from-json references/series_example.json
    python3 scripts/cover_series.py register --id my-series --name '我的系列' \
        --reference latest-3x4.png --reference-4x3 latest-4x3.png --portrait me.jpg \
        --stamp '系列名' --look '...' --main-text 'heavy black ink' --accent-text 'cobalt blue, the largest line'
    python3 scripts/cover_series.py add-reference --id my-series --ratio 3:4 --image new-final.png
    python3 scripts/cover_series.py list | show --id my-series
"""

import argparse
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path


SCHEMA_VERSION = 1
TEXT_FIELDS = {
    "name": "Display name.",
    "look": "One English sentence describing the series look for image models.",
    "main_text": "How non-accent title lines are rendered, e.g. 'heavy black ink'.",
    "accent_text": "How the accent title line is rendered, e.g. 'cobalt blue, the largest line'.",
    "accent_mark": "Mark on the accent line, e.g. 'one red crayon underline'.",
    "stamp_text": "Small fixed label text that appears on every cover.",
    "stamp_style": "Where/how the stamp is drawn.",
    "person_style": "How the presenter is treated, e.g. 'die-cut photo with a thick white border'.",
    "palette_text": "Palette in words for prompts.",
    "title_rule": "Line rule in plain words, e.g. '2-3 lines, accent line last and largest'.",
    "avoid": "What this series never does.",
}


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def series_home():
    return Path(os.environ.get("VIDEO_COVER_HOME", "~/.video-cover")).expanduser()


def series_dir(series_id):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", series_id or ""):
        raise SystemExit("Series id must be lowercase letters, digits, '-' or '_' (e.g. paper-print).")
    return series_home() / "series" / series_id


def read_series_file(series_id):
    path = series_dir(series_id) / "series.json"
    if not path.exists():
        raise SystemExit(f"Series '{series_id}' is not registered ({path}). Run cover_series.py list.")
    return json.loads(path.read_text(encoding="utf-8")), path.parent


def load_series(series_id):
    """Return the series with every file path resolved to an absolute, existing path."""
    data, folder = read_series_file(series_id)
    resolved = dict(data)
    resolved["dir"] = str(folder)
    refs = {}
    for ratio in ("3:4", "4:3"):
        items = []
        for item in (data.get("references") or {}).get(ratio, []):
            path = (folder / item).resolve()
            if path.exists():
                items.append(str(path))
        refs[ratio] = items
    resolved["references"] = refs
    portrait = data.get("portrait", "")
    resolved["portrait"] = str((folder / portrait).resolve()) if portrait and (folder / portrait).exists() else ""
    return resolved


def write_series(folder, data):
    folder.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = now()
    (folder / "series.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def copy_in(folder, source, prefix):
    source = Path(source).expanduser().resolve()
    if not source.exists():
        raise SystemExit(f"File not found: {source}")
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    target = folder / f"{prefix}-{stamp}{source.suffix.lower()}"
    index = 1
    while target.exists():
        target = folder / f"{prefix}-{stamp}-{index}{source.suffix.lower()}"
        index += 1
    shutil.copy2(source, target)
    return target.name


def add_reference(data, folder, ratio, image, keep=3):
    name = copy_in(folder, image, "ref-" + ratio.replace(":", "x"))
    refs = data.setdefault("references", {}).setdefault(ratio, [])
    refs.insert(0, name)
    del refs[keep:]
    return name


def command_register(args):
    seed = {}
    base = None
    if args.from_json:
        source = Path(args.from_json).expanduser().resolve()
        seed = json.loads(source.read_text(encoding="utf-8"))
        base = source.parent
    series_id = args.id or seed.get("id", "")
    folder = series_dir(series_id)
    existing = {}
    if (folder / "series.json").exists():
        existing, _ = read_series_file(series_id)
    data = dict(existing)
    data.update({key: value for key, value in seed.items() if key not in {"references", "portrait"} and not key.startswith("_")})
    data["schema_version"] = SCHEMA_VERSION
    data["id"] = series_id
    data.setdefault("created_at", now())
    for field in TEXT_FIELDS:
        value = getattr(args, field, None)
        if value:
            data[field] = value.strip()
    palette = dict(data.get("palette") or {})
    for item in args.palette:
        if "=" not in item:
            raise SystemExit("--palette expects key=#RRGGBB, e.g. accent=#1C3ED6")
        key, value = item.split("=", 1)
        palette[key.strip()] = value.strip()
    if palette:
        data["palette"] = palette
    folder.mkdir(parents=True, exist_ok=True)
    seed_refs = seed.get("references") or {}
    cli_refs = {"3:4": args.reference, "4:3": args.reference_4x3}
    for ratio in ("3:4", "4:3"):
        # Your own covers replace the seed's example references.
        values = [] if cli_refs[ratio] else seed_refs.get(ratio, [])
        for value in reversed(values):
            add_reference(data, folder, ratio, (base / value) if base else value)
    for value in reversed(args.reference):
        add_reference(data, folder, "3:4", value)
    for value in reversed(args.reference_4x3):
        add_reference(data, folder, "4:3", value)
    portrait = args.portrait or ((base / seed["portrait"]) if base and seed.get("portrait") else "")
    if portrait:
        data["portrait"] = copy_in(folder, portrait, "portrait")
    if not data.get("name"):
        data["name"] = series_id
    write_series(folder, data)
    print(folder / "series.json")


def command_add_reference(args):
    data, folder = read_series_file(args.id)
    name = add_reference(data, folder, args.ratio, args.image, keep=args.keep)
    write_series(folder, data)
    print(folder / name)


def command_list(args):
    root = series_home() / "series"
    if not root.exists():
        print("(no series registered)")
        return
    for path in sorted(root.glob("*/series.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        refs = data.get("references") or {}
        print(f"{data.get('id')}\t{data.get('name', '')}\t3:4 refs={len(refs.get('3:4', []))}\t4:3 refs={len(refs.get('4:3', []))}")


def command_show(args):
    print(json.dumps(load_series(args.id), ensure_ascii=False, indent=2))


def build_parser():
    parser = argparse.ArgumentParser(description="Register and reuse cover series.")
    sub = parser.add_subparsers(dest="command", required=True)
    register = sub.add_parser("register", help="Create or update a series.")
    register.add_argument("--id", default="")
    register.add_argument("--from-json", default="", help="Seed JSON; relative file paths resolve next to it.")
    register.add_argument("--reference", action="append", default=[], help="Approved 3:4 cover (newest first).")
    register.add_argument("--reference-4x3", action="append", default=[], help="Approved 4:3 cover (newest first).")
    register.add_argument("--portrait", default="", help="Fixed identity photo of the presenter.")
    register.add_argument("--palette", action="append", default=[], help="key=#RRGGBB, e.g. paper=#EEE9DE")
    for field, help_text in TEXT_FIELDS.items():
        register.add_argument("--" + field.replace("_", "-"), dest=field, default="", help=help_text)
    register.add_argument("--stamp", dest="stamp_text", default="", help="Alias of --stamp-text.")
    register.set_defaults(func=command_register)
    reference = sub.add_parser("add-reference", help="Add a newly approved cover as the newest style reference.")
    reference.add_argument("--id", required=True)
    reference.add_argument("--ratio", required=True, choices=["3:4", "4:3"])
    reference.add_argument("--image", required=True)
    reference.add_argument("--keep", type=int, default=3)
    reference.set_defaults(func=command_add_reference)
    listing = sub.add_parser("list")
    listing.set_defaults(func=command_list)
    show = sub.add_parser("show")
    show.add_argument("--id", required=True)
    show.set_defaults(func=command_show)
    return parser


if __name__ == "__main__":
    parsed = build_parser().parse_args()
    parsed.func(parsed)
