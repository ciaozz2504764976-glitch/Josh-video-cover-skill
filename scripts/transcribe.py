#!/usr/bin/env python3
"""Read what the video actually says before planning a cover.

Priority: a script file > an SRT file > an SRT next to the video > local
whisper.cpp transcription. The output keeps the spoken opening separately,
because the strongest cover titles in this workflow are a compressed version of
the first spoken sentence.

    python3 scripts/transcribe.py --video '<video.mp4>' --out-dir "$WORKDIR/transcript" \
        [--script '<稿子.md>'] [--srt '<字幕.srt>']

Nothing is installed automatically. Without a script, SRT or whisper.cpp the
command stops and says what is missing.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


DEFAULT_WHISPER_MODEL = "~/models/whisper/ggml-large-v3-turbo-q5_0.bin"
WHISPER_PROMPT = "以下是普通话口播，使用简体中文和标点。"
SENTENCE_END = re.compile(r"(?<=[。！？!?；;])")
TIMESTAMP = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})")


def parse_timestamp(value):
    match = TIMESTAMP.search(value)
    if not match:
        raise ValueError(f"Bad SRT timestamp: {value}")
    hours, minutes, seconds, millis = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis.ljust(3, "0")) / 1000


def parse_srt(text):
    segments = []
    blocks = re.split(r"\r?\n\s*\r?\n", text.lstrip("﻿").strip())
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            continue
        start_text, end_text = lines[timing_index].split("-->", 1)
        caption = "".join(lines[timing_index + 1:]).strip()
        caption = re.sub(r"<[^>]+>", "", caption)
        if not caption:
            continue
        segments.append({
            "start": round(parse_timestamp(start_text), 3),
            "end": round(parse_timestamp(end_text), 3),
            "text": caption,
        })
    return segments


def clean_script(text):
    """Keep spoken lines; drop markdown headings, stage directions and labels."""
    kept = []
    for raw in text.lstrip("﻿").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("|") or line.startswith("```"):
            continue
        line = re.sub(r"^[-*>\d.、)\s]+", "", line)
        line = re.sub(r"【[^】]*】|\[[^\]]*\]|（[^）]*画面[^）]*）|\([^)]*画面[^)]*\)", "", line)
        line = re.sub(r"^(口播|旁白|台词|VO|画外音)\s*[:：]\s*", "", line)
        line = line.replace("**", "").strip()
        if line:
            kept.append(line)
    return kept


def split_sentences(text):
    parts = [part.strip() for part in SENTENCE_END.split(text) if part.strip()]
    return parts or ([text.strip()] if text.strip() else [])


def opening_from_lines(lines, max_chars=60):
    sentences = []
    for line in lines:
        sentences.extend(split_sentences(line))
        if sum(len(item) for item in sentences) >= max_chars:
            break
    picked, total = [], 0
    for sentence in sentences:
        if picked and total + len(sentence) > max_chars:
            break
        picked.append(sentence)
        total += len(sentence)
        if len(picked) >= 3:
            break
    return picked


def opening_from_segments(segments, opening_seconds=15.0, max_chars=60):
    window = [item["text"] for item in segments if item["start"] < opening_seconds]
    if not window and segments:
        window = [segments[0]["text"]]
    return opening_from_lines(window, max_chars=max_chars)


def sidecar_srt(video):
    if not video:
        return None
    video = Path(video).expanduser()
    for candidate in (video.with_suffix(".srt"), video.with_suffix(".zh.srt")):
        if candidate.exists():
            return candidate
    return None


def find_whisper_model(explicit):
    for value in (explicit, os.environ.get("WHISPER_MODEL", ""), DEFAULT_WHISPER_MODEL):
        if value and Path(value).expanduser().exists():
            return Path(value).expanduser()
    return None


def whisper_transcribe(video, out_dir, model, language, hint=""):
    cli = shutil.which("whisper-cli") or shutil.which("whisper-cpp")
    missing = []
    if not shutil.which("ffmpeg"):
        missing.append("ffmpeg")
    if not cli:
        missing.append("whisper.cpp 的 whisper-cli（macOS: brew install whisper-cpp）")
    if not model:
        missing.append(f"whisper 模型（默认找 {DEFAULT_WHISPER_MODEL}，ggml-large-v3-turbo-q5_0 约 550MB，可用 --whisper-model 或环境变量 WHISPER_MODEL 指定）")
    if missing:
        raise SystemExit(
            "没有稿子和字幕，本地转写又缺：" + "；".join(missing)
            + "。\n请用 --script 给稿子或 --srt 给字幕；或者确认后再安装上面缺的东西。"
        )
    with tempfile.TemporaryDirectory() as temp:
        wav = Path(temp) / "audio.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(video), "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        stem = out_dir / "whisper"
        subprocess.run(
            [cli, "-m", str(model), "-f", str(wav), "-l", language, "-osrt", "-of", str(stem),
             "--prompt", WHISPER_PROMPT + (f"会提到：{hint}。" if hint else "")],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    srt = stem.with_suffix(".srt")
    if not srt.exists():
        raise SystemExit(f"whisper 没有生成字幕文件：{srt}")
    return srt


def build_transcript(args):
    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    segments, lines = [], []
    if args.script:
        path = Path(args.script).expanduser().resolve()
        if not path.exists():
            raise SystemExit(f"Script not found: {path}")
        source = "script"
        lines = clean_script(path.read_text(encoding="utf-8"))
        opening = opening_from_lines(lines, args.max_opening_chars)
    else:
        srt = Path(args.srt).expanduser().resolve() if args.srt else sidecar_srt(args.video)
        source = "srt"
        if not srt:
            if not args.video:
                raise SystemExit("Give --video, --script or --srt.")
            video = Path(args.video).expanduser().resolve()
            if not video.exists():
                raise SystemExit(f"Video not found: {video}")
            srt = whisper_transcribe(video, out_dir, find_whisper_model(args.whisper_model), args.language, getattr(args, "hint", ""))
            source = "whisper"
        if not Path(srt).exists():
            raise SystemExit(f"SRT not found: {srt}")
        path = Path(srt)
        segments = parse_srt(path.read_text(encoding="utf-8", errors="replace"))
        lines = [item["text"] for item in segments]
        opening = opening_from_segments(segments, args.opening_seconds, args.max_opening_chars)
    text = "\n".join(lines)
    payload = {
        "source": source,
        "source_path": str(path),
        "opening": "".join(opening),
        "opening_sentences": opening,
        "segments": segments,
        "text": text,
        "note": "opening 是口播开头原话；标题候选里必须有一版它的压缩版。数字和结论只取这里说过的。"
                + (" whisper 可能听错英文名和专有名词（如把 Skill 听成 Scale），以画面和稿子为准。" if source == "whisper" else ""),
    }
    (out_dir / "transcript.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "transcript.txt").write_text(text + "\n", encoding="utf-8")
    print(out_dir / "transcript.json")
    print("口播开头：" + payload["opening"])
    return payload


def main():
    parser = argparse.ArgumentParser(description="Get the spoken words of a video: script > SRT > sidecar SRT > local whisper.")
    parser.add_argument("--video", default="")
    parser.add_argument("--script", default="", help="Narration script (.txt/.md).")
    parser.add_argument("--srt", default="", help="Subtitle file.")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--whisper-model", default="")
    parser.add_argument("--language", default="zh")
    parser.add_argument("--hint", default="", help="Product names or terms said in the video, e.g. 'Skill Agent MCP'; helps whisper spell them.")
    parser.add_argument("--opening-seconds", type=float, default=15.0)
    parser.add_argument("--max-opening-chars", type=int, default=60)
    build_transcript(parser.parse_args())


if __name__ == "__main__":
    main()
