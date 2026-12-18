"""Paso 2: personaje opcional e imágenes de referencia (estilo y escenografía)."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import config
import runner
from errors import AppError
from plan import store
from plan.models import Project
from ui.widgets import PathRow


class ReferencePage(ttk.Frame):
    def __init__(self, master, window) -> None:
        super().__init__(master, padding=16, style="Page.TFrame")
        self.window = window
        self._buttons: list[ttk.Button] = []
        self._character_buttons: list[ttk.Button] = []
        self._style_items: list[str] = []
        self._syncing = False
        self._busy = False
        self.use_character_var = tk.BooleanVar(value=True)
        self._build()
        self.row.var.trace_add("write", self._on_change)
        self.use_character_var.trace_add("write", self._on_character_var_change)

    # ------------------------------------------------------------- layout
    def _build(self) -> None:
        minimum, maximum = config.reference_limits()
        ttk.Label(self, text="2 · Referencia", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self,
            text=(
                "Anclas visuales: puedes usar un personaje fijo y entre "
                f"{minimum} y {maximum} imágenes de referencia (estilo, paleta, "
                "escenografía, lugares, objetos o elementos recurrentes). La IA las "
                "analiza juntas para escribir el patrón base y las imágenes de Flow "
                "las usan como referencia. Se copian solas a la carpeta del proyecto."
            ),
            style="Subtitle.TLabel",
            wraplength=900,
            justify="left",
        ).pack(anchor="w", pady=(2, 10))

        self.character_toggle = ttk.Checkbutton(
            self,
            text="Usar personaje fijo",
            variable=self.use_character_var,
            command=self._on_character_toggle,
        )
        self.character_toggle.pack(anchor="w", pady=(0, 10))

        self._build_character()
        self._build_styles()

        self.status = ttk.Label(self, text="Sin referencias.", style="Subtitle.TLabel")
        self.status.pack(anchor="w", pady=(12, 0))

        ttk.Label(
            self,
            text=(
                f"Necesitas entre {minimum} y {maximum} imágenes de referencia: con "
                "referencias el estilo es mucho más preciso. Sin personaje fijo la "
                "historia se apoya en la escenografía y las imágenes de referencia. "
                "Cambiar el modo o cualquiera de las imágenes borra el patrón base y "
                "los prompts generados. Usa «Probar visión» para comprobar que el "
                "modelo las ve antes de gastar tiempo."
            ),
            style="Muted.TLabel",
            wraplength=880,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))
        self._apply_character_state()

    def _build_character(self) -> None:
        card = ttk.LabelFrame(self, text="Personaje", padding=12)
        card.pack(fill="x")
        self.character_hint = ttk.Label(
            card,
            text="Una sola imagen ya hecha. Es la identidad; la app no la regenera.",
            style="Muted.TLabel",
            wraplength=860,
            justify="left",
        )
        self.character_hint.pack(anchor="w")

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
        self._character_buttons.extend([test, clear])

    def _build_styles(self) -> None:
        minimum, maximum = config.reference_limits()
        card = ttk.LabelFrame(self, text="Imágenes de referencia", padding=12)
        card.pack(fill="x", pady=(10, 0))
        self.references_hint = ttk.Label(
            card,
            text="",
            style="Muted.TLabel",
            wraplength=860,
            justify="left",
        )
        self.references_hint.pack(anchor="w")

        body = ttk.Frame(card)
        body.pack(fill="x", pady=(8, 0))
        self.style_list = tk.Listbox(
            body,
            height=6,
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
        self.style_counter = ttk.Label(
            bar,
            text=f"0/{maximum} · mín. {minimum}",
            style="Muted.TLabel",
        )
        self.style_counter.pack(side="right")

    # ------------------------------------------------------------ acciones
    def use_character(self) -> bool:
        return bool(self.use_character_var.get())

    def selected(self) -> str:
        if not self.use_character():
            return ""
        return self.row.get()

    def style_paths(self) -> list[str]:
        return list(self._style_items)

    def _on_character_var_change(self, *_args) -> None:
        if self._syncing:
            return
        self._apply_character_state()
        self._refresh_status()

    def _on_character_toggle(self) -> None:
        """Guarda el modo en el proyecto al pulsar el interruptor."""
        if self._syncing:
            return
        desired = bool(self.use_character_var.get())
        project = self.window.project
        if not project or project.use_character == desired:
            self._apply_character_state()
            self._refresh_status()
            return

        had_outputs = bool(
            project.base_pattern or project.prompts or project.base_prompt
        )
        try:
            store.set_character_enabled(project, desired, invalidate=True)
        except AppError as exc:
            messagebox.showerror("No se pudo cambiar el modo", exc.user_message)
            self._set_character(project.use_character)
            self._apply_character_state()
            return
        except Exception as exc:  # noqa: BLE001 - guardar puede fallar por permisos
            messagebox.showerror("No se pudo cambiar el modo", str(exc))
            self._set_character(project.use_character)
            self._apply_character_state()
            return

        if had_outputs:
            if desired:
                self.window.log.append(
                    "Personaje fijo activado: se borraron el patrón base y los prompts."
                )
            else:
                self.window.log.append(
                    "Personaje fijo desactivado: se borraron el patrón base y los "
                    "prompts. La imagen del personaje se conserva para cuando lo "
                    "vuelvas a activar."
                )
            self._warn_images()
        self._apply_character_state()
        self.window.reload()

    def _on_change(self, *_args) -> None:
        """Guarda sola la referencia cada vez que cambia la ruta."""
        if self._syncing:
            return
        if not self.use_character():
            self._refresh_status()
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
        minimum, maximum = config.reference_limits()
        types = " ".join(f"*{suffix}" for suffix in config.IMAGE_SUFFIXES)
        chosen = filedialog.askopenfilenames(
            parent=self,
            title="Imágenes de referencia",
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

        if len(items) > maximum:
            messagebox.showwarning(
                "Demasiadas imágenes",
                f"Como máximo se usan {maximum} imágenes de referencia; "
                "se conservan las primeras.",
                parent=self,
            )
            items = items[:maximum]

        self._set_styles(items)
        if len(items) < minimum:
            self.window.log.append(
                f"Imágenes de referencia: {len(items)} de mínimo {minimum}; "
                f"añade {minimum - len(items)} más para guardarlas."
            )
            self._refresh_status()
            return
        self._save_styles()

    def _remove_styles(self) -> None:
        selection = sorted(self.style_list.curselection(), reverse=True)
        if not selection:
            messagebox.showinfo(
                "Sin selección",
                "Selecciona una o varias imágenes de la lista y vuelve a pulsar Quitar.",
            )
            return
        minimum, maximum = config.reference_limits()
        items = list(self._style_items)
        for index in selection:
            if 0 <= index < len(items):
                items.pop(index)
        if len(items) < minimum and len(self._style_items) >= minimum:
            messagebox.showwarning(
                "Mínimo de imágenes",
                f"Debes conservar entre {minimum} y {maximum} imágenes de referencia; "
                f"no puedes bajar de {minimum}.",
                parent=self,
            )
            return
        self._set_styles(items)
        self._save_styles()
        if len(items) >= minimum:
            self.window.log.append(f"Imágenes de referencia: quedan {len(items)}.")
        else:
            self.window.log.append(
                f"Imágenes de referencia: {len(items)} de mínimo {minimum}."
            )

    def _clear_styles(self) -> None:
        if not self._style_items:
            return
        minimum, maximum = config.reference_limits()
        messagebox.showwarning(
            "Mínimo de imágenes",
            f"No se pueden quitar todas: debes conservar entre {minimum} y {maximum} "
            "imágenes de referencia. Selecciona las que sobren y usa «Quitar "
            "seleccionadas».",
            parent=self,
        )

    def _save_styles(self) -> None:
        project = self.window.project
        if not project:
            self._refresh_status()
            return

        minimum, maximum = config.reference_limits()
        wanted = [Path(path) for path in self._style_items]
        current = [Path(path) for path in project.style_images]
        if [str(path) for path in current] == [str(path) for path in wanted]:
            self._refresh_status()
            return
        if len(wanted) > maximum or (len(wanted) < minimum and current):
            messagebox.showwarning(
                "Número de imágenes",
                f"Debes conservar entre {minimum} y {maximum} imágenes de referencia; "
                f"llevas {len(wanted)}.",
                parent=self,
            )
            self.refresh()
            return
        if len(wanted) < minimum:
            self._refresh_status()
            return

        had_outputs = bool(project.base_pattern or project.prompts or project.base_prompt)
        try:
            store.save_style_images(project, wanted)
        except AppError as exc:
            messagebox.showerror("No se pudieron guardar las referencias", exc.user_message)
            self.refresh()
            return
        except Exception as exc:  # noqa: BLE001 - copiar puede fallar por permisos
            messagebox.showerror("No se pudieron guardar las referencias", str(exc))
            self.refresh()
            return
        if had_outputs:
            if wanted:
                self.window.log.append(
                    "Imágenes de referencia actualizadas: se borraron el patrón "
                    "base y los prompts."
                )
            else:
                self.window.log.append(
                    "Se quitaron todas las imágenes de referencia: se borraron el "
                    "patrón base y los prompts."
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
                "Sin imágenes",
                "Elige primero un personaje o alguna imagen de referencia.",
            )
            return
        self.window.images_page.persist_settings()
        self.window.run_task(runner.test_vision, sources, "Probando visión…")

    def _vision_sources(self) -> list[str]:
        sources: list[str] = []
        if self.use_character():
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
        # Las referencias y el modo viven en cada proyecto; no se cachean en ui.json.
        pass

    def apply_project(self, project: Project) -> None:
        self._set_character(project.use_character)
        self._set_row(str(project.reference_image or ""))
        self._set_styles([str(path) for path in project.style_images])
        self._apply_character_state()
        self._refresh_status()

    # ------------------------------------------------------------- estado
    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        state = "disabled" if busy else "normal"
        for button in self._buttons:
            button.configure(state=state)
        self.character_toggle.configure(state=state)
        self.row.set_enabled(not busy)
        self.style_list.configure(state="disabled" if busy else "normal")
        self._apply_character_state()

    def refresh(self) -> None:
        project = self.window.project
        if project:
            if self.use_character() != project.use_character:
                self._set_character(project.use_character)
            expected = str(project.reference_image or "")
            if self.row.get() != expected:
                self._set_row(expected)
            styles = [str(path) for path in project.style_images]
            if self._style_items != styles:
                self._set_styles(styles)
        else:
            self._set_character(True)
            self._set_row("")
            self._set_styles([])
        self._apply_character_state()
        self._refresh_status()

    def _set_row(self, value: str) -> None:
        self._syncing = True
        try:
            self.row.set(value)
        finally:
            self._syncing = False

    def _set_character(self, value: bool) -> None:
        self._syncing = True
        try:
            self.use_character_var.set(bool(value))
        finally:
            self._syncing = False

    def _set_styles(self, paths: list[str]) -> None:
        minimum, maximum = config.reference_limits()
        self._style_items = list(paths)[:maximum]
        self.style_list.delete(0, "end")
        for path in self._style_items:
            self.style_list.insert("end", Path(path).name)
        self.style_counter.configure(
            text=f"{len(self._style_items)}/{maximum} · mín. {minimum}"
        )

    def _apply_character_state(self) -> None:
        minimum, maximum = config.reference_limits()
        active = self.use_character() and not self._busy
        self.row.set_enabled(active)
        for button in self._character_buttons:
            button.configure(state="normal" if active else "disabled")
        if self.use_character():
            self.character_hint.configure(
                text="Una sola imagen ya hecha. Es la identidad; la app no la regenera."
            )
            self.references_hint.configure(
                text=(
                    f"Entre {minimum} y {maximum} imágenes de apoyo del mismo estilo, "
                    "paleta y nivel de detalle: escenografía, lugares, objetos o "
                    "elementos recurrentes. El personaje se usa como ancla fija y se "
                    "mantiene en todas las escenas."
                )
            )
        else:
            self.character_hint.configure(
                text=(
                    "Personaje fijo desactivado: la imagen se conserva en el proyecto "
                    "pero no se usará ni se enviará a Flow."
                )
            )
            self.references_hint.configure(
                text=(
                    f"Entre {minimum} y {maximum} imágenes de referencia para estilo, "
                    "paleta, iluminación, escenografía, lugares, objetos y elementos "
                    "recurrentes. No hay un protagonista fijo: los personajes "
                    "aparecen solo cuando la historia los pide."
                )
            )

    def _refresh_status(self) -> None:
        host = self.row.get()
        refs = len(self._style_items)
        minimum, maximum = config.reference_limits()
        missing = (
            f" · faltan {minimum - refs} para el mínimo ({minimum})"
            if refs < minimum
            else ""
        )
        if not self.use_character():
            if not refs:
                self.status.configure(
                    text=(
                        "Personaje fijo desactivado · Sin imágenes de referencia"
                        f"{missing}."
                    )
                )
            else:
                self.status.configure(
                    text=(
                        "Personaje fijo desactivado · "
                        f"Referencias: {refs}/{maximum}{missing}"
                    )
                )
            return
        if not host and not refs:
            self.status.configure(
                text=f"Sin referencias: necesitas entre {minimum} y {maximum}."
            )
            return
        if host and not Path(host).expanduser().is_file():
            self.status.configure(text="La ruta del personaje ya no existe: elige otra.")
            return
        if host and Path(host).expanduser().suffix.lower() not in config.IMAGE_SUFFIXES:
            self.status.configure(text="Formato no compatible en el personaje.")
            return
        host_text = Path(host).name if host else "sin personaje"
        self.status.configure(
            text=(
                f"Personaje: {host_text} · "
                f"Referencias: {refs}/{maximum}{missing}"
            )
        )
