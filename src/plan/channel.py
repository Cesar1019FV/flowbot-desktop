"""Brief de canal: dirección extra del dueño del canal para las etapas de IA.

El texto es opcional. Cuando existe se añade a los prompts de sistema como una
capa de contexto editorial y visual; nunca sustituye las reglas del sistema ni
se escribe literal en los prompts de imagen.
"""

from __future__ import annotations

import config
from plan.models import Project

EN_MARKER = "Return only JSON:"
ES_MARKER = "Devuelve SOLO JSON:"

_HEADINGS = {
    "en": (
        "CHANNEL BRIEF (extra direction from the channel owner):\n"
        "{brief}\n\n"
        "Apply it to tone, subject, visual identity, pacing preferences and format. "
        "If it contradicts any rule above, the rules above always win."
    ),
    "es": (
        "BRIEF DEL CANAL (dirección extra del dueño del canal):\n"
        "{brief}\n\n"
        "Aplícalo al tono, el tema, la identidad visual, las preferencias de ritmo y "
        "el formato. Si contradice cualquier regla anterior, mandan las reglas anteriores."
    ),
}


def normalise(text: object) -> str:
    """Colapsa espacios y limita la longitud del brief."""
    value = " ".join(str(text or "").split()).strip()
    limit = max(1, int(config.MAX_CHANNEL_CHARS))
    if len(value) > limit:
        value = value[:limit].rstrip()
    return value


def brief(project: Project) -> str:
    """Texto normalizado del brief del proyecto; vacío si no tiene."""
    return normalise(project.channel_prompt)


def with_brief(system: str, project: Project, lang: str = "en") -> str:
    """Añade el brief al prompt de sistema antes de la orden de JSON."""
    text = brief(project)
    if not text:
        return system
    heading = _HEADINGS.get(lang, _HEADINGS["en"]).format(brief=text)
    marker = EN_MARKER if lang == "en" else ES_MARKER
    if marker not in system:
        marker = ES_MARKER if ES_MARKER in system else EN_MARKER
    if marker in system:
        return system.replace(marker, f"{heading}\n\n{marker}", 1)
    return f"{system.rstrip()}\n\n{heading}"


def block_sentence(project: Project) -> str:
    """Frase para la cabecera de los bloques de Flow; vacía si no hay brief."""
    text = brief(project)
    if not text:
        return ""
    return (
        "Channel direction (use it only to guide tone and visual consistency; "
        f"never render this brief as text in the images): {text} "
    )
