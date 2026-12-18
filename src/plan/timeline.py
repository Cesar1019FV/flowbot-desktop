"""Planificador exacto en frames.

Cada slot usa una duración EXACTA del conjunto de su tramo (2/3, 2/3/5,
3/4/5…). La última imagen absorbe el sobrante del audio. El DP elige la
secuencia que mejor encaja con las pausas y con el ritmo pedido por la IA.
"""

from __future__ import annotations

import bisect
import math
from typing import Callable, Sequence

from errors import PlanError
from plan.models import (
    EFFECTS,
    MAX_SHOT_SECONDS,
    MIN_SHOT_SECONDS,
    Beat,
    Phrase,
    Slot,
    Transcript,
    Word,
    ZoneRule,
)
from plan.rhythm import preferred_seconds

Log = Callable[[str], None]

MIN_TAIL_SECONDS = 0.5
TAIL_FIXED_COST = 2.0
TAIL_DISTANCE_WEIGHT = 1.5   # por segundo de desviación
PAUSE_WEIGHT = 0.20          # por segundo de distancia a una pausa
PACE_WEIGHT = 1.00           # por segundo de desviación del ritmo pedido
CROSSING_PENALTY = 1.5


def plan_timeline(
    transcript: Transcript,
    zones: Sequence[ZoneRule],
    fps: float,
    phrases: Sequence[Phrase] | None = None,
    log: Log | None = None,
) -> list[Slot]:
    log = log or (lambda _message: None)
    if not zones:
        raise PlanError("no hay reglas de duración")
    if fps <= 0:
        raise PlanError("los fps del vídeo no son válidos")

    total = int(round(transcript.duration * fps))
    if total < 1:
        raise PlanError("el audio es demasiado corto")

    frames_by_zone: dict[int, list[int]] = {}
    for zone in zones:
        frames_by_zone[id(zone)] = _frames(zone.values(), fps)
        if not frames_by_zone[id(zone)]:
            raise PlanError(f"el tramo {zone.label} no tiene valores válidos")

    cut_cost = _cut_costs(transcript.words, total, fps)
    preferred = _preferred_frames(phrases or [], zones, fps, total)
    tail_min = max(1, int(round(MIN_TAIL_SECONDS * fps)))

    attempts = (
        (True, False, None),
        (True, True, "La duración total no encaja exacta: la última imagen absorbe el sobrante."),
        (False, False, "Un tramo no se puede cerrar con valores exactos: permito un cruce."),
        (False, True, "Se permite cruce y cola para cerrar el audio."),
    )

    for strict, allow_tail, warning in attempts:
        if warning:
            log(warning)
        path = _solve(
            zones, frames_by_zone, total, fps, cut_cost, preferred, tail_min, strict, allow_tail
        )
        if path:
            return _slots(path, transcript, zones, fps, frames_by_zone)

    log("Aviso: no se encontró una combinación válida; uso reparto de emergencia.")
    path = _fallback(total, zones, frames_by_zone, fps)
    return _slots(path, transcript, zones, fps, frames_by_zone)


def from_beats(
    transcript: Transcript,
    beats: Sequence[Beat],
    zones: Sequence[ZoneRule],
    fps: float,
    log: Log | None = None,
) -> list[Slot]:
    """Convierte los cortes de la IA en slots con tiempos exactos del audio.

    La IA decide qué palabras van juntas; aquí se mide cada grupo y se corta en
    la mitad de la pausa. La suma de frames es exactamente la del audio.
    """
    log = log or (lambda _message: None)
    if not zones:
        raise PlanError("no hay reglas de duración")
    if fps <= 0:
        raise PlanError("los fps del vídeo no son válidos")

    words = [word for word in transcript.words if word.end > word.start]
    if not words:
        raise PlanError("la transcripción no tiene palabras con tiempos")
    if not beats:
        raise PlanError("la IA no devolvió cortes")
    _validate_words(words, transcript.duration)
    _check_coverage(beats, len(words))

    total = int(round(transcript.duration * fps))
    if total < 1:
        raise PlanError("el audio es demasiado corto")

    repairs, repaired = _repair_beats(beats, words)
    if repairs:
        log(
            f"Guion: {repairs} cortes ajustados al límite "
            f"de {MIN_SHOT_SECONDS:g}–{MAX_SHOT_SECONDS:g} s."
        )

    bounds = _beat_bounds(transcript, words, repaired)
    frames = _beat_frames(bounds, total, fps)
    slots = _beat_slots(transcript, repaired, frames, zones, fps)
    _validate_slots(slots, total, fps)
    return slots


