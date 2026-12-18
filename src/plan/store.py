"""Persistencia atómica del proyecto y de la transcripción."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Sequence

import config
from errors import PlanError
from plan import channel
from plan.models import Project, Seo, Slot, Transcript

REFERENCE_STEM = "reference"
STYLE_DIR = "styles"


def save(project: Project) -> None:
    _write(project.project_path, project.to_dict())


def load(work_dir: Path) -> Project:
    folder = Path(work_dir).expanduser().absolute()
    path = folder / "project.json"
    if not path.exists():
        raise PlanError("no hay proyecto en esa carpeta; crea uno primero")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise PlanError(f"project.json está dañado ({exc})") from exc
    project = Project.from_dict(data)
    # La carpeta manda: si el proyecto se movió, todo se reancla aquí.
    project.work_dir = folder
    project.input_path = _resolve_input(folder, project.input_path)
    project.reference_image = _resolve_reference(folder, project.reference_image)
    project.style_images = [_resolve_style(folder, item) for item in project.style_images]
    return project


def import_audio(project: Project, source: Path) -> Path:
    """Copia el audio elegido dentro del proyecto como `input.<ext>`."""
    audio = Path(source).expanduser()
    if not audio.is_file():
        raise PlanError("el archivo de audio no existe")
    suffix = audio.suffix.lower() or ".audio"
    project.work_dir.mkdir(parents=True, exist_ok=True)
    target = (project.work_dir / f"input{suffix}").absolute()
    if not _same_file(audio, target):
        shutil.copyfile(audio, target)
    for candidate in project.work_dir.glob("input.*"):
        if (
            candidate.is_file()
            and candidate.suffix.lower() in config.AUDIO_SUFFIXES
            and not _same_file(candidate, target)
        ):
            try:
                candidate.unlink()
            except OSError:
                pass
    return target


def save_transcript(project: Project, transcript: Transcript) -> None:
    _write(project.transcript_path, transcript.to_dict())


def load_transcript(project: Project) -> Transcript:
    if not project.transcript_path.exists():
        raise PlanError("todavía no hay transcripción; ejecuta primero el guion")
    try:
        data = json.loads(project.transcript_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise PlanError(f"transcript.json está dañado ({exc})") from exc
    return Transcript.from_dict(data)


def image_exists(project: Project, slot: Slot) -> bool:
    path = project.image_path(slot)
    return path.exists() and path.stat().st_size > 0


def missing_slots(project: Project) -> list[Slot]:
    return [slot for slot in project.slots if not image_exists(project, slot)]


# ------------------------------------------------------------- referencia
def save_reference(project: Project, source: Path, invalidate: bool = False) -> Path:
    """Copia la imagen a la carpeta del proyecto y la guarda como referencia.

    La copia vive junto a project.json (`reference.<ext>`), así que mover o
    borrar el archivo original no rompe el proyecto. Con `invalidate`, el patrón
    base y los prompts anteriores se borran porque dependían de la referencia
    vieja; el estilo fijo que haya escrito el usuario se conserva.
    """
    source = Path(source).expanduser()
    if not source.is_file():
        raise PlanError("la imagen de referencia no existe")
    suffix = source.suffix.lower()
    if suffix not in config.IMAGE_SUFFIXES:
        raise PlanError("formato de imagen no compatible; usa png, jpg, jpeg o webp")
    project.work_dir.mkdir(parents=True, exist_ok=True)
    target = (project.work_dir / f"{REFERENCE_STEM}{suffix}").absolute()
    if source.resolve() != target.resolve():
        shutil.copyfile(source, target)
    _remove_reference_copies(project.work_dir, keep=target)
    project.reference_image = target
    if invalidate:
        _invalidate_generated(project)
    save(project)
    return target


def clear_reference(project: Project, invalidate: bool = True) -> None:
    """Olvida la referencia y borra la copia que gestiona la app."""
    path = project.reference_image
    project.reference_image = None
    if invalidate:
        _invalidate_generated(project)
    save(project)
    if path and _is_managed_reference(project.work_dir, path):
        try:
            Path(path).unlink()
        except OSError:
            pass


def set_channel_prompt(
    project: Project, text: str, invalidate: bool = True
) -> bool:
    """Guarda el brief del canal e invalida lo que dependía del anterior.

    El brief entra en el guion, el patrón base, los prompts y el SEO; si cambia,
    esas salidas se borran para que no se reutilicen textos del canal viejo.
    Las imágenes ya generadas no se tocan.
    """
    value = channel.normalise(text)
    changed = project.channel_prompt != value
    project.channel_prompt = value
    if changed and invalidate:
        _invalidate_generated(project)
        project.seo = Seo()
    save(project)
    return changed


def set_character_enabled(
    project: Project, enabled: bool, invalidate: bool = True
) -> None:
    """Activa o desactiva el personaje fijo sin borrar su imagen guardada.

    El modo forma parte del patrón base y de los prompts; cambiarlo los invalida
    para que no se reutilicen textos escritos con el modo anterior.
    """
    enabled = bool(enabled)
    changed = project.use_character != enabled
    project.use_character = enabled
    if changed and invalidate:
        _invalidate_generated(project)
    save(project)


def save_style_images(project: Project, sources: Sequence[Path]) -> list[Path]:
    """Copia las imágenes de referencia a `styles/` y guarda la lista.

    Los archivos que ya viven en `styles/` conservan su nombre: quitar
    `style-02` deja `style-01` y `style-03`, sin renumerar. Las imágenes
    externas toman el siguiente número libre.
    """
    unique: list[Path] = []
    seen: set[str] = set()
    for item in sources:
        source = Path(item).expanduser()
        key = str(source.resolve()) if source.exists() else str(source)
        if key in seen:
            continue
        seen.add(key)
        unique.append(source)
    minimum, maximum = config.reference_limits()
    if len(unique) < minimum or len(unique) > maximum:
        raise PlanError(
            f"se necesitan entre {minimum} y {maximum} imágenes de referencia "
            f"(hay {len(unique)})"
        )

    folder = project.work_dir / STYLE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    used = _style_numbers(folder)
    targets: list[Path] = []
    copied = False
    for source in unique:
        if not source.is_file():
            raise PlanError(f"no existe la imagen de estilo: {source.name}")
        suffix = source.suffix.lower()
        if suffix not in config.IMAGE_SUFFIXES:
            raise PlanError(
                f"formato no compatible en {source.name}; usa png, jpg, jpeg o webp"
            )
        if _same_file(source.parent, folder):
            target = source.resolve()
        else:
            number = max(used, default=0) + 1
            target = (folder / f"style-{number:02d}{suffix}").absolute()
            if not _same_file(source, target):
                shutil.copyfile(source, target)
                copied = True
            used.add(number)
        targets.append(target)

    _remove_style_copies(folder, keep=targets)
    changed = [str(path) for path in project.style_images] != [str(path) for path in targets]
    project.style_images = targets
    if changed or copied:
        _invalidate_generated(project)
    save(project)
    return targets


def clear_style_images(project: Project, invalidate: bool = True) -> None:
    """Olvida las escenas de ejemplo y borra las copias que gestiona la app."""
    folder = project.work_dir / STYLE_DIR
    project.style_images = []
    if invalidate:
        _invalidate_generated(project)
    save(project)
    if folder.is_dir():
        for candidate in folder.glob("style-*"):
            if _style_number(candidate) is None:
                continue
            try:
                candidate.unlink()
            except OSError:
                pass


def _invalidate_generated(project: Project) -> None:
    project.prompts = []
    project.base_prompt = ""
    project.base_pattern = ""
    project.base_key = ""


def _style_number(path: Path) -> int | None:
    stem = Path(path).stem
    if not stem.startswith("style-"):
        return None
    part = stem.split("-", 1)[1]
    return int(part) if part.isdigit() else None


def _style_numbers(folder: Path) -> set[int]:
    numbers: set[int] = set()
    for candidate in Path(folder).glob("style-*"):
        if not candidate.is_file():
            continue
        number = _style_number(candidate)
        if number is not None:
            numbers.add(number)
    return numbers


def _remove_style_copies(folder: Path, keep: Sequence[Path]) -> None:
    keep_set = {str(Path(path).resolve()) for path in keep}
    for candidate in Path(folder).glob("style-*"):
        if not candidate.is_file() or _style_number(candidate) is None:
            continue
        try:
            same = str(candidate.resolve()) in keep_set
        except OSError:
            same = str(candidate) in keep_set
        if same:
            continue
        try:
            candidate.unlink()
        except OSError:
            pass


def _candidate(folder: Path, path: Path | None) -> Path:
    text = str(path or "").strip()
    if not text or text == ".":
        return folder / "audio.wav"
    candidate = Path(text)
    return candidate if candidate.is_absolute() else folder / candidate


def _inside(folder: Path, path: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except (ValueError, OSError):
        return False


def _resolve_input(folder: Path, path: Path) -> Path:
    for candidate in sorted(folder.glob("input.*")):
        if candidate.is_file() and candidate.suffix.lower() in config.AUDIO_SUFFIXES:
            return candidate
    candidate = _candidate(folder, path)
    if candidate.is_file() and _inside(folder, candidate):
        return candidate
    audio = folder / "audio.wav"
    if audio.is_file():
        return audio
    return candidate


def _resolve_reference(folder: Path, path: Path | None) -> Path | None:
    if path:
        candidate = _candidate(folder, path)
        if candidate.is_file() and _inside(folder, candidate):
            return candidate
    for candidate in sorted(folder.glob(f"{REFERENCE_STEM}.*")):
        if candidate.is_file() and candidate.suffix.lower() in config.IMAGE_SUFFIXES:
            return candidate
    if path:
        candidate = _candidate(folder, path)
        if candidate.is_file():
            return candidate
    return _candidate(folder, path) if path else None


def _resolve_style(folder: Path, path: Path) -> Path:
    candidate = _candidate(folder, path)
    if candidate.is_file() and _inside(folder, candidate):
        return candidate
    fallback = folder / STYLE_DIR / candidate.name
    if fallback.is_file():
        return fallback
    return candidate


def _same_file(left: Path, right: Path) -> bool:
    try:
        return Path(left).resolve() == Path(right).resolve()
    except OSError:
        return False


def _remove_reference_copies(work_dir: Path, keep: Path) -> None:
    keep = Path(keep)
    for candidate in Path(work_dir).glob(f"{REFERENCE_STEM}.*"):
        if not candidate.is_file():
            continue
        try:
            same = candidate.resolve() == keep.resolve()
        except OSError:
            same = candidate == keep
        if same:
            continue
        try:
            candidate.unlink()
        except OSError:
            pass


def _is_managed_reference(work_dir: Path, path: Path) -> bool:
    path = Path(path)
    try:
        return path.parent.resolve() == Path(work_dir).resolve() and path.stem == REFERENCE_STEM
    except OSError:
        return False


def _write(path: Path, payload: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
