"""Tema visual de la aplicación (ttk + paleta)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

BG = "#f1f5f9"
CARD = "#ffffff"
TEXT = "#0f172a"
MUTED = "#64748b"
ACCENT = "#2563eb"
ACCENT_ACTIVE = "#1d4ed8"
BORDER = "#e2e8f0"


def apply(root: tk.Tk) -> None:
    root.configure(background=BG)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure("TFrame", background=CARD)
    style.configure("Page.TFrame", background=BG)

    style.configure("TLabel", background=CARD, foreground=TEXT, font=("Segoe UI", 10))
    style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 17, "bold"))
    style.configure("Subtitle.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Section.TLabel", background=CARD, foreground=TEXT, font=("Segoe UI", 11, "bold"))

    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(8, 6, 8, 0))
    style.configure(
        "TNotebook.Tab", background=BG, foreground=MUTED, padding=(18, 9), font=("Segoe UI", 10)
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", CARD)],
        foreground=[("selected", TEXT)],
    )

    style.configure("TLabelframe", background=CARD, bordercolor=BORDER, relief="solid", borderwidth=1)
    style.configure(
        "TLabelframe.Label", background=CARD, foreground=TEXT, font=("Segoe UI", 10, "bold")
    )

    style.configure(
        "TButton", background="#e2e8f0", foreground=TEXT, padding=(12, 6), borderwidth=0
    )
    style.map(
        "TButton",
        background=[("active", "#cbd5e1"), ("disabled", "#f1f5f9")],
        foreground=[("disabled", "#94a3b8")],
    )
    style.configure(
        "Accent.TButton", background=ACCENT, foreground="#ffffff", padding=(14, 7), borderwidth=0
    )
    style.map(
        "Accent.TButton",
        background=[("active", ACCENT_ACTIVE), ("disabled", "#93c5fd")],
        foreground=[("disabled", "#eff6ff")],
    )
    style.configure("Ghost.TButton", background=CARD, foreground=ACCENT, padding=(10, 6))
    style.map("Ghost.TButton", background=[("active", "#eff6ff")])

    style.configure("TEntry", fieldbackground="#ffffff", padding=4)
    style.configure("TCombobox", fieldbackground="#ffffff", padding=4)
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "#ffffff"), ("disabled", "#f1f5f9")],
        foreground=[("readonly", TEXT), ("disabled", MUTED)],
    )
    root.option_add("*TCombobox*Listbox.background", "#ffffff")
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    style.configure("Treeview", background="#ffffff", fieldbackground="#ffffff", rowheight=25)
    style.configure(
        "Treeview.Heading", background="#f8fafc", foreground=TEXT, font=("Segoe UI", 9, "bold"), padding=6
    )
    style.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor="#e2e8f0", borderwidth=0)
