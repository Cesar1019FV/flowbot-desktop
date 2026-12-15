"""Normaliza el audio de entrada a WAV mono 16 kHz para la transcripción."""

from __future__ import annotations

import subprocess
from pathlib import Path

import config
from errors import MediaFailed
from media import ffmpeg, probe


def normalize(source: Path, target: Path) -> Path:
    source = Path(source)
    target = Path(target)
    if not source.exists():
        raise MediaFailed(f"no existe el audio: {source.name}")

    info = probe.info(source)
    if not info.has_audio:
        raise MediaFailed("el archivo no tiene pista de audio")

    target.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.run(
        [
            "-i", str(source),
            "-vn",
            "-ac", "1",
            "-ar", str(config.AUDIO_SAMPLE_RATE),
            "-c:a", "pcm_s16le",
            str(target),
        ]
    )
    if not target.exists() or target.stat().st_size == 0:
        raise MediaFailed("no se pudo convertir el audio")
    return target


def duration(path: Path) -> float:
    return probe.info(path).duration


def load_pcm(path: Path, sample_rate: int = config.AUDIO_SAMPLE_RATE):
    """Decodifica a float32 mono con ffmpeg (evita depender de PyAV)."""
    try:
        import numpy as np
    except ImportError as exc:  # noqa: BLE001
        raise MediaFailed("falta numpy: pip install -r requirements.txt") from exc

    command = [
        config.FFMPEG, "-v", "error",
        "-i", str(path),
        "-vn", "-ac", "1", "-ar", str(sample_rate),
        "-f", "f32le", "-",
    ]
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[:300]
        raise MediaFailed(f"no se pudo decodificar el audio: {detail}")
    return np.frombuffer(result.stdout, dtype=np.float32).copy()
