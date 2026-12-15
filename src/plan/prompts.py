"""Estilo visual, prompts de imagen (siempre en inglés) y bloque SEO."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Sequence

import config
from errors import LLMError, PlanError, StopRequested
from llm.base import LLM
from plan.models import (
    MAX_STYLE_IMAGES,
    ImagePrompt,
    Project,
    Seo,
    Slot,
    Transcript,
)

Log = Callable[[str], None]
Progress = Callable[[float, str], None]

FALLBACK_STYLE = (
    "consistent 2D illustration, clean linework, solid colors, clear character "
    "design, matching the reference image"
)

MAX_STORY_CHARS = 12000
MAX_TOPIC_CHARS = 8000
CONTEXT_SLOTS = 3
MIN_SCENE_WORDS = 8
MAX_SCENE_WORDS = 120

STYLE_SYSTEM = """You are a film art director.
Read the transcript excerpt and write ONE paragraph of at most 90 words
describing a consistent visual bible for an image sequence.

Rules:
- Describe characters, setting, palette, lighting, camera style and era.
- Keep it usable as a prefix for every image prompt.
- Do not mention shot numbers, durations or the transcript.
- Write it in English.

Return only JSON: {"style": "..."}
"""

BASE_PATTERN_SYSTEM = """You are a film art director and character designer.
You receive ONE character image and, optionally, 3-5 example scene images from
the same production.

- The FIRST attached image is the recurring host character. Describe it exactly
  as drawn: head/face, eyes, eyebrows, mouth, hair/hat, body, limbs, clothing,
  accessories, colors and proportions.
- The REST are style examples: the same show, illustrator or visual family. Take
  from them the technique, linework/outlines, shading/coloring, palette,
  lighting, composition, texture and level of detail. Never describe or reuse
  their subjects, characters, poses, backgrounds or on-image text.
- If no example scenes are attached, infer the style from the character image
  and the story excerpt.

Write ONE fixed visual base pattern in English, at most 190 words, as one
continuous paragraph without numbering or bullets, with these parts:

1. A style sentence:
   "<technique> matching the reference image style: <linework/outlines>,
   <shading/coloring>, <palette>, <lighting>, <composition>, <acting>."
   Use the real technique of the images (2D cartoon, anime, flat vector, etc.).
2. "Recurring host character (identical to the reference image): <description>."
3. Optional guest characters: if the story names recurring characters besides
   the host, add one line per character:
   "[Name, when they appear] Name, a <age> <role> drawn in the same style:
   <description>."
   If the story names none, omit this part.
4. When example scenes are attached, end with this exact sentence:
   "Match the palette, linework, shading and rendering of the attached example
   scenes; never copy their subjects, poses or backgrounds."

Rules:
- Read the whole excerpt, including the end: recurring characters can appear
  late and still need an entry.
- Return it as one continuous paragraph, without numbering, bullets or headings.
  Keep the exact phrases "Recurring host character (identical to the reference
  image):" and "[Name, when they appear]".
- Describe only what is visible in the character image for the host; do not
  invent traits.
- Do not copy the character image background, pose or framing; the scene prompt
  chooses the shot, angle and framing.
- Do not turn a drawing into a photo, a 3D render or a different person.
- Do not identify real people, celebrities or brands.
- The host description must be reusable as a literal prefix for every scene.
- Do not mention shot numbers, durations, the scene list or the aspect ratio.
- If a fixed style is provided, merge it with the visual description.
- Write it in English.

Return only JSON: {"base_pattern": "..."}
"""

STYLE_ONLY_SYSTEM = """You are a film art director.
You receive 3-5 example scene images from the same production.

Write ONE fixed style paragraph in English, at most 120 words, as one
continuous paragraph without numbering or bullets, describing the technique,
linework/outlines, shading/coloring, palette, lighting, composition, texture
and level of detail shared by the examples.

Rules:
- Never describe or reuse the subjects, characters, poses, backgrounds or text
  of the examples.
- The paragraph must work as a literal prefix for every scene.
- Do not mention shot numbers, durations or the scene list.
- Write it in English.

