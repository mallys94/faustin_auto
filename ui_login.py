import tkinter as tk
from tkinter import messagebox, ttk
import database as db
from i18n import t


class LoginWindow(tk.Toplevel):
    def __init__(self, parent, on_success):
        super().__init__(parent)
        self.on_success = on_success
        self.authentifie = False

        self.title(t("Connexion — Gestion Auto PME"))
        self.geometry("420x285")
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self._quitter)

        frame = tk.Frame(self, bg="#f9fafb", padx=22, pady=18)
        frame.pack(fill="both", expand=True)

        tk.Label(
            frame,
            text=t("    Authentification requise  Mr: Faustin Kouadio"),
            bg="#f9fafb",
            fg="#111827",
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w", pady=(0, 4))

        tk.Label(
            frame,
            text=t("Connectez-vous pour accéder au tableau de bord et aux dossiers."),
            bg="#f9fafb",
            fg="#4b5563",
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(0, 14))

        tk.Label(
            frame,
            text=t("Nom d'utilisateur"),
            bg="#f9fafb",
            fg="#111827",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")
        self.ent_user = ttk.Entry(frame, width=38)
        self.ent_user.pack(fill="x", pady=(3, 10), ipady=3)
        self.ent_user.focus_set()

        tk.Label(
            frame,
            text=t("Mot de passe"),
            bg="#f9fafb",
            fg="#111827",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")
        self.ent_pwd = ttk.Entry(frame, show="*", width=38)
        self.ent_pwd.pack(fill="x", pady=(3, 16), ipady=3)
        self.ent_pwd.bind("<Return>", lambda _e: self._valider())

        btn_frame = tk.Frame(frame, bg="#f9fafb")
        btn_frame.pack(fill="x", pady=(4, 0))

        self.btn_quitter = tk.Button(
            btn_frame,
            text=t("Quitter"),
            bg="#e5e7eb",
            fg="#111827",
            activebackground="#d1d5db",
            activeforeground="#111827",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=14,
            pady=6,
            cursor="hand2",
            command=self._quitter,
        )
        self.btn_quitter.pack(side="right", padx=(8, 0))

        self.btn_connexion = tk.Button(
            btn_frame,
            text=t("Se connecter"),
            bg="#1d4ed8",
            fg="#ffffff",
            activebackground="#1e40af",
            activeforeground="#ffffff",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=16,
            pady=6,
            cursor="hand2",
            command=self._valider,
        )
        self.btn_connexion.pack(side="right")

        self.update_idletasks()
        self._centrer()
        self.wait_visibility()
        self.lift()
        self.attributes("-topmost", True)
        self.after(200, lambda: self.winfo_exists() and self.attributes("-topmost", False))
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _centrer(self):
        self.update_idletasks()
        w = self.winfo_width() or 420
        h = self.winfo_height() or 285
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = max((sw - w) // 2, 0)
        y = max((sh - h) // 2, 0)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _valider(self):
        user = self.ent_user.get().strip()
        pwd = self.ent_pwd.get()
        if db.verifier_connexion(user, pwd):
            self.authentifie = True
            try:
                self.grab_release()
            except tk.TclError:
                pass
            self.destroy()
            self.on_success()
        else:
            messagebox.showerror(t("Échec de connexion"), t("Nom d'utilisateur ou mot de passe incorrect."))
            self.ent_pwd.delete(0, "end")
            self.ent_pwd.focus_set()

    def _quitter(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        self.master.destroy()