def _validate_words(words: Sequence[Word], duration: float) -> None:
    """Rechaza tiempos no finitos, fuera del audio o que retroceden."""
    previous = -1.0
    for index, word in enumerate(words, start=1):
        start, end = word.start, word.end
        if not (math.isfinite(start) and math.isfinite(end)):
            raise PlanError(f"la palabra {index} tiene tiempos no finitos")
        if start < -1e-4 or end < start - 1e-4:
            raise PlanError(f"la palabra {index} tiene un intervalo inválido")
        if duration > 0 and end > duration + 0.25:
            raise PlanError(f"la palabra {index} cae fuera del audio")
        if start + 1e-4 < previous:
            raise PlanError(
                "los tiempos de las palabras retroceden; vuelve a transcribir el audio"
            )
        previous = start


def _validate_slots(slots: Sequence[Slot], total: int, fps: float) -> None:
    """Garantiza cobertura exacta y que ninguna imagen normal supere el máximo."""
    if not slots:
        raise PlanError("no se pudo construir el guion")
    cursor = 0
    limit = MAX_SHOT_SECONDS + 2.0 / fps
    for slot in slots:
        start_frame = int(round(slot.start * fps))
        end_frame = int(round(slot.end * fps))
        if start_frame != cursor or end_frame <= start_frame:
            raise PlanError("los tramos del guion no son continuos")
        if not slot.tail and slot.frames / fps > limit:
            raise PlanError(
                f"el guion contiene un tramo de {slot.frames / fps:.1f} s; "
                "los tiempos del audio no son fiables"
            )
        cursor = end_frame
    if cursor != total or sum(slot.frames for slot in slots) != total:
        raise PlanError("el guion no cubre el audio completo")


def _check_coverage(beats: Sequence[Beat], total: int) -> None:
    """Los cortes deben cubrir todas las palabras, en orden y sin huecos."""
    cursor = 0
    for beat in beats:
        if beat.first != cursor or beat.last < beat.first or beat.last >= total:
            raise PlanError("los cortes de la IA no cubren el audio en orden")
        cursor = beat.last + 1
    if cursor != total:
        raise PlanError("los cortes de la IA no cubren todo el audio")


def _repair_beats(beats: Sequence[Beat], words: Sequence[Word]) -> tuple[int, list[Beat]]:
    """Une los cortes demasiado cortos y parte los demasiado largos."""
    result: list[Beat] = []
    queue = list(beats)
    repairs = 0
    guard = 0
    limit = len(beats) * 6 + 50

    while queue:
        guard += 1
        if guard > limit:
            result.extend(queue)
            break
        beat = queue.pop(0)
        seconds = words[beat.last].end - words[beat.first].start

        if seconds < MIN_SHOT_SECONDS:
            repairs += 1
            if queue:
                following = queue.pop(0)
                queue.insert(0, Beat(beat.first, following.last, beat.kind, beat.effect))
            elif result:
                previous = result.pop()
                result.append(Beat(previous.first, beat.last, previous.kind, previous.effect))
            else:
                result.append(beat)
            continue

        if seconds > MAX_SHOT_SECONDS:
            split = _split_point(words, beat)
            if split is not None:
                repairs += 1
                queue.insert(0, Beat(split + 1, beat.last, beat.kind, beat.effect))
                queue.insert(0, Beat(beat.first, split, beat.kind, beat.effect))
                continue

        result.append(beat)

    return repairs, result


def _split_point(words: Sequence[Word], beat: Beat) -> int | None:
    """Palabra donde partir un corte largo, lo más cerca de su mitad."""
    if beat.last <= beat.first:
        return None
    middle = (words[beat.first].start + words[beat.last].end) / 2
    best: int | None = None
    best_cost = float("inf")
    for index in range(beat.first, beat.last):
        boundary = (words[index].end + words[index + 1].start) / 2
        cost = abs(boundary - middle)
        if words[index].text.endswith((".", "?", "!", "…", ":", ";")):
            cost -= 0.4
        if cost < best_cost:
            best_cost, best = cost, index
    if best is None or best >= beat.last:
        return None
    return best


def _beat_bounds(
    transcript: Transcript,
    words: Sequence[Word],
    beats: Sequence[Beat],
) -> list[tuple[float, float]]:
    bounds: list[tuple[float, float]] = []
    last_word = len(words) - 1
    for beat in beats:
        start = 0.0 if beat.first == 0 else _cut(words[beat.first - 1], words[beat.first])
        if beat.last >= last_word:
            end = max(words[last_word].end, transcript.duration)
        else:
            end = _cut(words[beat.last], words[beat.last + 1])
        bounds.append((start, max(start, end)))
    return bounds