Return only JSON: {"base_pattern": "..."}
"""

PROMPTS_SYSTEM = """You are a storyboard artist for a narrated 2D animated video.
For each requested slot, write ONE vivid image prompt in English that shows the
recurring character acting out the narration.

The slot text is a FRAGMENT of the narration. Read STORY, CONTEXT and the
neighbouring scenes to understand the full idea. Never copy the narration into
the prompt.

Each slot carries two metadata fields:
- `kind`: the dramatic function of the shot (hook, scene, action, list, number,
  name, question, answer, contrast, quote, detail, close).
- `why`: a short internal note in another language explaining the intent. Use it
  to understand what the image must communicate; never quote or translate it
  into the prompt.

A working title for the final video may be provided as `video_title`. Use it as
the thematic north star for metaphors, continuity and tone, but the transcript is
the source of truth. The title may be in another language: translate the meaning,
never the words. Never render the title as on-image text, caption or title card
unless the scene itself explicitly calls for a sign.

Use `kind` to stage the shot:
- hook: medium shot, character to camera, open gesture, one strong prop.
- scene: wide or medium establishing shot of the place.
- action: the character doing the action, clear full silhouette.
- list: ONE object or icon for the next item; keep the same framing family as
  the other list items but change the subject.
- number: the number visible on a sign, screen, chart, label or price tag
  (1-5 words maximum, correctly spelled).
- name: the person, place or brand introduced, clearly the subject.
- question: medium shot, the character looks at the camera with a questioning
  gesture.
- answer: the character demonstrates or points, slightly closer than the
  question shot.
- contrast: two opposing objects or states in the same frame; never split
  screen.
- quote: the character speaking, or the quoted idea as one single visual.
- detail: close-up of the object, face or gesture of the line.
- close: wider shot with breathing room to end a section.
- If a slot has no kind, treat it as a scene.

Structure the scene-specific part in this order:
1. A short scene setup: where the character is and what they are doing.
2. The character's pose, gesture, facial expression and gaze. When the
   narration addresses the viewer ("you", "your"), the character looks at the
   camera and gestures; otherwise, the character looks at the object or scene.
3. The environment, props and visual metaphor that illustrate the idea.
4. Shot size, angle and framing.
5. Optional short English text on screen (1-4 words) only when it belongs to
   the scene and reinforces the idea, e.g. "WORK HARD". No captions or subtitles.

Length: 45 to 70 words for the scene-specific part. Never more than 100.

Rules:
- Do NOT repeat the base pattern: the app prepends it to every prompt.
- The base pattern already names the host and any recurring guest characters.
  In the scene, use them by name and describe only their action, expression and
  gaze; do not repeat their fixed appearance.
- Keep the character, wardrobe and palette exactly as the base pattern and the
  reference image. Do not turn a drawing into a realistic person.
- The character is the visual narrator: they can demonstrate, react, compare or
  talk to the camera. Turn abstract ideas into concrete visual metaphors
  (comfort zone as a chalk circle, growth as stairs, wasted time as a trash can).
- English text is allowed inside the image when it belongs to the scene
  (signs, screens, labels, book covers, posters, clothing prints). Keep it
  short (1-5 words), correctly spelled and legible. Use English only; never
  Spanish or another language. Never use it as a caption, subtitle, watermark,
  logo, brand mark, UI element or random pseudo-text.
- One frozen frame: no collage, no split screen, no panels, no borders, no UI.
- Vary shot size and angle between consecutive scenes.
- When the scene does not include the character, keep the same palette,
  lighting and technique and state explicitly that the character is not in frame.
- If the line mentions real people, use stylized figures, silhouettes or
  recognizable symbols; never reproduce real faces.
- Do not mention durations, seconds, scene numbers or block numbers.
- Never write a scene id (s001), a block number, a duration or the aspect ratio:
  the app adds the format.
- Prompts must be self-contained and must not reference "the previous image".
- Do not invent durations; the timeline is fixed by the caller.

