"""Monta el vídeo con los frames exactos del plan y el audio del proyecto.

Ruta rápida (la normal): una sola pasada de ffmpeg con el concat demuxer.
Cada imagen aporta su duración exacta (`frames / fps`) y el audio entra en la
misma orden. La ruta por segmentos queda para Ken Burns, que necesita zoompan
por imagen.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from errors import MediaFailed
from media import ffmpeg

Pct = Callable[[float], None]
Log = Callable[[str], None]


@dataclass
class Still:
    image: Path
    frames: int
    label: str = ""


def segment_args(
    still: Still,
    out: Path,
    fps: float,
    size: tuple[int, int],
    ken_burns: bool = False,
) -> list[str]:
    width, height = size
    if ken_burns:
        video_filter = (
            f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
            f"crop={width * 2}:{height * 2},"
            f"zoompan=z='min(zoom+0.0008,1.12)':d={still.frames}"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}:fps={fps:g}"
        )
    else:
        video_filter = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1"
        )
    return [
        "-loop", "1",
        "-framerate", f"{fps:g}",
        "-i", str(still.image),
        "-frames:v", str(still.frames),
        "-vf", video_filter,
        "-r", f"{fps:g}",
        *ffmpeg.VIDEO_ARGS,
        "-an",
        str(out),
    ]


def _quote(path: Path) -> str:
    """Ruta POSIX entre comillas simples para el concat demuxer."""
    return path.expanduser().resolve().as_posix().replace("'", "'\\''")


def concat_script(stills: Sequence[Still], fps: float) -> str:
    """Lista `ffconcat` con la duración exacta de cada imagen.

    La última imagen se repite porque el concat demuxer ignora la duración del
    último archivo; con la repetición y `-t`, se queda el tiempo que toca.
    """
    lines = ["ffconcat version 1.0"]
    for still in stills:
        lines.append(f"file '{_quote(Path(still.image))}'")
        lines.append(f"duration {still.frames / fps:.6f}")
    last = Path(stills[-1].image)
    lines.append(f"file '{_quote(last)}'")
    return "\n".join(lines) + "\n"


def concat_args(
    listing: Path,
    audio: Path,
    out: Path,
    fps: float,
    size: tuple[int, int],
    total_seconds: float,
    total_frames: int,
) -> list[str]:
    width, height = size
    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,fps={fps:g},format=yuv420p"
    )
    return [
        "-f", "concat", "-safe", "0", "-i", str(listing),
        "-i", str(audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", video_filter,
        "-r", f"{fps:g}",
        *ffmpeg.VIDEO_ARGS,
        "-tune", "stillimage",
        "-fps_mode", "cfr",
        *ffmpeg.AUDIO_ARGS,
        "-b:a", "192k",
        "-frames:v", str(total_frames),
        "-t", f"{total_seconds:.6f}",
        "-shortest",
        "-movflags", "+faststart",
        str(out),
    ]


def _render_concat(
    stills: Sequence[Still],
    audio: Path,
    out: Path,
    fps: float,
    size: tuple[int, int],
    on_pct: Pct | None,
    log: Log,
) -> Path:
    listing = out.parent / "concat_render.txt"
    total_frames = sum(still.frames for still in stills)
    total_seconds = total_frames / fps
    listing.write_text(concat_script(stills, fps), encoding="utf-8")
    log(
        f"Render en una pasada: {len(stills)} imágenes · "
        f"{total_frames} frames · {total_seconds:.2f} s"
    )
    try:
        ffmpeg.run(
            concat_args(listing, audio, out, fps, size, total_seconds, total_frames),
            total_seconds=total_seconds,
            on_pct=on_pct,
        )
    finally:
        listing.unlink(missing_ok=True)
    if on_pct:
        on_pct(100)
    log("Vídeo montado con el audio.")
    return out


def _render_segments(
    stills: Sequence[Still],
    audio: Path,
    out: Path,
    fps: float,
    size: tuple[int, int],
    on_pct: Pct | None,
    log: Log,
    ken_burns: bool,
) -> Path:
    """Camino por segmentos; solo se usa con Ken Burns."""
    work = out.parent / "segments"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)

    segments: list[Path] = []
    try:
        for position, still in enumerate(stills, start=1):
            if not Path(still.image).exists():
                raise MediaFailed(f"falta la imagen {Path(still.image).name}")
            target = work / f"{position:05d}.mp4"
            label = still.label or Path(still.image).name
            log(f"Render {position}/{len(stills)} · {label}")
            ffmpeg.run(segment_args(still, target, fps, size, ken_burns))
            segments.append(target)
            if on_pct:
                on_pct(position / len(stills) * 90)

        listing = work / "list.txt"
        listing.write_text(
            "".join(f"file '{segment.as_posix()}'\n" for segment in segments),
            encoding="utf-8",
        )
        joined = work / "joined.mp4"
        ffmpeg.run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(joined)])
        if on_pct:
            on_pct(95)

        log("Añadiendo el audio…")
        ffmpeg.run(
            [
                "-i", str(joined),
                "-i", str(audio),
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-c:v", "copy",
                *ffmpeg.AUDIO_ARGS,
                "-b:a", "192k",
                "-shortest",
                "-movflags", "+faststart",
                str(out),
            ]
        )
        if on_pct:
            on_pct(100)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def render(
    stills: Sequence[Still],
    audio: Path,
    out: Path,
    fps: float,
    size: tuple[int, int],
    on_pct: Pct | None = None,
    log: Log | None = None,
    ken_burns: bool = False,
) -> Path:
    if not stills:
        raise MediaFailed("no hay imágenes para montar")

    audio = Path(audio)
    out = Path(out)
    if not audio.exists():
        raise MediaFailed("falta el audio del proyecto")
    log = log or (lambda _message: None)

    for still in stills:
        if not Path(still.image).exists():
            raise MediaFailed(f"falta la imagen {Path(still.image).name}")

    # Limpia restos de renders anteriores.
    shutil.rmtree(out.parent / "segments", ignore_errors=True)

    if ken_burns:
        result = _render_segments(stills, audio, out, fps, size, on_pct, log, True)
    else:
        result = _render_concat(stills, audio, out, fps, size, on_pct, log)

    if not result.exists() or result.stat().st_size == 0:
        raise MediaFailed("el vídeo final no se ha creado")
    return result
