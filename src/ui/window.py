"""Ventana principal: asistente en 6 pestañas, log, progreso y caché de UI."""

from __future__ import annotations

import os
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any, Callable

import checks
import config
import runner
from plan import store
from ui import state, theme
from ui.pages.images import ImagesPage
from ui.pages.input import InputPage
from ui.pages.output import OutputPage
from ui.pages.plan import PlanPage
from ui.pages.prompts import PromptsPage
from ui.pages.reference import ReferencePage
from ui.widgets import LogPanel, ProgressRow
from ui.worker import Worker


class MainWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.worker = Worker()
        self.project = None
        self.work_dir: Path | None = None
        self.recent_projects: list[str] = []
        self._pages: list = []
        self._last_snapshot: dict[str, Any] = {}

        root.title(config.APP_TITLE)
        theme.apply(root)
        width = min(1080, max(900, root.winfo_screenwidth() - 80))
        height = min(900, max(620, root.winfo_screenheight() - 100))
        root.geometry(f"{width}x{height}")
        root.minsize(min(920, width), min(640, height))

        self._build()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._restore_ui()
        root.after(config.POLL_MS, self._poll)
        root.after(1000, self._persist_tick)
        self._run_checks()

    # ------------------------------------------------------------- layout
    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=14, style="Page.TFrame")
        outer.pack(fill="both", expand=True)

        header = ttk.Frame(outer, style="Page.TFrame")
        header.pack(fill="x")
        ttk.Label(header, text="FlowBot", style="Title.TLabel").pack(side="left")
        ttk.Label(
            header,
            text="audio → referencia → guion → prompts → imágenes → vídeo",
            style="Subtitle.TLabel",
        ).pack(side="left", padx=(12, 0), pady=(8, 0))
        ttk.Label(header, text=f"v{config.VERSION}", style="Subtitle.TLabel").pack(
            side="right", pady=(8, 0)
        )

        self.log = LogPanel(outer, height=7)
        self.log.pack(side="bottom", fill="x", pady=(8, 0))

        bottom = ttk.Frame(outer, style="Page.TFrame")
        bottom.pack(side="bottom", fill="x")
        self.progress = ProgressRow(bottom)
        self.progress.pack(side="left", fill="x", expand=True)
        self.stop_button = ttk.Button(bottom, text="Parar", command=self._stop, state="disabled")
        self.stop_button.pack(side="right")
        ttk.Button(bottom, text="Comprobar", command=self._run_checks).pack(
            side="right", padx=(8, 0)
        )

        self.notebook = ttk.Notebook(outer)
        self.notebook.pack(side="top", fill="both", expand=True, pady=(12, 8))

        self.input_page = InputPage(self.notebook, self)
        self.reference_page = ReferencePage(self.notebook, self)
        self.plan_page = PlanPage(self.notebook, self)
        self.prompts_page = PromptsPage(self.notebook, self)
        self.images_page = ImagesPage(self.notebook, self)
        self.output_page = OutputPage(self.notebook, self)
        self._pages = [
            self.input_page,
            self.reference_page,
            self.plan_page,
            self.prompts_page,
            self.images_page,
            self.output_page,
        ]

        for page, title in zip(
            self._pages,
            (
                "1 · Audio",
                "2 · Referencia",
                "3 · Guion",
                "4 · Prompts",
                "5 · Imágenes",
                "6 · Salida",
            ),
        ):
            self.notebook.add(page, text=title)

    # ------------------------------------------------------ caché de la UI
    def _restore_ui(self) -> None:
        data = state.load()
        self.recent_projects = [str(item) for item in data.get("recent_projects") or []]

        self.input_page.restore(data.get("input") or {})
        self.reference_page.restore(data.get("reference") or {})
        self.prompts_page.restore(data.get("prompts") or {})
        self.images_page.restore(data.get("images") or {})
        self.output_page.restore(data.get("output") or {})

        try:
            index = int(data.get("last_tab", 0) or 0)
            if 0 <= index < self.notebook.index("end"):
                self.notebook.select(index)
        except (TypeError, ValueError):
            pass

        geometry = str(data.get("window") or "")
        if geometry:
            self._restore_geometry(geometry)

        last = str(data.get("last_project") or "")
        cached_work = str((data.get("input") or {}).get("work_dir") or "")
        if not last:
            last = cached_work

        # La carpeta elegida en «Carpeta» es el proyecto: si tiene project.json, se carga
        # esa y no el último proyecto abierto, para que el campo Proyecto no muestre otra.
        target = cached_work or last
        if target and (Path(target).expanduser() / "project.json").exists():
            sync_forms = bool(cached_work) and self._same_path(cached_work, target)
            self._load_project(target, sync_forms=sync_forms, remember=True, save=False)
        elif last and cached_work and not self._same_path(cached_work, last):
            self.log.append(
                f"La carpeta del proyecto es {cached_work}; aún no tiene project.json. "
                "Pulsa «Transcribir y planificar» para crearlo."
            )
        elif last:
            self.log.append("El último proyecto ya no existe; elige otro o crea uno nuevo.")

        self._last_snapshot = self._capture_ui()

    @staticmethod
    def _same_path(left: str, right: str) -> bool:
        try:
            return os.path.normcase(str(Path(left).expanduser().resolve())) == os.path.normcase(
                str(Path(right).expanduser().resolve())
            )
        except OSError:
            return False

    def _capture_ui(self) -> dict[str, Any]:
        geometry = str(getattr(self, "_last_snapshot", {}).get("window", ""))
        try:
            if self.root.state() == "normal":
                geometry = (
                    f"{self.root.winfo_width()}x{self.root.winfo_height()}"
                    f"+{self.root.winfo_x()}+{self.root.winfo_y()}"
                )
        except Exception:  # noqa: BLE001
            pass

        try:
            tab = self.notebook.index("current")
        except Exception:  # noqa: BLE001
            tab = 0

        images = self.images_page.snapshot()
        images["_llm"] = self.images_page.llm_values()

        return {
            "version": 1,
            "last_tab": tab,
            "window": geometry,
            "last_project": str(self.work_dir) if self.work_dir else "",
            "recent_projects": list(self.recent_projects),
            "input": self.input_page.snapshot(),
            "reference": self.reference_page.snapshot(),
            "prompts": self.prompts_page.snapshot(),
            "images": images,
            "output": self.output_page.snapshot(),
        }

    def _save_ui(self) -> None:
        try:
            data = self._capture_ui()
            payload = dict(data)
            images = dict(payload.get("images") or {})
            images.pop("_llm", None)
            payload["images"] = images

            state.save(payload)
            self.images_page.persist_settings()
            self._last_snapshot = data
        except Exception as exc:  # noqa: BLE001
            self.log.append(f"No se pudo guardar la configuración: {exc}")

    def _persist_tick(self) -> None:
        try:
            if self._capture_ui() != self._last_snapshot:
                self._save_ui()
        except Exception:  # noqa: BLE001
            pass
        self.root.after(1000, self._persist_tick)

    def _restore_geometry(self, value: str) -> None:
        match = re.match(r"^(\d+)x(\d+)([+-]\d+)([+-]\d+)$", value.strip())
        if not match:
            return
        width, height, x, y = (int(part) for part in match.groups())
        if width < 800 or height < 560:
            return
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        if x < -50 or y < -50 or x > screen_w - 200 or y > screen_h - 150:
            self.root.geometry(f"{width}x{height}")
        else:
            self.root.geometry(value)

    # ------------------------------------------------------------ proyectos
    def set_work_dir(self, path: Path) -> None:
        self.work_dir = Path(path)
        self.reload()
        self.remember_project(self.work_dir)
        self._save_ui()

    def clear_project(self) -> None:
        """La carpeta ya no es un proyecto cargado: vacía las pestañas sin tocar archivos."""
        self.work_dir = None
        self.project = None
        for page in self._pages:
            page.refresh()
        self._save_ui()

    def open_project(self, path: str) -> None:
        self._load_project(path, sync_forms=True, remember=True)

    def _load_project(
        self, path: str, sync_forms: bool, remember: bool, save: bool = True
    ) -> bool:
        work = Path(path).expanduser()
        if not (work / "project.json").exists():
            messagebox.showwarning(
                "Proyecto no encontrado", f"No existe project.json en:\n{work}"
            )
            self._forget_project(work)
            return False

        self.work_dir = work
        self.reload()
        if sync_forms and self.project:
            self.input_page.apply_project(self.project)
            self.reference_page.apply_project(self.project)
            self.images_page.apply_project(self.project)
            self.output_page.apply_style(self.project.subtitles)
        if remember:
            self.remember_project(work)
        if save:
            self._save_ui()
        self.log.append(f"Proyecto cargado: {work}")
        return True

    def remember_project(self, path: Path) -> None:
        resolved = str(Path(path).expanduser().resolve())
        key = os.path.normcase(resolved)
        items = [resolved]
        for item in self.recent_projects:
            try:
                if os.path.normcase(str(Path(item).expanduser().resolve())) == key:
                    continue
            except OSError:
                pass
            items.append(item)
        self.recent_projects = items[:12]

    def _forget_project(self, path: Path) -> None:
        key = os.path.normcase(str(Path(path).expanduser().resolve()))
        self.recent_projects = [
            item
            for item in self.recent_projects
            if os.path.normcase(str(Path(item).expanduser().resolve())) != key
        ]
        self._save_ui()

    def reload(self) -> None:
        project = None
        if self.work_dir and (self.work_dir / "project.json").exists():
            try:
                project = store.load(self.work_dir)
            except Exception as exc:  # noqa: BLE001
                self.log.append(f"No se pudo leer el proyecto: {exc}")
        self.project = project
        for page in self._pages:
            page.refresh()

    def run(self, fn: Callable[..., Any], label: str) -> None:
        if not self.work_dir:
            messagebox.showwarning("Sin proyecto", "Crea primero el plan en la pestaña Audio.")
            return
        self.run_task(fn, str(self.work_dir), label)

    def run_task(self, fn: Callable[..., Any], job: Any, label: str) -> None:
        if self.worker.running:
            return
        self.log.append(label)
        self.progress.reset()
        self._busy(True)
        self.worker.start(fn, job)

    def _stop(self) -> None:
        self.worker.stop()
        self.log.append("Parando… se cerrará el navegador al terminar el paso actual.")

    def _busy(self, busy: bool) -> None:
        for page in self._pages:
            page.set_busy(busy)
        self.stop_button.configure(state="normal" if busy else "disabled")

    # ------------------------------------------------------------- eventos
    def _poll(self) -> None:
        for event in self.worker.drain():
            self._handle(event)
        self.root.after(config.POLL_MS, self._poll)

    def _handle(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "log":
            self.log.append(str(event.get("msg", "")))
        elif kind == "progress":
            self.progress.set(event.get("pct") or 0, event.get("label"))
        elif kind == "preview":
            self.output_page.show_preview(event)
        elif kind == "error":
            self.log.append(f"ERROR: {event.get('msg', '')}")
            messagebox.showerror("Error", str(event.get("msg", "")))
        elif kind == "done":
            self.progress.set(100, "Terminado")
            self.log.append(str(event.get("msg", "Terminado.")))
            if event.get("path"):
                self.log.append(f"Archivo: {event['path']}")
            for path in event.get("paths", []) or []:
                self.log.append(f"Archivo: {path}")
            self.reload()
        elif kind == "idle":
            self._busy(False)

    # ---------------------------------------------------------------- checks
    def _run_checks(self) -> None:
        threading.Thread(target=self._checks_job, daemon=True).start()

    def _checks_job(self) -> None:
        try:
            results = checks.run_checks()
        except Exception as exc:  # noqa: BLE001
            self.worker.emit({"type": "log", "msg": f"No se pudo comprobar el entorno: {exc}"})
            return
        self.worker.emit({"type": "log", "msg": "Comprobación del entorno:"})
        for check in results:
            mark = "AVISO" if check.warning else ("OK  " if check.ok else "FALLO")
            self.worker.emit({"type": "log", "msg": f"  [{mark}] {check.name}: {check.detail}"})

    def _on_close(self) -> None:
        if self.worker.running:
            if not messagebox.askyesno("Hay una tarea en marcha", "¿Detener y cerrar?"):
                return
            self.worker.stop()
        self._save_ui()
        self.root.destroy()
