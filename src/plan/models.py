"""Modelos del proyecto: transcript, zones, slots, prompts y SEO."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any


# ------------------------------------------------------------------ reglas
MIN_SHOT_SECONDS = 0.8   # por debajo, el ojo ve un parpadeo
MAX_SHOT_SECONDS = 8.0   # por encima, la imagen se queda muerta
EFFECTS = ("none", "zoom_in", "zoom_out")   # movimiento de cámara por escena


@dataclass
class ZoneRule:
    start: float
    end: float | None
    minimum: float
    maximum: float
    allowed: tuple[float, ...] = ()

    def contains(self, moment: float) -> bool:
        return moment >= self.start and (self.end is None or moment < self.end)

    @property
    def label(self) -> str:
        if self.end is None:
            return f"{self.start:g}s+"
        return f"{self.start:g}s-{self.end:g}s"

    def preferred(self) -> float:
        values = self.values()
        return values[len(values) // 2]

    def values(self) -> tuple[float, ...]:
        """Duraciones exactas permitidas en este tramo."""
        if self.allowed:
            return tuple(sorted({float(value) for value in self.allowed}))
        if self.maximum > 0:
            low = int(math.ceil(self.minimum))
            high = int(math.floor(self.maximum))
            if high >= low:
                return tuple(float(value) for value in range(low, high + 1))
            return (float(self.minimum), float(self.maximum))
        return (2.0, 3.0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "allowed": list(self.allowed),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ZoneRule":
        zone = cls(
            start=float(data["start"]),
            end=None if data.get("end") is None else float(data["end"]),
            minimum=float(data.get("minimum", 2.0)),
            maximum=float(data.get("maximum", 5.0)),
            allowed=tuple(float(value) for value in data.get("allowed") or ()),
        )
        if not zone.allowed:
            zone.allowed = zone.values()
        return zone


def default_zones() -> list[ZoneRule]:
    """Rangos de referencia; la IA decide el corte exacto dentro de cada uno."""
    return [
        ZoneRule(0.0, 30.0, 1.0, 3.0, (1.0, 2.0, 3.0)),
        ZoneRule(30.0, 120.0, 1.0, 5.0, (1.0, 2.0, 3.0, 4.0, 5.0)),
        ZoneRule(120.0, None, 3.0, 5.0, (3.0, 4.0, 5.0)),
    ]


# Los tramos exactos de la versión anterior (2/3, 2/3/5, 3/4/5). Un proyecto
# guardado con ellos se actualiza a los rangos nuevos al cargarse.
_LEGACY_ZONES: tuple[tuple[float, float | None, tuple[float, ...]], ...] = (
    (0.0, 30.0, (2.0, 3.0)),
    (30.0, 60.0, (2.0, 3.0, 5.0)),
    (60.0, None, (3.0, 4.0, 5.0)),
)


def upgrade_zones(zones: list[ZoneRule]) -> list[ZoneRule]:
    """Cambia los tramos exactos heredados por los rangos nuevos."""
    if len(zones) != len(_LEGACY_ZONES):
        return zones
    for zone, (start, end, allowed) in zip(zones, _LEGACY_ZONES):
        if round(zone.start, 3) != start:
            return zones
        if (zone.end is None) != (end is None):
            return zones
        if end is not None and round(zone.end, 3) != end:
            return zones
        if tuple(round(value, 3) for value in zone.values()) != allowed:
            return zones
    return default_zones()


# -------------------------------------------------------------- transcripción
@dataclass
class Word:
    start: float
    end: float
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {"start": self.start, "end": self.end, "text": self.text}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Word":
        return cls(start=float(data["start"]), end=float(data["end"]), text=str(data.get("text", "")))


@dataclass
class Transcript:
    language: str
    duration: float
    words: list[Word] = field(default_factory=list)
    text: str = ""
    model: str = ""
    cache_key: str = ""
    source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "duration": self.duration,
            "text": self.text,
            "model": self.model,
            "cache_key": self.cache_key,
            "source": self.source,
            "words": [word.to_dict() for word in self.words],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Transcript":
        return cls(
            language=str(data.get("language", "")),
            duration=float(data.get("duration", 0.0)),
            words=[Word.from_dict(item) for item in data.get("words", [])],
            text=str(data.get("text", "")),
            model=str(data.get("model", "")),
            cache_key=str(data.get("cache_key", "")),
            source=str(data.get("source", "")),
        )


# ------------------------------------------------------------------ plan
@dataclass
class Slot:
    id: str
    index: int
    start: float
    end: float
    frames: int
    text: str = ""
    zone: str = ""
    tail: bool = False
    kind: str = ""
    effect: str = "none"   # none | zoom_in | zoom_out

    @property
    def duration(self) -> float:
        return self.end - self.start

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "index": self.index,
            "start": self.start,
            "end": self.end,
            "frames": self.frames,
            "text": self.text,
            "zone": self.zone,
            "tail": self.tail,
            "kind": self.kind,
            "effect": self.effect,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Slot":
        return cls(
            id=str(data["id"]),
            index=int(data.get("index", 0)),
            start=float(data["start"]),
            end=float(data["end"]),
            frames=int(data.get("frames", 0)),
            text=str(data.get("text", "")),
            zone=str(data.get("zone", "")),
            tail=bool(data.get("tail", False)),
            kind=str(data.get("kind", "")),
            effect=str(data.get("effect") or "none"),
        )


@dataclass
class Beat:
    """Un corte propuesto por la IA: palabras `first`..`last` (inclusive)."""

    first: int
    last: int
    kind: str = "scene"
    effect: str = "none"

    def to_dict(self) -> dict[str, Any]:
        return {
            "first": self.first,
            "last": self.last,
            "kind": self.kind,
            "effect": self.effect,
        }


@dataclass
class ImagePrompt:
    slot_id: str
    prompt: str
    batch: int = 0
    fingerprint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "slot_id": self.slot_id,
            "prompt": self.prompt,
            "batch": self.batch,
            "fingerprint": self.fingerprint,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ImagePrompt":
        return cls(
            slot_id=str(data["slot_id"]),
            prompt=str(data.get("prompt", "")),
            batch=int(data.get("batch", 0)),
            fingerprint=str(data.get("fingerprint", "")),
        )


@dataclass
class Phrase:
    """Unidad semántica del guion; la IA le asigna un ritmo."""

    id: str
    start: float
    end: float
    text: str
    pace: str = "normal"  # fast | normal | slow

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "pace": self.pace,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Phrase":
        return cls(
            id=str(data["id"]),
            start=float(data["start"]),
            end=float(data["end"]),
            text=str(data.get("text", "")),
            pace=str(data.get("pace", "normal")),
        )


@dataclass
class Seo:
    title: str = ""
    description: str = ""
    keywords: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"title": self.title, "description": self.description, "keywords": self.keywords}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Seo":
        data = data or {}
        return cls(
            title=str(data.get("title", "")),
            description=str(data.get("description", "")),
            keywords=str(data.get("keywords", "")),
        )


# ---------------------------------------------------------- subtítulos
@dataclass
class SubtitleStyle:
    """Cómo se queman los subtítulos en el vídeo.

    Un campo vacío o `None` significa «lo que diga el preset»: solo se guarda
    lo que el usuario ha cambiado de verdad.
    """

    enabled: bool = False
    mode: str = "karaoke"
    preset: str = "tiktok"
    font_size: int | None = None
    font_color: str = ""
    highlight_color: str = ""
    outline_color: str = ""
    outline_width: int | None = None
    shadow_color: str = ""
    shadow_offset: int | None = None
    highlight_size: int | None = None   # None = sin efecto pop
    uppercase: bool = False
    max_lines: int | None = None
    words_per_line: int | None = None
    words_per_chunk: int | None = None
    position: str = ""
    margin_x: int | None = None
    margin_y: int | None = None
    export_srt: bool = False

    def copy(self) -> "SubtitleStyle":
        return replace(self)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "mode": self.mode,
            "preset": self.preset,
            "font_size": self.font_size,
            "font_color": self.font_color,
            "highlight_color": self.highlight_color,
            "outline_color": self.outline_color,
            "outline_width": self.outline_width,
            "shadow_color": self.shadow_color,
            "shadow_offset": self.shadow_offset,
            "highlight_size": self.highlight_size,
            "uppercase": self.uppercase,
            "max_lines": self.max_lines,
            "words_per_line": self.words_per_line,
            "words_per_chunk": self.words_per_chunk,
            "position": self.position,
            "margin_x": self.margin_x,
            "margin_y": self.margin_y,
            "export_srt": self.export_srt,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "SubtitleStyle":
        data = data or {}
        return cls(
            enabled=bool(data.get("enabled", False)),
            mode=str(data.get("mode") or "karaoke"),
            preset=str(data.get("preset") or "tiktok"),
            font_size=_opt_int(data.get("font_size")),
            font_color=str(data.get("font_color") or ""),
            highlight_color=str(data.get("highlight_color") or ""),
            outline_color=str(data.get("outline_color") or ""),
            outline_width=_opt_int(data.get("outline_width")),
            shadow_color=str(data.get("shadow_color") or ""),
            shadow_offset=_opt_int(data.get("shadow_offset")),
            highlight_size=_opt_int(data.get("highlight_size")),
            uppercase=bool(data.get("uppercase", False)),
            max_lines=_opt_int(data.get("max_lines")),
            words_per_line=_opt_int(data.get("words_per_line")),
            words_per_chunk=_opt_int(data.get("words_per_chunk")),
            position=str(data.get("position") or ""),
            margin_x=_opt_int(data.get("margin_x")),
            margin_y=_opt_int(data.get("margin_y")),
            export_srt=bool(data.get("export_srt", False)),
        )


def _opt_int(value: Any) -> int | None:
    """Convierte un número opcional; vacío o ilegible cuentan como «sin fijar»."""
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------- proyecto
@dataclass
class Project:
    work_dir: Path
    input_path: Path
    reference_image: Path | None = None
    use_character: bool = True
    style_images: list[Path] = field(default_factory=list)
    language: str = ""
    fps: float = 60.0
    aspect: str = "16:9"
    width: int = 1920
    height: int = 1080
    whisper_model: str = "small"
    provider: str = "openai"
    llm_model: str = ""
    style: str = ""
    video_title: str = ""
    channel_prompt: str = ""
    video_info: str = ""
    base_prompt: str = ""
    base_pattern: str = ""
    base_key: str = ""      # huella de referencia/estilo/idioma que produjo base_pattern
    batch_size: int = 20
    zones: list[ZoneRule] = field(default_factory=default_zones)
    slots: list[Slot] = field(default_factory=list)
    prompts: list[ImagePrompt] = field(default_factory=list)
    phrases: list[Phrase] = field(default_factory=list)
    rhythm_key: str = ""
    plan_source: str = ""   # "ai" si el guion lo cortó la IA, "local" si fue el planificador
    seo: Seo = field(default_factory=Seo)
    subtitles: SubtitleStyle = field(default_factory=SubtitleStyle)

    # ------------------------------------------------------------- rutas
    @property
    def project_path(self) -> Path:
        return self.work_dir / "project.json"

    @property
    def audio_path(self) -> Path:
        return self.work_dir / "audio.wav"

    @property
    def transcript_path(self) -> Path:
        return self.work_dir / "transcript.json"

    @property
    def images_dir(self) -> Path:
        return self.work_dir / "images"

    @property
    def video_path(self) -> Path:
        return self.work_dir / "video.mp4"

    @property
    def srt_path(self) -> Path:
        return self.work_dir / "video.srt"

    @property
    def zip_path(self) -> Path:
        return self.work_dir / "images.zip"

    @property
    def seo_path(self) -> Path:
        return self.work_dir / "seo.txt"

    def image_path(self, slot: Slot) -> Path:
        return self.images_dir / f"{slot.id}.png"

    def zone_for(self, moment: float) -> ZoneRule:
        for zone in self.zones:
            if zone.contains(moment):
                return zone
        return self.zones[-1] if self.zones else ZoneRule(0.0, None, 2.0, 5.0)

    # ------------------------------------------------------------- json
    def _store_path(self, path: Path | None) -> str:
        """Ruta relativa al proyecto cuando vive dentro; si no, absoluta."""
        if not path:
            return ""
        candidate = Path(path).expanduser()
        try:
            return candidate.resolve().relative_to(self.work_dir.resolve()).as_posix()
        except (ValueError, OSError):
            return str(candidate)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 13,
            "input_path": self._store_path(self.input_path),
            "reference_image": self._store_path(self.reference_image),
            "use_character": self.use_character,
            "style_images": [self._store_path(path) for path in self.style_images],
            "language": self.language,
            "fps": self.fps,
            "aspect": self.aspect,
            "width": self.width,
            "height": self.height,
            "whisper_model": self.whisper_model,
            "provider": self.provider,
            "llm_model": self.llm_model,
            "style": self.style,
            "video_title": self.video_title,
            "channel_prompt": self.channel_prompt,
            "video_info": self.video_info,
            "base_prompt": self.base_prompt,
            "base_pattern": self.base_pattern,
            "base_key": self.base_key,
            "batch_size": self.batch_size,
            "zones": [zone.to_dict() for zone in self.zones],
            "slots": [slot.to_dict() for slot in self.slots],
            "prompts": [prompt.to_dict() for prompt in self.prompts],
            "phrases": [phrase.to_dict() for phrase in self.phrases],
            "rhythm_key": self.rhythm_key,
            "plan_source": self.plan_source,
            "seo": self.seo.to_dict(),
            "subtitles": self.subtitles.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Project":
        work_dir = Path(str(data.get("work_dir") or ".")).expanduser().absolute()
        reference = str(data.get("reference_image") or "").strip()
        styles = [
            Path(str(item)).expanduser()
            for item in data.get("style_images") or []
            if str(item).strip()
        ]
        # El modo «sin IA» ya no existe en la app: los proyectos viejos pasan a OpenAI.
        provider = str(data.get("provider", "openai"))
        if provider == "template":
            provider = "openai"
        return cls(
            work_dir=work_dir,
            input_path=Path(str(data.get("input_path") or "")).expanduser(),
            reference_image=Path(reference).expanduser() if reference else None,
            use_character=bool(data.get("use_character", True)),
            style_images=styles,
            language=str(data.get("language", "")),
            fps=float(data.get("fps", 60.0)),
            aspect=str(data.get("aspect", "16:9")),
            width=int(data.get("width", 1920)),
            height=int(data.get("height", 1080)),
            whisper_model=str(data.get("whisper_model", "small")),
            provider=provider,
            llm_model=str(data.get("llm_model", "")),
            style=str(data.get("style", "")),
            video_title=str(data.get("video_title", "")),
            channel_prompt=str(data.get("channel_prompt", "")),
            video_info=str(data.get("video_info", "")),
            base_prompt=str(data.get("base_prompt", "")),
            base_pattern=str(data.get("base_pattern", "")),
            base_key=str(data.get("base_key", "")),
            batch_size=int(data.get("batch_size", 20)),
            zones=upgrade_zones(
                [ZoneRule.from_dict(zone) for zone in data.get("zones") or []]
            )
            or default_zones(),
            slots=[Slot.from_dict(slot) for slot in data.get("slots", [])],
            prompts=[ImagePrompt.from_dict(prompt) for prompt in data.get("prompts", [])],
            phrases=[Phrase.from_dict(phrase) for phrase in data.get("phrases", [])],
            rhythm_key=str(data.get("rhythm_key", "")),
            plan_source=str(data.get("plan_source", "")),
            seo=Seo.from_dict(data.get("seo")),
            subtitles=SubtitleStyle.from_dict(data.get("subtitles")),
        )
