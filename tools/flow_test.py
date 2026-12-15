"""Prueba de humo: 5 imágenes con un detalle distinto cada una, en una sola petición.

Uso:
    .venv\\Scripts\\python tools\\flow_test.py            # proyecto de Flow nuevo
    .venv\\Scripts\\python tools\\flow_test.py --reuse    # usa el proyecto abierto
    .venv\\Scripts\\python tools\\flow_test.py --clean    # borra las salidas de antes
    .venv\\Scripts\\python tools\\flow_test.py --reference "C:\\ruta\\reference.jpg"
    .venv\\Scripts\\python tools\\flow_test.py --style "C:\\ruta\\estilo1.png" --style "C:\\ruta\\estilo2.png"
    .venv\\Scripts\\python tools\\flow_test.py --settings-only   # solo modelo, sin imágenes
    .venv\\Scripts\\python tools\\flow_test.py --reference-only  # solo sube las referencias, sin imágenes
    .venv\\Scripts\\python tools\\flow_test.py --dry-run  # muestra lo que enviaría, sin generar

Con --reference, la imagen se adjunta al compositor del agente de Flow como
ingrediente «host» y se usa en todas las escenas. Con --style (repetible) se
adjuntan escenas de ejemplo como «style-1…N» para el estilo. Sin referencias,
el test vuelve al zorro de nieve.

Se envía UN solo POST /api/agent con 5 escenas. Cada escena pide la misma cosa
(el zorro en la nieve) con su propio detalle y avisa de que no haga preguntas:
el agente de Flow escribe el guion y pulsa Start una vez. El toggle queda
encendido y no se tocan modelo, aspecto ni x1. Las imágenes cuestan 0 créditos.

Por defecto cada ejecución crea su propio proyecto de Flow: una generación que
Flow siguió haciendo después de interrumpir la tanda anterior se queda en el
proyecto viejo y no puede colarse como si fuera una imagen nueva.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import config  # noqa: E402
from errors import AppError  # noqa: E402
from flow import images, service  # noqa: E402

COUNT = 5
BASE_TITLE = "FlowBotPrueba"
# Modelo del agente para evitar la cuota de Nano Banana 3. Se selecciona antes de generar.
AGENT_MODEL = "Nano Banana 2.1"
# Cambia esto para probar otra cosa: el tema y un detalle por imagen.
# Cada detalle empieza por una palabra que Flow repite en el título de la
# imagen ("retrato", "rostro", "alerta", "caminando", "saltando"): así cada
# archivo se empareja con su escena.
SUBJECT = "a red fox in the snow"
DETAILS = (
    "close-up portrait of the head and gaze",
    "face among snowflakes, close-up",
    "full body in an alert pose",
    "side view, walking through the snow",
    "jumping over the snow, full body",
)
# Con --reference, el test usa al personaje de la imagen como protagonista.
HOST_SUBJECT = "the recurring host character from the reference image"
HOST_DETAILS = (
    "standing in a simple room, medium shot",
    "close-up of the face looking at the camera",
    "full body in a confident pose",
    "walking through a simple street, wide shot",
    "sitting with a book, medium shot",
)


def prompt_for(detail: str, subject: str) -> str:
    return (
        f"Generate an image of {subject}: {detail}. "
        "Do not ask questions or ask for confirmation: generate the image directly."
    )


def clean_previous() -> int:
    """Borra solo las salidas de pruebas anteriores (nunca el proyecto de Flow)."""
    removed = 0
    for folder in config.flow_mcp_output().glob(f"{BASE_TITLE}*"):
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    for file in (ROOT / "prueba_flow" / "images").glob("*.png"):
        file.unlink(missing_ok=True)
        removed += 1
    return removed


def _upload_references(project: str, references) -> list[tuple[str, str]]:
    """Sube personaje y ejemplos una vez; devuelve asset:<nombre> o la ruta local."""
    uploaded: list[tuple[str, str]] = []
    for path, name in references:
        try:
            result = service.upload_reference(project, path, name)
        except AppError as exc:
            print(
                f"Aviso: no pude subir {name} ({exc.user_message}); "
                "se adjunta desde el archivo."
            )
            uploaded.append((str(path), name))
            continue
        asset = str(result.get("name") or "").strip()
        uploaded.append((f"asset:{asset}" if asset else str(path), name))
        print(f"Referencia subida: {name} → {asset or path}")
    return uploaded


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001 - consola sin UTF-8
        pass

    parser = argparse.ArgumentParser(description="Prueba de 5 imágenes con un detalle distinto cada una.")
    parser.add_argument("--reuse", action="store_true", help="usa el proyecto de Flow que ya está abierto")
    parser.add_argument("--clean", action="store_true", help="borra las salidas de pruebas anteriores")
    parser.add_argument("--settings-only", action="store_true", help="solo selecciona el modelo del agente, sin generar imágenes")
    parser.add_argument("--reference-only", action="store_true", help="solo sube la referencia y acepta derechos, sin generar")
    parser.add_argument("--reference", default="", help="imagen de referencia del personaje; se adjunta al agente de Flow")
    parser.add_argument("--style", action="append", default=[], help="escena de ejemplo del estilo (repetible, hasta 5)")
    parser.add_argument("--dry-run", action="store_true", help="muestra lo que se enviaría, sin generar imágenes")
    args = parser.parse_args()

    config.load_env()
    if args.clean:
        print(f"Limpiadas {clean_previous()} salidas de pruebas anteriores.")
        print()

    project = BASE_TITLE if args.reuse else service.project_title(BASE_TITLE)

    if args.settings_only:
        print(f"Proyecto de Flow: {project}")
        print(f"Modelo del agente: {AGENT_MODEL}")
        print()
        log = lambda message: print(message, flush=True)  # noqa: E731
        try:
            service.ensure_ready(project, log, fresh=not args.reuse)
            result = service.agent_settings(project, AGENT_MODEL, "16:9")
        except AppError as exc:
            print(f"ERROR [{exc.code}]: {exc.user_message}")
            return 1
        selected = result.get("model", AGENT_MODEL)
        print(f"Modelo configurado: {selected}")
        print("Settings listos. No se generó ninguna imagen.")
        return 0

    reference = Path(args.reference).expanduser() if args.reference else None
    if reference is not None and not reference.is_file():
        print(f"No existe la referencia: {reference}")
        return 1
    styles = [Path(item).expanduser() for item in args.style]
    for style in styles:
        if not style.is_file():
            print(f"No existe el estilo: {style}")
            return 1
    if len(styles) > 5:
        print("Como máximo 5 escenas de ejemplo.")
        return 1
    references = ([(reference, "host")] if reference else []) + [
        (path, f"style-{index}") for index, path in enumerate(styles, start=1)
    ]

    if args.reference_only:
        if not references:
            print("Falta --reference o --style para subir referencias.")
            return 1
        print(f"Proyecto de Flow: {project}")
        print(f"Referencias:      {', '.join(name for _path, name in references)}")
        log = lambda message: print(message, flush=True)  # noqa: E731
        try:
            service.ensure_ready(project, log, fresh=not args.reuse)
            for path, name in references:
                result = service.upload_reference(project, path, name)
                print(f"Referencia subida: {name} → {result.get('name')}")
        except AppError as exc:
            print(f"ERROR [{exc.code}]: {exc.user_message}")
            return 1
        print("No se generó ninguna imagen.")
        return 0

    subject = HOST_SUBJECT if references else SUBJECT
    details = HOST_DETAILS if references else DETAILS

    if len(details) != COUNT:
        print(f"DETAILS tiene {len(details)} entradas y COUNT es {COUNT}.")
        return 1

    targets = [
        ROOT / "prueba_flow" / "images" / f"s{index:03d}.png"
        for index in range(1, COUNT + 1)
    ]
    items = [
        (f"s{index:03d}", prompt_for(detail, subject), target)
        for index, (detail, target) in enumerate(zip(details, targets), start=1)
    ]

    print(f"Proyecto de Flow: {project}")
    print(f"Modelo del agente: {AGENT_MODEL}")
    print(f"Referencias:      {', '.join(name for _path, name in references) or 'ninguna'}")
    print(f"Destino:          {targets[0].parent}")
    print(f"Tema:             {subject}")
    print()
    print(f"UNA sola petición HTTP (POST /api/agent) con {COUNT} escenas:")
    for slot_id, prompt, _target in items:
        print(f"{slot_id}: {prompt}")
    print()

    if args.dry_run:
        print("Dry run: no se generó ninguna imagen.")
        return 0

    log = lambda message: print(message, flush=True)  # noqa: E731
    try:
        service.ensure_ready(project, log, fresh=not args.reuse)
        pending = service.cancel_queued(project)
        if pending:
            print(f"Cancelados {pending} trabajos pendientes del test.")
            print()
        # Sube las referencias antes de encender el agente y reutiliza asset:<nombre>.
        uploaded = _upload_references(project, references)
        service.agent_settings(project, AGENT_MODEL, "16:9")
        # --- Generación de imágenes ---------------------------------------------
        # Con --settings-only se sale antes; este bloque se conserva para la prueba completa.
        print(f"Generando {COUNT} imágenes separadas dentro de esa única petición…")
        saved = images.generate(
            project,
            items,
            "16:9",
            threading.Event(),
            log=log,
            fresh_project=False,
            agent_model=AGENT_MODEL,
            agent_references=uploaded or None,
        )
    except AppError as exc:
        print(f"ERROR [{exc.code}]: {exc.user_message}")
        return 1

    for path in saved:
        print(f"Guardada: {path} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
