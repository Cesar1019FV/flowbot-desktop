"""Lee metadatos de un vídeo con ffprobe."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import config
from errors import MediaFailed


@dataclass
class VideoInfo:
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool


def info(path: Path) -> VideoInfo:
    command = [
        config.FFPROBE, "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    process = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if process.returncode != 0:
        raise MediaFailed(f"ffprobe no pudo leer {Path(path).name}")

    data = json.loads(process.stdout or "{}")
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = _to_float((data.get("format") or {}).get("duration")) or _to_float((video or {}).get("duration"))

    return VideoInfo(
        duration=duration,
        width=int(video.get("width") or 0) if video else 0,
        height=int(video.get("height") or 0) if video else 0,
        fps=_fps(video or {}),
        has_audio=audio is not None,
    )


def _to_float(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _fps(stream: dict) -> float:
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = str(stream.get(key) or "")
        if "/" not in raw:
            continue
        numerator, _, denominator = raw.partition("/")
        try:
            if float(denominator):
                return float(numerator) / float(denominator)
        except ValueError:
            continue
    return 0.0
