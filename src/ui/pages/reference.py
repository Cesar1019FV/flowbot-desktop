"""Paso 2: personaje y escenas de ejemplo que anclan el estilo."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import config
import runner
from errors import AppError
from plan import store
from plan.models import MAX_STYLE_IMAGES, Project
from ui.widgets import PathRow


class ReferencePage(ttk.Frame):
    def __init__(self, master, window) -> None:
        super().__init__(master, padding=16, style="Page.TFrame")
        self.window = window
        self._buttons: list[ttk.Button] = []
        self._style_items: list[str] = []
        self._syncing = False
        self._build()
        self.row.var.trace_add("write", self._on_change)

    # ------------------------------------------------------------- layout
    def _build(self) -> None:
        ttk.Label(self, text="2 · Referencia", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self,
            text=(
                "Dos anclas visuales: una imagen del personaje y 3-5 escenas de ejemplo "
                "del estilo que quieres. La IA las analiza juntas para escribir el patrón "
                "base y las imágenes de Flow las usan como referencia. Se copian solas a "
                "la carpeta del proyecto."
            ),
            style="Subtitle.TLabel",
            wraplength=900,
            justify="left",
        ).pack(anchor="w", pady=(2, 12))

        self._build_character()
        self._build_styles()

        self.status = ttk.Label(self, text="Sin referencias.", style="Subtitle.TLabel")
        self.status.pack(anchor="w", pady=(12, 0))

        ttk.Label(
            self,
            text=(
                "Es opcional, pero recomendable: con personaje y ejemplos el estilo es "
                "mucho más preciso. Cambiar cualquiera de las dos cosas borra el patrón "
                "base y los prompts generados. Usa «Probar visión» para comprobar que el "
                "modelo las ve antes de gastar tiempo."
            ),
            style="Muted.TLabel",
            wraplength=880,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

    def _build_character(self) -> None:
        card = ttk.LabelFrame(self, text="Personaje", padding=12)
        card.pack(fill="x")
        ttk.Label(
            card,
            text="Una sola imagen ya hecha. Es la identidad; la app no la regenera.",
            style="Muted.TLabel",
        ).pack(anchor="w")

        types = " ".join(f"*{suffix}" for suffix in config.IMAGE_SUFFIXES)
        self.row = PathRow(
            card,
            "Imagen",
            filetypes=[("Imágenes", types), ("Todos", "*.*")],
        )
        self.row.pack(fill="x", pady=(6, 0))

        bar = ttk.Frame(card)
        bar.pack(fill="x", pady=(10, 0))
        test = ttk.Button(
            bar, text="Probar visión", style="Ghost.TButton", command=self._test_vision
        )
        test.pack(side="left", padx=(0, 8))
        clear = ttk.Button(bar, text="Quitar", style="Ghost.TButton", command=self._clear)
        clear.pack(side="left")
        self._buttons.extend([test, clear])

    def _build_styles(self) -> None:
        card = ttk.LabelFrame(self, text="Escenas de ejemplo", padding=12)
        card.pack(fill="x", pady=(10, 0))
        ttk.Label(
            card,
            text=(
                "3 a 5 imágenes del mismo estilo, paleta y nivel de detalle. Sin texto, "
                "logos ni personajes que no quieras que aparezcan: el modelo copia la "
                "estética, no el contenido."
            ),
            style="Muted.TLabel",
            wraplength=860,
            justify="left",
        ).pack(anchor="w")

        body = ttk.Frame(card)
        body.pack(fill="x", pady=(8, 0))
        self.style_list = tk.Listbox(
            body,
            height=5,
            selectmode="extended",
            activestyle="none",
            exportselection=False,
        )
        self.style_list.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.style_list.yview)
        self.style_list.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")

        bar = ttk.Frame(card)
        bar.pack(fill="x", pady=(8, 0))
        add = ttk.Button(
            bar, text="Añadir imágenes…", style="Ghost.TButton", command=self._add_styles
        )
        add.pack(side="left", padx=(0, 8))
        remove = ttk.Button(
            bar, text="Quitar seleccionadas", style="Ghost.TButton", command=self._remove_styles
        )
        remove.pack(side="left", padx=(0, 8))
        remove_all = ttk.Button(
            bar, text="Quitar todas", style="Ghost.TButton", command=self._clear_styles
        )
        remove_all.pack(side="left")
        self._buttons.extend([add, remove, remove_all])
        self.style_counter = ttk.Label(bar, text="0/5", style="Muted.TLabel")
        self.style_counter.pack(side="right")

    # ------------------------------------------------------------ acciones
    def selected(self) -> str:
        return self.row.get()

    def style_paths(self) -> list[str]:
        return list(self._style_items)

    def _on_change(self, *_args) -> None:
        """Guarda sola la referencia cada vez que cambia la ruta."""
        if self._syncing:
            return
        path = self.row.get()
        project = self.window.project

        if not path:
            if project and project.reference_image:
                self._clear_reference(project)
            else:
                self._refresh_status()
            return

        source = Path(path).expanduser()
        if not source.is_file():
            self._refresh_status()
            return
        if source.suffix.lower() not in config.IMAGE_SUFFIXES:
            self._refresh_status()
            return

        if not project:
            self._refresh_status()
            return

        current = project.reference_image
        if current and self._same_file(current, source):
            self._refresh_status()
            return

        had_outputs = bool(project.base_pattern or project.prompts or project.base_prompt)
        try:
            store.save_reference(project, source, invalidate=True)
        except AppError as exc:
            messagebox.showerror("No se pudo guardar la referencia", exc.user_message)
            return
        except Exception as exc:  # noqa: BLE001 - copiar puede fallar por permisos
            messagebox.showerror("No se pudo guardar la referencia", str(exc))
            return
        if had_outputs:
            self.window.log.append(
                "Referencia actualizada: se borraron el patrón base y los prompts."
            )
            self._warn_images()
        self.window.reload()

    def _add_styles(self) -> None:
        types = " ".join(f"*{suffix}" for suffix in config.IMAGE_SUFFIXES)
        chosen = filedialog.askopenfilenames(
            parent=self,
            title="Escenas de ejemplo",
            filetypes=[("Imágenes", types), ("Todos", "*.*")],
        )
        if not chosen:
            return

        items = list(self._style_items)
        for raw in chosen:
            path = Path(raw).expanduser()
            if not path.is_file() or path.suffix.lower() not in config.IMAGE_SUFFIXES:
                messagebox.showwarning(
                    "Imagen no válida",
                    f"{path.name} no es png, jpg, jpeg ni webp; se omite.",
                    parent=self,
                )
                continue
            text = str(path)
            if text not in items:
                items.append(text)

        if len(items) > MAX_STYLE_IMAGES:
            messagebox.showwarning(
                "Demasiadas imágenes",
                f"Como máximo se usan {MAX_STYLE_IMAGES} escenas de ejemplo; "
                "se conservan las primeras.",
                parent=self,
            )
            items = items[:MAX_STYLE_IMAGES]

        self._set_styles(items)
        self._save_styles()

    def _remove_styles(self) -> None:
        selection = sorted(self.style_list.curselection(), reverse=True)
        if not selection:
            messagebox.showinfo(
                "Sin selección",
                "Selecciona una o varias imágenes de la lista y vuelve a pulsar Quitar.",
            )
            return
        items = list(self._style_items)
        for index in selection:
            if 0 <= index < len(items):
                items.pop(index)
        self._set_styles(items)
        self._save_styles()
        self.window.log.append(f"Escenas de ejemplo: quedan {len(items)}.")

    def _clear_styles(self) -> None:
        if not self._style_items:
            return
        if not messagebox.askyesno(
            "Quitar todas",
            f"¿Quitar las {len(self._style_items)} imágenes de ejemplo de este proyecto?",
        ):
            return
        self._set_styles([])
        self._save_styles()
        self.window.log.append("Escenas de ejemplo: se quitaron todas.")

    def _save_styles(self) -> None:
        project = self.window.project
        if not project:
            self._refresh_status()
            return

        wanted = [Path(path) for path in self._style_items]
        current = [Path(path) for path in project.style_images]
        if [str(path) for path in current] == [str(path) for path in wanted]:
            self._refresh_status()
            return

        had_outputs = bool(project.base_pattern or project.prompts or project.base_prompt)
        try:
            store.save_style_images(project, wanted)
        except AppError as exc:
            messagebox.showerror("No se pudieron guardar los ejemplos", exc.user_message)
            self.refresh()
            return
        except Exception as exc:  # noqa: BLE001 - copiar puede fallar por permisos
            messagebox.showerror("No se pudieron guardar los ejemplos", str(exc))
            self.refresh()
            return
        if had_outputs:
            if wanted:
                self.window.log.append(
                    "Escenas de ejemplo actualizadas: se borraron el patrón base y los prompts."
                )
            else:
                self.window.log.append(
                    "Se quitaron todas las escenas de ejemplo: se borraron el patrón "
                    "base y los prompts."
                )
            self._warn_images()
        self.window.reload()

    def _clear_reference(self, project: Project) -> None:
        had_outputs = bool(project.base_pattern or project.prompts or project.base_prompt)
        try:
            store.clear_reference(project, invalidate=True)
        except Exception as exc:  # noqa: BLE001 - borrar es best-effort
            messagebox.showerror("No se pudo quitar la referencia", str(exc))
            return
        if had_outputs:
            self.window.log.append(
                "Referencia quitada: se borraron el patrón base y los prompts."
            )
            self._warn_images()
        self.window.reload()

    def _test_vision(self) -> None:
        sources = self._vision_sources()
        if not sources:
            messagebox.showwarning(
                "Sin imágenes", "Elige primero el personaje o alguna escena de ejemplo."
            )
            return
        self.window.images_page.persist_settings()
        self.window.run_task(runner.test_vision, sources, "Probando visión…")

    def _vision_sources(self) -> list[str]:
        sources: list[str] = []
        host = self.row.get().strip()
        if host and Path(host).expanduser().is_file():
            sources.append(host)
        for path in self._style_items:
            if Path(path).expanduser().is_file():
                sources.append(path)
        return sources

    def _clear(self) -> None:
        project = self.window.project
        if project:
            self._clear_reference(project)
            return
        self._set_row("")
        self._refresh_status()

    def _warn_images(self) -> None:
        """Las imágenes viejas no se borran: avisa para que no se mezclen estilos."""
        project = self.window.project
        if not project or not project.images_dir.is_dir():
            return
        try:
            has_images = any(project.images_dir.iterdir())
        except OSError:
            has_images = False
        if has_images:
            self.window.log.append(
                "Las imágenes ya generadas no se borran. Si quieres el estilo nuevo, "
                "vacía la carpeta images antes de generar."
            )

    @staticmethod
    def _same_file(left: Path, right: Path) -> bool:
        try:
            return Path(left).expanduser().resolve() == Path(right).expanduser().resolve()
        except OSError:
            return False

    # ------------------------------------------------------ proyecto / caché
    def snapshot(self) -> dict:
        return {}

    def restore(self, data: dict) -> None:
        # Las referencias viven en cada proyecto; no se cachean en ui.json.
        pass

    def apply_project(self, project: Project) -> None:
        self._set_row(str(project.reference_image or ""))
        self._set_styles([str(path) for path in project.style_images])
        self._refresh_status()

    # ------------------------------------------------------------- estado
    def set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        for button in self._buttons:
            button.configure(state=state)
        self.row.set_enabled(not busy)
        self.style_list.configure(state="disabled" if busy else "normal")

    def refresh(self) -> None:
        project = self.window.project
        if project:
            expected = str(project.reference_image or "")
            if self.row.get() != expected:
                self._set_row(expected)
            styles = [str(path) for path in project.style_images]
            if self._style_items != styles:
                self._set_styles(styles)
        else:
            self._set_row("")
            self._set_styles([])
        self._refresh_status()

    def _set_row(self, value: str) -> None:
        self._syncing = True
        try:
            self.row.set(value)
        finally:
            self._syncing = False

    def _set_styles(self, paths: list[str]) -> None:
        self._style_items = list(paths)[:MAX_STYLE_IMAGES]
        self.style_list.delete(0, "end")
        for path in self._style_items:
            self.style_list.insert("end", Path(path).name)
        self.style_counter.configure(text=f"{len(self._style_items)}/{MAX_STYLE_IMAGES}")

    def _refresh_status(self) -> None:
        host = self.row.get()
        styles = len(self._style_items)
        if not host and not styles:
            self.status.configure(text="Sin referencias. Es opcional.")
            return
        if host and not Path(host).expanduser().is_file():
            self.status.configure(text="La ruta del personaje ya no existe: elige otra.")
            return
        if host and Path(host).expanduser().suffix.lower() not in config.IMAGE_SUFFIXES:
            self.status.configure(text="Formato no compatible en el personaje.")
            return
        host_text = Path(host).name if host else "sin personaje"
        self.status.configure(
            text=f"Personaje: {host_text} · Escenas de ejemplo: {styles}/{MAX_STYLE_IMAGES}"
        )
