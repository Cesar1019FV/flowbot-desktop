"""Genera las imágenes de cada slot a través de flow-mcp.

flow-mcp se encarga de Chrome, Flow, las pausas y la descarga. Aquí solo se
preparan las escenas, se espera y se copian los archivos a `images/sXXX.png`.

Por defecto las imágenes las hace el agente de Flow (`POST /api/agent`): recibe
el guion entero, escribe y pulsa Start una sola vez. Es la única ruta que deja
el toggle del agente encendido; el composer clásico obliga a apagarlo y a
configurar modelo, aspecto y x1 en cada imagen.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Callable, Sequence

import config
from errors import FlowServiceError, StopRequested
from flow import service

Item = tuple[str, str, Path]  # slot_id, prompt, destino
Progress = Callable[[float, str], None]
Log = Callable[[str], None]
BATCH = 20  # 20 escenas por tanda; flow-mcp también parte el agente en 20
_SCENE = re.compile(r"scene-(\d+)")


def generate(
    project_name: str,
    items: Sequence[Item],
    aspect: str,
    stop,
    log: Log | None = None,
    on_progress: Progress | None = None,
    fresh_project: bool | None = None,
    agent_model: str = "",
    agent_references: Sequence[tuple[str | Path, str]] | None = None,
) -> list[Path]:
    log = log or (lambda _message: None)
    if not items:
        return []

    # Un proyecto de Flow por tanda: si una tanda anterior se interrumpió, Flow
    # puede seguir generando esa imagen en su proyecto de antes, y esa tile
    # terminaría contándose como resultado de la tanda nueva.
    fresh = config.flow_mcp_fresh_project() if fresh_project is None else fresh_project
    flow_project = service.project_title(project_name) if fresh else project_name

    service.ensure_server(log)
    service.ensure_ready(flow_project, log, fresh=fresh)

    run = _run_agent if config.flow_mcp_agent_only() else _run_batch
    total = len(items)
    saved: list[Path] = []
    errors: list[str] = []
    for start in range(0, total, BATCH):
        if stop.is_set():
            raise StopRequested()
        chunk = list(items[start : start + BATCH])
        chunk_saved, chunk_errors = run(
            flow_project,
            chunk,
            aspect,
            stop,
            log,
            on_progress,
            len(saved),
            total,
            agent_model,
            agent_references,
        )
        saved.extend(chunk_saved)
        errors.extend(chunk_errors)

    if errors:
        raise FlowServiceError("; ".join(errors[:5]))
    return saved


def _run_agent(
    flow_project: str,
    chunk: Sequence[Item],
    aspect: str,
    stop,
    log: Log,
    on_progress: Progress | None,
    done_before: int,
    total: int,
    agent_model: str = "",
    agent_references: Sequence[tuple[str | Path, str]] | None = None,
) -> tuple[list[Path], list[str]]:
    """Un solo trabajo del agente para todo el lote; una imagen por escena."""
    result = service.agent(
        flow_project,
        [prompt for _slot, prompt, _target in chunk],
        aspect,
        model=agent_model,
        references=agent_references,
    )
    jobs = result.get("jobs") or []
    if not jobs:
        raise FlowServiceError("flow-mcp no devolvió ningún trabajo de generación.")
    job_id = jobs[0]["id"]
    output_dir = result.get("output_dir", "")
    first = _scene_number(str(jobs[0].get("scene") or ""))

    try:
        final = _wait_all([job_id], stop, log, on_progress, done_before, total)
    except StopRequested:
        try:
            service.cancel(job_id)
        except FlowServiceError as exc:
            log(f"{job_id} sigue generando en Flow: {exc.user_message}")
        except Exception:  # noqa: BLE001 - cancelar es best-effort
            log(f"No se pudo cancelar {job_id}.")
        raise

    job = (final.get("jobs") or jobs)[0]
    files = _scene_files(job.get("files") or [])
    saved: list[Path] = []
    errors: list[str] = []
    for offset, (slot_id, _prompt, target) in enumerate(chunk):
        # flow-mcp names each tile scene-NN in exact scene order. The slot id (s021 -> 21) is the canonical scene
        # number, so a partial or retried batch does not depend on files arriving consecutively.
        slot_number = _slot_number(slot_id)
        number = slot_number if slot_number is not None else first + offset
        if job.get("status") != "done":
            errors.append(f"{slot_id}: {job.get('error') or job.get('note') or 'sin resultado'}")
            continue
        source = files.get(number) or _numbered_file(output_dir, number)
        if source is None:
            errors.append(f"{slot_id}: Flow no entregó la imagen {number}")
            continue
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        saved.append(target)
        if on_progress:
            done = done_before + len(saved)
            on_progress(done / total * 100, f"Imagen {done}/{total}")
    return saved, errors


def _run_batch(
    flow_project: str,
    chunk: Sequence[Item],
    aspect: str,
    stop,
    log: Log,
    on_progress: Progress | None,
    done_before: int,
    total: int,
    agent_model: str = "",
    agent_references: Sequence[tuple[str | Path, str]] | None = None,
) -> tuple[list[Path], list[str]]:
    """Camino clásico: una generación por escena (apaga el agente en Flow)."""
    model = config.flow_mcp_image_model()
    scenes = [service.scene(prompt, aspect, model) for _slot, prompt, _target in chunk]
    result = service.generate(flow_project, scenes)
    jobs = result.get("jobs") or []
    job_ids = [job["id"] for job in jobs]
    if not job_ids:
        raise FlowServiceError("flow-mcp no devolvió ningún trabajo de generación.")
    output_dir = result.get("output_dir", "")

    try:
        final = _wait_all(job_ids, stop, log, on_progress, done_before, total)
    except StopRequested:
        for job_id in job_ids:
            try:
                service.cancel(job_id)
            except FlowServiceError as exc:
                log(f"{job_id} sigue generando en Flow: {exc.user_message}")
            except Exception:  # noqa: BLE001 - cancelar es best-effort
                log(f"No se pudo cancelar {job_id}.")
        raise

    final_jobs = final.get("jobs") or jobs
    saved: list[Path] = []
    errors: list[str] = []
    for index, (slot_id, _prompt, target) in enumerate(chunk):
        job = final_jobs[index] if index < len(final_jobs) else {}
        if job.get("status") != "done":
            errors.append(f"{slot_id}: {job.get('error') or job.get('note') or 'sin resultado'}")
            continue
        source = _source_file(job, output_dir)
        if source is None:
            errors.append(f"{slot_id}: no encuentro el archivo descargado")
            continue
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        saved.append(target)
        if on_progress:
            done = done_before + len(saved)
            on_progress(done / total * 100, f"Imagen {done}/{total}")
    return saved, errors


def _wait_all(
    job_ids: list[str],
    stop,
    log: Log,
    on_progress: Progress | None,
    done_before: int,
    total: int,
) -> dict:
    last = ""
    while True:
        if stop.is_set():
            raise StopRequested()
        state = service.wait(job_ids, config.flow_mcp_wait())
        jobs = state.get("jobs") or []
        done = sum(1 for job in jobs if job.get("status") == "done")
        # En el agente hay un solo job para 20 escenas: los archivos ya descargados
        # dan el avance real; en el compositor clásico cada job es una imagen.
        files = sum(len(job.get("files") or []) for job in jobs)
        current = min(total, done_before + max(files, done))
        if on_progress and total:
            on_progress(current / total * 100, f"Imagen {current}/{total}")
        if state.get("finished"):
            return state
        # El agente cuenta lo que está haciendo ("3 rendering", "downloading scene 4").
        progress = " · ".join(
            message for message in (str(job.get("progress") or "").strip() for job in jobs) if message
        )
        if progress:
            if progress != last:
                log(progress)
                last = progress
        else:
            log(f"Flow sigue generando ({done_before + done}/{total})…")


def _scene_number(stem: str) -> int:
    """Primer número de escena del lote: 'scene-07' → 7."""
    match = _SCENE.search(stem)
    return int(match.group(1)) if match else 1


def _slot_number(slot_id: str) -> int | None:
    """Número de escena del slot: 's021' → 21."""
    match = re.search(r"(\d+)$", str(slot_id))
    return int(match.group(1)) if match else None


def _scene_files(files: Sequence[str]) -> dict[int, Path]:
    """Archivos descargados, indexados por su número de escena."""
    found: dict[int, Path] = {}
    for file in files:
        path = Path(file)
        match = _SCENE.search(path.stem)
        if match and path.exists():
            found.setdefault(int(match.group(1)), path)
    return found


def _numbered_file(output_dir: str, number: int) -> Path | None:
    """Busca `scene-NN.ext` en la carpeta del proyecto cuando el job no la lista."""
    if not output_dir:
        return None
    base = Path(output_dir)
    for suffix in (".png", ".jpg", ".jpeg", ".webp"):
        candidate = base / f"scene-{number:02d}{suffix}"
        if candidate.exists():
            return candidate
    return None


def _source_file(job: dict, output_dir: str) -> Path | None:
    files = job.get("files") or []
    if files:
        source = Path(files[0])
        if source.exists():
            return source
    stem = job.get("scene") or ""
    if output_dir and stem:
        base = Path(output_dir)
        for suffix in (".png", ".jpg", ".jpeg", ".webp"):
            candidate = base / f"{stem}{suffix}"
            if candidate.exists():
                return candidate
        matches = sorted(base.glob(f"{stem}.*"))
        if matches:
            return matches[0]
    return None
