from datetime import date, datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import database as db

from i18n import t, get_language
try:
    from fpdf import FPDF
    HAS_FPDF = True
except ImportError:
    FPDF = None
    HAS_FPDF = False


class InterventionsTab(ttk.Frame):
    _DB_STATUSES = ["Devis", "En cours", "Terminé", "Facturé", "Tous"]

    def _status_label(self, value):
        return t(value) if value else value

    def _status_db(self, label):
        for v in self._DB_STATUSES:
            if t(v) == label or v == label:
                return v
        return label

    FORMATS_DATE = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y")

    def __init__(self, parent, on_data_change=None):
        super().__init__(parent, padding=12)
        self.on_data_change = on_data_change
        self.vehicules_map = {}
        self.intervention_en_edition = None
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        form_frame = ttk.LabelFrame(self, text=t("Nouvelle intervention / réparation / devis"), padding=10)
        form_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(form_frame, text=t("Véhicule *")).grid(row=0, column=0, sticky="w", padx=4, pady=4)
        self.cmb_vehicule = ttk.Combobox(form_frame, state="readonly", width=34)
        self.cmb_vehicule.grid(row=0, column=1, padx=4, pady=4)

        ttk.Label(form_frame, text=t("Date *")).grid(row=0, column=2, sticky="w", padx=4, pady=4)
        self.ent_date = ttk.Entry(form_frame, width=14)
        self.ent_date.insert(0, date.today().isoformat())
        self.ent_date.grid(row=0, column=3, padx=4, pady=4)

        ttk.Label(form_frame, text=t("Montant (€) *")).grid(row=0, column=4, sticky="w", padx=4, pady=4)
        self.ent_montant = ttk.Entry(form_frame, width=12)
        self.ent_montant.grid(row=0, column=5, padx=4, pady=4)

        ttk.Label(form_frame, text=t("Statut")).grid(row=0, column=6, sticky="w", padx=4, pady=4)
        self._status_values = ["Devis", "En cours", "Terminé", "Facturé"]
        self.cmb_statut = ttk.Combobox(
            form_frame, values=[t(v) for v in ["En cours", "Terminé", "Facturé"]], state="readonly", width=13
        )
        self.cmb_statut.set(t("En cours"))
        self.cmb_statut.grid(row=0, column=7, padx=4, pady=4)

        ttk.Label(form_frame, text=t("Prestation / Réparation *")).grid(row=1, column=0, sticky="w", padx=4, pady=4)
        self.ent_desc = ttk.Entry(form_frame, width=68)
        self.ent_desc.grid(row=1, column=1, columnspan=5, sticky="we", padx=4, pady=4)

        actions_form = ttk.Frame(form_frame)
        actions_form.grid(row=1, column=6, columnspan=2, padx=4, pady=4)
        self.btn_enregistrer = ttk.Button(actions_form, text=t("Enregistrer"), command=self.enregistrer)
        self.btn_enregistrer.pack(side="left", padx=(0, 4))
        self.btn_annuler = ttk.Button(
            actions_form, text=t("Annuler"), command=self.annuler_edition
        )
        self.btn_annuler.pack(side="left")
        self.btn_annuler.pack_forget()

        self.lbl_contexte = tk.Label(
            self,
            text=t("Sélectionnez un véhicule pour afficher son coût de revient."),
            bg="#f1f5f9",
            fg="#0f172a",
            anchor="w",
            padx=10,
            pady=6,
            font=("Segoe UI", 9, "bold"),
        )
        self.lbl_contexte.pack(fill="x", pady=(0, 8))
        self.cmb_vehicule.bind("<<ComboboxSelected>>", lambda _e: self._maj_contexte())

        filter_frame = ttk.Frame(self)
        filter_frame.pack(fill="x", pady=(0, 6))
        ttk.Label(filter_frame, text=t("Filtrer par statut :")).pack(side="left", padx=(0, 6))
        self._filtre_values = ["Tous", "Devis", "En cours", "Terminé", "Facturé"]
        self.cmb_filtre = ttk.Combobox(
            filter_frame, values=[t(v) for v in self._filtre_values], state="readonly", width=15
        )
        self.cmb_filtre.set(t("Tous"))
        self.cmb_filtre.pack(side="left")
        self.cmb_filtre.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        ttk.Button(filter_frame, text=t("Nouvelle / Vider"), command=self.annuler_edition).pack(
            side="right", padx=(0, 6)
        )
        ttk.Button(filter_frame, text=t("Modifier"), command=self.modifier).pack(
            side="right", padx=(0, 6)
        )
        ttk.Button(filter_frame, text=t("Exporter facture PDF"), command=self.exporter_facture).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(filter_frame, text=t("Marquer Facturé"), command=self.marquer_facture).pack(
            side="right", padx=(6, 0)
        )
        ttk.Button(filter_frame, text=t("Supprimer"), command=self.supprimer).pack(side="right")

        colonnes = ("id", "date", "immatriculation", "vehicule", "client", "description", "montant", "statut")
        self.tree = ttk.Treeview(self, columns=colonnes, show="headings", height=15)
        for col, titre, largeur in [
            ("id", "ID", 45),
            ("date", "Date", 100),
            ("immatriculation", "Plaque / VIN", 130),
            ("vehicule", "Véhicule", 160),
            ("client", "Client / Réf.", 160),
            ("description", "Prestation", 260),
            ("montant", "Montant (€)", 100),
            ("statut", "Statut", 100),
        ]:
            self.tree.heading(col, text=titre)
            self.tree.column(col, width=largeur, anchor="e" if "(€)" in titre else "w")

        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _e: self.modifier())
        self.lbl_total = ttk.Label(self, text=t("0 intervention — Total : 0,00 €"), foreground="#334155")
        self.lbl_total.pack(fill="x", pady=(4, 0))

    def _recharger_vehicules(self):
        libelle_actuel = self.cmb_vehicule.get()
        vehicules = db.lister_vehicules()
        self.vehicules_map = {
            f"{v['immatriculation'] or v['num_chassis']} — {v['marque']} {v['modele']} ({v['client_nom'] or 'Stock PME'})": v["id"]
            for v in vehicules
        }
        self.cmb_vehicule["values"] = list(self.vehicules_map.keys())
        if libelle_actuel and libelle_actuel in self.vehicules_map:
            self.cmb_vehicule.set(libelle_actuel)
        elif self.vehicules_map and not self.cmb_vehicule.get():
            self.cmb_vehicule.current(0)
        self._maj_contexte()

    def _maj_contexte(self):
        vehicule_id = self.vehicules_map.get(self.cmb_vehicule.get())
        if not vehicule_id:
            self.lbl_contexte.config(
                text=t("Sélectionnez un véhicule pour afficher son coût de revient."),
                fg="#0f172a",
            )
            return
        data = db.obtenir_vehicule_detail(vehicule_id)
        if not data:
            return
        achat = float(data.get("somme_brute") or 0.0)
        reparations = float(data.get("total_reparations") or 0.0)
        cout = float(data.get("cout_revient") or (achat + reparations))
        texte = (
            f"Véhicule #{vehicule_id} — Achat : {self._fmt_montant(achat)} €   +   "
            f"Réparations cumulées : {self._fmt_montant(reparations)} €   =   "
            f"Coût de revient : {self._fmt_montant(cout)} €"
        )
        if data.get("statut_stock") == "Vendu":
            texte += (
                f"   |   Vente : {self._fmt_montant(data.get('prix_vente_effectif'))} €"
                f"   |   Marge : {self._fmt_montant(data.get('marge'), signe=True)} €"
            )
        self.lbl_contexte.config(text=texte)

    @classmethod
    def _normaliser_date(cls, valeur, libelle="date", obligatoire=False):
        texte = (valeur or "").strip()
        if not texte:
            if obligatoire:
                raise ValueError(f"Le champ {libelle} est obligatoire.")
            return date.today().isoformat()
        for format_date in cls.FORMATS_DATE:
            try:
                return datetime.strptime(texte, format_date).date().isoformat()
            except ValueError:
                continue
        raise ValueError(f"{libelle.capitalize()} invalide. Utilisez AAAA-MM-JJ ou JJ/MM/AAAA.")

    @staticmethod
    def _fmt_montant(valeur, signe=False):
        try:
            nombre = float(valeur or 0.0)
        except (TypeError, ValueError):
            nombre = 0.0
        texte = f"{nombre:+,.2f}" if signe else f"{nombre:,.2f}"
        return texte.replace(",", " ").replace(".", ",")

    @staticmethod
    def _parse_montant(valeur):
        texte = (
            str(valeur or "")
            .replace("€", "")
            .replace(" ", "")
            .replace("\u00a0", "")
            .replace("\u202f", "")
            .replace(",", ".")
            .strip()
        )
        if not texte:
            return 0.0
        try:
            montant = float(texte)
        except ValueError:
            raise ValueError("Le montant doit être un nombre valide.") from None
        if montant < 0:
            raise ValueError("Le montant ne peut pas être négatif.")
        return round(montant, 2)

    def _selectionner_vehicule(self, vehicule_id):
        for libelle, ident in self.vehicules_map.items():
            if ident == vehicule_id:
                self.cmb_vehicule.set(libelle)
                return True
        return False

    def _verrouiller_vehicule(self, verrouille):
        self.cmb_vehicule.config(state="disabled" if verrouille else "readonly")

    def enregistrer(self):
        v_label = self.cmb_vehicule.get()
        desc = self.ent_desc.get().strip()
        montant_str = self.ent_montant.get().strip()

        if not v_label or not desc or not montant_str:
            messagebox.showwarning(
                t("Champs requis"),
                t("Veuillez remplir le véhicule, la date, la prestation et un montant valide."),
            )
            return

        try:
            date_intervention = self._normaliser_date(
                self.ent_date.get(), "la date d'intervention", obligatoire=True
            )
            montant = self._parse_montant(montant_str)
            if montant <= 0:
                raise ValueError("Le montant de la réparation doit être supérieur à 0.")
            vehicule_id = self.vehicules_map[v_label]
        except KeyError:
            messagebox.showerror(t("Erreur"), t("Véhicule introuvable."))
            return
        except ValueError as exc:
            messagebox.showerror(t("Valeurs invalides"), str(exc))
            return

        try:
            if self.intervention_en_edition:
                db.mettre_a_jour_intervention(
                    self.intervention_en_edition,
                    date_intervention,
                    desc,
                    montant,
                    self._status_db(self.cmb_statut.get()),
                )
                action = "mise à jour"
            else:
                db.ajouter_intervention(
                    vehicule_id, date_intervention, desc, montant, self.cmb_statut.get()
                )
                action = "enregistrée"
        except ValueError as exc:
            messagebox.showerror(t("Enregistrement impossible"), str(exc))
            return
        except Exception as exc:
            messagebox.showerror(t("Erreur"), t("Impossible d'enregistrer l'intervention : {err}", err=exc))
            return

        self.ent_desc.delete(0, "end")
        self.ent_montant.delete(0, "end")
        self.intervention_en_edition = None
        self._verrouiller_vehicule(False)
        self.btn_enregistrer.config(text=t("Enregistrer"))
        self.btn_annuler.pack_forget()
        self.refresh()
        if self.on_data_change:
            self.on_data_change()
        messagebox.showinfo(t("Intervention enregistrée"), t("L'intervention a bien été {action}.", action=action))

    def modifier(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez une intervention à modifier."))
            return
        intervention_id = int(self.tree.item(selection[0], "values")[0])
        data = db.obtenir_intervention_detail(intervention_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Intervention introuvable."))
            return

        self.intervention_en_edition = intervention_id
        self._selectionner_vehicule(data.get("vehicule_id"))
        self.ent_date.delete(0, "end")
        self.ent_date.insert(0, data.get("date_intervention") or date.today().isoformat())
        self.ent_desc.delete(0, "end")
        self.ent_desc.insert(0, data.get("description") or "")
        self.ent_montant.delete(0, "end")
        self.ent_montant.insert(0, f"{float(data.get('montant') or 0.0):.2f}")
        self.cmb_statut.set(data.get("statut") or "En cours")
        self._verrouiller_vehicule(True)
        self.btn_enregistrer.config(text=t("Mettre à jour"))
        self.btn_annuler.pack(side="left")
        self._maj_contexte()

    def annuler_edition(self):
        self.intervention_en_edition = None
        self._verrouiller_vehicule(False)
        self.ent_date.delete(0, "end")
        self.ent_date.insert(0, date.today().isoformat())
        self.ent_desc.delete(0, "end")
        self.ent_montant.delete(0, "end")
        self.cmb_statut.set(t("En cours"))
        self.btn_enregistrer.config(text=t("Enregistrer"))
        self.btn_annuler.pack_forget()
        self._maj_contexte()

    def marquer_facture(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez une intervention à passer en Facturé."))
            return
        inter_id = self.tree.item(selection[0], "values")[0]
        db.mettre_a_jour_statut_intervention(inter_id, "Facturé")
        self.refresh()
        if self.on_data_change:
            self.on_data_change()

    @staticmethod
    def _texte_pdf_compatible(texte):
        remplacements = {
            "€": "EUR",
            "—": "-",
            "–": "-",
            "«": '"',
            "»": '"',
            "’": "'",
            "…": "...",
        }
        for src, dst in remplacements.items():
            texte = texte.replace(src, dst)
        return texte.encode("latin-1", errors="replace").decode("latin-1")

    def _pdf_t(self, fr: str, de: str) -> str:
        return de if get_language() == "de" else fr

    def _ecrire_pdf(self, chemin_pdf, data):
        if not HAS_FPDF:
            raise RuntimeError(
                "Le module fpdf2 n'est pas installé. Exécutez : pip install -r requirements.txt"
            )
        de = get_language() == "de"
        annee_txt = f" ({data['annee']})" if data["annee"] else ""
        plaque_txt = data["immatriculation"] or ("Ohne Kennzeichen" if de else "Sans immatriculation")
        montant_txt = f"{float(data['montant']):.2f} EUR"
        statut_map = {"Devis": "Kostenvoranschlag", "En cours": "In Bearbeitung", "Terminé": "Abgeschlossen", "Facturé": "Abgerechnet"}
        statut_txt = statut_map.get(data.get("statut"), data.get("statut") or "-") if de else (data.get("statut") or "-")

        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(0, 10, self._texte_pdf_compatible(self._pdf_t("FACTURE / RECU D'INTERVENTION", "RECHNUNG / ARBEITSBELEG")), ln=True, align="C")
        pdf.ln(4)

        pdf.set_font("Helvetica", "", 11)
        pdf.cell(0, 7, self._texte_pdf_compatible(f"{self._pdf_t('Reference intervention', 'Auftragsnummer')} : #{data['id']}"), ln=True)
        pdf.cell(0, 7, self._texte_pdf_compatible(f"{self._pdf_t('Date d intervention', 'Auftragsdatum')}    : {data['date_intervention']}"), ln=True)
        pdf.cell(0, 7, self._texte_pdf_compatible(f"{self._pdf_t('Statut', 'Status')}                 : {statut_txt}"), ln=True)
        pdf.ln(4)

        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, self._texte_pdf_compatible(self._pdf_t("CLIENT / REFERENCE", "KUNDE / REFERENZ")), ln=True)
        pdf.set_font("Helvetica", "", 11)
        pdf.cell(0, 6, self._texte_pdf_compatible(f"{self._pdf_t('Nom', 'Name')}       : {data['client_nom']}"), ln=True)
        pdf.cell(0, 6, self._texte_pdf_compatible(f"{self._pdf_t('Telephone', 'Telefon')} : {data['client_telephone'] or '-'}"), ln=True)
        pdf.cell(0, 6, self._texte_pdf_compatible(f"Email     : {data['client_email'] or '-'}"), ln=True)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, 6, self._texte_pdf_compatible(f"{self._pdf_t('Adresse', 'Adresse')}   : {data['client_adresse'] or '-'}"))
        pdf.ln(4)

        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, self._texte_pdf_compatible(self._pdf_t("VEHICULE", "FAHRZEUG")), ln=True)
        pdf.set_font("Helvetica", "", 11)
        pdf.cell(
            0,
            6,
            self._texte_pdf_compatible(
                f"{self._pdf_t('Plaque', 'Kennzeichen')} : {plaque_txt} | VIN : {data['num_chassis']} | {data['marque']} {data['modele']}{annee_txt}"
            ),
            ln=True,
        )
        pdf.cell(0, 6, self._texte_pdf_compatible(f"{self._pdf_t('Kilometrage', 'Kilometerstand')} : {data['kilometrage']} km"), ln=True)
        pdf.ln(4)

        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, self._texte_pdf_compatible(self._pdf_t("DETAIL DE LA PRESTATION", "LEISTUNGSDETAILS")), ln=True)
        pdf.set_font("Helvetica", "", 11)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, 6, self._texte_pdf_compatible(data["description"]))
        pdf.ln(6)

        pdf.set_font("Helvetica", "B", 13)
        pdf.cell(0, 10, self._texte_pdf_compatible(f"{self._pdf_t('TOTAL A PAYER', 'GESAMTBETRAG')} : {montant_txt}"), ln=True, align="R")

        pdf.output(str(chemin_pdf))

    def exporter_facture(self):
        if not HAS_FPDF:
            messagebox.showerror(
                "Module PDF manquant",
                "Le module fpdf2 n'est pas installé.\n\n"
                "Exécutez : pip install -r requirements.txt",
            )
            return
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez une intervention pour exporter sa facture ou son reçu."))
            return

        inter_id = self.tree.item(selection[0], "values")[0]
        data = db.obtenir_intervention_detail(inter_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Intervention introuvable dans la base."))
            return

        identifiant_vehicule = (
            data["immatriculation"] or data["num_chassis"] or f"vehicule_{data['id']}"
        )
        nom_fichier_defaut = f"facture_intervention_{data['id']}_{identifiant_vehicule}.pdf"
        chemin_choisi = filedialog.asksaveasfilename(
            title="Enregistrer la facture / le reçu (PDF)",
            initialfile=nom_fichier_defaut,
            defaultextension=".pdf",
            filetypes=[("Facture PDF", "*.pdf"), ("Tous les fichiers", "*.*")],
        )
        if not chemin_choisi:
            return

        chemin_pdf = Path(chemin_choisi)
        if chemin_pdf.suffix.lower() != ".pdf":
            chemin_pdf = chemin_pdf.with_suffix(".pdf")

        try:
            self._ecrire_pdf(chemin_pdf, data)
        except Exception as e:
            messagebox.showerror(t("Erreur d'export"), t("Impossible d'enregistrer le PDF : {err}", err=e))
            return

        if data["statut"] != "Facturé" and messagebox.askyesno(
            "Statut de l'intervention",
            "La facture PDF a été exportée. Voulez-vous passer le statut de cette intervention à « Facturé » ?",
        ):
            db.mettre_a_jour_statut_intervention(inter_id, "Facturé")
            self.refresh()
            if self.on_data_change:
                self.on_data_change()

        messagebox.showinfo(t("Export réussi"), t("Facture PDF enregistrée :\n{path}", path=chemin_pdf))

    def supprimer(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez une intervention à supprimer."))
            return
        intervention_id = int(self.tree.item(selection[0], "values")[0])
        data = db.obtenir_intervention_detail(intervention_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Intervention introuvable."))
            return
        if messagebox.askyesno(
            "Confirmation",
            (
                f"Supprimer l'intervention #{intervention_id} ?\n\n"
                f"{data.get('date_intervention') or '-'} — {data.get('description') or '-'}\n"
                f"Montant : {self._fmt_montant(data.get('montant'))} €\n\n"
                "Le coût de revient du véhicule sera recalculé automatiquement."
            ),
        ):
            db.supprimer_intervention(intervention_id)
            if self.intervention_en_edition == intervention_id:
                self.annuler_edition()
            self.refresh()
            if self.on_data_change:
                self.on_data_change()

    def refresh(self):
        selection_id = None
        if self.tree.selection():
            selection_id = str(self.tree.item(self.tree.selection()[0], "values")[0])

        self._recharger_vehicules()
        for row in self.tree.get_children():
            self.tree.delete(row)

        total = 0.0
        lignes = db.lister_interventions(self.cmb_filtre.get())
        for intervention in lignes:
            montant = float(intervention["montant"] or 0.0)
            total += montant
            self.tree.insert(
                "",
                "end",
                iid=str(intervention["id"]),
                values=(
                    intervention["id"],
                    intervention["date_intervention"],
                    intervention["immatriculation"] or intervention["num_chassis"] or "-",
                    f"{intervention['marque']} {intervention['modele']}",
                    intervention["client_nom"],
                    intervention["description"],
                    self._fmt_montant(montant),
                    intervention["statut"],
                ),
            )
        if selection_id and self.tree.exists(selection_id):
            self.tree.selection_set(selection_id)
        self.lbl_total.config(
            text=(
                f"{len(lignes)} intervention(s) affichée(s) — "
                f"Total : {self._fmt_montant(total)} €"
            )
        )
        self._maj_contexte()
