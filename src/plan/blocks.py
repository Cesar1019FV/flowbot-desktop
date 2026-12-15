"""Bloques de escenas listos para pegar en Flow.

Cada bloque agrupa exactamente 20 escenas (el último puede llevar menos),
empieza con la instrucción para el agente de Flow y sigue con una línea
`s001: prompt` por escena. El patrón base del personaje y del estilo ya viaja
dentro de cada prompt, no como párrafo aparte.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import config
from plan.models import Project, Slot

FLOW_INSTRUCTION = (
    "INSTRUCTIONS FOR FLOW: Generate exactly {count} images, one per scene line "
    "below (scenes {first} to {last}). Each line that starts with a scene id "
    'followed by a colon (for example, "s001:") is an independent prompt. Do not '
    "skip any line and do not combine scenes into one image. Keep the same "
    "character and the same visual style in every image. {reference}"
    "Order the images by scene id. Name each image with its scene id in Flow's "
    "title or caption, never inside the picture."
)


@dataclass(frozen=True)
class Block:
    number: int
    start_id: str
    end_id: str
    text: str

    @property
    def label(self) -> str:
        return f"Bloque {self.number} · {self.start_id}–{self.end_id}"

    @property
    def size(self) -> int:
        body = self.text.split("\n\n", 1)[-1]
        return len([line for line in body.splitlines() if line.strip()])


def build_blocks(project: Project) -> list[Block]:
    """Agrupa los prompts del proyecto en bloques listos para copiar."""
    prompts = {
        item.slot_id: " ".join(item.prompt.split())
        for item in project.prompts
        if item.prompt.strip()
    }
    if not prompts:
        return []

    blocks: list[Block] = []
    for number, batch in enumerate(_batches(project.slots, config.BATCH_SIZE), start=1):
        present = [slot for slot in batch if slot.id in prompts]
        if not present:
            continue
        lines = [f"{slot.id}: {prompts[slot.id]}" for slot in present]
        header = FLOW_INSTRUCTION.format(
            count=len(present),
            first=present[0].id,
            last=present[-1].id,
            reference=_reference_sentence(project),
        )
        blocks.append(
            Block(
                number=number,
                start_id=present[0].id,
                end_id=present[-1].id,
                text=f"{header}\n\n" + "\n".join(lines),
            )
        )
    return blocks


def _has_reference(project: Project) -> bool:
    path = project.reference_image
    return bool(path and Path(path).expanduser().is_file())


def _has_style_examples(project: Project) -> bool:
    return any(Path(path).expanduser().is_file() for path in project.style_images)


def _reference_sentence(project: Project) -> str:
    parts: list[str] = []
    if _has_reference(project):
        parts.append("Use the attached character image as the visual anchor.")
    if _has_style_examples(project):
        parts.append(
            "Use the attached example scenes only for palette, linework, shading "
            "and rendering; never copy their subjects, poses or backgrounds."
        )
    return (" ".join(parts) + " ") if parts else ""


def _batches(slots: Sequence[Slot], size: int) -> list[list[Slot]]:
    step = max(1, int(size))
    return [list(slots[index : index + step]) for index in range(0, len(slots), step)]
