"""Cliente de la API local de flow-mcp y arranque de su servicio.

flow-mcp (Node) es quien maneja Chrome y Google Flow. Aquí solo hablamos
HTTP con su API en 127.0.0.1 y arrancamos su servidor si no está vivo.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Sequence

import config
from errors import FlowServiceError, LoginRequired

Log = Callable[[str], None]
_PROC: subprocess.Popen | None = None
_CREATE_FLAGS = 0
if sys.platform == "win32":
    _CREATE_FLAGS = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP


# ------------------------------------------------------------------ HTTP
def _base_url() -> str:
    return f"http://127.0.0.1:{config.flow_mcp_port()}"


def _token_path() -> Path:
    return config.flow_mcp_home() / "token"


def _health(timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(_base_url() + "/api/health", timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - servicio caído o puerto ocupado
        return False
    return data.get("name") == "flow-mcp"


def _token() -> str:
    path = _token_path()
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise FlowServiceError(f"No existe el token de flow-mcp en {path}.") from exc
    if not token:
        raise FlowServiceError("El token de flow-mcp está vacío.")
    return token


def _post(method: str, payload: dict[str, Any] | None = None, timeout: float = 120.0) -> dict[str, Any]:
    body = json.dumps(payload or {}).encode("utf-8")
    request = urllib.request.Request(
        f"{_base_url()}/api/{method}",
        data=body,
        headers={"content-type": "application/json", "x-flow-token": _token()},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("error", detail)
        except ValueError:
            pass
        raise FlowServiceError(f"{method}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise FlowServiceError(f"No puedo conectar con flow-mcp en {_base_url()}.") from exc


# ------------------------------------------------------------- arranque
def ensure_server(log: Log | None = None, timeout_s: int = 30) -> None:
    """Comprueba la API y, si no está, arranca el servidor del proyecto flow-mcp."""
    global _PROC
    log = log or (lambda _message: None)
    config.load_env()
    if _health():
        return

    flow_dir = config.flow_mcp_dir()
    entry = flow_dir / "dist" / "index.js"
    if not entry.exists():
        raise FlowServiceError(
            f"No encuentro flow-mcp compilado en {flow_dir}. Revisa FLOW_MCP_DIR y ejecuta npm run build."
        )
    node = shutil.which("node")
    if not node:
        raise FlowServiceError("No encuentro Node.js. Instala Node 22 o superior.")

    log("Arrancando flow-mcp…")
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = config.LOGS_DIR / "flow-mcp.log"
    handle = open(log_path, "ab")
    try:
        _PROC = subprocess.Popen(
            [node, str(entry)],
            cwd=str(flow_dir),
            stdin=subprocess.PIPE,
            stdout=handle,
            stderr=handle,
            creationflags=_CREATE_FLAGS,
        )
    finally:
        handle.close()

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if _health() and _token_path().exists():
            log("Servicio de Flow listo.")
            return
        time.sleep(0.5)
    raise FlowServiceError(f"flow-mcp no respondió en {timeout_s} s. Revisa {log_path}.")


# --------------------------------------------------------------- estado
def status(detailed: bool = False) -> dict[str, Any]:
    ensure_server()
    return _post("status", {"detailed": detailed})


def new_project(title: str) -> dict[str, Any]:
    ensure_server()
    return _post("new_project", {"title": title})


def _signed_in(flow: dict[str, Any]) -> bool:
    """`signedIn` solo mira la URL; /about y accounts.google.com son sesión ausente."""
    url = str(flow.get("url", ""))
    return bool(flow.get("signedIn")) and "/about" not in url and "accounts.google.com" not in url


def project_title(base: str) -> str:
    """Título único para el proyecto de Flow de esta tanda.

    Flow guarda cada generación dentro del proyecto abierto. Con un título nuevo
    por tanda, lo que quedó a medias en la tanda anterior vive en otro proyecto y
    no puede confundirse con una imagen recién pedida.
    """
    stamp = datetime.now().strftime("%Y-%m-%d %H.%M.%S")
    return f"{base.strip() or 'FlowBot'} {stamp}"


def _create_project(title: str, log: Log) -> None:
    log(f"Creando el proyecto de Flow «{title}»…")
    try:
        new_project(title)
    except FlowServiceError as exc:
        text = exc.user_message.lower()
        if "new project" in text or "sign" in text:
            raise LoginRequired(
                "Flow no tiene una sesión válida. Ejecuta `npm run login` en "
                "flow-mcp y entra con tu cuenta en la ventana de Chrome."
            ) from exc
        raise


def ensure_ready(title: str, log: Log | None = None, fresh: bool = False) -> dict[str, Any]:
    """Valida la sesión y deja listo el proyecto; con `fresh`, crea uno nuevo."""
    log = log or (lambda _message: None)
    state = status(detailed=False)
    flow = state.get("flow") or {}
    if not _signed_in(flow):
        raise LoginRequired(
            "No hay sesión en Google Flow. Ejecuta `npm run login` en flow-mcp "
            "y entra con tu cuenta en la ventana de Chrome."
        )
    if fresh or not flow.get("inProject"):
        _create_project(title, log)
        flow = status(detailed=False).get("flow") or {}
    log(f"Flow abierto en {flow.get('url', '')}")
    return flow


# ----------------------------------------------------------- generación
def scene(prompt: str, aspect: str, model: str = "") -> dict[str, Any]:
    data: dict[str, Any] = {
        "prompt": prompt,
        "type": "image",
        "aspect_ratio": aspect,
        "max_credits": 0,
        "variants": 1,
        "download_quality": "original",
    }
    if model:
        data["model"] = model
    return data


def generate(project: str, scenes: list[dict[str, Any]]) -> dict[str, Any]:
    ensure_server()
    return _post("generate", {"project": project, "scenes": scenes}, timeout=180)


def agent(
    project: str,
    scenes: Sequence[str],
    aspect: str = "16:9",
    model: str = "",
    references: Sequence[tuple[str | Path, str]] | None = None,
) -> dict[str, Any]:
    """Un lote de imágenes con el agente de Flow.

    El agente recibe el guion entero en una sola petición, escribe y pulsa Start una
    vez. Es la única ruta compatible con el toggle del agente encendido: el composer
    clásico obliga a apagarlo. `model` elige el modelo del agente (p. ej. "Nano
    Banana 2.1"); vacío deja el que tenga Flow. `references` son las imágenes que
    se adjuntan al compositor como ingredientes (ruta, nombre); se usan en todas
    las escenas del lote.
    """
    ensure_server()
    payload: dict[str, Any] = {
        "project": project,
        "scenes": list(scenes),
        "aspect_ratio": aspect,
        "download_quality": "original",
    }
    if model:
        payload["model"] = model
    if references:
        payload["references"] = [
            {"image": _reference_value(image), "name": name}
            for image, name in references
        ]
        # Solo el personaje se declara escena a escena. Con escenas de ejemplo
        # (mood board) no se etiquetan: se adjuntan como ancla visual y el agente
        # decide qué tomar de cada una sin copiar su composición.
        if all(name == "host" for _image, name in references):
            payload["scene_references"] = [
                [name for _image, name in references] for _scene in scenes
            ]
    return _post("agent", payload, timeout=180)


def _reference_value(image: str | Path) -> str:
    """`asset:<nombre>` lo entiende flow-mcp tal cual; una ruta se normaliza."""
    text = str(image)
    if text.startswith("asset:"):
        return text
    return str(Path(text))


def agent_settings(
    project: str,
    model: str = "",
    aspect: str = "",
) -> dict[str, Any]:
    """Abre los ajustes del agente y selecciona el modelo sin generar imágenes."""
    ensure_server()
    payload: dict[str, Any] = {"project": project}
    if model:
        payload["model"] = model
    if aspect:
        payload["aspect_ratio"] = aspect
    return _post("agent_settings", payload, timeout=180)


def upload_reference(
    project: str,
    file: str | Path,
    label: str = "reference",
) -> dict[str, Any]:
    """Sube una imagen al proyecto de Flow y acepta el diálogo de derechos. No genera."""
    ensure_server()
    return _post(
        "upload_asset",
        {"file": str(Path(file)), "label": label},
        timeout=300,
    )


def upload_references(
    project: str,
    files: Sequence[tuple[str | Path, str]],
) -> dict[str, Any]:
    """Sube varias imágenes en una sola petición y devuelve el resultado por archivo.

    `files` son pares (ruta, nombre). La respuesta trae `results` en el mismo
    orden, cada uno con `name` o `error`.
    """
    ensure_server()
    payload = {
        "files": [
            {"file": _reference_value(image), "label": name}
            for image, name in files
        ]
    }
    return _post("upload_assets", payload, timeout=600)


def wait(job_ids: list[str], timeout_s: int = 60) -> dict[str, Any]:
    ensure_server()
    return _post(
        "wait",
        {"job_ids": job_ids, "timeout_seconds": timeout_s},
        timeout=timeout_s + 60,
    )


def cancel(job_id: str) -> dict[str, Any]:
    """Cancela un trabajo en cola. Uno que ya está generando no se puede parar."""
    job = _post("cancel", {"job_id": job_id}, timeout=20)
    if job.get("status") == "running":
        raise FlowServiceError(
            f"El trabajo {job_id} ya está generando en Flow y no se cancela desde la API. "
            "Cierra el proceso de flow-mcp para detenerlo."
        )
    return job


def cancel_queued(project_name: str) -> int:
    """Cancela los trabajos en cola de un proyecto local (no toca el que corre)."""
    state = status(detailed=False)
    cancelled = 0
    for job in state.get("jobs") or []:
        if job.get("status") != "queued":
            continue
        if Path(str(job.get("project") or "")).name != project_name:
            continue
        try:
            cancel(str(job["id"]))
            cancelled += 1
        except FlowServiceError:
            pass
    return cancelled


# El login lo hace el propio proyecto:
#   cd flow-mcp
#   npm run login
