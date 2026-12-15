"""Ejecuta ffmpeg y traduce su progreso a porcentaje."""

from __future__ import annotations

import subprocess
from typing import Callable

import config
from errors import FfmpegFailed

VIDEO_ARGS = [
    "-c:v", "libx264",
    "-preset", config.VIDEO_PRESET,
    "-crf", config.VIDEO_CRF,
    "-pix_fmt", "yuv420p",
]
AUDIO_ARGS = [
    "-c:a", "aac",
    "-ar", str(config.AUDIO_RATE),
    "-ac", str(config.AUDIO_CHANNELS),
]


def run(
    args: list[str],
    total_seconds: float | None = None,
    on_pct: Callable[[float], None] | None = None,
) -> None:
    command = [
        config.FFMPEG, "-hide_banner", "-loglevel", "error",
        "-progress", "pipe:1", "-nostats", "-y", *args,
    ]
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert process.stdout is not None

    problems: list[str] = []
    for raw in process.stdout:
        line = raw.strip()
        if not line:
            continue
        pct = _progress_from(line, total_seconds)
        if pct is not None:
            if on_pct:
                on_pct(pct)
        elif "=" not in line:
            problems.append(line)

    code = process.wait()
    if code != 0:
        tail = " | ".join(problems[-4:]) or "sin detalles"
        raise FfmpegFailed(f"(código {code}) {tail}")


def _progress_from(line: str, total_seconds: float | None) -> float | None:
    if not total_seconds or total_seconds <= 0:
        return None
    if not line.startswith("out_time_us="):
        return None
    raw = line.split("=", 1)[1].strip()
    if not raw.isdigit():
        return None
    seconds = int(raw) / 1_000_000
    return max(0.0, min(100.0, seconds / total_seconds * 100))
