"""Alineación forzada de palabras con WhisperX.

WhisperX usa un modelo wav2vec2 para ajustar el inicio y el fin de cada palabra
a la señal de voz. Aquí solo se usa esa parte: la transcripción sigue siendo
faster-whisper. Si WhisperX no está instalado o falla, el llamador conserva los
timestamps de faster-whisper.
"""

from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path
from typing import Any, Callable, Sequence

ALIGNMENT_VERSION = "whisperx-v1"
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
    """Conserva el texto/puntuación original y toma start/end de WhisperX."""
    if not original or not aligned:
        return None

    if len(original) == len(aligned):
        pairs: list[tuple[dict[str, Any], dict[str, Any] | None]] = list(
            zip(original, aligned)
        )
    else:
        pairs = _match_by_text(original, aligned)
    if not pairs:
        return None

    result: list[dict[str, Any]] = []
    for old, new in pairs:
        start = _time(new, "start", old)
        end = _time(new, "end", old)
        if end <= start:
            start = _time(old, "start", old)
            end = _time(old, "end", old)
        result.append(
            {
                "start": start,
                "end": end,
                "text": str(old.get("text", "")).strip(),
            }
        )
    return result


def _match_by_text(
    original: Sequence[dict[str, Any]],
    aligned: Sequence[dict[str, Any]],
) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
    """Empareja por palabra normalizada cuando WhisperX devuelve otra cantidad."""
    pairs: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    cursor = 0
    for old in original:
        key = _normalise(old.get("text", ""))
        found: dict[str, Any] | None = None
        for index in range(cursor, len(aligned)):
            candidate = aligned[index]
            text = candidate.get("word") or candidate.get("text") or ""
            if _normalise(text) == key:
                found = candidate
                cursor = index + 1
                break
        pairs.append((old, found))
    return pairs


def _time(
    word: dict[str, Any] | None,
    key: str,
    fallback: dict[str, Any],
) -> float:
    if word is not None:
        try:
            return float(word[key])
        except (KeyError, TypeError, ValueError):
            pass
    try:
        return float(fallback[key])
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