Return only JSON:
{"prompts": [{"slot_id": "s001", "prompt": "..."}]}
"""

VISION_RULE = (
    "- One or more reference images are attached. The first is the recurring "
    "character; the rest are style examples of the same production. Match the "
    "character and the artistic style, but never copy the subjects, poses, "
    "backgrounds or framing of the references; the scene prompt decides the "
    "shot. Describe only visible traits; never identify real people or invent a "
    "different design.\n"
)

SEO_SYSTEM = """Eres especialista en SEO para vídeo.
A partir de la transcripción, escribe el título, la descripción y las keywords.

Reglas:
- Escribe en el idioma indicado.
- Título: máximo 70 caracteres, claro y atractivo, sin clickbait.
- Descripción: entre 700 y 1100 caracteres, natural, con las palabras clave integradas.
- Keywords: entre 10 y 18 términos separados por comas, sin repetir, máximo 500 caracteres.
- Si se da un título de trabajo (`working_title`), conserva su enfoque pero escribe un título mejor; no lo copies literal si es débil.
- No inventes datos que no aparezcan en la transcripción.

Devuelve SOLO JSON:
{"title": "...", "description": "...", "keywords": "..."}
"""

LANGUAGES = {
    "es": "español",
    "en": "English",
    "pt": "português",
    "fr": "français",
    "de": "Deutsch",
    "it": "italiano",
}

STOPWORDS = {
    "para", "pero", "porque", "cuando", "donde", "desde", "hasta", "sobre",
    "entre", "también", "tambien", "siempre", "nunca", "todo", "todos", "todas",
    "esto", "esta", "estos", "estas", "aquel", "aquella", "muy", "más", "mas",
    "los", "las", "del", "una", "unos", "unas", "con", "por", "que", "como",
    "sus", "esa", "ese", "esos", "esas", "hay", "ser", "son", "fue", "eran",
    "the", "and", "that", "this", "with", "from", "have", "they", "your",
    "what", "when", "were", "will", "would", "there", "their", "about",
    "into", "just", "like", "then", "than", "them", "these", "some", "very",
}

# Escena neutra en inglés cuando la IA no devuelve el prompt de una escena.
# Nunca se usa el texto narrado: podría estar en otro idioma y acabaría dentro
# de la imagen como si fuera un cartel.
KIND_SCENES = {
    "hook": "the host character in a medium shot looking straight at the camera "
            "with an open, questioning gesture",
    "scene": "a wide establishing shot of the place described by the line, "
             "same palette and lighting",
    "action": "the host character performing the action of the line with a clear "
              "full silhouette, simple background",
    "list": "one single object that represents the next item of the list, "
            "centered, clean background",
    "number": "the number of the line painted on a sign or shown on a screen, "
              "large and legible, no other text",
    "name": "the person, place or brand introduced by the line, clearly centered "
            "and lit as the main subject",
    "question": "the host character in a medium shot looking at the camera and "
                "raising an eyebrow",
    "answer": "the host character demonstrating the answer with a clear hand "
              "gesture, slightly closer than the question shot",
    "contrast": "two opposing objects facing each other in the same frame, "
                "no split screen",
    "quote": "the host character speaking with an expressive gesture, the quoted "
             "idea as one single visual",
    "detail": "an extreme close-up of the object, face or gesture of the line",
    "close": "a wide shot with breathing room to close the section, same palette",
}
FALLBACK_SCENE = (
    "the host character acting out the current beat with a clear gesture and a "
    "simple background, same palette and lighting"
)

_SCENE_ID = re.compile(r"\bs\d{2,4}\b", re.IGNORECASE)
_ASPECT = re.compile(r"\b(?:16:9|9:16|4:3|1:1|21:9)\b(?:\s+(?:horizontal|vertical))?", re.IGNORECASE)
_SPACED_PUNCTUATION = re.compile(r"\s+([,.;:!?])")


def build_batches(slots: Sequence[Slot], size: int) -> list[list[Slot]]:
    step = max(1, int(size))
    return [list(slots[position : position + step]) for position in range(0, len(slots), step)]


def clean_legacy_style(project: Project) -> bool:
    """Descarta el estilo cinematic que guardaba la plantilla antigua."""
    if project.style.strip() == config.LEGACY_FALLBACK_STYLE:
        project.style = ""
        return True
    return False


def generate(
    project: Project,
    transcript: Transcript,
    llm: LLM,
    log: Log | None = None,
    on_progress: Progress | None = None,
    stop: Any | None = None,
) -> tuple[str, list[ImagePrompt]]:
    """Genera el patrón base y un prompt por slot, reutilizando lo que no cambió.

    `stop` es el evento de parada de la UI. Se comprueba al inicio de cada
    lote de 20: el lote en curso termina y el siguiente no empieza.
    """
    log = log or (lambda _message: None)
    if not project.slots:
        raise PlanError("no hay slots; genera primero el plan")
    if clean_legacy_style(project):
        log("Estilo viejo de plantilla descartado.")

    reference = _reference_image(project)
    styles = _style_images(project)
    if llm.name != "template":
        if reference is not None:
            log(f"Usando imagen de referencia: {reference.name} ({_size_kb(reference)} KB)")
        elif project.reference_image:
            log("Aviso: la imagen de referencia no existe; sigo solo con texto.")
        if styles:
            log(f"Escenas de ejemplo para el estilo: {len(styles)}.")

    base_pattern = resolve_base_pattern(project, transcript, llm, log, reference)
    project.base_pattern = base_pattern
    fingerprints = _fingerprints(
        project.slots, base_pattern, project.aspect, project.video_title
    )
    reused = _reuse_prompts(project.prompts, fingerprints)
    if reused:
        log(f"Prompts reutilizados: {len(reused)} de {len(project.slots)} escenas sin cambios.")

    pending = [slot for slot in project.slots if slot.id not in reused]
    batches = build_batches(pending, config.BATCH_SIZE)
    results: dict[str, ImagePrompt] = dict(reused)

    for number, batch in enumerate(batches, start=1):
        if stop is not None and stop.is_set():
            raise StopRequested()
        _report(on_progress, (number - 1) / len(batches) * 100, f"Lote {number}/{len(batches)}")
        chunk = _batch(
            project, llm, base_pattern, transcript, batch, batches, number, log,
            reference, fingerprints,
        )
        results.update({item.slot_id: item for item in chunk})
        log(
            f"Lote {number}/{len(batches)} · {batch[0].id}–{batch[-1].id} · "
            f"{len(chunk)} prompts"
        )

    ordered: list[ImagePrompt] = []
    for slot in project.slots:
        item = results.get(slot.id)
        if item is None:
            item = ImagePrompt(
                slot.id,
                template_prompt(slot, base_pattern, project.aspect),
                0,
                fingerprints[slot.id],
            )
        ordered.append(item)

    _report(on_progress, 100, "Prompts listos")
    return base_pattern, ordered


def regenerate_one(
    project: Project,
    transcript: Transcript,
    llm: LLM,
    slot: Slot,
    log: Log | None = None,
) -> ImagePrompt:
    """Vuelve a escribir un solo prompt, con el mismo contexto que su lote."""
    log = log or (lambda _message: None)
    reference = _reference_image(project)
    base_pattern = resolve_base_pattern(project, transcript, llm, log, reference)
    project.base_pattern = base_pattern
    index = next(
        (position for position, item in enumerate(project.slots) if item.id == slot.id), 0
    )
    fingerprint = _fingerprint(
        slot, index, project.slots, base_pattern, project.aspect, project.video_title
    )

    if llm.name == "template":
        return ImagePrompt(
            slot.id,
            template_prompt(slot, base_pattern, project.aspect),
            0,
            fingerprint,
        )

    payload = _batch_payload(project, transcript, base_pattern, [slot], [slot], 1, 1)
    try:
        data = _json_with_image(llm, PROMPTS_SYSTEM, payload, reference, log)
        found = _map_prompts(data, [slot])
    except LLMError as exc:
        log(f"Aviso: no se pudo regenerar {slot.id} ({exc}). Uso la plantilla.")
        found = {}

    scene = found.get(slot.id)
    prompt = (
        _final_prompt(scene, base_pattern, project.aspect)
        if scene
        else template_prompt(slot, base_pattern, project.aspect)
    )
    return ImagePrompt(slot.id, prompt, 0, fingerprint)


def resolve_base_pattern(
    project: Project,
    transcript: Transcript,
    llm: LLM,
    log: Log,
    reference: Path | None = None,
) -> str:
    """Patrón visual fijo: descripción de la referencia + estilo + paleta.

    Se reutiliza si la referencia, el estilo y el idioma no cambiaron: así un
    cambio en una escena no obliga a reescribir el resto.
    """
    key = _base_key(project, transcript)
    if project.base_pattern.strip() and project.base_key == key:
        log("Patrón base reutilizado.")
        return project.base_pattern

    if llm.name == "template":
        return _template_base_pattern(project, reference)

    if reference is not None:
        base = generate_base_prompt(
            project, transcript, llm, project.style.strip(), log, reference=reference
        )
    elif _style_images(project):
        base = generate_base_prompt(
            project, transcript, llm, project.style.strip(), log, reference=None
        )
    else:
        base = resolve_style(project, transcript, llm, log)

    style = project.style.strip()
    if style and style.lower() not in base.lower():
        base = f"{base.rstrip('.')}. Fixed style: {style.rstrip('.')}."
    project.base_key = key
    return base


def resolve_style(
    project: Project,
    transcript: Transcript,
    llm: LLM,
    log: Log,
) -> str:
    """Estilo visual cuando no hay imagen de referencia."""
    if project.style.strip():
        return project.style.strip()
    if llm.name == "template":
        return FALLBACK_STYLE

    payload = {
        "topic": transcript.text[:MAX_TOPIC_CHARS // 2],
        "language": project.language,
        "aspect_ratio": project.aspect,
    }
    try:
        data = llm.json(STYLE_SYSTEM, json.dumps(payload, ensure_ascii=False))
    except LLMError as exc:
        log(f"Aviso: no se pudo generar el estilo con IA ({exc}). Uso el estilo base.")
        return FALLBACK_STYLE

    if isinstance(data, dict):
        style = " ".join(str(data.get("style", "")).split())
    else:
        style = " ".join(str(data).split())
    return style or FALLBACK_STYLE


def generate_base_prompt(
    project: Project,
    transcript: Transcript,
    llm: LLM,
    style: str,
    log: Log,
    reference: Path | None = None,
) -> str:
    """Descripción fija de la referencia y el estilo, lista para cada prompt."""
    if reference is None:
        reference = _reference_image(project)
    if llm.name == "template":
        return _template_base_pattern(project, reference, style)

    styles = _style_images(project)
    images = ([reference] if reference is not None else []) + styles
    system = BASE_PATTERN_SYSTEM if reference is not None else STYLE_ONLY_SYSTEM
    payload = {
        "aspect_ratio": project.aspect,
        "style": style,
        "topic": transcript.text[:MAX_TOPIC_CHARS],
        "language": project.language,
        "has_reference": reference is not None,
        "style_examples": len(styles),
    }
    try:
        data = _json_with_images(llm, system, payload, images, log)
    except LLMError as exc:
        log(f"Aviso: no se pudo generar el patrón base ({exc}). Uso la plantilla.")
        return _template_base_pattern(project, reference, style)

    base = _base_text(data)
    if reference is not None and not _valid_base(base):
        log("Aviso: el patrón base no describe al personaje; reintento una vez.")
        try:
            data = _json_with_images(llm, system, payload, images, log)
            retry = _base_text(data)
            if _valid_base(retry):
                base = retry
        except LLMError as exc:
            log(f"Aviso: el reintento del patrón base falló ({exc}).")
    if styles and "example scenes" not in base.lower():
        base = (
            f"{base.rstrip('.')}. Match the palette, linework, shading and "
            "rendering of the attached example scenes; never copy their "
            "subjects, poses or backgrounds."
        )
    return base or _template_base_pattern(project, reference, style)


def _base_text(data: object) -> str:
    if isinstance(data, dict):
        return " ".join(str(data.get("base_pattern", "")).split())
    return " ".join(str(data).split())


def _valid_base(base: str) -> bool:
    text = base.lower()
    return "recurring host character" in text and "reference image" in text


def _template_base_pattern(
    project: Project,
    reference: Path | None,
    style: str = "",
) -> str:
    parts: list[str] = []
    if reference is not None:
        parts.append("the same character as the attached reference image")
    chosen = style.strip() or project.style.strip() or FALLBACK_STYLE
    parts.append(chosen)
    parts.append("consistent character, palette and lighting across every scene")
    if _style_images(project):
        parts.append(
            "match the palette, linework and rendering of the attached example scenes"
        )
    return ". ".join(part.rstrip(".") for part in parts if part) + "."


def template_prompt(slot: Slot, base_pattern: str, aspect: str) -> str:
    """Escena neutra en inglés: nunca mete la narración dentro de la imagen."""
    scene = KIND_SCENES.get(slot.kind, FALLBACK_SCENE)
    return _final_prompt(scene, base_pattern, aspect)


def _final_prompt(scene: str, base_pattern: str, aspect: str) -> str:
    base = " ".join(base_pattern.split()).strip()
    text = _clean_scene(scene)
    orientation = "vertical" if str(aspect).startswith("9:16") else "horizontal"
    suffix = f"{aspect} {orientation}"
    prefix = base.lower()[:60]
    if len(prefix) >= 20 and text.lower().startswith(prefix):
        text = text[len(base) :].lstrip(" .,;")
    parts = [base.rstrip(".")] if base else []
    if text:
        parts.append(text.rstrip("."))
    parts.append(suffix)
    return ". ".join(part for part in parts if part) + "."


def _clean_scene(raw: str) -> str:
    """Quita ids, formato y exceso de palabras del texto de una escena."""
    value = " ".join(str(raw or "").split())
    value = _SCENE_ID.sub("", value)
    value = _ASPECT.sub("", value)
    value = _SPACED_PUNCTUATION.sub(r"\1", value)
    value = " ".join(value.split()).strip(" .,;:")
    if len(value.split()) < MIN_SCENE_WORDS:
        return ""
    words = value.split()
    if len(words) > MAX_SCENE_WORDS:
        head = " ".join(words[:MAX_SCENE_WORDS])
        cut = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
        value = head[: cut + 1] if cut > 0 else head
    return value


def _fingerprints(
    slots: Sequence[Slot],
    base_pattern: str,
    aspect: str,
    video_title: str = "",
) -> dict[str, str]:
    return {
        slot.id: _fingerprint(slot, index, slots, base_pattern, aspect, video_title)
        for index, slot in enumerate(slots)
    }


def _fingerprint(
    slot: Slot,
    index: int,
    slots: Sequence[Slot],
    base_pattern: str,
    aspect: str,
    video_title: str = "",
) -> str:
    around = " ".join(
        item.text for item in slots[max(0, index - 2) : index + 3]
    )
    raw = "|".join(
        (base_pattern, aspect, slot.id, slot.kind, slot.text, around)
    )
    # El título solo entra si existe: los proyectos sin título conservan su huella.
    title = str(video_title or "").strip()
    if title:
        raw = f"{raw}|{title}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _base_key(project: Project, transcript: Transcript) -> str:
    images: list[str] = []
    if project.reference_image:
        images.append(_image_key(project.reference_image))
    images.extend(_image_key(path) for path in project.style_images)
    raw = "|".join(
        (
            *images,
            project.style,
            project.language,
            project.aspect,
            project.provider,
            project.llm_model,
            transcript.cache_key,
        )
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _image_key(path: Path) -> str:
    candidate = Path(path).expanduser()
    try:
        info = candidate.stat()
        return f"{candidate.resolve()}|{info.st_mtime_ns}|{info.st_size}"
    except OSError:
        return str(candidate)


def _reuse_prompts(
    prompts: Sequence[ImagePrompt],
    fingerprints: dict[str, str],
) -> dict[str, ImagePrompt]:
    reused: dict[str, ImagePrompt] = {}
    for item in prompts:
        fingerprint = fingerprints.get(item.slot_id)
        if fingerprint and item.fingerprint == fingerprint and item.prompt.strip():
            reused[item.slot_id] = item
    return reused


def generate_seo(
    project: Project,
    transcript: Transcript,
    llm: LLM,
    log: Log | None = None,
) -> Seo:
    log = log or (lambda _message: None)
    if llm.name == "template" or not transcript.text.strip():
        return _template_seo(project, transcript)

    payload = {
        "language": LANGUAGES.get(project.language, "el mismo idioma que la transcripción"),
        "transcript": transcript.text[:MAX_STORY_CHARS],
    }
    title = project.video_title.strip()
    if title:
        payload["working_title"] = title
    try:
        data = llm.json(SEO_SYSTEM, json.dumps(payload, ensure_ascii=False))
    except LLMError as exc:
        log(f"Aviso: SEO con IA no disponible ({exc}). Uso el generador local.")
        return _template_seo(project, transcript)

    if not isinstance(data, dict):
        return _template_seo(project, transcript)

    seo = Seo(
        title=" ".join(str(data.get("title", "")).split())[:100],
        description=str(data.get("description", "")).strip(),
        keywords=enforce_keywords(str(data.get("keywords", ""))),
    )
    if not seo.title or not seo.description:
        return _template_seo(project, transcript)
    return seo


def enforce_keywords(raw: str, limit: int = config.SEO_KEYWORDS_MAX) -> str:
    seen: set[str] = set()
    terms: list[str] = []
    for item in re.split(r"[,\n;]+", raw or ""):
        term = " ".join(item.split()).strip(" .")
        if not term:
            continue
        key = term.lower()
        if key in seen:
            continue
        candidate = ", ".join([*terms, term])
        if len(candidate) > limit:
            break
        seen.add(key)
        terms.append(term)
    return ", ".join(terms)


# ---------------------------------------------------------------- internos
def _reference_image(project: Project) -> Path | None:
    path = project.reference_image
    if not path:
        return None
    candidate = Path(path).expanduser()
    return candidate if candidate.is_file() else None


def _style_images(project: Project) -> list[Path]:
    result: list[Path] = []
    for item in project.style_images:
        candidate = Path(item).expanduser()
        if candidate.is_file():
            result.append(candidate)
    return result[:MAX_STYLE_IMAGES]


def _size_kb(path: Path) -> int:
    try:
        return max(1, path.stat().st_size // 1024)
    except OSError:
        return 0


def _with_vision(system: str, images: Sequence[Path]) -> str:
    if not images:
        return system
    marker = "Return only JSON:"
    if marker in system:
        return system.replace(marker, VISION_RULE + "\n" + marker, 1)
    return system.rstrip() + "\n" + VISION_RULE


def _json_with_images(
    llm: LLM,
    system: str,
    payload: dict[str, Any],
    images: Sequence[Path],
    log: Log,
) -> Any:
    """Llama al modelo con una o varias imágenes; degrada si el proveedor no puede."""
    text = json.dumps(payload, ensure_ascii=False)
    paths = [Path(path) for path in images if path is not None]
    if not paths:
        return llm.json(system, text)
    with_vision = _with_vision(system, paths)
    try:
        return llm.json(with_vision, text, image=list(paths))
    except LLMError as exc:
        log(f"Aviso: no se pudieron usar las imágenes de referencia ({exc}).")
        if len(paths) > 1:
            try:
                return llm.json(with_vision, text, image=[paths[0]])
            except LLMError as retry_exc:
                log(f"Aviso: la imagen principal tampoco sirvió ({retry_exc}).")
        return llm.json(system, text)


def _json_with_image(
    llm: LLM,
    system: str,
    payload: dict[str, Any],
    reference: Path | None,
    log: Log,
) -> Any:
    return _json_with_images(
        llm, system, payload, [reference] if reference is not None else [], log
    )


def _batch(
    project: Project,
    llm: LLM,
    base_pattern: str,
    transcript: Transcript,
    batch: Sequence[Slot],
    batches: Sequence[Sequence[Slot]],
    number: int,
    log: Log,
    reference: Path | None = None,
    fingerprints: dict[str, str] | None = None,
) -> list[ImagePrompt]:
    if llm.name == "template":
        return [
            ImagePrompt(
                slot.id,
                template_prompt(slot, base_pattern, project.aspect),
                number,
                (fingerprints or {}).get(slot.id, ""),
            )
            for slot in batch
        ]

    found: dict[str, str] = {}
    pending = list(batch)
    error: LLMError | None = None
    for attempt in (1, 2):
        payload = _batch_payload(
            project, transcript, base_pattern, pending, batch, number, len(batches)
        )
        try:
            data = _json_with_image(llm, PROMPTS_SYSTEM, payload, reference, log)
        except LLMError as exc:
            error = exc
            log(f"Aviso: el lote {number} falló ({exc}); reintento una vez.")
            continue
        found.update(_map_prompts(data, pending))
        pending = [slot for slot in batch if slot.id not in found]
        if not pending:
            break
        log(f"Lote {number}: faltan {len(pending)} prompts; reintento solo con esos.")

    if pending and error is not None and not found:
        raise error

    result: list[ImagePrompt] = []
    for slot in batch:
        scene = found.get(slot.id)
        prompt = (
            _final_prompt(scene, base_pattern, project.aspect)
            if scene
            else template_prompt(slot, base_pattern, project.aspect)
        )
        result.append(
            ImagePrompt(
                slot.id,
                prompt,
                number,
                (fingerprints or {}).get(slot.id, ""),
            )
        )
    return result


def _batch_payload(
    project: Project,
    transcript: Transcript,
    base_pattern: str,
    pending: Sequence[Slot],
    batch: Sequence[Slot],
    number: int,
    batch_count: int,
) -> dict[str, Any]:
    slots = project.slots
    order = {slot.id: index for index, slot in enumerate(slots)}
    first = order.get(batch[0].id, 0)
    last = order.get(batch[-1].id, len(slots) - 1)
    payload: dict[str, Any] = {
        "base_pattern": base_pattern,
        "aspect_ratio": project.aspect,
        "story": transcript.text[:MAX_STORY_CHARS],
        "batch": number,
        "batch_count": batch_count,
        "context_before": [slot.text for slot in slots[max(0, first - CONTEXT_SLOTS) : first]],
        "context_after": [slot.text for slot in slots[last + 1 : last + 1 + CONTEXT_SLOTS]],
        "slots": [
            {
                "slot_id": slot.id,
                "kind": slot.kind,
                "why": slot.why,
                "text": slot.text,
            }
            for slot in pending
        ],
    }
    tone = project.video_info.strip()
    if tone:
        payload["tone"] = tone
    title = project.video_title.strip()
    if title:
        payload["video_title"] = title
    return payload


def _map_prompts(data: object, batch: Sequence[Slot]) -> dict[str, str]:
    items = data.get("prompts") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return {}

    by_number = {_slot_number(slot.id): slot.id for slot in batch}
    mapping: dict[str, str] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        number = _slot_number(item.get("slot_id"))
        slot_id = by_number.get(number) if number is not None else None
        scene = _clean_scene(str(item.get("prompt", "")))
        if slot_id and scene:
            mapping[slot_id] = scene
    return mapping


def _slot_number(value: object) -> int | None:
    digits = "".join(char for char in str(value or "") if char.isdigit())
    return int(digits) if digits else None


def _template_seo(project: Project, transcript: Transcript) -> Seo:
    text = " ".join(transcript.text.split())
    title = _first_sentence(text)[:70] or Path(project.work_dir).name
    description = text[:900].strip()
    if len(text) > 900:
        description = description.rsplit(" ", 1)[0] + "…"
    keywords = enforce_keywords(", ".join(_top_terms(text, 15)))
    return Seo(title=title, description=description, keywords=keywords)


def _first_sentence(text: str) -> str:
    match = re.search(r"(.+?[.!?…])(?:\s|$)", text)
    return (match.group(1) if match else text).strip()


def _top_terms(text: str, limit: int) -> list[str]:
    words = re.findall(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{4,}", text.lower())
    counter = Counter(word for word in words if word not in STOPWORDS)
    ordered = sorted(counter.items(), key=lambda pair: (-pair[1], -len(pair[0])))
    return [word for word, _count in ordered[:limit]]


def _report(on_progress: Progress | None, pct: float, label: str) -> None:
    if on_progress:
        on_progress(pct, label)
