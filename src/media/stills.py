"""Monta el vídeo con los frames exactos del plan y el audio del proyecto.

Ruta única: una sola pasada de ffmpeg con el filtro `concat`. Cada imagen entra
en bucle y se recorta con `trim=end_frame=N`, de modo que aporta exactamente sus
frames del plan (sin redondeos de duración decimal). El audio y los subtítulos
entran en la misma pasada.

Si el guion pidió movimiento, la imagen lleva un zoom lento con `perspective`
evaluado por frame: interpola de forma subpíxel y no necesita sobremuestrear la
imagen como `zoompan`. La fuerza del zoom se calcula con los segundos de cada
escena (`config.ZOOM_*`), así una imagen corta no se mueve a toda velocidad.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

import config
from errors import MediaFailed
from media import ffmpeg

Pct = Callable[[float], None]
Log = Callable[[str], None]
MOTIONS = ("zoom_in", "zoom_out")


@dataclass
class Still:
    image: Path
    frames: int
    label: str = ""
    effect: str = "none"


def zoom_amount(still: Still, fps: float) -> float:
    """Fuerza del zoom según los segundos de la imagen; 0 = imagen quieta.

    La velocidad es constante por segundo, con un mínimo para que se note y un
    máximo para que una escena larga no termine mareando.
    """
    if still.effect not in MOTIONS or still.frames <= 1 or fps <= 0:
        return 0.0
    seconds = still.frames / fps
    if seconds < config.ZOOM_MIN_SECONDS:
        return 0.0
    return max(
        config.ZOOM_MIN,
        min(config.ZOOM_MAX, seconds * config.ZOOM_RATE),
    )


def _zoom_filter(still: Still, fps: float) -> str:
    """Filtro `perspective` centrado que acerca o aleja según el efecto."""
    amount = zoom_amount(still, fps)
    if amount <= 0:
        return ""
    last = still.frames - 1
    if still.effect == "zoom_out":
        zoom = f"({1.0 + amount:.4f}-{amount:.4f}*in/{last})"
    else:
        zoom = f"(1+{amount:.4f}*in/{last})"
    return (
        "perspective="
        f"x0='W/2-W/(2*{zoom})':y0='H/2-H/(2*{zoom})':"
        f"x1='W/2+W/(2*{zoom})':y1='H/2-H/(2*{zoom})':"
        f"x2='W/2-W/(2*{zoom})':y2='H/2+H/(2*{zoom})':"
        f"x3='W/2+W/(2*{zoom})':y3='H/2+H/(2*{zoom})':"
        "interpolation=cubic:sense=source:eval=frame"
    )


def _still_chain(index: int, still: Still, size: tuple[int, int], fps: float) -> str:
    width, height = size
    chain = (
        f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1"
    )
    motion = _zoom_filter(still, fps)
    if motion:
        chain += f",{motion}"
    return (
        f"{chain},trim=end_frame={still.frames},"
        f"setpts=PTS-STARTPTS[v{index}]"
    )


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
        chains.append(_still_chain(index, still, size, fps))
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
    moving = sum(1 for still in stills if zoom_amount(still, fps) > 0)
    log(
        f"Render exacto en una pasada: {len(stills)} imágenes · "
        f"{total_frames} frames · {total_seconds:.2f} s"
        + (f" · {moving} con zoom" if moving else "")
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


def render(
    stills: Sequence[Still],
    audio: Path,
    out: Path,
    fps: float,
    size: tuple[int, int],
    on_pct: Pct | None = None,
    log: Log | None = None,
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

    # Limpia restos de los renders antiguos por segmentos.
    shutil.rmtree(out.parent / "segments", ignore_errors=True)

    result = _render_exact(stills, audio, out, fps, size, on_pct, log, overlay)
    if not result.exists() or result.stat().st_size == 0:
        raise MediaFailed("el vídeo final no se ha creado")
    return result
