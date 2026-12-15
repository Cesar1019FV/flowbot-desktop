"""Ritmo de respaldo: frases semánticas y preferencia de duración.

La segmentación buena la hace la IA en `plan/beats.py`. Este módulo queda como
red de seguridad cuando la IA no está disponible: parte el guion en frases y
les pone un ritmo heurístico que el planificador en frames puede usar.
"""

from __future__ import annotations

from collections import Counter
from typing import Callable, Sequence

from plan.models import Phrase, Project, Transcript, ZoneRule

Log = Callable[[str], None]
MAX_PHRASE_SECONDS = 12.0
MIN_GAP = 0.35
PACES = ("fast", "normal", "slow")


def build_phrases(transcript: Transcript) -> list[Phrase]:
    words = [word for word in transcript.words if word.end > word.start]
    if not words:
        return []

    phrases: list[Phrase] = []
    current: list = []
    start: float | None = None

    for index, word in enumerate(words):
        if start is None:
            start = word.start
        current.append(word)

        following = words[index + 1] if index + 1 < len(words) else None
        gap = (following.start - word.end) if following else 99.0
        closes = word.text.endswith((".", "?", "!", "…", ":", ";"))
        too_long = (word.end - start) >= MAX_PHRASE_SECONDS

        if following is None or closes or gap >= MIN_GAP or too_long:
            phrases.append(
                Phrase(
                    id=f"p{len(phrases) + 1:03d}",
                    start=start,
                    end=word.end,
                    text=" ".join(item.text for item in current),
                )
            )
            current = []
            start = None

    return phrases


def heuristic_pace(phrase: Phrase) -> str:
    words = len(phrase.text.split())
    seconds = max(0.01, phrase.end - phrase.start)
    if words <= 6 or seconds <= 2.5:
        return "fast"
    if words >= 14 or seconds >= 6.0:
        return "slow"
    return "normal"


def apply_heuristic(phrases: Sequence[Phrase]) -> None:
    for phrase in phrases:
        phrase.pace = heuristic_pace(phrase)


def ensure(
    project: Project,
    transcript: Transcript,
    log: Log | None = None,
) -> list[Phrase]:
    """Frases con ritmo heurístico, reutilizadas si no cambió la transcripción."""
    log = log or (lambda _message: None)
    key = f"{transcript.cache_key}|heuristic-v2"

    if project.phrases and project.rhythm_key == key:
        log(f"Ritmo de respaldo reutilizado: {len(project.phrases)} frases.")
        return project.phrases

    phrases = build_phrases(transcript)
    if not phrases:
        return []

    apply_heuristic(phrases)
    project.phrases = phrases
    project.rhythm_key = key

    counts = Counter(phrase.pace for phrase in phrases)
    log(
        f"Ritmo de respaldo: {len(phrases)} frases · "
        f"{counts.get('fast', 0)} rápidas · {counts.get('normal', 0)} normales · "
        f"{counts.get('slow', 0)} lentas"
    )
    return phrases


def preferred_seconds(pace: str, zone: ZoneRule) -> float:
    values = zone.values()
    if pace == "fast":
        return values[0]
    if pace == "slow":
        return values[-1]
    return values[len(values) // 2]
