"""Transcripción local con faster-whisper y alineación opcional con WhisperX.

Decisiones de diseño:
- CPU por defecto (funciona en cualquier equipo; no requiere CUDA).
- La GPU solo se usa si se pide con FLOWBOT_WHISPER_DEVICE=cuda y las DLL
  de CUDA 12 (cuBLAS/cuDNN) están disponibles. Si no, se cae a CPU.
- La transcripción corre en un PROCESO aparte: un cuelgue nativo se puede
  matar, y el botón Parar funciona de verdad.
- WhisperX solo ajusta los tiempos por palabra; si falta o falla, se usan los
  timestamps de faster-whisper.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import queue
import time
from pathlib import Path
from typing import Any, Callable

from errors import StopRequested, TranscriptionError
from media import audio as audio_media
from media import probe
from plan.models import Transcript
from speech import align

Progress = Callable[[float, str], None]
Log = Callable[[str], None]

CUDA_DLLS = ("cublas64_12.dll",)
CUDNN_DLLS = ("cudnn64_9.dll", "cudnn_ops64_9.dll")


# ------------------------------------------------------------------ device
def device_status() -> tuple[str, str, str]:
    """Devuelve (device, compute_type, aviso)."""
    requested = (os.environ.get("FLOWBOT_WHISPER_DEVICE", "cpu") or "cpu").strip().lower()
    compute_env = os.environ.get("FLOWBOT_WHISPER_COMPUTE", "").strip()

    if requested in ("cuda", "auto"):
        if _cuda_ready():
            return "cuda", compute_env or "float16", ""
        return "cpu", compute_env or "int8", "CUDA pedida, pero faltan cuBLAS/cuDNN de CUDA 12; se usará CPU"

    return "cpu", compute_env or "int8", ""


def _cuda_ready() -> bool:
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() <= 0:
            return False
    except Exception:  # noqa: BLE001
        return False
    return _dll_available(CUDA_DLLS) and _dll_available(CUDNN_DLLS)


def _dll_available(names: tuple[str, ...]) -> bool:
    directories = [
        Path(item)
        for item in os.environ.get("PATH", "").split(os.pathsep)
        if item
    ]
    toolkit = Path(r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA")
    if toolkit.exists():
        directories.extend(path for path in toolkit.glob("v12*/bin") if path.is_dir())

    for directory in directories:
        for name in names:
            try:
                if (directory / name).exists():
                    return True
            except OSError:
                continue
    return False


# ------------------------------------------------------------------ proceso
def _worker(
    channel: Any,
    audio_path: str,
    model_size: str,
    language: str,
    device: str,
    compute: str,
) -> None:
    try:
        from faster_whisper import WhisperModel

        path = Path(audio_path)
        duration = probe.info(path).duration or 0.0
        channel.put(("stage", f"Decodificando audio ({duration:.1f} s)…"))
        samples = audio_media.load_pcm(path)
        channel.put(("stage", f"Cargando modelo '{model_size}' en {device}/{compute}…"))
        model = WhisperModel(model_size, device=device, compute_type=compute)
        channel.put(("stage", "Modelo cargado. Transcribiendo…"))
        segments, info = model.transcribe(
            samples,
            language=language or None,
            word_timestamps=True,
            vad_filter=True,
            beam_size=5,
        )

        words: list[dict[str, Any]] = []
        texts: list[str] = []
        segment_rows: list[dict[str, Any]] = []
        for segment in segments:
            texts.append(segment.text.strip())
            segment_rows.append(
                {
                    "text": segment.text.strip(),
                    "start": float(segment.start),
                    "end": float(segment.end),
                }
            )
            for word in segment.words or []:
                cleaned = word.word.strip()
                if cleaned:
                    words.append(
                        {"start": float(word.start), "end": float(word.end), "text": cleaned}
                    )
            if duration:
                channel.put(
                    (
                        "progress",
                        min(99.0, float(segment.end) / duration * 100),
                        info.language or "",
                        segment.text.strip(),
                    )
                )

        model_name = model_size
        if segment_rows and words:
            channel.put(("stage", "Alineando palabras con WhisperX…"))
            aligned = align.align_words(
                segment_rows,
                path,
                info.language or language,
                device,
                words,
                lambda message: channel.put(("stage", message)),
            )
            problem = align.validate_words(aligned, duration) if aligned else None
            if problem:
                channel.put(
                    (
                        "stage",
                        f"Aviso: alineación descartada ({problem}); "
                        "uso los timestamps de faster-whisper.",
                    )
                )
            elif aligned:
                words = aligned
                model_name = f"{model_size}+whisperx"
                if duration:
                    channel.put(
                        (
                            "progress",
                            99.0,
                            info.language or "",
                            "Palabras alineadas con WhisperX",
                        )
                    )

        channel.put(
            (
                "done",
                {
                    "language": info.language or "",
                    "duration": duration,
                    "words": words,
                    "text": " ".join(item for item in texts if item),
                    "model": model_name,
                },
            )
        )
    except BaseException as exc:  # noqa: BLE001 - se informa al proceso padre
        try:
            channel.put(("error", f"{type(exc).__name__}: {str(exc)[:400]}"))
        except Exception:  # noqa: BLE001
            pass


def transcribe(
    audio_path: Path,
    model_size: str = "small",
    language: str = "",
    on_progress: Progress | None = None,
    log: Log | None = None,
    stop: Any = None,
    timeout_s: float | None = None,
) -> Transcript:
    log = log or (lambda _message: None)
    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise TranscriptionError(f"no existe el audio: {audio_path}")

    try:
        duration = probe.info(audio_path).duration
    except Exception as exc:  # noqa: BLE001
        raise TranscriptionError(f"no se pudo leer el audio ({exc})") from exc

    model_size = (model_size or "small").strip() or "small"
    device, compute, warning = device_status()
    if warning:
        log(f"Aviso: {warning}")
    alignment = align.available()
    if alignment:
        log("Alineación de palabras: WhisperX (wav2vec2).")
    else:
        log(
            "Alineación de palabras: WhisperX no instalada; "
            "uso timestamps de faster-whisper."
        )
    log(f"Whisper '{model_size}' · {device}/{compute} (la primera vez descarga el modelo)…")

    if timeout_s is None:
        timeout_s = max(420.0, duration * 4) if alignment else max(300.0, duration * 3)

    context = mp.get_context("spawn")
    channel: Any = context.Queue()
    process = context.Process(
        target=_worker,
        args=(channel, str(audio_path), model_size, language, device, compute),
        daemon=True,
    )
    process.start()

    started = time.monotonic()
    last_note = started
    try:
        while True:
            if stop is not None and stop.is_set():
                _stop_process(process)
                raise StopRequested()

            elapsed = time.monotonic() - started
            if elapsed > timeout_s:
                _stop_process(process)
                raise TranscriptionError(
                    f"la transcripción superó {int(timeout_s)} s y se canceló"
                )

            try:
                message = channel.get(timeout=1.0)
            except queue.Empty:
                if time.monotonic() - last_note >= 10:
                    log(f"Transcribiendo… {int(elapsed)} s")
                    last_note = time.monotonic()
                continue

            kind = message[0]
            if kind == "stage":
                log(str(message[1]))
            elif kind == "progress":
                pct = message[1]
                detected = message[2] if len(message) > 2 else ""
                snippet = message[3] if len(message) > 3 else ""
                if on_progress:
                    on_progress(pct, "Transcribiendo")
                if time.monotonic() - last_note >= 10:
                    suffix = f" · idioma {detected}" if detected else ""
                    if snippet:
                        suffix += f" · «{snippet[:70]}»"
                    log(f"Transcribiendo… {pct:.0f}%{suffix}")
                    last_note = time.monotonic()
            elif kind == "done":
                process.join(5)
                transcript = Transcript.from_dict(message[1])
                log(
                    f"Transcripción lista: {len(transcript.words)} palabras "
                    f"(idioma {transcript.language or 'auto'})."
                )
                return transcript
            elif kind == "error":
                process.join(5)
                raise TranscriptionError(message[1])
    finally:
        if process.is_alive():
            _stop_process(process)
        try:
            channel.close()
        except Exception:  # noqa: BLE001
            pass


def _stop_process(process: Any) -> None:
    try:
        process.terminate()
        process.join(3)
    except Exception:  # noqa: BLE001
        pass
    if process.is_alive():
        try:
            process.kill()
        except Exception:  # noqa: BLE001
            pass
