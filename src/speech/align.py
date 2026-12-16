"""Alineación forzada de palabras con WhisperX.

WhisperX usa un modelo wav2vec2 para ajustar el inicio y el fin de cada palabra
a la señal de voz. Aquí solo se usa esa parte: la transcripción sigue siendo
faster-whisper. Si WhisperX no está instalado o falla, el llamador conserva los
timestamps de faster-whisper.
"""

from __future__ import annotations

import difflib
import importlib.util
import math
import os
import re
from pathlib import Path
from typing import Any, Callable, Sequence

ALIGNMENT_VERSION = "whisperx-v2"
MAX_WORD_SHIFT_SECONDS = 2.0
MAX_WORD_SECONDS = 10.0
Log = Callable[[str], None]


def available() -> bool:
    return importlib.util.find_spec("whisperx") is not None


def cache_suffix() -> str:
    """Cambia la clave de caché cuando se activa o desactiva la alineación."""
    return ALIGNMENT_VERSION if available() else "words"


def align_words(
    segments: Sequence[dict[str, Any]],
    audio_path: Path,
    language: str,
    device: str,
    original: Sequence[dict[str, Any]],
    log: Log,
) -> list[dict[str, Any]] | None:
    """Devuelve las palabras originales con start/end alineados, o None."""
    if not segments or not original:
        return None
    if not available():
        log("Aviso: WhisperX no está instalado; uso los timestamps de faster-whisper.")
        return None
    try:
        import whisperx
    except Exception as exc:  # noqa: BLE001
        log(
            f"Aviso: WhisperX no se pudo importar ({exc}). "
            "Uso los timestamps de faster-whisper."
        )
        return None

    language = (language or "en").strip()
    model_name = os.environ.get("FLOWBOT_ALIGN_MODEL", "").strip() or None
    try:
        log("Cargando el modelo de alineación de WhisperX (la primera vez lo descarga)…")
        audio = whisperx.load_audio(str(audio_path))
        kwargs = {"model_name": model_name} if model_name else {}
        _use_local_nltk()
        model_a, metadata = whisperx.load_align_model(
            language_code=language, device=device, **kwargs
        )
        log("Alineando palabras con WhisperX…")
        result = whisperx.align(
            list(segments),
            model_a,
            metadata,
            audio,
            device,
            return_char_alignments=False,
        )
    except Exception as exc:  # noqa: BLE001
        log(
            f"Aviso: la alineación WhisperX falló ({exc}). "
            "Uso los timestamps de faster-whisper."
        )
        return None

    aligned = [
        word
        for segment in result.get("segments", [])
        for word in segment.get("words", [])
    ]
    if not aligned:
        log("Aviso: WhisperX no devolvió palabras alineadas.")
        return None

    merged = merge_timings(original, aligned)
    if merged is None:
        log("Aviso: no pude emparejar las palabras alineadas.")
        return None
    problem = validate_words(merged)
    if problem:
        log(f"Aviso: alineación descartada ({problem}); uso los tiempos de faster-whisper.")
        return None

    shifts = [
        abs(float(new["start"]) - float(old["start"]))
        for old, new in zip(original, merged)
        if "start" in old and "start" in new
    ]
    mean = sum(shifts) / len(shifts) if shifts else 0.0
    log(
        f"WhisperX: {len(merged)} palabras alineadas · "
        f"desplazamiento medio {mean:.3f} s."
    )
    return merged


def merge_timings(
    original: Sequence[dict[str, Any]],
    aligned: Sequence[dict[str, Any]],
) -> list[dict[str, Any]] | None:
    """Conserva el texto/puntuación original y toma start/end de WhisperX.

    WhisperX y faster-whisper tokenizan distinto (por ejemplo `autism-linked`
    frente a `autism` + `-linked`). El emparejamiento es monótono: una palabra
    solo puede tomar el tiempo de la palabra alineada equivalente en esa
    posición, nunca el de una repetición lejana. Las que no tienen equivalente
    conservan el tiempo de faster-whisper y el resultado se fuerza a ser
    creciente para que un corte no pueda saltar atrás en el audio.
    """
    if not original or not aligned:
        return None

    pairs = _match_monotonic(original, aligned)
    if not pairs:
        return None

    result: list[dict[str, Any]] = []
    previous_end = 0.0
    for old, new in pairs:
        start, end = _choose_times(old, new)
        start = max(0.0, start)
        if start < previous_end:
            start = previous_end
        end = max(start, end)
        result.append(
            {
                "start": start,
                "end": end,
                "text": str(old.get("text", "")).strip(),
            }
        )
        previous_end = end
    return result


