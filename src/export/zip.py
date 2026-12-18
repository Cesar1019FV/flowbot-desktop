"""Empaqueta imágenes, plan, prompts y SEO en un ZIP."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Callable

from plan.models import Project

Log = Callable[[str], None]


def create(project: Project, log: Log | None = None) -> Path:
    log = log or (lambda _message: None)
    target = project.zip_path
    target.parent.mkdir(parents=True, exist_ok=True)

    included = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        for slot in project.slots:
            image = project.image_path(slot)
            if image.exists():
                bundle.write(image, f"images/{image.name}")
                included += 1
        bundle.writestr(
            "timeline.json",
            json.dumps([slot.to_dict() for slot in project.slots], ensure_ascii=False, indent=2),
        )
        bundle.writestr(
            "prompts.json",
            json.dumps([prompt.to_dict() for prompt in project.prompts], ensure_ascii=False, indent=2),
        )
        bundle.writestr("seo.txt", _seo_text(project))
        bundle.writestr("manifest.csv", _manifest_csv(project))
        if project.srt_path.exists():
            bundle.write(project.srt_path, "video.srt")

    log(f"ZIP creado con {included}/{len(project.slots)} imágenes.")
    return target


def _seo_text(project: Project) -> str:
    seo = project.seo
    return (
        f"TÍTULO\n{seo.title or '(sin generar)'}\n\n"
        f"DESCRIPCIÓN\n{seo.description or '(sin generar)'}\n\n"
        f"KEYWORDS\n{seo.keywords or '(sin generar)'}\n"
    )


def _manifest_csv(project: Project) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([
        "index", "slot_id", "start", "end", "duration", "frames", "effect", "image", "text"
    ])
    for slot in project.slots:
        image = project.image_path(slot)
        writer.writerow([
            slot.index,
            slot.id,
            f"{slot.start:.3f}",
            f"{slot.end:.3f}",
            f"{slot.duration:.3f}",
            slot.frames,
            slot.effect or "none",
            image.name if image.exists() else "",
            " ".join(slot.text.split()),
        ])
    return buffer.getvalue()