def _cut(previous: Word, following: Word) -> float:
    """Mitad de la pausa entre dos palabras, con tope de 0.25 s."""
    gap = following.start - previous.end
    if gap <= 0:
        return following.start
    return previous.end + min(gap / 2, 0.25)


def _beat_frames(
    bounds: Sequence[tuple[float, float]],
    total: int,
    fps: float,
) -> list[tuple[int, int]]:
    frames: list[tuple[int, int]] = []
    cursor = 0
    last = len(bounds) - 1
    for position, (start, end) in enumerate(bounds):
        start_frame = 0 if position == 0 else int(round(start * fps))
        end_frame = total if position == last else int(round(end * fps))
        if position == last:
            start_frame = min(start_frame, total - 1)
        start_frame = max(cursor, start_frame)
        end_frame = max(start_frame + 1, end_frame)
        if position < last:
            end_frame = min(end_frame, total - 1)
        frames.append((start_frame, end_frame))
        cursor = end_frame
    return frames


def _beat_slots(
    transcript: Transcript,
    beats: Sequence[Beat],
    frames: Sequence[tuple[int, int]],
    zones: Sequence[ZoneRule],
    fps: float,
) -> list[Slot]:
    slots: list[Slot] = []
    for position, ((start_frame, end_frame), beat) in enumerate(
        zip(frames, beats), start=1
    ):
        start = start_frame / fps
        end = end_frame / fps
        zone = _zone_at(start, zones)
        slots.append(
            Slot(
                id=f"s{position:03d}",
                index=position,
                start=start,
                end=end,
                frames=end_frame - start_frame,
                text=_text_between(transcript.words, start, end),
                zone=zone.label,
                tail=position == len(frames),
                kind=beat.kind,
                effect=_safe_effect(beat.effect),
            )
        )
    return slots


