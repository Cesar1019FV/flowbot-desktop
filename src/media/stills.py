"""Monta el vídeo con los frames exactos del plan y el audio del proyecto.

Ruta rápida (la normal): una sola pasada de ffmpeg con el filtro `concat`.
Cada imagen entra en bucle y se recorta con `trim=end_frame=N`, de modo que
aporta exactamente sus frames del plan (sin redondeos de duración decimal).
El audio entra en la misma pasada. La ruta por segmentos queda para Ken Burns,
que necesita zoompan por imagen.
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


def exact_filter(
    stills: Sequence[Still],
    size: tuple[int, int],
    overlay: int | None = None,
    fps: float = 60.0,
) -> str:
    """Filtro que recorta cada imagen a sus frames exactos y las concatena.

    Con `overlay` (índice de la entrada del concat de subtítulos) la última
    rama quema el texto transparente encima del montaje.
    """
    if not stills:
        raise MediaFailed("no hay imágenes para montar")
    width, height = size
    chains: list[str] = []
    labels: list[str] = []
    for index, still in enumerate(stills):
        if still.frames <= 0:
            raise MediaFailed(f"la imagen {Path(still.image).name} no tiene frames")
        chains.append(
            f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,"
            f"trim=end_frame={still.frames},setpts=PTS-STARTPTS[v{index}]"
        )
        labels.append(f"[v{index}]")

    if len(stills) == 1:
        body = "[v0]"
        glue = ""
    else:
        body = f"{''.join(labels)}concat=n={len(stills)}:v=1:a=0"
        glue = ","

    if overlay is None:
        chains.append(f"{body}{glue}format=yuv420p[v]")
        return ";\n".join(chains) + "\n"

    chains.append(f"{body}{glue}format=yuv420p[vbase]")
    chains.append(
        f"[{overlay}:v]fps={fps:g},"
        f"scale={width}:{height},format=yuva420p,setpts=PTS-STARTPTS[sub]"
    )
    chains.append(
        "[vbase][sub]overlay=0:0:eof_action=pass:repeatlast=0,format=yuv420p[v]"
    )
    return ";\n".join(chains) + "\n"


def still_inputs(stills: Sequence[Still], fps: float) -> list[str]:
    """Entradas en bucle de cada imagen; `trim` recorta los frames exactos."""
    args: list[str] = []
    for still in stills:
        # Un frame extra de margen: `trim=end_frame` deja justo los del plan.
        seconds = (still.frames + 1) / fps
        args.extend(
            [
                "-loop", "1",
                "-framerate", f"{fps:g}",
                "-t", f"{seconds:.6f}",
                "-i", str(still.image),
            ]
        )
    return args


def render_args(
    stills: Sequence[Still],
    audio: Path,
    out: Path,
    fps: float,
    total_seconds: float,
    total_frames: int,
    filter_script: Path,
    overlay: Path | None = None,
) -> list[str]:
    """Argumentos de ffmpeg para montar todas las imágenes y el audio una vez."""
    inputs = still_inputs(stills, fps)
    if overlay is not None:
        inputs.extend(["-f", "concat", "-safe", "0", "-i", str(overlay)])
    audio_index = len(stills) + (1 if overlay is not None else 0)
    inputs.extend(["-i", str(audio)])
    return [
        *inputs,
        "-filter_complex_script", str(filter_script),
        "-map", "[v]",
        "-map", f"{audio_index}:a:0",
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


def _render_exact(
    stills: Sequence[Still],
    audio: Path,
    out: Path,
    fps: float,
    size: tuple[int, int],
    on_pct: Pct | None,
    log: Log,
    overlay: Path | None = None,
) -> Path:
    filters = out.parent / "render_filters.txt"
    total_frames = sum(still.frames for still in stills)
    total_seconds = total_frames / fps
    index = len(stills) if overlay is not None else None
    filters.write_text(exact_filter(stills, size, index, fps), encoding="utf-8")
    log(
        f"Render exacto en una pasada: {len(stills)} imágenes · "
        f"{total_frames} frames · {total_seconds:.2f} s"
        + (" · subtítulos quemados" if overlay is not None else "")
    )
    try:
        ffmpeg.run(
            render_args(
                stills, audio, out, fps, total_seconds, total_frames, filters, overlay
            ),
            total_seconds=total_seconds,
            on_pct=on_pct,
        )
    finally:
        filters.unlink(missing_ok=True)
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
    overlay: Path | None = None,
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

    if overlay is not None:
        overlay = Path(overlay)
        if not overlay.exists():
            raise MediaFailed("falta la lista de subtítulos para quemar")
        if ken_burns:
            raise MediaFailed(
                "los subtítulos no se pueden quemar junto a Ken Burns; usa uno de los dos"
            )

    # Limpia restos de renders anteriores.
    shutil.rmtree(out.parent / "segments", ignore_errors=True)

    if ken_burns:
        result = _render_segments(stills, audio, out, fps, size, on_pct, log, True)
    else:
        result = _render_exact(
            stills, audio, out, fps, size, on_pct, log, overlay
        )

    if not result.exists() or result.stat().st_size == 0:
        raise MediaFailed("el vídeo final no se ha creado")
    return result
