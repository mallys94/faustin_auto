from tkinter import messagebox, ttk

import database as db
from i18n import t


class ClientsTab(ttk.Frame):
    def __init__(self, parent, on_data_change=None):
        super().__init__(parent, padding=12)
        self.on_data_change = on_data_change
        self.client_en_edition = None
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        self.form_frame = ttk.LabelFrame(self, text=t("Nouveau client"), padding=10)
        form_frame = self.form_frame
        form_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(form_frame, text=t("Nom complet *")).grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.ent_nom = ttk.Entry(form_frame, width=28)
        self.ent_nom.grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(form_frame, text=t("Téléphone *")).grid(row=0, column=2, sticky="w", padx=4, pady=4)
        self.ent_tel = ttk.Entry(form_frame, width=22)
        self.ent_tel.grid(row=0, column=3, padx=4, pady=4)

        ttk.Label(form_frame, text=t("Email")).grid(row=1, column=0, sticky="w", padx=4, pady=4)
        self.ent_email = ttk.Entry(form_frame, width=28)
        self.ent_email.grid(row=1, column=1, padx=4, pady=4)

        ttk.Label(form_frame, text=t("Adresse")).grid(row=1, column=2, sticky="w", padx=4, pady=4)
        self.ent_adresse = ttk.Entry(form_frame, width=22)
        self.ent_adresse.grid(row=1, column=3, padx=4, pady=4)

        actions = ttk.Frame(form_frame)
        actions.grid(row=1, column=4, padx=10, pady=4)
        self.btn_enregistrer = ttk.Button(actions, text=t("Ajouter client"), command=self.enregistrer)
        self.btn_enregistrer.pack(side="left", padx=(0, 4))
        self.btn_annuler = ttk.Button(actions, text=t("Annuler"), command=self.annuler_edition)
        self.btn_annuler.pack(side="left")
        self.btn_annuler.pack_forget()

        search_frame = ttk.Frame(self)
        search_frame.pack(fill="x", pady=(0, 6))
        ttk.Label(search_frame, text=t("Recherche :")).pack(side="left", padx=(0, 6))
        self.ent_search = ttk.Entry(search_frame, width=30)
        self.ent_search.pack(side="left", padx=(0, 6))
        self.ent_search.bind("<KeyRelease>", lambda _e: self.refresh())

        ttk.Button(search_frame, text=t("Supprimer sélection"), command=self.supprimer).pack(side="right")
        ttk.Button(search_frame, text=t("Nouveau / Vider"), command=self.annuler_edition).pack(
            side="right", padx=(0, 6)
        )
        ttk.Button(search_frame, text=t("Modifier"), command=self.modifier).pack(
            side="right", padx=(0, 6)
        )

        colonnes = ("id", "nom", "telephone", "email", "adresse")
        self.tree = ttk.Treeview(self, columns=colonnes, show="headings", height=14)
        for col, titre, largeur in [
            ("id", t("ID"), 50),
            ("nom", t("Nom"), 220),
            ("telephone", t("Téléphone"), 140),
            ("email", t("Email"), 220),
            ("adresse", t("Adresse"), 250),
        ]:
            self.tree.heading(col, text=titre)
            self.tree.column(col, width=largeur, anchor="w")

        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self.modifier())

    def enregistrer(self):
        nom = self.ent_nom.get().strip()
        tel = self.ent_tel.get().strip()
        if not nom or not tel:
            messagebox.showwarning(t("Champs requis"), t("Le nom et le téléphone du client sont obligatoires."))
            return

        try:
            if self.client_en_edition:
                db.mettre_a_jour_client(
                    self.client_en_edition,
                    nom,
                    tel,
                    self.ent_email.get(),
                    self.ent_adresse.get(),
                )
                action = t("modifié")
            else:
                db.ajouter_client(nom, tel, self.ent_email.get(), self.ent_adresse.get())
                action = t("ajouté")
        except ValueError as exc:
            messagebox.showerror(t("Enregistrement impossible"), str(exc))
            return
        except Exception as exc:
            messagebox.showerror(t("Erreur"), t("Impossible d'enregistrer le client : {err}", err=exc))
            return

        self.annuler_edition()
        self.refresh()
        if self.on_data_change:
            self.on_data_change()
        messagebox.showinfo(t("Client enregistré"), t("Le client a bien été {action}.", action=action))

    def modifier(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez un client à modifier."))
            return
        valeurs = self.tree.item(selection[0], "values")
        self.client_en_edition = int(valeurs[0])
        self.ent_nom.delete(0, "end")
        self.ent_nom.insert(0, valeurs[1])
        self.ent_tel.delete(0, "end")
        self.ent_tel.insert(0, valeurs[2])
        self.ent_email.delete(0, "end")
        self.ent_email.insert(0, valeurs[3])
        self.ent_adresse.delete(0, "end")
        self.ent_adresse.insert(0, valeurs[4])
        self.form_frame.config(text=t("Modification du client #{id}", id=self.client_en_edition))
        self.btn_enregistrer.config(text=t("Mettre à jour"))
        self.btn_annuler.pack(side="left")

    def annuler_edition(self):
        self.client_en_edition = None
        self.ent_nom.delete(0, "end")
        self.ent_tel.delete(0, "end")
        self.ent_email.delete(0, "end")
        self.ent_adresse.delete(0, "end")
        self.form_frame.config(text=t("Nouveau client"))
        self.btn_enregistrer.config(text=t("Ajouter client"))
        self.btn_annuler.pack_forget()

    def supprimer(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez un client à supprimer."))
            return
        valeurs = self.tree.item(selection[0], "values")
        client_id = int(valeurs[0])
        if messagebox.askyesno(
            t("Confirmation"),
            t("Supprimer le client « {nom} » ?", nom=valeurs[1]),
        ):
            db.supprimer_client(client_id)
            if self.client_en_edition == client_id:
                self.annuler_edition()
            self.refresh()
            if self.on_data_change:
                self.on_data_change()

    def refresh(self):
        selection_id = None
        if self.tree.selection():
            selection_id = str(self.tree.item(self.tree.selection()[0], "values")[0])
        for row in self.tree.get_children():
            self.tree.delete(row)
        for client in db.lister_clients(self.ent_search.get()):
            self.tree.insert(
                "",
                "end",
                iid=str(client["id"]),
                values=(
                    client["id"],
                    client["nom"],
                    client["telephone"],
                    client["email"] or "",
                    client["adresse"] or "",
                ),
            )
        if selection_id and self.tree.exists(selection_id):
            self.tree.selection_set(selection_id)
