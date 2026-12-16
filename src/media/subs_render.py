"""Pinta los subtítulos y prepara el overlay que se quema con ffmpeg.

Puerto de KillerSubtitles (`renderer.py` + `compositor.py`, MIT, Glen Rhodes).
Aquí solo hay dibujo de texto y listas de concat: nada de subprocess (eso vive
en `media/ffmpeg.py`) ni de hilos.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from PIL import Image, ImageDraw

import config
from errors import MediaFailed, StopRequested
from media.subs_layout import Layout, Resolved, SubState, resolve
from plan.models import SubtitleStyle, Word

Pct = Callable[[int, int], None]

BLANK_NAME = "blank.png"


def _rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    raw = (hex_color or "#FFFFFF").lstrip("#")
    if len(raw) != 6:
        raw = "FFFFFF"
    try:
        red, green, blue = (int(raw[index : index + 2], 16) for index in (0, 2, 4))
    except ValueError:
        red = green = blue = 255
    return (red, green, blue, alpha)


class Painter:
    """Dibuja un estado de subtítulo sobre un lienzo transparente."""

    def __init__(self, size: tuple[int, int], style: Resolved) -> None:
        self.size = size
        self.style = style
        layout = Layout(size, style)
        self.font = layout.font
        self.big = layout.highlight_font
        self.font_color = _rgba(style.font_color)
        self.highlight_color = _rgba(style.highlight_color)
        self.outline_color = _rgba(style.outline_color)
        self.shadow_color = _rgba(style.shadow_color, alpha=160)

    def image(self, state: SubState) -> Image.Image:
        canvas = Image.new("RGBA", self.size, (0, 0, 0, 0))
        if not state.words:
            return canvas
        draw = ImageDraw.Draw(canvas)
        for word in state.words:
            fill = self.highlight_color if word.current else self.font_color
            self._draw(draw, word.text, word.x, word.y, word.current, fill)
        return canvas

    def _draw(
        self,
        draw: ImageDraw.ImageDraw,
        text: str,
        x: int,
        y: int,
        current: bool,
        fill: tuple[int, int, int, int],
    ) -> None:
        style = self.style
        big = current and style.highlight_size > 0
        font = self.big if big else self.font
        if big:
            normal_asc, normal_desc = self.font.getmetrics()
            big_asc, big_desc = self.big.getmetrics()
            y -= ((big_asc + big_desc) - (normal_asc + normal_desc)) // 2
            x -= int((self.big.getlength(text) - self.font.getlength(text)) / 2)

        if style.shadow_offset > 0:
            draw.text(
                (x + style.shadow_offset, y + style.shadow_offset),
                text,
                font=font,
                fill=self.shadow_color,
                stroke_width=style.outline_width,
                stroke_fill=self.shadow_color,
            )
        draw.text(
            (x, y),
            text,
            font=font,
            fill=fill,
            stroke_width=style.outline_width,
            stroke_fill=self.outline_color,
        )


def render_states(
    states: Sequence[SubState],
    style: Resolved,
    size: tuple[int, int],
    folder: Path,
    stop: object | None = None,
    on_progress: Pct | None = None,
) -> list[Path]:
    """Un PNG por estado en `folder`. Comprueba la parada cada 25 imágenes."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    painter = Painter(size, style)
    paths: list[Path] = []
    total = len(states)
    for index, state in enumerate(states, start=1):
        if stop is not None and getattr(stop, "is_set", lambda: False)() and index % 25 == 1:
            raise StopRequested()
        path = folder / f"sub_{index:05d}.png"
        painter.image(state).save(path, "PNG", optimize=False)
        paths.append(path)
        if on_progress and (index % 10 == 0 or index == total):
            on_progress(index, total)
    return paths


