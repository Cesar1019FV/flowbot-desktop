"""Paso 4: generar, revisar y editar los prompts de cada escena."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

import runner
from plan import blocks as block_plan
from plan import store
from plan.models import ImagePrompt

SCENE_COLUMNS = ("index", "kind", "text", "prompt")
SCENE_HEADINGS = {
    "index": "#",
    "kind": "Tipo",
    "text": "Texto del audio",
    "prompt": "Prompt",
}
SCENE_WIDTHS = {"index": 40, "kind": 80, "text": 360, "prompt": 520}
EFFECT_LABELS = {"zoom_in": "Zoom in", "zoom_out": "Zoom out", "none": "Quieta"}


def _effect_label(effect: str) -> str:
    return EFFECT_LABELS.get(effect, "Quieta")


class PromptsPage(ttk.Frame):
    def __init__(self, master, window) -> None:
        super().__init__(master, padding=16, style="Page.TFrame")
        self.window = window
        self._buttons: list[ttk.Button] = []
        self._build()

    # ------------------------------------------------------------- layout
    def _build(self) -> None:
        ttk.Label(self, text="4 · Prompts", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self,
            text=(
                "La IA convierte cada escena del guion en un prompt en inglés. Revisa "
                "la pestaña «Por escena», edita lo que quieras y regenera solo lo que "
                "haga falta: los prompts sin cambios se reutilizan. Los «Bloques» "
                "agrupan 20 escenas con la instrucción de Flow, listos para copiar."
            ),
            style="Subtitle.TLabel",
            wraplength=900,
            justify="left",
        ).pack(anchor="w", pady=(2, 10))

        actions = ttk.Frame(self, style="Page.TFrame")
        actions.pack(fill="x")
        generate = ttk.Button(
            actions,
            text="Generar prompts",
            style="Accent.TButton",
            command=self._generate,
        )
        generate.pack(side="left", padx=(0, 8))
        export = ttk.Button(
            actions, text="Exportar bloques (.txt)", command=self._export
        )
        export.pack(side="left")
        self._buttons.extend([generate, export])

        self.status = ttk.Label(self, text="Sin proyecto.", style="Subtitle.TLabel")
        self.status.pack(anchor="w", pady=(8, 0))

        base_card = ttk.LabelFrame(self, text="Patrón base (solo lectura)", padding=10)
        base_card.pack(fill="x", pady=(10, 0))
        ttk.Label(
            base_card,
            text=(
                "Descripción fija de la referencia, el estilo y la paleta. Se repite "
                "al inicio de cada prompt; no hay que pegarla aparte en Flow."
            ),
            style="Muted.TLabel",
            wraplength=880,
            justify="left",
        ).pack(anchor="w")
        self.base_pattern = tk.Text(
            base_card,
            height=4,
            wrap="word",
            relief="solid",
            borderwidth=1,
            padx=8,
            pady=6,
            background="#ffffff",
            state="disabled",
        )
        self.base_pattern.pack(fill="x", pady=(6, 0))

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, pady=(10, 0))
        self.tabs.add(self._build_scenes(), text="Por escena")
        self.tabs.add(self._build_blocks(), text="Bloques")

    def _build_scenes(self) -> ttk.Frame:
        tab = ttk.Frame(self.tabs, padding=8)

        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 8))
        edit = ttk.Button(bar, text="Editar prompt", command=self._edit_selected)
        edit.pack(side="left")
        again = ttk.Button(bar, text="Regenerar con IA", command=self._regenerate_selected)
        again.pack(side="left", padx=(8, 0))
        self._buttons.extend([edit, again])
        ttk.Label(
            bar,
            text="Doble clic en una fila para editarla.",
            style="Muted.TLabel",
        ).pack(side="left", padx=(12, 0))

        table = ttk.Frame(tab)
        table.pack(fill="both", expand=True)
        self.scene_tree = ttk.Treeview(
            table, columns=SCENE_COLUMNS, show="headings", height=10
        )
        for column in SCENE_COLUMNS:
            self.scene_tree.heading(column, text=SCENE_HEADINGS[column])
            self.scene_tree.column(
                column,
                width=SCENE_WIDTHS[column],
                anchor="w",
                stretch=(column == "prompt"),
            )
        self.scene_tree.tag_configure("empty", foreground="#b45309")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.scene_tree.yview)
        self.scene_tree.configure(yscrollcommand=scroll.set)
        self.scene_tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.scene_tree.bind("<Double-1>", lambda _event: self._edit_selected())
        self.scene_tree.bind("<Return>", lambda _event: self._edit_selected())
        return tab

    def _build_blocks(self) -> ttk.Frame:
        tab = ttk.Frame(self.tabs, padding=8)
        self.empty = ttk.Label(
            tab,
            text="Genera los prompts para ver los bloques.",
            style="Muted.TLabel",
        )
        self.empty.pack(anchor="w", pady=8)

        self.list_frame = ttk.Frame(tab)
        self.canvas = tk.Canvas(
            self.list_frame,
            background="#ffffff",
            highlightthickness=0,
            borderwidth=0,
        )
        self.scroll = ttk.Scrollbar(
            self.list_frame, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scroll.pack(side="right", fill="y")

        self.inner = ttk.Frame(self.canvas)
        self._inner_id = self.canvas.create_window(
            (0, 0), window=self.inner, anchor="nw"
        )
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        return tab

    def _on_inner_configure(self, _event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self._inner_id, width=event.width)

    # ------------------------------------------------------------ acciones
    def _prepare(self) -> bool:
        return self.window.images_page.prepare_project()

    def _generate(self) -> None:
        if self._prepare():
            self.window.run(runner.generate_prompts, "Generando prompts…")

    def _export(self) -> None:
        if self._prepare():
            self.window.run(runner.export_prompts, "Exportando bloques…")

    def _copy(self, content: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(content)
        self.status.configure(text="Bloque copiado al portapapeles.")

    def _selected(self) -> str:
        selection = self.scene_tree.selection()
        return str(selection[0]) if selection else ""

    def _edit_selected(self) -> None:
        slot_id = self._selected()
        if slot_id:
            self._open_editor(slot_id)

    def _regenerate_selected(self) -> None:
        slot_id = self._selected()
        if not slot_id:
            messagebox.showinfo("Elige una escena", "Selecciona una fila de la tabla.")
            return
        if not self.window.work_dir:
            messagebox.showwarning("Sin proyecto", "Crea primero el plan en la pestaña Audio.")
            return
        self.window.run_task(
            runner.regenerate_prompt,
            (str(self.window.work_dir), slot_id),
            f"Regenerando el prompt de {slot_id}…",
        )

    def _open_editor(self, slot_id: str) -> None:
        project = self.window.project
        if not project:
            return
        slot = next((item for item in project.slots if item.id == slot_id), None)
        if slot is None:
            return
        item = next((prompt for prompt in project.prompts if prompt.slot_id == slot_id), None)

        editor = tk.Toplevel(self)
        editor.title(f"Prompt {slot_id}")
        editor.geometry("900x600")
        editor.transient(self.winfo_toplevel())
        editor.grab_set()

        ttk.Label(
            editor,
            text=(
                f"{slot_id} · {slot.kind or 'escena'} · {slot.text}\n"
                f"Efecto: {_effect_label(slot.effect)}"
            ),
            style="Muted.TLabel",
            wraplength=860,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(12, 6))

        body = tk.Text(editor, wrap="word", padx=8, pady=6, height=18)
        body.insert("1.0", item.prompt if item else "")
        body.pack(fill="both", expand=True, padx=12)

        bar = ttk.Frame(editor)
        bar.pack(fill="x", padx=12, pady=12)

        def save() -> None:
            text = " ".join(body.get("1.0", "end").split())
            if len(text.split()) < 10:
                messagebox.showwarning(
                    "Prompt demasiado corto",
                    "Escribe al menos una frase que describa la imagen.",
                    parent=editor,
                )
                return
            self._upsert(slot_id, text, item)
            editor.destroy()
            self.refresh()

        def regenerate() -> None:
            editor.destroy()
            self.window.run_task(
                runner.regenerate_prompt,
                (str(self.window.work_dir), slot_id),
                f"Regenerando el prompt de {slot_id}…",
            )

        ttk.Button(bar, text="Guardar", style="Accent.TButton", command=save).pack(
            side="right"
        )
        ttk.Button(bar, text="Regenerar con IA", command=regenerate).pack(
            side="right", padx=(0, 8)
        )
        ttk.Button(bar, text="Cancelar", command=editor.destroy).pack(
            side="right", padx=(0, 8)
        )

    def _upsert(self, slot_id: str, text: str, item: ImagePrompt | None) -> None:
        project = self.window.project
        if project is None:
            return
        if item is None:
            project.prompts.append(ImagePrompt(slot_id, text, 0, ""))
        else:
            item.prompt = text
        store.save(project)
        self.status.configure(text=f"Prompt de {slot_id} guardado a mano.")

    # ------------------------------------------------------ proyecto / caché
    def snapshot(self) -> dict:
        return {}

    def restore(self, data: dict) -> None:
        pass

    # ------------------------------------------------------------- estado
    def set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        for button in self._buttons:
            button.configure(state=state)

    def refresh(self) -> None:
        project = self.window.project
        if not project:
            self._render_scenes([], {})
            self._render_blocks([])
            self._set_base_pattern("")
            self.status.configure(text="Sin proyecto.")
            return

        prompts = {item.slot_id: item.prompt for item in project.prompts}
        self._render_scenes(project.slots, prompts)
        blocks = block_plan.build_blocks(project)
        self._render_blocks(blocks)
        self._set_base_pattern(project.base_pattern)
        self.status.configure(
            text=(
                f"{len(project.slots)} escenas · {len(project.prompts)} prompts · "
                f"{len(blocks)} bloques"
            )
        )

    def _set_base_pattern(self, value: str) -> None:
        self.base_pattern.configure(state="normal")
        self.base_pattern.delete("1.0", "end")
        self.base_pattern.insert(
            "1.0",
            value.strip() or "Genera los prompts para ver el patrón base.",
        )
        self.base_pattern.configure(state="disabled")

    def _render_scenes(self, slots, prompts: dict[str, str]) -> None:
        selected = self.scene_tree.selection()
        self.scene_tree.delete(*self.scene_tree.get_children())
        for slot in slots:
            text = prompts.get(slot.id, "")
            values = (
                slot.index,
                slot.kind or "—",
                " ".join(slot.text.split())[:160],
                " ".join(text.split())[:400] or "— sin prompt —",
            )
            self.scene_tree.insert(
                "",
                "end",
                iid=slot.id,
                values=values,
                tags=() if text else ("empty",),
            )
        keep = [item for item in selected if self.scene_tree.exists(item)]
        if keep:
            self.scene_tree.selection_set(keep[0])

    def _render_blocks(self, blocks) -> None:
        for child in self.inner.winfo_children():
            child.destroy()
        self.canvas.yview_moveto(0)

        if not blocks:
            self.list_frame.pack_forget()
            self.empty.pack(anchor="w", pady=8)
            return

        self.empty.pack_forget()
        self.list_frame.pack(fill="both", expand=True)
        for block in blocks:
            card = ttk.LabelFrame(self.inner, text=block.label, padding=8)
            card.pack(fill="x", expand=False, padx=2, pady=(0, 8))

            body = ttk.Frame(card)
            body.pack(fill="both", expand=True)
            text = tk.Text(
                body,
                height=8,
                wrap="word",
                relief="solid",
                borderwidth=1,
                padx=8,
                pady=6,
                background="#ffffff",
            )
            scroll = ttk.Scrollbar(body, orient="vertical", command=text.yview)
            text.configure(yscrollcommand=scroll.set)
            text.insert("1.0", block.text)
            text.configure(state="disabled")
            text.pack(side="left", fill="both", expand=True)
            scroll.pack(side="right", fill="y")

            copy = ttk.Button(
                card,
                text="Copiar bloque",
                command=lambda value=block.text: self._copy(value),
            )
            copy.pack(anchor="e", pady=(6, 0))

        self.inner.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
