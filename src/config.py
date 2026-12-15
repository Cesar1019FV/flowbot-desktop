"""Constantes, rutas y preferencias. Sin lógica de negocio."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_NAME = "FlowBot"
APP_TITLE = "FlowBot - imágenes sincronizadas con audio"
VERSION = "0.3.0"

_local_appdata = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
BASE_DIR = Path(_local_appdata) / APP_NAME
LOGS_DIR = BASE_DIR / "logs"
SETTINGS_PATH = BASE_DIR / "settings.json"
UI_PATH = BASE_DIR / "ui.json"
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

FFMPEG = os.environ.get("FLOWBOT_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("FLOWBOT_FFPROBE", "ffprobe")

VIDEO_CRF = "20"
VIDEO_PRESET = "veryfast"
AUDIO_RATE = 48000
AUDIO_CHANNELS = 2

AUDIO_SAMPLE_RATE = 16000
WHISPER_CHOICES = (
    ("tiny", "tiny · el más rápido"),
    ("base", "base · rápido"),
    ("small", "small · equilibrado (recomendado)"),
    ("medium", "medium · muy preciso"),
    ("large-v3", "large-v3 · el más potente (lento y mucha RAM)"),
)
DEFAULT_WHISPER_MODEL = "small"

ASPECTS = {"16:9": (1920, 1080), "9:16": (1080, 1920)}
FPS_CHOICES = ("60", "30", "25", "24")
DEFAULT_FPS = 60
DEFAULT_ASPECT = "16:9"

BATCH_SIZE = 20
# Estilo que guardaba la plantilla antigua; al cargar un proyecto se descarta.
LEGACY_FALLBACK_STYLE = (
    "cinematic photography, natural lighting, shallow depth of field, "
    "consistent characters and color palette across every shot, film grain"
)
LLM_PROVIDERS = ("openai",)
LLM_BASE_URL = "https://ollama.com/v1"
LLM_MODEL = "gemma4:31b"
LLM_BASE_URL_ENV = "OPENAI_BASE_URL"
LLM_API_KEY_ENV = "OPENAI_API_KEY"
LLM_MODEL_ENV = "OPENAI_MODEL"
SEO_KEYWORDS_MAX = 500

AUDIO_SUFFIXES = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus", ".wma")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")

POLL_MS = 120


def ensure_dirs() -> None:
    for directory in (BASE_DIR, LOGS_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def load_env(path: Path | None = None) -> None:
    """Carga un .env sencillo sin sobrescribir variables ya definidas."""
    source = path or ENV_PATH
    if not source.exists():
        return
    data = source.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            os.environ.setdefault(key, value)


def load_settings() -> dict[str, Any]:
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(data: dict[str, Any]) -> None:
    ensure_dirs()
    SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def setting(key: str, default: str = "") -> str:
    return str(load_settings().get(key, default) or default)


# ---------------------------------------------------------------- flow-mcp
def flow_mcp_dir() -> Path:
    """Carpeta donde está instalado flow-mcp (por defecto, junto al repo)."""
    default = Path(__file__).resolve().parent.parent / "flow-mcp"
    return Path(os.environ.get("FLOW_MCP_DIR", str(default))).expanduser()


def flow_mcp_port() -> int:
    return int(os.environ.get("FLOW_MCP_PORT", "8787"))


def flow_mcp_home() -> Path:
    default = Path.home() / ".flow-mcp"
    return Path(os.environ.get("FLOW_MCP_HOME", str(default))).expanduser()


def flow_mcp_output() -> Path:
    default = Path.home() / "flow-mcp-out"
    return Path(os.environ.get("FLOW_MCP_OUTPUT", str(default))).expanduser()


def flow_mcp_timeout() -> int:
    return int(os.environ.get("FLOW_MCP_TIMEOUT_S", "900"))


def flow_mcp_wait() -> int:
    return int(os.environ.get("FLOW_MCP_WAIT_S", "60"))


def flow_mcp_image_model() -> str:
    return os.environ.get("FLOW_MCP_IMAGE_MODEL", "")


def flow_mcp_agent_model() -> str:
    """Modelo del agente de Flow; por defecto Nano Banana 2.1. Vacío = el que tenga Flow."""
    return os.environ.get("FLOW_MCP_AGENT_MODEL", "Nano Banana 2.1").strip()


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw not in {"0", "false", "no", "off"}


def flow_mcp_agent_only() -> bool:
    """Las imágenes van por el agente de Flow: el toggle queda encendido y sin tocar ajustes."""
    return _flag("FLOW_MCP_AGENT_ONLY", True)


def flow_mcp_fresh_project() -> bool:
    """Un proyecto de Flow nuevo por tanda: una generación huérfana se queda atrás.

    Sin esto, una generación que Flow siguió haciendo tras interrumpir una tanda
    termina dentro del mismo proyecto y se descarga como si fuera una imagen nueva.
    """
    return _flag("FLOW_MCP_FRESH_PROJECT", True)


def flow_mcp_style_refs() -> bool:
    """Adjunta las escenas de ejemplo al agente de Flow como ancla de estilo."""
    return _flag("FLOW_MCP_STYLE_REFS", True)
