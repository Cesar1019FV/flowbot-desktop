"""Orquesta el proyecto: guion, prompts, imágenes, ZIP, vídeo y SEO.

Uso desde la interfaz o como lote:

    python src/runner.py <carpeta-del-proyecto> --step all
    python src/runner.py <carpeta-del-proyecto> --step video   # explícito

El vídeo NUNCA se renderiza dentro de "all": solo con --step video o con el
botón "Obtener vídeo con audio", porque tarda varios minutos.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import threading
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import config
from errors import (
    AppError,
    FlowServiceError,
    LLMError,
    MissingImages,
    PlanError,
    StopRequested,
    TranscriptionError,
)
from export import zip as zip_export
from flow import images as flow_images, manual, service
from llm.base import create as create_llm
from media import audio, stills
from media import subs_layout, subs_render
from plan import beats as beats_plan
from plan import blocks as block_plan
from plan import channel as channel_plan
from plan import prompts as prompt_plan
from plan import rhythm as rhythm_plan
from plan import store, timeline
from plan.models import (
    Project,
    Seo,
    Slot,
    SubtitleStyle,
    Transcript,
    Word,
)
from speech import align as word_align
from speech import transcribe as transcriber

Emit = Callable[[dict[str, Any]], None]
Stop = threading.Event
Log = Callable[[str], None]
Progress = Callable[[float, str], None]


# ------------------------------------------------------------------ etapas
def plan(work_dir: str, emit: Emit, stop: Stop) -> None:
    project = _load(work_dir)
    log, progress = _log(emit), _progress(emit)

    source = project.input_path
    if not source.exists():
        source = project.audio_path
    if not source.exists():
        raise PlanError("no encuentro el audio del proyecto (input.* ni audio.wav)")

    progress(2, "Audio")
    if source.resolve() != project.audio_path.resolve():
        log(f"Preparando audio: {source.name}")
        audio.normalize(source, project.audio_path)
    else:
        log("Reutilizando el audio normalizado del proyecto.")
    total = audio.duration(project.audio_path)
    log(f"Duración del audio: {total:.1f} s ({_clock(total)})")

    transcript = _transcript(project, stop, log, progress)
    if stop.is_set():
        raise StopRequested()

    preview = " ".join(transcript.text.split())[:180]
    if preview:
        log(f"Muestra del audio: «{preview}»")
    _log_channel(project, log)

    progress(82, "Guion")
    llm = None
    try:
        llm = create_llm(project.provider, project.llm_model)
    except LLMError as exc:
        log(f"Aviso: IA no disponible ({exc}). Uso el reparto local.")

    old_signature = _slots_signature(project.slots)
    progress(86, "Guion")
    slots = _ai_slots(project, transcript, llm, log, stop, progress)
    if slots is None:
        progress(88, "Planificando")
        log("Planificando imágenes con el reparto local (pausas + ritmo).")
        phrases = rhythm_plan.ensure(project, transcript, log)
        project.slots = timeline.plan_timeline(
            transcript, project.zones, project.fps, phrases=phrases, log=log
        )
        project.plan_source = "local"
    else:
        project.slots = slots
        project.plan_source = "ai"

    if stop.is_set():
        raise StopRequested()
    if old_signature and old_signature != _slots_signature(project.slots):
        log(
            "Aviso: el plan cambió respecto al anterior. "
            "Las imágenes existentes pueden no coincidir: bórralas o regenéralas."
        )
    project.prompts = []
    project.seo = Seo()
    store.save(project)

    _log_plan(project, log)
    _warn_ranges(project, log)
    log(f"Plan listo: {len(project.slots)} imágenes.")
    emit({"type": "done", "msg": f"{len(project.slots)} imágenes planificadas."})


def generate_prompts(work_dir: str, emit: Emit, stop: Stop) -> None:
    project = _load(work_dir)
    transcript = store.load_transcript(project)
    if stop.is_set():
        raise StopRequested()

    log, progress = _log(emit), _progress(emit)
    if prompt_plan.clean_legacy_style(project):
        store.save(project)
        log("Estilo viejo de plantilla descartado.")
    log("Preparando el proveedor de IA…")
    llm = create_llm(project.provider, project.llm_model)
    endpoint = getattr(llm, "base_url", "") or "sin URL"
    model = getattr(llm, "model", "") or project.llm_model or "por defecto"
    log(f"Proveedor: {project.provider} · {endpoint} · modelo: {model}")
    _log_channel(project, log)
    log("Generando patrón base y prompts en inglés…")

    base_pattern, items = prompt_plan.generate(
        project, transcript, llm, log=log, on_progress=progress, stop=stop
    )
    project.base_pattern = base_pattern
    project.prompts = items
    project.base_prompt = ""

    log(f"Patrón base: {base_pattern[:180]}")
    if items:
        log(f"Muestra de prompt: «{items[0].prompt[:170]}»")

    store.save(project)
    blocks = block_plan.build_blocks(project)
    log(f"Prompts listos: {len(items)} en {len(blocks)} bloques.")
    emit({"type": "done", "msg": f"{len(items)} prompts en {len(blocks)} bloques."})


def regenerate_prompt(job: Any, emit: Emit, stop: Stop) -> None:
    """Reescribe un solo prompt; `job` es (carpeta del proyecto, id de escena)."""
    work_dir, slot_id = job
    project = _load(str(work_dir))
    transcript = store.load_transcript(project)
    slot = next((item for item in project.slots if item.id == slot_id), None)
    if slot is None:
        raise PlanError(f"no existe la escena {slot_id} en el plan")
    if stop.is_set():
        raise StopRequested()

    log = _log(emit)
    log(f"Regenerando el prompt de {slot_id}…")
    llm = create_llm(project.provider, project.llm_model)
    item = prompt_plan.regenerate_one(project, transcript, llm, slot, log)

    order = {scene.id: index for index, scene in enumerate(project.slots)}
    project.prompts = [prompt for prompt in project.prompts if prompt.slot_id != slot_id]
    project.prompts.append(item)
    project.prompts.sort(key=lambda prompt: order.get(prompt.slot_id, len(order)))
    store.save(project)
    log(f"Muestra: «{item.prompt[:170]}»")
    emit({"type": "done", "msg": f"Prompt de {slot_id} regenerado."})


def export_prompts(work_dir: str, emit: Emit, stop: Stop) -> None:
    project = _load(work_dir)
    blocks = block_plan.build_blocks(project)
    if not blocks:
        raise PlanError("no hay prompts; genera primero los prompts en la pestaña Prompts")

    files = manual.export(
        project.work_dir,
        [block.text for block in blocks],
        log=_log(emit),
    )
    emit({
        "type": "done",
        "msg": f"{len(files)} bloques exportados.",
        "paths": [str(path) for path in files],
    })


def images_flow(work_dir: str, emit: Emit, stop: Stop) -> None:
    project = _load(work_dir)
    missing = store.missing_slots(project)
    if not missing:
        emit({"type": "done", "msg": "Todas las imágenes ya están descargadas."})
        return

    mapping = {prompt.slot_id: prompt.prompt for prompt in project.prompts}
    without_prompt = [slot.id for slot in missing if not mapping.get(slot.id)]
    if without_prompt:
        raise PlanError(f"faltan prompts para {len(without_prompt)} imágenes; regenéralos.")

    batches = _flow_batches(project)
    log = _log(emit)
    log(f"Generando {len(missing)} imágenes en Flow · {len(batches)} bloques de 20…")

    flow_project = service.project_title(project.work_dir.name or "FlowBot")
    service.ensure_ready(flow_project, log, fresh=True)
    pending = service.cancel_queued(flow_project)
    if pending:
        log(f"Cancelados {pending} trabajos pendientes de Flow.")

    # Las referencias se suben antes de encender el agente: en modo agente Flow
    # esconde el menú de subida. Luego se reutilizan con asset:<nombre>.
    agent_references = _flow_references(flow_project, project, log)

    agent_model = config.flow_mcp_agent_model()
    if agent_model:
        log(f"Configurando el agente de Flow: {agent_model}…")
        configured = service.agent_settings(flow_project, agent_model, project.aspect)
        log(f"Agente configurado: {configured.get('model', agent_model)}")

    saved = 0
    total = len(batches)
    for index, batch in enumerate(batches, start=1):
        if stop.is_set():
            raise StopRequested()
        items = [(slot.id, mapping[slot.id], project.image_path(slot)) for slot in batch]
        log(f"Bloque {index}/{total} · {batch[0].id}–{batch[-1].id} · {len(items)} imágenes")
        saved += _generate_block(
            flow_project,
            project,
            items,
            index,
            total,
            stop,
            emit,
            log,
            agent_model,
            agent_references,
        )
        log(f"Bloque {index}/{total} listo.")

    emit({"type": "done", "msg": f"{saved} imágenes procesadas."})


def _generate_block(
    flow_project: str,
    project: Project,
    items: list,
    index: int,
    total: int,
    stop: Stop,
    emit: Emit,
    log: Log,
    agent_model: str,
    agent_references: list[tuple[str, str]] | None,
) -> int:
    """Genera un bloque; si Flow no adjunta los ejemplos, reintenta con el personaje."""
    try:
        return len(
            flow_images.generate(
                flow_project,
                items,
                project.aspect,
                stop,
                log,
                on_progress=_block_progress(emit, index, total),
                fresh_project=False,
                agent_model=agent_model,
                agent_references=agent_references,
            )
        )
    except FlowServiceError as exc:
        fallback = _host_only(agent_references)
        if not fallback or not _reference_attach_error(exc):
            raise
        log(
            f"Aviso: Flow no adjuntó las referencias ({exc.user_message}). "
            "Reintento el bloque solo con el personaje."
        )
        return len(
            flow_images.generate(
                flow_project,
                items,
                project.aspect,
                stop,
                log,
                on_progress=_block_progress(emit, index, total),
                fresh_project=False,
                agent_model=agent_model,
                agent_references=fallback,
            )
        )


def _host_only(references: list[tuple[str, str]] | None) -> list[tuple[str, str]] | None:
    if not references:
        return None
    chosen = [(value, name) for value, name in references if name == "host"]
    return chosen or None


def _reference_attach_error(exc: FlowServiceError) -> bool:
    text = exc.user_message.lower()
    return "reference" in text and ("attach" in text or "adjunt" in text)


def _flow_references(
    flow_project: str,
    project: Project,
    log: Log,
) -> list[tuple[str, str]] | None:
    """Sube personaje (si está activo) y referencias una vez; reutiliza asset:."""
    if not config.flow_mcp_agent_only():
        return None

    items: list[tuple[Path, str]] = []
    host = project.reference_image
    if project.use_character and host and Path(host).is_file():
        items.append((Path(host), "host"))
    if config.flow_mcp_style_refs():
        references = [
            Path(path)
            for path in project.style_images
            if Path(path).is_file()
        ]
        _minimum, maximum = config.reference_limits()
        items.extend(
            (path, f"ref-{index}")
            for index, path in enumerate(references[:maximum], start=1)
        )
    if not items:
        return None

    references = _flow_assets(flow_project, items, log)
    log("Referencias del agente: " + ", ".join(name for _value, name in references))
    return references


def _flow_assets(
    flow_project: str,
    items: list[tuple[Path, str]],
    log: Log,
) -> list[tuple[str, str]]:
    """Sube todas las referencias en una sola petición y conserva el orden."""
    try:
        result = service.upload_references(flow_project, items)
    except FlowServiceError as exc:
        log(
            f"Aviso: no pude subir las referencias en lote ({exc.user_message}); "
            "reintento una a una."
        )
        return [
            (_flow_asset(flow_project, path, name, log), name)
            for path, name in items
        ]

    outcomes = result.get("results") or []
    references: list[tuple[str, str]] = []
    for index, (path, name) in enumerate(items):
        outcome = (
            outcomes[index]
            if index < len(outcomes) and isinstance(outcomes[index], dict)
            else {}
        )
        asset = str(outcome.get("name") or "").strip()
        if asset:
            log(f"Referencia subida una vez: {name} → {asset}")
            references.append((f"asset:{asset}", name))
            continue
        error = str(outcome.get("error") or "").strip() or "sin nombre de asset"
        log(f"Aviso: no pude subir {name} ({error}); se adjunta desde el archivo.")
        references.append((str(path), name))
    return references


def _flow_asset(flow_project: str, path: Path, name: str, log: Log) -> str:
    """Devuelve `asset:<nombre>` si la subida funciona; si no, la ruta local."""
    try:
        result = service.upload_reference(flow_project, path, name)
        asset = str(result.get("name") or "").strip()
        if asset:
            log(f"Referencia subida una vez: {name} → {asset}")
            return f"asset:{asset}"
        log(f"Aviso: {name} no devolvió nombre; se adjunta desde el archivo.")
    except FlowServiceError as exc:
        log(f"Aviso: no pude subir {name} ({exc.user_message}); se adjunta desde el archivo.")
    return str(path)


def _flow_batches(project: Project) -> list[list[Slot]]:
    """Escenas pendientes agrupadas de 20 en 20 para Flow."""
    batches = prompt_plan.build_batches(project.slots, config.BATCH_SIZE)
    pending = [
        [slot for slot in batch if not store.image_exists(project, slot)]
        for batch in batches
    ]
    return [batch for batch in pending if batch]


def _block_progress(emit: Emit, index: int, total: int) -> Progress:
    """Convierte el progreso de un bloque (0-100) en progreso de toda la tanda."""

    def report(pct: float, label: str) -> None:
        overall = ((index - 1) + pct / 100) / max(1, total) * 100
        emit(
            {
                "type": "progress",
                "pct": overall,
                "label": f"Bloque {index}/{total} · {label}",
            }
        )

    return report


def make_zip(work_dir: str, emit: Emit, stop: Stop) -> None:
    project = _load(work_dir)
    path = zip_export.create(project, log=_log(emit))
    emit({"type": "done", "msg": f"ZIP creado: {path.name}", "path": str(path)})


def generate_seo(work_dir: str, emit: Emit, stop: Stop) -> None:
    project = _load(work_dir)
    transcript = store.load_transcript(project)
    llm = create_llm(project.provider, project.llm_model)
    log = _log(emit)

    _log_channel(project, log)
    log("Analizando la transcripción para el título, la descripción y las keywords…")
    seo = prompt_plan.generate_seo(project, transcript, llm, log)
    project.seo = seo
    store.save(project)
    project.seo_path.write_text(_seo_text(seo), encoding="utf-8")

    keywords = len([item for item in seo.keywords.split(",") if item.strip()])
    log(f"SEO listo: «{seo.title[:90]}» · {keywords} keywords · {len(seo.keywords)} caracteres.")
    emit({"type": "done", "msg": "Descripción y keywords listas.", "path": str(project.seo_path)})


SUBS_PCT = 18.0   # % del progreso que ocupa pintar los PNGs de subtítulos


def render_video(work_dir: str, emit: Emit, stop: Stop) -> None:
    """Etapa explícita: es la única que tarda minutos."""
    project = _load(work_dir)
    if not project.slots:
        raise PlanError("no hay plan; genera el guion primero")

    missing = store.missing_slots(project)
    if missing:
        raise MissingImages(f"faltan {len(missing)} de {len(project.slots)} imágenes")
    if not project.audio_path.exists():
        raise PlanError("falta audio.wav; ejecuta el guion primero")

    log, progress = _log(emit), _progress(emit)
    items = [
        stills.Still(
            project.image_path(slot),
            slot.frames,
            f"{slot.id} · {slot.duration:.1f} s",
            slot.effect,
        )
        for slot in project.slots
    ]
    total_frames = sum(still.frames for still in items)
    total_seconds = total_frames / project.fps
    log(
        f"Montando el vídeo en una sola pasada: {len(items)} imágenes · "
        f"{total_frames} frames · {total_seconds:.1f} s…"
    )

    style = project.subtitles
    words: list[Word] = []
    overlay: Path | None = None
    subs_temp: Path | None = None
    if style.enabled:
        words = store.load_transcript(project).words
        overlay, subs_temp = _overlay_for(
            project, words, total_seconds, stop, progress, log
        )

    last = -1

    def on_pct(pct: float) -> None:
        nonlocal last
        pct = max(0.0, min(100.0, pct))
        overall = pct if overlay is None else SUBS_PCT + pct * (100 - SUBS_PCT) / 100
        seconds = total_seconds * pct / 100
        progress(overall, f"Vídeo {pct:.0f}% · {seconds:.0f}/{total_seconds:.0f} s")
        step = int(pct // 10)
        if step > last:
            last = step
            log(f"Render {pct:.0f}% · {seconds:.1f}/{total_seconds:.1f} s")

    try:
        out = stills.render(
            items,
            project.audio_path,
            project.video_path,
            project.fps,
            (project.width, project.height),
            on_pct=on_pct,
            log=log,
            overlay=overlay,
        )
    finally:
        if subs_temp is not None:
            shutil.rmtree(subs_temp, ignore_errors=True)

    extra = ""
    if style.enabled and style.export_srt and words:
        srt = subs_render.write_srt(words, project.srt_path)
        log(f"Subtítulos en texto: {srt.name}")
        extra = f" · {srt.name}"
    emit({"type": "done", "msg": f"Vídeo creado: {out.name}{extra}", "path": str(out)})


def _overlay_for(
    project: Project,
    words: list[Word],
    duration: float,
    stop: Stop,
    progress: Progress,
    log: Log,
) -> tuple[Path, Path]:
    """Pinta los subtítulos y devuelve (lista de concat, carpeta temporal)."""
    if not words:
        raise PlanError(
            "la transcripción no tiene palabras: vuelve a ejecutar el guion antes de subtitular"
        )
    style = project.subtitles
    size = (project.width, project.height)
    resolved = subs_layout.resolve(style, *size)
    states = subs_layout.Layout(size, resolved).states(words, duration)
    if not states:
        raise PlanError("no se pudo repartir ningún subtítulo en el vídeo")

    temp = Path(tempfile.mkdtemp(prefix="flowbot_subs_"))
    log(
        f"Subtítulos {style.mode} · {len(states)} estados · "
        f"'{config.SUBTITLE_PRESET_LABELS.get(style.preset, style.preset)}'"
    )

    def report(done: int, total: int) -> None:
        progress(SUBS_PCT * done / max(1, total), f"Subtítulos {done}/{total}")

    try:
        pngs = subs_render.render_states(states, resolved, size, temp, stop, report)
        blank = subs_render.blank_png(temp, size)
        listing = subs_render.overlay_list(
            temp / "subtitulos.txt", states, pngs, duration, blank
        )
    except BaseException:  # noqa: BLE001 - se limpia el temporal también al interrumpir
        shutil.rmtree(temp, ignore_errors=True)
        raise
    progress(SUBS_PCT, "Subtítulos listos")
    return listing, temp


def preview_subtitles(job: Any, emit: Emit, stop: Stop) -> None:
    """Fotos de muestra de los cuatro tipos de subtítulo (no toca el vídeo).

    `job` = (carpeta del proyecto, ajustes de la pestaña de salida).
    """
    work_dir, overrides = job if isinstance(job, (tuple, list)) else (job, {})
    project = _load(str(work_dir))
    words = store.load_transcript(project).words
    style = (
        SubtitleStyle.from_dict(dict(overrides))
        if overrides
        else project.subtitles.copy()
    )
    style.enabled = True

    size = config.PREVIEW_SIZES.get(project.aspect) or config.PREVIEW_SIZES["16:9"]
    at = sum(slot.duration for slot in project.slots) * config.PREVIEW_SUBSAMPLE
    samples = subs_render.preview(
        _preview_background(project, at), words, style, size, at
    )
    emit(
        {
            "type": "preview",
            "paths": [str(sample.path) for sample in samples],
            "labels": [sample.label for sample in samples],
            "modes": [sample.mode for sample in samples],
            "pop": [sample.pop for sample in samples],
        }
    )
    emit(
        {
            "type": "done",
            "msg": f"Muestra lista: {len(samples)} fotos en {config.PREVIEW_DIR}",
            "path": str(config.PREVIEW_DIR),
        }
    )


def _preview_background(project: Project, at: float) -> Path | None:
    """La imagen del plan que cubre ese momento (o la primera que exista)."""
    for slot in project.slots:
        if slot.start <= at < slot.end and store.image_exists(project, slot):
            return project.image_path(slot)
    for slot in project.slots:
        if store.image_exists(project, slot):
            return project.image_path(slot)
    return None


def test_llm(work_dir: Any, emit: Emit, stop: Stop) -> None:
    """Comprueba que el proveedor configurado responde (no toca el proyecto)."""
    llm = create_llm("openai")
    endpoint = getattr(llm, "base_url", "")
    emit({"type": "log", "msg": f"Probando {endpoint} · {getattr(llm, 'model', '')}"})
    answer = llm.text("You are a connectivity test.", "Reply with the single word OK.")
    emit({"type": "done", "msg": f"Proveedor OK: {answer[:120]}"})


def test_vision(job: Any, emit: Emit, stop: Stop) -> None:
    """Comprueba que el proveedor ve el personaje y las escenas de ejemplo."""
    sources = job if isinstance(job, (list, tuple)) else [job]
    paths = [Path(str(item)).expanduser() for item in sources if str(item).strip()]
    if not paths or any(not path.is_file() for path in paths):
        raise PlanError("la imagen de referencia no existe")
    llm = create_llm("openai")
    emit({"type": "log", "msg": f"Probando visión con {len(paths)} imagen(es)…"})
    answer = llm.text(
        "You are a vision capability test. Answer in one short sentence.",
        "Describe the main subject of the first attached image and the shared art "
        "style of all of them. If you cannot see the images, reply exactly NO_IMAGE.",
        image=paths,
    )
    if "NO_IMAGE" in answer.upper():
        raise LLMError("el modelo ha respondido que no ve las imágenes")
    emit({"type": "done", "msg": f"Visión OK: {answer[:160]}"})


# ---------------------------------------------------------------- internos
def _load(work_dir: str) -> Project:
    return store.load(Path(work_dir))


def _transcript(project: Project, stop: Stop, log: Log, progress: Progress) -> Transcript:
    key = _cache_key(project)
    if project.transcript_path.exists():
        try:
            cached = store.load_transcript(project)
        except AppError:
            cached = None
        if cached and cached.cache_key == key and cached.words:
            problem = word_align.validate_words(cached.words, cached.duration)
            if problem:
                log(
                    f"Aviso: la transcripción en caché no es válida ({problem}); "
                    "vuelvo a transcribir."
                )
            else:
                log("Reutilizando la transcripción existente.")
                progress(80, "Transcripción")
                return cached

    if stop.is_set():
        raise StopRequested()
    transcript = transcriber.transcribe(
        project.audio_path,
        model_size=project.whisper_model,
        language=project.language,
        on_progress=lambda pct, label: progress(10 + pct * 0.7, label),
        log=log,
        stop=stop,
    )
    problem = word_align.validate_words(transcript.words, transcript.duration)
    if problem:
        raise TranscriptionError(
            f"los tiempos de las palabras no son consistentes ({problem})"
        )
    transcript.cache_key = key
    transcript.source = str(project.input_path)
    store.save_transcript(project, transcript)
    return transcript


def _cache_key(project: Project) -> str:
    source = project.input_path if project.input_path.exists() else project.audio_path
    stat = source.stat()
    return (
        f"{source.resolve()}|{stat.st_mtime_ns}|{stat.st_size}"
        f"|{project.whisper_model}|{project.language}|{word_align.cache_suffix()}"
    )


def _slots_signature(slots: list[Slot]) -> str:
    return "|".join(
        f"{slot.id}:{slot.start:.3f}:{slot.end:.3f}:{slot.frames}:{slot.text}"
        for slot in slots
    )


def _ai_slots(
    project: Project,
    transcript: Transcript,
    llm: Any,
    log: Log,
    stop: Stop,
    progress: Progress,
) -> list[Slot] | None:
    """Corta el guion con IA; None si no se puede y toca usar el plan local."""
    if llm is None:
        return None
    log("Cortando el guion con IA: una idea por imagen…")
    try:
        proposed = beats_plan.propose(
            project,
            transcript,
            llm,
            log,
            stop.is_set,
            on_progress=lambda pct: progress(86 + pct * 0.03, "Guion"),
        )
        return timeline.from_beats(
            transcript, proposed, project.zones, project.fps, log=log
        )
    except StopRequested:
        raise
    except (LLMError, PlanError) as exc:
        log(f"Aviso: el guion con IA no se pudo usar ({exc}). Uso el reparto local.")
        return None


def _log_channel(project: Project, log: Log) -> None:
    brief = channel_plan.brief(project)
    if brief:
        log(f"Brief de canal activo: {len(brief)} caracteres.")


def _log_plan(project: Project, log: Log) -> None:
    source = "IA" if project.plan_source == "ai" else "reparto local"
    counts = Counter(slot.zone for slot in project.slots)
    summary = " · ".join(f"{zone}: {count}" for zone, count in counts.items())
    log(f"Plan ({source}): {len(project.slots)} imágenes · {summary}")

    kinds = Counter(slot.kind for slot in project.slots if slot.kind)
    if kinds:
        log("Tipos: " + " · ".join(f"{kind} {count}" for kind, count in kinds.most_common()))

    effects = Counter(slot.effect or "none" for slot in project.slots)
    labels = {"zoom_in": "zoom in", "zoom_out": "zoom out", "none": "quietas"}
    log(
        "Efectos: "
        + " · ".join(
            f"{labels.get(effect, effect)} {count}"
            for effect, count in effects.most_common()
        )
    )

    average = sum(slot.duration for slot in project.slots) / len(project.slots)
    log(f"Duración media: {average:.2f} s por imagen.")

    for slot in project.slots[:6]:
        text = " ".join(slot.text.split())[:70]
        marker = " · cola" if slot.tail else ""
        kind = f" [{slot.kind}]" if slot.kind else ""
        effect = f" · {slot.effect or 'none'}"
        log(
            f"  {slot.id} · {slot.start:6.2f}–{slot.end:6.2f} s "
            f"({slot.duration:.2f} s, {slot.frames} f, {slot.zone}{marker}{kind}{effect}) · {text}"
        )
    if len(project.slots) > 6:
        log(f"  … y {len(project.slots) - 6} imágenes más")


def _warn_ranges(project: Project, log: Log) -> None:
    outside = []
    for slot in project.slots:
        if slot.tail:
            continue
        zone = project.zone_for(slot.start)
        if slot.duration < zone.minimum - 0.01 or slot.duration > zone.maximum + 0.01:
            outside.append(slot.id)
    if outside:
        log(
            f"Aviso: {len(outside)} imágenes se salen del rango de su tramo "
            "(el sentido del texto manda sobre el ritmo)."
        )


def _seo_text(seo: Seo) -> str:
    return (
        f"TÍTULO\n{seo.title}\n\n"
        f"DESCRIPCIÓN\n{seo.description}\n\n"
        f"KEYWORDS\n{seo.keywords}\n"
    )


def _clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}:{rest:02d}"


def _log(emit: Emit) -> Log:
    return lambda message: emit({"type": "log", "msg": message})


def _progress(emit: Emit) -> Progress:
    return lambda pct, label: emit({"type": "progress", "pct": pct, "label": label})


# ------------------------------------------------------------------- CLI
STEPS = {
    "plan": plan,
    "prompts": generate_prompts,
    "export": export_prompts,
    "images": images_flow,
    "zip": make_zip,
    "video": render_video,
    "seo": generate_seo,
    "preview": preview_subtitles,
}


def _main(argv: list[str]) -> int:
    config.load_env()
    parser = argparse.ArgumentParser(description="FlowBot - pipeline de imágenes sincronizadas")
    parser.add_argument("project", help="carpeta que contiene project.json")
    parser.add_argument("--step", choices=[*STEPS, "all"], default="all")
    args = parser.parse_args(argv)

    work_dir = Path(args.project)
    if work_dir.is_file():
        work_dir = work_dir.parent

    def emit(event: dict[str, Any]) -> None:
        print(json.dumps(event, ensure_ascii=False), flush=True)

    steps = ["plan", "prompts", "seo", "zip"] if args.step == "all" else [args.step]
    try:
        for step in steps:
            STEPS[step](str(work_dir), emit, threading.Event())
    except AppError as exc:
        emit({"type": "error", "msg": exc.user_message, "code": exc.code, "fatal": True})
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    raise SystemExit(_main(sys.argv[1:]))