def _solve(
    zones: Sequence[ZoneRule],
    frames_by_zone: dict[int, list[int]],
    total: int,
    fps: float,
    cut_cost: Sequence[float],
    preferred: Sequence[int],
    tail_min: int,
    strict: bool,
    allow_tail: bool,
) -> list[int] | None:
    infinity = float("inf")
    best = [infinity] * (total + 1)
    back = [-1] * (total + 1)
    best[0] = 0.0

    for start in range(total):
        if best[start] == infinity:
            continue
        zone = _zone_at(start / fps, zones)
        values = frames_by_zone[id(zone)]
        zone_end = None if zone.end is None else int(round(zone.end * fps))

        for duration in values:
            end = start + duration
            if end > total:
                continue
            crossing = zone_end is not None and end > zone_end
            if strict and crossing:
                continue

            cost = best[start] + cut_cost[end]
            cost += abs(duration - preferred[(start + end) // 2]) / fps * PACE_WEIGHT
            if crossing:
                cost += CROSSING_PENALTY
            if cost < best[end]:
                best[end] = cost
                back[end] = start

        if allow_tail:
            remaining = total - start
            if remaining >= tail_min:
                cost = best[start] + cut_cost[total] + _tail_cost(remaining, values, fps)
                if cost < best[total]:
                    best[total] = cost
                    back[total] = start

    if best[total] == infinity:
        return None
    return _reconstruct(back, total)


def _reconstruct(back: Sequence[int], total: int) -> list[int] | None:
    path = [total]
    cursor = total
    guard = 0
    while cursor > 0:
        previous = back[cursor]
        if previous < 0:
            return None
        path.append(previous)
        cursor = previous
        guard += 1
        if guard > total + 1:
            return None
    path.reverse()
    return path


def _tail_cost(remaining: int, values: Sequence[int], fps: float) -> float:
    nearest = min(values, key=lambda value: abs(value - remaining))
    return TAIL_FIXED_COST + abs(remaining - nearest) / fps * TAIL_DISTANCE_WEIGHT


def _fallback(
    total: int,
    zones: Sequence[ZoneRule],
    frames_by_zone: dict[int, list[int]],
    fps: float,
) -> list[int]:
    path = [0]
    cursor = 0
    while cursor < total:
        zone = _zone_at(cursor / fps, zones)
        values = frames_by_zone[id(zone)]
        step = values[len(values) // 2]
        if cursor + step >= total:
            path.append(total)
            break
        cursor += step
        path.append(cursor)
    if len(path) < 2:
        path = [0, total]
    return path


# ------------------------------------------------------------ costes
def _cut_costs(words: Sequence[Word], total: int, fps: float) -> list[float]:
    """Coste de cortar en cada frame: 0 en pausa fuerte, más alto lejos de pausas."""
    boundaries: dict[int, float] = {0: 0.0, total: 0.0}

    for previous, following in zip(words, words[1:]):
        gap = following.start - previous.end
        sentence_end = previous.text.endswith((".", "?", "!", "…"))

        if sentence_end:
            frame = int(round(previous.end * fps))
            if 0 < frame < total:
                boundaries[frame] = min(boundaries.get(frame, 99.0), 0.0)

        if gap <= 0.02:
            continue
        moment = previous.end + min(gap / 2, 0.2)
        frame = int(round(moment * fps))
        if not 0 < frame < total:
            continue
        if sentence_end:
            penalty = 0.0
        elif gap >= 0.35:
            penalty = 0.05
        elif gap >= 0.12:
            penalty = 0.25
        else:
            penalty = 0.6
        boundaries[frame] = min(boundaries.get(frame, 99.0), penalty)

    points = sorted(boundaries)
    penalties = [boundaries[point] for point in points]
    cost = [1.0] * (total + 1)

    for frame in range(1, total):
        index = bisect.bisect_left(points, frame)
        candidates = []
        if index < len(points):
            candidates.append(index)
        if index > 0:
            candidates.append(index - 1)
        if not candidates:
            continue
        cost[frame] = min(
            penalties[item] + PAUSE_WEIGHT * abs(frame - points[item]) / fps
            for item in candidates
        )

    cost[0] = 0.0
    cost[total] = 0.0
    return cost


def _preferred_frames(
    phrases: Sequence[Phrase],
    zones: Sequence[ZoneRule],
    fps: float,
    total: int,
) -> list[int]:
    starts = [phrase.start for phrase in phrases]
    preferred = [0] * total
    cache = {id(zone): _frames(zone.values(), fps) for zone in zones}

    for frame in range(total):
        moment = frame / fps
        zone = _zone_at(moment, zones)
        values = cache[id(zone)]

        if phrases:
            index = bisect.bisect_right(starts, moment) - 1
            pace = "normal"
            if 0 <= index < len(phrases) and phrases[index].start <= moment < phrases[index].end:
                pace = phrases[index].pace
            target = round(preferred_seconds(pace, zone) * fps)
        else:
            target = values[len(values) // 2]

        preferred[frame] = min(values, key=lambda value: abs(value - target))

    return preferred


# ------------------------------------------------------------ utilidades
def _frames(values: Sequence[float], fps: float) -> list[int]:
    frames = sorted({max(1, int(round(value * fps))) for value in values if value > 0})
    return frames


def _zone_at(moment: float, zones: Sequence[ZoneRule]) -> ZoneRule:
    for zone in zones:
        if zone.contains(moment):
            return zone
    return zones[-1]


def _safe_effect(value: str) -> str:
    return value if value in EFFECTS else "none"


def _local_effect(position: int, seconds: float) -> str:
    """Sin IA, un patrón suave: solo se mueven las escenas con recorrido."""
    if seconds < 2.0:
        return "none"
    if position % 5 == 1:
        return "zoom_in"
    if position % 5 == 3:
        return "zoom_out"
    return "none"


def _slots(
    path: Sequence[int],
    transcript: Transcript,
    zones: Sequence[ZoneRule],
    fps: float,
    frames_by_zone: dict[int, list[int]],
) -> list[Slot]:
    slots: list[Slot] = []
    for position, (start_frame, end_frame) in enumerate(zip(path, path[1:]), start=1):
        if end_frame <= start_frame:
            continue
        start = start_frame / fps
        end = end_frame / fps
        zone = _zone_at(start, zones)
        frames = end_frame - start_frame
        slots.append(
            Slot(
                id=f"s{position:03d}",
                index=position,
                start=start,
                end=end,
                frames=frames,
                text=_text_between(transcript.words, start, end),
                zone=zone.label,
                tail=frames not in frames_by_zone[id(zone)],
                effect=_local_effect(position, frames / fps),
            )
        )

    if not slots:
        raise PlanError("no se pudo repartir el audio en imágenes")
    return slots


def _text_between(words: Sequence[Word], start: float, end: float) -> str:
    chosen = [
        word.text
        for word in words
        if start <= (word.start + word.end) / 2 < end
    ]
    if chosen:
        return " ".join(chosen).strip()
    nearest = min(words, key=lambda word: abs((word.start + word.end) / 2 - start), default=None)
    return nearest.text.strip() if nearest else ""
