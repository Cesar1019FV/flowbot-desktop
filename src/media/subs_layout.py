"""Reparto de los subtítulos en pantalla: palabras → estados con coordenadas.

Puerto de KillerSubtitles (`layout.py`, MIT, Glen Rhodes) adaptado al plan de
FlowBot: aquí las palabras llegan de `transcript.json`, no de la API, y los
estados se recortan contra la duración exacta del vídeo.

Un `SubState` es una foto fija del subtítulo: qué palabras se ven, dónde y
cuál está resaltada. El tiempo lo pone el código, nunca un LLM.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from PIL import ImageFont

import config
from plan.models import SubtitleStyle, Word

POSITION_ANCHORS: dict[str, float] = {
    "top": 0.10,
    "upper": 0.25,
    "center": 0.50,
    "lower": 0.75,
    "bottom": 0.90,
}


@dataclass
class SubWord:
    """Una palabra ya colocada en el lienzo."""

    text: str
    x: int
    y: int
    current: bool = False


@dataclass
class SubState:
    """Fotograma de subtítulo: palabras visibles y cuánto dura."""

    words: list[SubWord]
    start: float
    end: float


@dataclass
class Resolved:
    """Estilo de subtítulos con todos sus valores ya resueltos a píxeles."""

    font_path: Path
    font_size: int
    highlight_size: int
    font_color: str
    highlight_color: str
    outline_color: str
    outline_width: int
    shadow_color: str
    shadow_offset: int
    uppercase: bool
    max_lines: int
    words_per_line: int
    words_per_chunk: int
    position: str
    margin_x: int
    margin_y: int
    mode: str


def resolve(style: SubtitleStyle, width: int, height: int) -> Resolved:
    """Aplica el preset y completa con píxeles lo que el usuario no ha fijado."""
    base = config.SUBTITLE_PRESETS.get(style.preset) or config.SUBTITLE_PRESETS["tiktok"]

    def pick(value: object, key: str, default: object) -> object:
        if value is None or value == "":
            return base.get(key, default)
        return value

    font_size = style.font_size
    if not font_size or font_size <= 0:
        font_size = int(height * float(base["font_size_frac"]))

    margin_x = style.margin_x
    if margin_x is None:
        margin_x = int(width * float(base["margin_x_frac"]))
    margin_x = max(0, min(int(margin_x), width // 3))

    margin_y = style.margin_y
    if margin_y is None:
        margin_y = int(height * float(base["margin_y_frac"]))
    margin_y = max(0, min(int(margin_y), height // 3))

    highlight = style.highlight_size or 0
    if highlight <= font_size:
        highlight = 0

    mode = style.mode if style.mode in config.SUBTITLE_MODES else "karaoke"
    position = str(pick(style.position, "position", "lower"))
    if position not in POSITION_ANCHORS:
        position = "lower"

    return Resolved(
        font_path=Path(config.SUBTITLE_FONT),
        font_size=int(font_size),
        highlight_size=int(highlight),
        font_color=str(pick(style.font_color, "font_color", "#FFFFFF")),
        highlight_color=str(pick(style.highlight_color, "highlight_color", "#FFD700")),
        outline_color=str(pick(style.outline_color, "outline_color", "#000000")),
        outline_width=max(0, int(pick(style.outline_width, "outline_width", 5))),
        shadow_color=str(pick(style.shadow_color, "shadow_color", "#000000")),
        shadow_offset=max(0, int(pick(style.shadow_offset, "shadow_offset", 2))),
        uppercase=bool(style.uppercase),
        max_lines=max(1, int(pick(style.max_lines, "max_lines", 3))),
        words_per_line=max(0, int(pick(style.words_per_line, "words_per_line", 0))),
        words_per_chunk=max(1, int(pick(style.words_per_chunk, "words_per_chunk", 3))),
        position=position,
        margin_x=margin_x,
        margin_y=margin_y,
        mode=mode,
    )


class Layout:
    """Mide con la fuente real, envuelve líneas y coloca cada palabra."""

    def __init__(self, size: tuple[int, int], style: Resolved) -> None:
        self.width, self.height = size
        self.style = style
        self.font = ImageFont.truetype(str(style.font_path), style.font_size)
        highlight = style.highlight_size or style.font_size
        self.highlight_font = ImageFont.truetype(str(style.font_path), highlight)
        self.space = self.font.getlength(" ")
        self.area_x = style.margin_x
        self.area_width = max(1, self.width - 2 * style.margin_x)
        self.anchor_y = int(self.height * POSITION_ANCHORS.get(style.position, 0.75))

    # ------------------------------------------------------------- público
    def states(self, words: Sequence[Word], duration: float) -> list[SubState]:
        """Estados ordenados y recortados a la duración exacta del vídeo."""
        if not words:
            return []
        prepared = [
            Word(start=word.start, end=word.end,
                 text=word.text.upper() if self.style.uppercase else word.text)
            for word in words
        ]
        if self.style.mode == "word":
            states = self._word(prepared)
        elif self.style.mode == "chunk":
            states = self._chunk(prepared)
        else:
            states = self._karaoke(prepared)
        return normalise(states, duration)

    # ---------------------------------------------------------------- modos
    def _karaoke(self, words: Sequence[Word]) -> list[SubState]:
        states: list[SubState] = []
        for page in self._paginate(words):
            total_lines = len(self._wrap(page))
            for index, word in enumerate(page):
                visible = self._wrap(page[: index + 1])
                end = page[index + 1].start if index + 1 < len(page) else word.end
                states.append(
                    SubState(
                        words=self._place(visible, index, total_lines),
                        start=word.start,
                        end=end,
                    )
                )
        return states

    def _word(self, words: Sequence[Word]) -> list[SubState]:
        return [
            SubState(
                words=[self._centre(word.text)],
                start=word.start,
                end=word.end,
            )
            for word in words
        ]

    def _chunk(self, words: Sequence[Word]) -> list[SubState]:
        size = max(1, self.style.words_per_chunk)
        states: list[SubState] = []
        for start in range(0, len(words), size):
            chunk = list(words[start : start + size])
            lines = self._wrap(chunk)
            for index, word in enumerate(chunk):
                end = chunk[index + 1].start if index + 1 < len(chunk) else chunk[-1].end
                states.append(
                    SubState(
                        words=self._place(lines, index, len(lines)),
                        start=word.start,
                        end=end,
                    )
                )
        return states

    # -------------------------------------------------------------- líneas
    def _paginate(self, words: Sequence[Word]) -> list[list[Word]]:
        """Corta el texto en páginas de `max_lines` líneas."""
        lines = self._wrap(words)
        limit = max(1, self.style.max_lines)
        pages: list[list[Word]] = []
        for start in range(0, len(lines), limit):
            pages.append([word for line in lines[start : start + limit] for word in line])
        return pages

    def _wrap(self, words: Sequence[Word]) -> list[list[Word]]:
        if self.style.words_per_line > 0:
            return _fixed(words, self.style.words_per_line)
        return self._greedy(words)

    def _greedy(self, words: Sequence[Word]) -> list[list[Word]]:
        lines: list[list[Word]] = []
        current: list[Word] = []
        used = 0.0
        for word in words:
            width = self._slot(word.text)
            needed = width + (self.space if current else 0)
            if current and used + needed > self.area_width * 0.95:
                lines.append(current)
                current = [word]
                used = width
            else:
                current.append(word)
                used += needed
        if current:
            lines.append(current)
        return lines

    # ---------------------------------------------------------- posición
    def _place(
        self,
        lines: Sequence[Sequence[Word]],
        current: int | None,
        total_lines: int,
    ) -> list[SubWord]:
        height = self._line_height()
        block = max(total_lines, len(lines)) * height
        if self.style.position == "top":
            top = self.style.margin_y
        elif self.style.position == "bottom":
            top = self.height - self.style.margin_y - block
        else:
            top = self.anchor_y - block // 2
        top = max(0, min(top, self.height - block))

        rendered: list[SubWord] = []
        index = 0
        for row, line in enumerate(lines):
            width = sum(self._slot(word.text) for word in line)
            width += self.space * max(0, len(line) - 1)
            x = self.area_x + int((self.area_width - width) / 2)
            y = top + row * height + self._vertical_padding()
            for word in line:
                normal = self.font.getlength(word.text)
                slot = self._slot(word.text)
                is_current = current is not None and index == current
                rendered.append(
                    SubWord(
                        text=word.text,
                        x=int(x + (slot - normal) / 2),
                        y=int(y),
                        current=is_current,
                    )
                )
                x += slot + self.space
                index += 1
        return rendered

    def _centre(self, text: str) -> SubWord:
        width = self.font.getlength(text)
        box = self.font.getbbox(text)
        big = self.highlight_font.getbbox(text)
        tall = max(box[3] - box[1], big[3] - big[1])
        padding = self._vertical_padding()
        x = self.area_x + int((self.area_width - width) / 2)
        if self.style.position == "top":
            y = self.style.margin_y + padding
        elif self.style.position == "bottom":
            y = self.height - self.style.margin_y - tall + padding
        else:
            y = self.anchor_y - tall // 2 + padding
        y = max(padding, min(y, self.height - tall + padding))
        return SubWord(text=text, x=int(x), y=int(y), current=True)

    # ---------------------------------------------------------- métricas
    def _line_height(self) -> int:
        normal = self.font.getbbox("Ayg|")
        big = self.highlight_font.getbbox("Ayg|")
        raw = max(normal[3] - normal[1], big[3] - big[1])
        return int(raw * 1.35)

    def _slot(self, text: str) -> float:
        """Hueco que reserva la palabra: el de su tamaño resaltado."""
        return max(self.font.getlength(text), self.highlight_font.getlength(text))

    def _vertical_padding(self) -> int:
        normal = self.font.getmetrics()
        big = self.highlight_font.getmetrics()
        return max(0, ((big[0] + big[1]) - (normal[0] + normal[1])) // 2)


def _fixed(words: Sequence[Word], size: int) -> list[list[Word]]:
    return [list(words[start : start + size]) for start in range(0, len(words), size)]


def normalise(states: Sequence[SubState], duration: float) -> list[SubState]:
    """Ordena, recorta a la duración y elimina solapes entre estados."""
    if duration <= 0:
        return []
    ordered = sorted(states, key=lambda state: state.start)
    clean: list[SubState] = []
    for index, state in enumerate(ordered):
        start = max(0.0, state.start)
        end = min(duration, state.end)
        if index + 1 < len(ordered):
            end = min(end, max(0.0, ordered[index + 1].start))
        if end <= start:
            continue
        clean.append(SubState(words=state.words, start=start, end=end))
    return clean