def _match_monotonic(
    original: Sequence[dict[str, Any]],
    aligned: Sequence[dict[str, Any]],
) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
    """Empareja por bloques iguales en orden, sin buscar más allá del bloque."""
    old_keys = [
        _normalise(item.get("text", "")) or f"\0orig{index}"
        for index, item in enumerate(original)
    ]
    new_keys = [
        _normalise(item.get("word") or item.get("text") or "") or f"\0align{index}"
        for index, item in enumerate(aligned)
    ]
    matcher = difflib.SequenceMatcher(None, old_keys, new_keys, autojunk=False)
    matches: list[dict[str, Any] | None] = [None] * len(original)
    for tag, old_start, old_end, new_start, _new_end in matcher.get_opcodes():
        if tag != "equal":
            continue
        for offset in range(old_end - old_start):
            matches[old_start + offset] = aligned[new_start + offset]
    return list(zip(original, matches))


def _choose_times(
    old: dict[str, Any],
    new: dict[str, Any] | None,
) -> tuple[float, float]:
    """Usa el tiempo alineado si es válido y cercano; si no, el original."""
    old_start = _time(old, "start")
    old_end = max(old_start, _time(old, "end"))
    if new is None:
        return old_start, old_end
    start = _time(new, "start")
    end = _time(new, "end")
    if not (math.isfinite(start) and math.isfinite(end)):
        return old_start, old_end
    if end < start:
        return old_start, old_end
    if abs(start - old_start) > MAX_WORD_SHIFT_SECONDS:
        return old_start, old_end
    if abs(end - old_end) > MAX_WORD_SHIFT_SECONDS:
        return old_start, old_end
    return start, end


def validate_words(
    words: Sequence[dict[str, Any]],
    duration: float | None = None,
) -> str | None:
    """Devuelve el motivo si los tiempos no son utilizables, o None si son válidos."""
    if not words:
        return "no hay palabras con tiempos"
    previous_start = -1.0
    for index, word in enumerate(words, start=1):
        try:
            start = float(_word_value(word, "start"))
            end = float(_word_value(word, "end"))
        except (KeyError, TypeError, ValueError):
            return f"la palabra {index} no tiene tiempos numéricos"
        if not (math.isfinite(start) and math.isfinite(end)):
            return f"la palabra {index} tiene tiempos no finitos"
        if start < -1e-6 or end + 1e-6 < start:
            return f"la palabra {index} tiene un intervalo inválido ({start:.3f}-{end:.3f})"
        if start + 1e-4 < previous_start:
            return (
                f"la palabra {index} retrocede en el tiempo "
                f"({previous_start:.3f} → {start:.3f})"
            )
        if end - start > MAX_WORD_SECONDS:
            return f"la palabra {index} dura demasiado ({end - start:.1f} s)"
        if duration is not None and duration > 0:
            if start > duration + 0.25 or end > duration + 0.25:
                return (
                    f"la palabra {index} cae fuera del audio "
                    f"({end:.3f} s > {duration:.3f} s)"
                )
        previous_start = start
    return None


def _word_value(word: Any, key: str) -> Any:
    """Lee un campo de un dict o de un dataclass (`Word`)."""
    if isinstance(word, dict):
        return word.get(key)
    return getattr(word, key, None)


def _time(word: dict[str, Any], key: str) -> float:
    try:
        return float(word[key])
    except (KeyError, TypeError, ValueError):
        return 0.0


def _normalise(text: Any) -> str:
    return re.sub(r"[\W_]+", "", str(text)).casefold()


def _use_local_nltk() -> None:
    """WhisperX usa nltk.sent_tokenize; dejamos punkt/punkt_tab dentro del repo."""
    try:
        import nltk
    except Exception:  # noqa: BLE001
        return
    local = Path(__file__).resolve().parents[2] / "tools" / "nltk_data"
    if local.is_dir() and str(local) not in nltk.data.path:
        nltk.data.path.insert(0, str(local))