def blank_png(folder: Path, size: tuple[int, int]) -> Path:
    """PNG transparente que rellena los silencios del concat."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / BLANK_NAME
    if not path.exists():
        Image.new("RGBA", size, (0, 0, 0, 0)).save(path, "PNG")
    return path


GAP_GLUE = 0.25   # huecos más cortos que esto se pegan al estado anterior


def overlay_list(
    path: Path,
    states: Sequence[SubState],
    pngs: Sequence[Path],
    duration: float,
    blank: Path,
) -> Path:
    """Lista del demuxer concat: cada PNG con su duración exacta.

    Los huecos cortos (respiración entre palabras) se pegan al estado anterior
    para que el texto no parpadee; los silencios de verdad los rellena una
    imagen transparente. El último tramo cubre lo que quede hasta el final.
    """
    states, pngs = _glued(states, pngs)
    lines: list[str] = []
    cursor = 0.0
    for state, png in zip(states, pngs):
        gap = state.start - cursor
        if gap > 0:
            lines.append(f"file '{_escape(blank)}'")
            lines.append(f"duration {gap:.6f}")
        lines.append(f"file '{_escape(png)}'")
        lines.append(f"duration {max(0.0, state.end - state.start):.6f}")
        cursor = state.end

    remaining = duration - cursor
    if remaining > 0:
        lines.append(f"file '{_escape(blank)}'")
        lines.append(f"duration {remaining:.6f}")
    lines.append(f"file '{_escape(blank)}'")
    path = Path(path)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _glued(
    states: Sequence[SubState],
    pngs: Sequence[Path],
) -> tuple[list[SubState], list[Path]]:
    """Estira cada estado hasta la palabra siguiente cuando el hueco es mínimo."""
    glued: list[SubState] = []
    kept: list[Path] = []
    for state, png in zip(states, pngs):
        if glued:
            previous = glued[-1]
            gap = state.start - previous.end
            if 0 < gap <= GAP_GLUE:
                glued[-1] = SubState(
                    words=previous.words, start=previous.start, end=state.start
                )
        glued.append(state)
        kept.append(png)
    return glued, kept


def write_srt(words: Sequence[Word], path: Path) -> Path:
    """SRT sencillo para subir el vídeo con subtítulos a YouTube."""
    blocks: list[str] = []
    size = max(1, config.SRT_WORDS_PER_BLOCK)
    number = 0
    for index in range(0, len(words), size):
        chunk = list(words[index : index + size])
        if not chunk:
            continue
        number += 1
        blocks.append(str(number))
        blocks.append(f"{_stamp(chunk[0].start)} --> {_stamp(chunk[-1].end)}")
        blocks.append(" ".join(word.text for word in chunk))
        blocks.append("")
    path = Path(path)
    path.write_text("\n".join(blocks), encoding="utf-8")
    return path


def _stamp(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    hours, rest = divmod(int(seconds), 3600)
    minutes, whole = divmod(rest, 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    if millis == 1000:
        millis = 999
    return f"{hours:02d}:{minutes:02d}:{whole:02d},{millis:03d}"


def _escape(path: Path) -> str:
    return str(path).replace("\\", "/").replace("'", "'\\''")


# ------------------------------------------------------------------ muestra
@dataclass
class Sample:
    """Fotograma de muestra: sirve para elegir el tipo de subtítulo."""

    path: Path
    label: str
    mode: str
    pop: bool = False


def preview(
    background: Path | None,
    words: Sequence[Word],
    style: SubtitleStyle,
    size: tuple[int, int],
    at: float,
) -> list[Sample]:
    """Cuatro fotos del mismo momento, una por tipo de subtítulo."""
    folder = config.PREVIEW_DIR
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    if not words:
        raise MediaFailed("la transcripción no tiene palabras para la muestra")

    window = _window(words, at)
    base = resolve(style, *size)
    pop_size = int(base.font_size * config.SUBTITLE_POP_FACTOR)
    variants = [
        ("Karaoke", style.copy(), False),
        ("Palabra a palabra", _with(style, mode="word"), False),
        ("Bloque de 3", _with(style, mode="chunk", words_per_chunk=3), False),
        ("Karaoke con pop", _with(style, mode="karaoke", uppercase=True,
                                  highlight_size=pop_size), True),
    ]

    canvas = _background(background, size)
    samples: list[Sample] = []
    for number, (label, variant, pop) in enumerate(variants, start=1):
        resolved = resolve(variant, *size)
        states = Layout(size, resolved).states(window, float("inf"))
        if not states:
            continue
        if resolved.mode == "word":
            # Una palabra corta («a», «to») no enseña nada: se elige la más larga.
            state = max(states, key=lambda item: len(item.words[0].text))
        else:
            state = states[min(len(states) // 2, len(states) - 1)]
        image = Painter(size, resolved).image(state)
        merged = Image.alpha_composite(canvas.copy(), image).convert("RGB")
        path = folder / f"muestra_{number}_{resolved.mode}.png"
        merged.save(path, "PNG")
        samples.append(Sample(path=path, label=label, mode=resolved.mode, pop=pop))
    return samples


def _with(style: SubtitleStyle, **changes: object) -> SubtitleStyle:
    variant = style.copy()
    for key, value in changes.items():
        setattr(variant, key, value)
    variant.enabled = True
    return variant


def _window(words: Sequence[Word], at: float, count: int = 14) -> list[Word]:
    """Palabras alrededor del momento pedido: una frase completa si se puede."""
    ordered = list(words)
    center = 0
    for index, word in enumerate(ordered):
        if word.start <= at:
            center = index
    start = max(0, center - count // 3)
    return ordered[start : start + count]


def _background(background: Path | None, size: tuple[int, int]) -> Image.Image:
    width, height = size
    if background and Path(background).is_file():
        try:
            with Image.open(background) as source:
                return source.convert("RGB").resize((width, height), Image.LANCZOS).convert("RGBA")
        except OSError:
            pass
    canvas = Image.new("RGBA", (width, height), (15, 23, 42, 255))
    draw = ImageDraw.Draw(canvas)
    for line in range(height):
        shade = int(15 + (line / max(1, height)) * 30)
        draw.line(((0, line), (width, line)), fill=(shade, shade + 8, shade + 25, 255))
    return canvas
