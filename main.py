import os
import sys
import tkinter as tk
from tkinter import ttk
import database as db
from i18n import t, get_language, set_language
from ui_clients import ClientsTab
from ui_dashboard import DashboardTab
from ui_interventions import InterventionsTab
from ui_login import LoginWindow
from ui_vehicules import VehiculesTab
from ui_copilot import CopilotTab


class GarageApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(t("Gestion Auto PME — Tableau de bord, Stock & Ventes"))
        self.geometry("1260x880")
        self.minsize(1020, 640)

        db.init_db()
        self._build_layout()
        self.notebook.pack_forget()
        self.after(50, self._ouvrir_connexion)

    def _ouvrir_connexion(self):
        LoginWindow(self, on_success=self._apres_connexion)

    def _apres_connexion(self):
        self.notebook.pack(fill="both", expand=True, padx=12, pady=10)
        self.actualiser_tout()

    def _build_layout(self):
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Treeview", rowheight=25, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
        style.configure("TNotebook.Tab", padding=(14, 6), font=("Segoe UI", 9, "bold"))
        style.configure("TLabelframe.Label", font=("Segoe UI", 9, "bold"))

        topbar = ttk.Frame(self)
        topbar.pack(fill="x", padx=12, pady=(10, 0))
        ttk.Label(topbar, text=t("Langue") + " :").pack(side="right", padx=(0, 6))
        self.lang_var = tk.StringVar(value=get_language())
        self.lang_combo = ttk.Combobox(
            topbar,
            textvariable=self.lang_var,
            values=["fr", "de"],
            state="readonly",
            width=6,
        )
        self.lang_combo.pack(side="right")
        self.lang_combo.bind("<<ComboboxSelected>>", self._on_language_change)
        ttk.Label(topbar, text=("Français / Deutsch"), foreground="#6b7280").pack(side="right", padx=(0, 10))

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=10)

        self.tab_dashboard = DashboardTab(self.notebook)
        self.tab_vehicules = VehiculesTab(self.notebook, on_data_change=self.on_any_change)
        self.tab_interventions = InterventionsTab(self.notebook, on_data_change=self.on_any_change)
        self.tab_clients = ClientsTab(self.notebook, on_data_change=self.on_any_change)
        self.tab_copilot = CopilotTab(self.notebook)

        self.notebook.add(self.tab_dashboard, text=t("Tableau de bord & Analyses"))
        self.notebook.add(self.tab_vehicules, text=t("Véhicules, Achat & Vente"))
        self.notebook.add(self.tab_interventions, text=t("Réparations & Factures PDF"))
        self.notebook.add(self.tab_clients, text=t("Clients"))
        self.notebook.add(self.tab_copilot, text="Copilot / " + t("Assistant IA"))

        self.notebook.bind("<<NotebookTabChanged>>", lambda _e: self.actualiser_tout())

    def on_any_change(self):
        self.actualiser_tout()

    def _on_language_change(self, _event=None):
        new_lang = self.lang_var.get()
        if new_lang == get_language():
            return
        set_language(new_lang)
        # Restart the app to apply language everywhere cleanly.
        self.destroy()
        os.execl(sys.executable, sys.executable, os.path.abspath(__file__))

    def actualiser_tout(self):
        self.tab_dashboard.refresh()
        self.tab_vehicules.refresh()
        self.tab_interventions.refresh()
        self.tab_clients.refresh()


if __name__ == "__main__":
    app = GarageApp()
    app.mainloop()
