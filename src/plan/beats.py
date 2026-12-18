"""Segmentación del guion en imágenes con IA.

La IA decide **qué palabras van juntas** en cada imagen; el código mide
cuántos segundos dura cada grupo y garantiza la sincronía con el audio.
Ningún modelo calcula frames ni duraciones: de eso se encarga `timeline`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Sequence

from errors import LLMError, StopRequested
from llm.base import LLM
from plan import channel
from plan.models import (
    EFFECTS,
    MAX_SHOT_SECONDS,
    MIN_SHOT_SECONDS,
    Beat,
    Project,
    Transcript,
    Word,
    ZoneRule,
)

Log = Callable[[str], None]
Stop = Callable[[], bool]

BEATS_VERSION = "beats-v1"
WINDOW_SECONDS = 60.0
WINDOW_WORDS = 150
RETRY_RATIO = 0.08
SEVERE_RATIO = 1.25
FALLBACK_SECONDS = 2.5

SHORT_KINDS = {"list", "number", "name", "hook", "detail"}
LONG_KINDS = {"close", "quote"}

SHORT_EFFECT_SECONDS = 1.5   # por debajo, el zoom se nota como un tirón
MAX_EFFECT_RUN = 2           # como mucho dos escenas seguidas con el mismo zoom

KINDS = (
    "hook",      # gancho de apertura
    "scene",     # presentación de escena o lugar
    "action",    # alguien hace algo
    "list",      # un elemento de una enumeración
    "number",    # cifra, fecha o porcentaje
    "name",      # persona, lugar, marca u obra
    "question",  # pregunta al espectador
    "answer",    # respuesta a esa pregunta
    "contrast",  # giro con pero / sin embargo / aunque
    "quote",     # cita textual
    "detail",    # primer plano de un detalle
    "close",     # cierre de una sección
)

BEATS_SYSTEM = """Eres editor de montaje de un vídeo narrado. Tu única tarea es
decidir qué palabras del guion van juntas en cada imagen (un "corte").

Recibes palabras numeradas con su reloj: i = número, s = inicio, e = fin (en
segundos), w = la palabra. Devuelves rangos de palabras. El programa mide el
tiempo real de cada rango: no escribas segundos ni duraciones.

ENTRADA
- `words`: las palabras de esta llamada, con su número global y su reloj.
- `window`: la primera y la última palabra que debes cubrir. Empieza en `first`
  y termina en `last`; no salgas de ahí.
- `targets`: los rangos de duración objetivo según el momento del vídeo.
- `shot_limits`: los límites duros de duración.
- `revision` (si aparece): tus cortes anteriores medidos en segundos. Rehazlos
  para cumplir los rangos.

REGLA DE ORO
Agrupa por ideas completas, no por longitud. El sentido decide dónde empieza y
acaba una imagen; el reloj decide si ese corte es aceptable. Si una idea no cabe
en el rango, pártela en dos imágenes (por pausa o por coma), no la estires.

RITMO POR MOMENTO DEL VÍDEO (objetivo, no dogma)
- 0–30 s: 1–3 s por imagen. Es el gancho: los tres primeros cortes son los más
  rápidos del vídeo (1–1.5 s) y deben crear curiosidad.
- 30–120 s: 1–5 s por imagen. Siempre ágil; llega a 4–5 s solo si la frase lo
  pide de verdad.
- 120 s en adelante: 3–5 s por imagen.
- Límites duros: ninguna imagen por debajo de 0.8 s (parpadeo) ni por encima de
  8 s (imagen muerta).
- Los rangos son obligatorios salvo excepción justificada. "El sentido manda" no
  significa pasarse del máximo del tramo: si una idea no cabe, pártela por la
  pausa o la coma más cercana, nunca por la mitad de un sintagma.
- Excepciones válidas y nada más: una enumeración puede bajar a 1 s (list,
  number, name, hook, detail); un cierre, una cita o una idea que no se puede
  partir sin romperla pueden llegar a 6 s (márcalas close o quote). En los
  primeros 30 s ninguna imagen pasa de 3 s: ahí manda el gancho.

REGLAS DE CORTE
1. Una imagen = una idea. No mezcles dos ideas que no van juntas.
2. Enumeraciones: una imagen por elemento, de 1 a 1.5 s cada una, aunque estés
   en el tramo de 3–5 s. "Abraham, Isaac y Jacob" son tres imágenes seguidas.
   Lo mismo con listas de objetos, pasos, ejemplos o "primero / segundo / tercero".
