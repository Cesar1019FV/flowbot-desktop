"""Comprobaciones del entorno para el arranque y el botón 'Comprobar'."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import config
from llm.base import llm_api_key, llm_base_url, llm_model
from speech.transcribe import device_status


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    warning: bool = False


def run_checks() -> list[Check]:
    return [
        _python(),
        _flow_mcp(),
        _whisper(),
        _alignment(),
        _module("OpenAI SDK", "openai"),
        _module("Pillow (subtítulos)", "PIL"),
        _subtitle_font(),
        _binary("ffmpeg", config.FFMPEG),
        _binary("ffprobe", config.FFPROBE),
        _browser(),
        _profile(),
        _llm(),
    ]


def _python() -> Check:
    version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    return Check("Python", sys.version_info >= (3, 10), version)


def _module(label: str, module: str) -> Check:
    found = importlib.util.find_spec(module) is not None
    detail = "instalado" if found else "falta: pip install -r requirements.txt"
    return Check(label, found, detail)


def _whisper() -> Check:
    installed = importlib.util.find_spec("faster_whisper") is not None
    device, compute, note = device_status()
    if not installed:
        return Check("Whisper", False, "falta: pip install -r requirements.txt")
    detail = f"{device}/{compute}"
    if note:
        detail += f" · {note}"
    return Check("Whisper", True, detail, warning=bool(note))


def _alignment() -> Check:
    from speech import align

    if align.available():
        return Check("Alineación WhisperX", True, "instalada (wav2vec2, CPU)")
    return Check(
        "Alineación WhisperX",
        True,
        "no instalada (opcional: pip install -r requirements-align.txt)",
        warning=True,
    )


def _subtitle_font() -> Check:
    font = Path(config.SUBTITLE_FONT)
    if font.is_file():
        return Check("Fuente de subtítulos", True, font.name)
    return Check(
        "Fuente de subtítulos",
        False,
        f"falta {font} (reinstala el repositorio)",
    )


def _binary(label: str, executable: str) -> Check:
    path = shutil.which(executable)
    if not path:
        return Check(label, False, "no está en PATH (winget install Gyan.FFmpeg)")
    try:
        result = subprocess.run([executable, "-version"], capture_output=True, text=True, timeout=15)
        lines = (result.stdout or result.stderr).splitlines()
        return Check(label, result.returncode == 0, (lines[0] if lines else "")[:70])
    except Exception as exc:  # noqa: BLE001
        return Check(label, False, str(exc)[:80])


def _browser() -> Check:
    for label, executable, relatives in (
        ("Chrome", "chrome.exe", ("Google/Chrome/Application/chrome.exe",)),
        ("Edge", "msedge.exe", ("Microsoft/Edge/Application/msedge.exe",)),
    ):
        found = shutil.which(executable)
        if not found:
            found = next((str(path) for path in _candidates(relatives) if path.exists()), "")
        if found:
            return Check("Navegador", True, f"{label}: {found}")
    return Check("Navegador", False, "no se encontró Chrome ni Edge")


def _candidates(relatives: tuple[str, ...]):
    bases = (
        os.environ.get("PROGRAMFILES"),
        os.environ.get("PROGRAMFILES(X86)"),
        os.environ.get("LOCALAPPDATA"),
    )
    for base in bases:
        if not base:
            continue
        for relative in relatives:
            yield Path(base) / relative


def _flow_mcp() -> Check:
    flow_dir = config.flow_mcp_dir()
    node = shutil.which("node")
    if not node:
        return Check("flow-mcp", False, "falta Node 22+ (node no está en PATH)")
    if not (flow_dir / "dist" / "core.js").exists():
        return Check("flow-mcp", False, f"no compilado en {flow_dir} (npm run build)")
    try:
        result = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10)
        version = (result.stdout or result.stderr).strip()
    except Exception as exc:  # noqa: BLE001
        version = str(exc)[:60]
    return Check("flow-mcp", True, f"Node {version} · {flow_dir}")


def _profile() -> Check:
    try:
        home = config.flow_mcp_home()
        home.mkdir(parents=True, exist_ok=True)
        probe = home / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return Check("Perfil Flow", True, str(home / "chrome-profile"))
    except Exception as exc:  # noqa: BLE001
        return Check("Perfil Flow", False, str(exc)[:80])


def _llm() -> Check:
    key = llm_api_key()
    endpoint = llm_base_url()
    model = llm_model()
    detail = f"{endpoint} · {model}"
    if key:
        return Check("IA (compatible OpenAI)", True, f"{detail} · key {key[:4]}…")
    return Check(
        "IA (compatible OpenAI)",
        True,
        f"{detail} · sin key: define {config.LLM_API_KEY_ENV} en .env o en 5 · Imágenes",
        warning=True,
    )