3. Nombre propio nuevo (persona, lugar, marca, libro, obra, empresa): imagen
   propia en cuanto se menciona.
4. Cifras, fechas, porcentajes y cantidades: imagen propia, para poder
   enseñarlas en pantalla. No separes el número de lo que mide ("30 %").
5. Pregunta y respuesta: una imagen para la pregunta y otra distinta para la
   respuesta. Nunca las juntes.
6. Giro ("pero", "sin embargo", "aunque", "en cambio", "aun así"): corta justo
   antes del giro; el giro abre imagen nueva.
7. Cambio de escena, lugar o tiempo ("al día siguiente", "en casa", "años
   después", "mientras tanto"): imagen nueva en el cambio.
8. Cita textual ("dijo: ..."): la cita entera en una imagen si es corta; si es
   larga, una imagen por idea dentro de la cita.
9. Cierre de sección: una imagen algo más larga (hasta 6 s) para dejar respirar.
   Después de dos imágenes de 5 s seguidas, acorta la siguiente.
10. Detalle concreto (un objeto, una mirada, un gesto): imagen propia de 1–2 s.
11. Frase de una sola palabra: solo si es un gancho ("Imagina.", "Detente.",
    "Mira."). Si no, únela a la frase vecina.
12. Prohibido cortar dentro de estos grupos; el corte va antes del grupo
    completo: artículo + sustantivo ("el fuego"), preposición + término ("en la
    parrilla"), auxiliar + verbo ("está cocinando"), nombre + apellido, número +
    unidad, negación + verbo, y cualquier nombre propio compuesto.
13. El corte va ANTES de "y", "o", "que", "de", "para", "con" cuando unen dos
    ideas; nunca justo después.
14. No cortes entre una coma y la palabra que la sigue si esa coma está dentro de
    la misma idea.
15. Prefiere cortar en puntuación (. ? ! … : ; —) o en la pausa más larga.
16. Cada palabra aparece exactamente una vez: sin huecos, sin solapes, sin
    reordenar. `from` <= `to`, en orden creciente.
17. La primera imagen empieza en `window.first` y la última termina en
    `window.last`: no dejes palabras fuera ni te salgas de la ventana.
18. No repitas el mismo `kind` más de tres imágenes seguidas.
19. Máximo una imagen de más de 6 s por cada minuto de audio.
20. Si el texto es una sola frase larga y reflexiva, puedes partirla por sus
    comas; nunca por la mitad de una palabra o de un sintagma.

TIPOS (`kind`), elige el más cercano:
hook, scene, action, list, number, name, question, answer, contrast, quote,
detail, close.

EFECTO DE CÁMARA (`effect`), elige uno por corte:
- "zoom_in": acerca poco a poco al sujeto. Úsalo en ganchos, cifras, nombres,
  detalles, preguntas o cuando la imagen tenga un sujeto claro que enseñar.
- "zoom_out": empieza cerca y abre el plano. Úsalo al presentar un lugar,
  cerrar una sección o una idea, y cuando la imagen necesite contexto.
- "none": deja la imagen quieta. Úsalo en enumeraciones, acciones rápidas,
  cortes de menos de 1.5 s y cuando el movimiento distraiga.
- Varía: no repitas el mismo efecto más de dos veces seguidas y deja al menos
  la mitad de las imágenes en "none". El efecto no cambia dónde empieza ni
  acaba el corte; solo indica el movimiento de la imagen.

ANTES DE RESPONDER, COMPRUEBA
- ¿Cada idea tiene su imagen y ninguna imagen tiene dos ideas?
- ¿Las enumeraciones tienen una imagen por elemento?
- ¿Los nombres y las cifras tienen imagen propia?
- ¿La pregunta y la respuesta están separadas?
- ¿Ninguna imagen pasa del máximo de su tramo y ninguna de los primeros 30 s
  pasa de 3 s?
- ¿Cubriste todas las palabras de la ventana, en orden y sin huecos?
- ¿Los efectos varían y al menos la mitad de las imágenes quedan en "none"?

Devuelve SOLO JSON:
{"beats": [{"from": 1, "to": 6, "kind": "hook", "effect": "zoom_in"}]}
"""


@dataclass
class Window:
    """Tramo de palabras que se manda en una sola llamada."""

    first: int
    last: int


def propose(
    project: Project,
    transcript: Transcript,
    llm: LLM,
    log: Log | None = None,
    stop: Stop | None = None,
    on_progress: Callable[[float], None] | None = None,
) -> list[Beat]:
    """Pide a la IA los cortes del guion. Lanza LLMError si no hay nada usable."""
    log = log or (lambda _message: None)
    stop = stop or (lambda: False)
    words = [word for word in transcript.words if word.end > word.start]
    if not words:
        raise LLMError("la transcripción no tiene palabras con tiempos")

    windows = _windows(words)
    log(f"Guion IA ({BEATS_VERSION}): {len(windows)} ventana(s) · {len(words)} palabras.")
    beats: list[Beat] = []
    for number, window in enumerate(windows, start=1):
        if stop():
            raise StopRequested()
        if on_progress is not None:
            on_progress((number - 1) / len(windows) * 100)
        log(
            f"Guion IA: ventana {number}/{len(windows)} · "
            f"{_clock(words[window.first])}–{_clock(words[window.last])}…"
        )
        try:
            beats.extend(_ask(project, transcript, words, window, llm, log))
        except LLMError as exc:
            log(
                f"Aviso: la IA falló en la ventana {number} ({exc}). "
                "Reparto esa parte por duración."
            )
            beats.extend(_even(words, window, _target_seconds(project, words[window.first])))

    if not beats:
        raise LLMError("la IA no devolvió ningún corte")

    if on_progress is not None:
        on_progress(100.0)
    result = normalise(beats, len(words))
    if not result:
        raise LLMError("la IA no devolvió cortes válidos")
    result = _disperse(result, words)
    zooms_in = sum(1 for beat in result if beat.effect == "zoom_in")
    zooms_out = sum(1 for beat in result if beat.effect == "zoom_out")
    log(
        f"Guion IA: {len(result)} imágenes · "
        f"{sum(1 for beat in result if beat.kind == 'list')} de lista · "
        f"{sum(1 for beat in result if beat.kind == 'number')} con cifra · "
        f"{zooms_in} zoom in · {zooms_out} zoom out."
    )
    return result


def _ask(
    project: Project,
    transcript: Transcript,
    words: Sequence[Word],
    window: Window,
    llm: LLM,
    log: Log,
) -> list[Beat]:
    payload = _payload(project, transcript, words, window)
    system = channel.with_brief(BEATS_SYSTEM, project, lang="es")
    data = llm.json(system, json.dumps(payload, ensure_ascii=False))
    beats = parse(data, window)
    if not beats:
        raise LLMError("la respuesta no traía cortes legibles")

    bad = _violations(beats, words, project.zones)
    if bad / max(1, len(beats)) > RETRY_RATIO:
        log(f"Guion IA: {bad}/{len(beats)} cortes fuera de rango; pido una revisión.")
        retry = dict(payload)
        retry["revision"] = {
            "motivo": "estos cortes no respetan los rangos de duración del momento",
            "cortes": [
                {
                    "from": beat.first + 1,
                    "to": beat.last + 1,
                    "seconds": round(_duration(words, beat), 2),
                    "kind": beat.kind,
                }
                for beat in beats
            ],
        }
        try:
            data = llm.json(system, json.dumps(retry, ensure_ascii=False))
            revised = parse(data, window)
            if revised and _violations(revised, words, project.zones) < bad:
                beats = revised
        except LLMError as exc:
            log(f"Aviso: la revisión del guion falló ({exc}); uso el primer intento.")
    return beats


def _payload(
    project: Project,
    transcript: Transcript,
    words: Sequence[Word],
    window: Window,
) -> dict:
    return {
        "video_seconds": round(transcript.duration, 2),
        "shot_limits": {"min": MIN_SHOT_SECONDS, "max": MAX_SHOT_SECONDS},
        "targets": [
            {
                "from": zone.start,
                "to": zone.end,
                "min": zone.minimum,
                "max": zone.maximum,
                "pace": _pace(zone),
            }
            for zone in project.zones
        ],
        "window": {"first": window.first + 1, "last": window.last + 1},
        "words": [
            {
                "i": index + 1,
                "s": round(word.start, 2),
                "e": round(word.end, 2),
                "w": word.text,
            }
            for index, word in enumerate(words)
            if window.first <= index <= window.last
        ],
    }


def _pace(zone: ZoneRule) -> str:
    if zone.start < 30.0:
        return "muy rápido (gancho)"
    if zone.start < 120.0:
        return "rápido"
    return "pausado"


def parse(data: object, window: Window) -> list[Beat]:
    """Convierte la respuesta de la IA en cortes dentro de la ventana."""
    items = data.get("beats") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    beats: list[Beat] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        first = _index(item.get("from"))
        last = _index(item.get("to"))
        if first is None or last is None:
            continue
        if last < first:
            first, last = last, first
        if last < window.first or first > window.last:
            continue
        first = max(window.first, min(window.last, first))
        last = max(first, min(window.last, last))
        kind = _kind(item.get("kind"))
        beats.append(
            Beat(
                first=first,
                last=last,
                kind=kind,
                effect=_effect(item.get("effect")),
            )
        )
    return _trim(beats, window)


_KIND_ALIASES = {
    "lista": "list",
    "escena": "scene",
    "acción": "action",
    "accion": "action",
    "pregunta": "question",
    "respuesta": "answer",
    "cifra": "number",
    "número": "number",
    "numero": "number",
    "nombre": "name",
    "gancho": "hook",
    "detalle": "detail",
    "cierre": "close",
    "contraste": "contrast",
    "cita": "quote",
}


def _kind(value: object) -> str:
    text = str(value or "").strip().lower()
    text = _KIND_ALIASES.get(text, text)
    return text if text in KINDS else "scene"


_EFFECT_ALIASES = {
    "zoom in": "zoom_in",
    "zoom-in": "zoom_in",
    "zoomin": "zoom_in",
    "acercar": "zoom_in",
    "acercamiento": "zoom_in",
    "zoom out": "zoom_out",
    "zoom-out": "zoom_out",
    "zoomout": "zoom_out",
    "alejar": "zoom_out",
    "alejamiento": "zoom_out",
    "nada": "none",
    "ninguno": "none",
    "ninguna": "none",
    "quieto": "none",
    "estatico": "none",
    "estático": "none",
    "static": "none",
}


def _effect(value: object) -> str:
    """Normaliza el movimiento; cualquier valor raro deja la imagen quieta."""
    text = " ".join(str(value or "").strip().lower().split())
    text = _EFFECT_ALIASES.get(text, text)
    return text if text in EFFECTS else "none"


def _disperse(beats: Sequence[Beat], words: Sequence[Word]) -> list[Beat]:
    """Evita zooms en escenas cortas y rachas del mismo movimiento.

    La IA elige el efecto; el código comprueba los segundos reales y limita la
    repetición para que el montaje no parezca un bucle.
    """
    result: list[Beat] = []
    run_effect = ""
    run = 0
    for beat in beats:
        seconds = words[beat.last].end - words[beat.first].start
        effect = beat.effect if beat.effect in EFFECTS else "none"
        if effect != "none" and seconds < SHORT_EFFECT_SECONDS:
            effect = "none"

        if effect == run_effect and effect != "none":
            run += 1
        else:
            run_effect = effect
            run = 1 if effect != "none" else 0
        if effect != "none" and run > MAX_EFFECT_RUN:
            effect = "none"
            run_effect = ""
            run = 0
        result.append(Beat(beat.first, beat.last, beat.kind, effect))
    return result


def _trim(beats: list[Beat], window: Window) -> list[Beat]:
    """Quita solapes dentro de la ventana dejando los cortes en orden."""
    result: list[Beat] = []
    cursor = window.first
    for beat in sorted(beats, key=lambda item: (item.first, item.last)):
        if beat.last < cursor:
            continue
        start = max(cursor, beat.first)
        end = max(start, min(beat.last, window.last))
        result.append(Beat(start, end, beat.kind, beat.effect))
        cursor = end + 1
        if cursor > window.last:
            break
    return result


def normalise(beats: Sequence[Beat], total: int) -> list[Beat]:
    """Garantiza cobertura exacta: cada palabra en un corte y solo en uno."""
    ordered = sorted(
        (
            Beat(
                max(0, min(total - 1, beat.first)),
                max(0, min(total - 1, beat.last)),
                beat.kind,
                beat.effect,
            )
            for beat in beats
        ),
        key=lambda item: (item.first, item.last),
    )
    result: list[Beat] = []
    cursor = 0
    for beat in ordered:
        if beat.last < cursor:
            continue
        first = max(cursor, beat.first)
        if first > cursor:
            gap = first - cursor
            if result and gap <= 8:
                result[-1].last = first - 1
            else:
                result.append(Beat(cursor, first - 1, "scene", "none"))
        result.append(Beat(first, max(first, beat.last), beat.kind, beat.effect))
        cursor = result[-1].last + 1
        if cursor >= total:
            break

    if cursor < total:
        if result:
            result[-1].last = total - 1
        else:
            result.append(Beat(0, total - 1, "scene", "none"))
    return result


def _windows(
    words: Sequence[Word],
    limit_s: float = WINDOW_SECONDS,
    limit_words: int = WINDOW_WORDS,
) -> list[Window]:
    windows: list[Window] = []
    start = 0
    while start < len(words):
        end = start
        while end < len(words):
            if end > start and (
                words[end].end - words[start].start > limit_s
                or end - start >= limit_words
            ):
                break
            end += 1
        end = _best_cut(words, start, end)
        windows.append(Window(start, end - 1))
        start = end
    return windows


def _best_cut(words: Sequence[Word], start: int, end: int) -> int:
    """Mueve el final de la ventana a la mejor pausa de su segunda mitad."""
    floor = start + max(1, (end - start) // 2)
    for index in range(end - 1, floor - 1, -1):
        word = words[index]
        following = words[index + 1] if index + 1 < len(words) else None
        closes = word.text.endswith((".", "?", "!", "…", ":", ";"))
        pause = following is not None and (following.start - word.end) >= 0.35
        if closes or pause:
            return index + 1
    return end


def _even(words: Sequence[Word], window: Window, seconds: float) -> list[Beat]:
    """Reparto determinista para una ventana que la IA no supo cortar."""
    beats: list[Beat] = []
    start = window.first
    while start <= window.last:
        end = start
        while end < window.last:
            if words[end].end - words[start].start >= seconds and end > start:
                break
            end += 1
        beats.append(Beat(start, end, "scene", "none"))
        start = end + 1
    return beats


def _violations(
    beats: Sequence[Beat],
    words: Sequence[Word],
    zones: Sequence[ZoneRule],
) -> int:
    """Cuenta cortes que rompen un límite duro o el rango sin justificación."""
    bad = 0
    seconds_total = 0.0
    long_shots = 0
    for beat in beats:
        seconds = _duration(words, beat)
        seconds_total += seconds
        zone = _zone_at(words[beat.first].start, zones)
        if seconds < MIN_SHOT_SECONDS or seconds > MAX_SHOT_SECONDS:
            bad += 2
        elif seconds < zone.minimum - 0.01 and beat.kind not in SHORT_KINDS:
            bad += 1
        elif seconds > zone.maximum + 0.01:
            # En el primer tramo (el gancho) no hay excepción que valga.
            if zone.start <= 0.0 or beat.kind not in LONG_KINDS:
                bad += 2 if seconds > zone.maximum * SEVERE_RATIO else 1
        if seconds > 6.0:
            long_shots += 1
    allowed = max(1, int(seconds_total / 60.0 + 0.5))
    return bad + max(0, long_shots - allowed)


def _duration(words: Sequence[Word], beat: Beat) -> float:
    return words[beat.last].end - words[beat.first].start


def _zone_at(moment: float, zones: Sequence[ZoneRule]) -> ZoneRule:
    for zone in zones:
        if zone.contains(moment):
            return zone
    return zones[-1] if zones else ZoneRule(0.0, None, 1.0, 5.0)


def _target_seconds(project: Project, word: Word) -> float:
    zone = _zone_at(word.start, project.zones)
    return max(zone.minimum, min(zone.maximum, FALLBACK_SECONDS))


def _index(value: object) -> int | None:
    """Acepta 4, "4", "w004" o "w0004"; None si no hay número."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value - 1
    if isinstance(value, float):
        return int(value) - 1
    text = str(value or "").strip()
    digits = "".join(char for char in text if char.isdigit())
    if not digits:
        return None
    return int(digits) - 1


def _clock(word: Word) -> str:
    minutes, rest = divmod(int(word.start), 60)
    return f"{minutes}:{rest:02d}"
