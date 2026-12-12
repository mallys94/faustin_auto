from datetime import date, datetime
import json
from pathlib import Path
import shutil
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import uuid

import database as db

from i18n import t, get_language
try:
    from fpdf import FPDF
    HAS_FPDF = True
except ImportError:
    FPDF = None
    HAS_FPDF = False

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


class VehiculesTab(ttk.Frame):
    """Fiche véhicule complète : achat, réparations, coût de revient et vente."""

    FORMATS_DATE = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y")

    def __init__(self, parent, on_data_change=None):
        super().__init__(parent, padding=5)
        self.on_data_change = on_data_change
        self.clients_map = {}
        self.photos_selectionnees = []
        self._photos_initiales = []
        self.vehicule_en_edition = None
        self._reparations_edition = 0.0
        self._prix_vente_edition = 0.0
        self._build_ui()
        self._reinitialiser_formulaire()
        self.refresh()

    def _build_ui(self):
        self.canvas = tk.Canvas(self, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.scroll_content = ttk.Frame(self.canvas)

        self.scroll_content.bind(
            "<Configure>",
            lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self._fenetre_canvas = self.canvas.create_window(
            (0, 0), window=self.scroll_content, anchor="nw"
        )
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfigure(self._fenetre_canvas, width=e.width),
        )
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self._build_resume_parc(self.scroll_content)
        self._build_formulaire(self.scroll_content)
        self._build_liste(self.scroll_content)

    STOCK_STATUS_VALUES = ["En stock", "Vendu"]

    def _status_label(self, value):
        mapping = {"En stock": t("En stock"), "Vendu": t("Vendu")}
        return mapping.get(value, t(value) if value else value)

    def _status_db(self, label):
        for v in self.STOCK_STATUS_VALUES:
            if t(v) == label or v == label:
                return v
        # also accept raw
        if label in ("En stock", "Vendu"):
            return label
        return label

    def _build_resume_parc(self, parent):
        box = ttk.LabelFrame(
            parent,
            text=t("Synthèse du parc — prix d'achat + réparations = coût de revient"),
            padding=8,
        )
        box.pack(fill="x", pady=(0, 10))

        grille = ttk.Frame(box)
        grille.pack(fill="x")
        self.lbl_stat_stock = self._creer_carte_stat(grille, t("Véhicules en stock"), "#1d4ed8", 0)
        self.lbl_stat_achat = self._creer_carte_stat(grille, t("Valeur d'achat du stock"), "#0f172a", 1)
        self.lbl_stat_rep = self._creer_carte_stat(grille, t("Réparations sur le stock"), "#b45309", 2)
        self.lbl_stat_cout = self._creer_carte_stat(grille, t("Coût de revient du stock"), "#7c3aed", 3)
        self.lbl_stat_marge = self._creer_carte_stat(grille, t("Marge sur véhicules vendus"), "#047857", 4)

    @staticmethod
    def _creer_carte_stat(parent, titre, couleur, col_index):
        box = tk.Frame(
            parent,
            bg="#ffffff",
            highlightbackground="#d1d5db",
            highlightthickness=1,
            padx=10,
            pady=6,
        )
        box.grid(row=0, column=col_index, sticky="nsew", padx=(0 if col_index == 0 else 6, 0))
        parent.columnconfigure(col_index, weight=1)
        tk.Label(box, text=titre, bg="#ffffff", fg="#4b5563", font=("Segoe UI", 8)).pack(anchor="w")
        lbl_val = tk.Label(box, text=t("0,00 €"), bg="#ffffff", fg=couleur, font=("Segoe UI", 12, "bold"))
        lbl_val.pack(anchor="w", pady=(1, 0))
        return lbl_val

    def _build_formulaire(self, parent):
        form = ttk.LabelFrame(parent, text=t("Fiche véhicule — Achat, réparations & stock"), padding=10)
        form.pack(fill="x", pady=(0, 10))
        form.columnconfigure(0, weight=1)
        form.columnconfigure(1, weight=1)

        self.lbl_mode = tk.Label(
            form,
            text=t("Nouveau véhicule — saisie d'une fiche d'achat"),
            bg="#0f172a",
            fg="#ffffff",
            anchor="w",
            padx=12,
            pady=6,
            font=("Segoe UI", 10, "bold"),
        )
        self.lbl_mode.grid(row=0, column=0, columnspan=2, sticky="we", pady=(0, 8))

        gauche = ttk.Frame(form)
        gauche.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        gauche.columnconfigure(0, weight=1)
        droite = ttk.Frame(form)
        droite.grid(row=1, column=1, sticky="nsew", padx=(8, 0))
        droite.columnconfigure(0, weight=1)

        self._build_bloc_identification(gauche)
        self._build_bloc_caracteristiques(gauche)
        self._build_bloc_achat(droite)
        self._build_bloc_photos_actions(droite)

        self._champs_simples = (
            self.ent_date_achat,
            self.ent_date_acq,
            self.ent_immat,
            self.ent_chassis,
            self.ent_marque,
            self.ent_modele,
            self.ent_annee,
            self.ent_origine,
            self.ent_vendeur,
            self.ent_achete_par,
            self.ent_lieu,
            self.ent_somme,
            self.ent_km,
            self.ent_coul_ext,
            self.ent_coul_int,
            self.ent_nb_proprio,
            self.ent_puissance,
            self.ent_nb_places,
            self.ent_equip,
            self.ent_desc,
        )

    def _ajouter_champ(self, parent, ligne, paire, libelle, widget):
        ttk.Label(parent, text=libelle).grid(
            row=ligne, column=paire * 2, sticky="w", padx=(0, 4), pady=3
        )
        widget.grid(
            row=ligne,
            column=paire * 2 + 1,
            sticky="we",
            padx=(0, 10 if paire == 0 else 0),
            pady=3,
        )
        parent.columnconfigure(paire * 2 + 1, weight=1)

    def _build_bloc_identification(self, parent):
        bloc = ttk.LabelFrame(parent, text=t("1 · Identification du véhicule"), padding=8)
        bloc.pack(fill="x", pady=(0, 8))

        self.ent_date_achat = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 0, 0, t("Date d'achat *"), self.ent_date_achat)

        self.ent_date_acq = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 0, 1, t("Date d'acquisition"), self.ent_date_acq)

        self.ent_immat = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 1, 0, t("Immatriculation"), self.ent_immat)

        self.ent_chassis = ttk.Entry(bloc, width=22)
        self._ajouter_champ(bloc, 1, 1, t("N° de chassis / VIN"), self.ent_chassis)

        self.ent_marque = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 2, 0, t("Marque *"), self.ent_marque)

        self.ent_modele = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 2, 1, t("Modèle *"), self.ent_modele)

        self.ent_annee = ttk.Entry(bloc, width=10)
        self._ajouter_champ(bloc, 3, 0, t("Année"), self.ent_annee)

        self._type_values = ["Citadine", "Berline", "SUV / 4x4", "Break", "Utilitaire", "Coupé", "Cabriolet", "Moto", "Autre"]
        self.cmb_type = ttk.Combobox(
            bloc,
            values=[t(v) for v in self._type_values],
            width=18,
        )
        self._ajouter_champ(bloc, 3, 1, t("Type de véhicule"), self.cmb_type)

        self.ent_origine = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 4, 0, t("Origine"), self.ent_origine)

        self.cmb_client = ttk.Combobox(bloc, state="readonly", width=24)
        self._ajouter_champ(bloc, 4, 1, t("Client (opt.)"), self.cmb_client)

    def _build_bloc_caracteristiques(self, parent):
        bloc = ttk.LabelFrame(parent, text=t("2 · Caractéristiques & équipements"), padding=8)
        bloc.pack(fill="x")

        self._carburant_values = ["Essence", "Diesel", "Hybride", "Électrique", "GPL / GNV"]
        self.cmb_carburant = ttk.Combobox(
            bloc, values=[t(v) for v in self._carburant_values], width=18
        )
        self._ajouter_champ(bloc, 0, 0, t("Carburant"), self.cmb_carburant)

        self._boite_values = ["Manuelle", "Automatique", "Semi-automatique"]
        self.cmb_boite = ttk.Combobox(
            bloc, values=[t(v) for v in self._boite_values], state="readonly", width=18
        )
        self._ajouter_champ(bloc, 0, 1, t("Transmission / boîte"), self.cmb_boite)

        self.ent_coul_ext = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 1, 0, t("Couleur extérieure"), self.ent_coul_ext)

        self.ent_coul_int = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 1, 1, t("Couleur intérieure"), self.ent_coul_int)

        self._mat_values = ["Tissu", "Cuir", "Semi-cuir", "Alcantara", "Vinyle", "Autre"]
        self.cmb_mat_int = ttk.Combobox(
            bloc, values=[t(v) for v in self._mat_values], width=18
        )
        self._ajouter_champ(bloc, 2, 0, t("Matériel intérieur"), self.cmb_mat_int)

        self._etat_values = ["Neuf", "Très bon", "Bon", "À réparer", "Accidenté"]
        self.cmb_etat = ttk.Combobox(
            bloc, values=[t(v) for v in self._etat_values], width=18
        )
        self._ajouter_champ(bloc, 2, 1, t("État"), self.cmb_etat)

        self.ent_nb_proprio = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 3, 0, t("Nombre de propriétaires précédents"), self.ent_nb_proprio)

        self.ent_puissance = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 3, 1, t("Puissance (ch)"), self.ent_puissance)

        self.ent_nb_places = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 4, 0, t("Nombre de places assises"), self.ent_nb_places)

        ttk.Label(bloc, text=t("Équipements")).grid(row=5, column=0, sticky="w", padx=(0, 4), pady=3)
        self.ent_equip = ttk.Entry(bloc, width=46)
        self.ent_equip.grid(row=5, column=1, columnspan=3, sticky="we", pady=3)

        ttk.Label(bloc, text=t("Description")).grid(row=6, column=0, sticky="nw", padx=(0, 4), pady=3)
        self.ent_desc = ttk.Entry(bloc, width=46)
        self.ent_desc.grid(row=6, column=1, columnspan=3, sticky="we", pady=3)

    def _build_bloc_achat(self, parent):
        bloc = ttk.LabelFrame(parent, text=t("3 · Achat, coût de revient & stock"), padding=8)
        bloc.pack(fill="x", pady=(0, 8))

        self.ent_vendeur = ttk.Entry(bloc, width=22)
        self._ajouter_champ(bloc, 0, 0, t("Coordonnées du vendeur"), self.ent_vendeur)

        self.ent_achete_par = ttk.Entry(bloc, width=16)
        self._ajouter_champ(bloc, 0, 1, t("Acheté par"), self.ent_achete_par)

        self.ent_lieu = ttk.Entry(bloc, width=22)
        self._ajouter_champ(bloc, 1, 0, t("Lieu d'achat"), self.ent_lieu)

        self._paiement_values = ["Virement", "Espèces", "Chèque", "Carte bancaire", "Financement", "Autre"]
        self.cmb_paiement = ttk.Combobox(
            bloc,
            values=[t(v) for v in self._paiement_values],
            width=18,
        )
        self._ajouter_champ(bloc, 1, 1, t("Mode de paiement achat"), self.cmb_paiement)

        self.ent_somme = ttk.Entry(bloc, width=14)
        self.ent_somme.bind("<KeyRelease>", lambda _e: self._maj_resume_cout())
        self._ajouter_champ(bloc, 2, 0, t("Somme brute d'achat (€)"), self.ent_somme)

        self.ent_km = ttk.Entry(bloc, width=14)
        self._ajouter_champ(bloc, 2, 1, t("Kilométrage"), self.ent_km)

        self.cmb_statut_stock = ttk.Combobox(
            bloc, values=[t("En stock"), t("Vendu")], state="readonly", width=18
        )
        self.cmb_statut_stock.bind("<<ComboboxSelected>>", lambda _e: self._maj_resume_cout())
        self._ajouter_champ(bloc, 3, 0, t("Statut stock"), self.cmb_statut_stock)

        ttk.Label(bloc, text=t("Calcul automatique")).grid(
            row=4, column=0, columnspan=4, sticky="w", pady=(4, 2)
        )
        self.lbl_cout = tk.Label(
            bloc,
            text=t(""),
            bg="#f1f5f9",
            fg="#0f172a",
            anchor="w",
            justify="left",
            padx=8,
            pady=6,
            font=("Segoe UI", 9, "bold"),
            wraplength=500,
        )
        self.lbl_cout.grid(row=5, column=0, columnspan=4, sticky="we")

    def _build_bloc_photos_actions(self, parent):
        bloc = ttk.LabelFrame(parent, text=t("4 · Photos & enregistrement"), padding=8)
        bloc.pack(fill="x")

        barre_photos = ttk.Frame(bloc)
        barre_photos.pack(fill="x", pady=(0, 8))
        ttk.Button(barre_photos, text=t("Ajouter des photos..."), command=self.choisir_photos).pack(
            side="left"
        )
        self.lbl_photos = ttk.Label(barre_photos, text=t("0 photo(s)"))
        self.lbl_photos.pack(side="left", padx=8)
        ttk.Button(
            barre_photos,
            text=t("Retirer les nouvelles"),
            command=self.retirer_nouvelles_photos,
        ).pack(side="left")

        actions = ttk.Frame(bloc)
        actions.pack(fill="x", pady=(2, 6))
        self.btn_enregistrer = ttk.Button(
            actions, text=t("Enregistrer le véhicule"), command=self.enregistrer
        )
        self.btn_enregistrer.grid(row=0, column=0, padx=(0, 6))
        self.btn_annuler = ttk.Button(
            actions, text=t("Annuler la modification"), command=self.annuler_modification
        )
        self.btn_annuler.grid(row=0, column=1, padx=(0, 6))
        self.btn_annuler.grid_remove()
        ttk.Button(actions, text=t("Vider le formulaire"), command=self.annuler_modification).grid(
            row=0, column=2
        )

        ttk.Label(
            bloc,
            text=(
                "Le coût de revient est calculé automatiquement : prix d'achat + toutes les "
                "réparations du véhicule. En cas de VIN déjà enregistré, la fiche existante "
                "peut être mise à jour."
            ),
            wraplength=520,
            justify="left",
            foreground="#475569",
        ).pack(anchor="w")

    def _build_liste(self, parent):
        barre = ttk.Frame(parent)
        barre.pack(fill="x", pady=(4, 4))

        ttk.Label(barre, text=t("Recherche :")).pack(side="left", padx=(0, 4))
        self.ent_search = ttk.Entry(barre, width=24)
        self.ent_search.pack(side="left", padx=(0, 10))
        self.ent_search.bind("<KeyRelease>", lambda _e: self.refresh())

        ttk.Label(barre, text=t("Statut :")).pack(side="left", padx=(0, 4))
        self._filtre_values = [t("Tous"), t("En stock"), t("Vendu")]
        self.cmb_filtre_stock = ttk.Combobox(
            barre, values=self._filtre_values, state="readonly", width=11
        )
        self.cmb_filtre_stock.set(t("Tous"))
        self.cmb_filtre_stock.pack(side="left")
        self.cmb_filtre_stock.bind("<<ComboboxSelected>>", lambda _e: self.refresh())

        ttk.Button(barre, text=t("Nouveau / Vider"), command=self.annuler_modification).pack(
            side="right", padx=(4, 0)
        )
        ttk.Button(barre, text=t("Modifier la fiche"), command=self.modifier_vehicule).pack(
            side="right", padx=(4, 0)
        )

        actions = ttk.Frame(parent)
        actions.pack(fill="x", pady=(0, 6))

        ttk.Button(actions, text=t("Détails / Photos"), command=self.ouvrir_details_vehicule).pack(
            side="left", padx=(0, 4)
        )
        ttk.Button(actions, text=t("Enregistrer / modifier la vente..."), command=self.ouvrir_fenetre_vente).pack(
            side="left", padx=(0, 4)
        )
        ttk.Button(actions, text=t("Remettre en stock"), command=lambda: self.changer_statut("En stock")).pack(
            side="left", padx=(0, 4)
        )
        ttk.Button(actions, text=t("Supprimer"), command=self.supprimer).pack(side="left", padx=(0, 4))

        ttk.Button(actions, text=t("Reçu client PDF"), command=self.exporter_recu_client_pdf).pack(
            side="right", padx=(4, 0)
        )
        ttk.Button(actions, text=t("PDF Vente"), command=lambda: self.exporter_pdf_vehicule("vente")).pack(
            side="right", padx=(4, 0)
        )
        ttk.Button(actions, text=t("PDF Achat / Revient"), command=lambda: self.exporter_pdf_vehicule("achat")).pack(
            side="right", padx=(4, 0)
        )
        ttk.Button(actions, text=t("PDF Véhicule (complet)"), command=self.exporter_pdf_vehicule_complet).pack(
            side="right", padx=(4, 0)
        )

        self.lbl_selection = ttk.Label(
            parent,
            text=t("Sélectionnez un véhicule pour afficher le détail achat + réparations."),
            foreground="#334155",
        )
        self.lbl_selection.pack(fill="x", pady=(0, 4))

        tree_box = ttk.Frame(parent)
        tree_box.pack(fill="both", expand=True)

        colonnes = (
            "id",
            "statut_stock",
            "immatriculation",
            "num_chassis",
            "marque",
            "modele",
            "achete_par",
            "somme_brute",
            "total_reparations",
            "cout_revient",
            "prix_vente",
            "marge",
            "acheteur",
            "date_achat",
        )
        self.tree = ttk.Treeview(tree_box, columns=colonnes, show="headings", height=13)
        entetes = [
            ("id", "ID", 42),
            ("statut_stock", "Statut", 76),
            ("immatriculation", "Plaque", 92),
            ("num_chassis", "N° châssis (VIN)", 140),
            ("marque", "Marque", 88),
            ("modele", "Modèle", 100),
            ("achete_par", "Acheté par", 92),
            ("somme_brute", "Achat (€)", 88),
            ("total_reparations", "Réparations (€)", 98),
            ("cout_revient", "Coût revient (€)", 108),
            ("prix_vente", "Vente (€)", 88),
            ("marge", "Marge (€)", 88),
            ("acheteur", "Acheteur", 135),
            ("date_achat", "Date achat", 86),
        ]
        for col, titre, largeur in entetes:
            self.tree.heading(col, text=titre)
            self.tree.column(col, width=largeur, anchor="e" if "(€)" in titre else "w")

        y_scroll = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        x_scroll = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="we")
        tree_box.rowconfigure(0, weight=1)
        tree_box.columnconfigure(0, weight=1)

        self.tree.tag_configure("stock", background="#ffffff", foreground="#111827")
        self.tree.tag_configure("vendu_ok", background="#ecfdf5", foreground="#065f46")
        self.tree.tag_configure("vendu_acompte", background="#fffbeb", foreground="#92400e")
        self.tree.tag_configure("vendu_incomplet", background="#fef2f2", foreground="#991b1b")
        self.tree.tag_configure("vendu_perte", background="#fef2f2", foreground="#991b1b")

        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._sur_selection())
        self.tree.bind("<Double-1>", lambda _e: self.modifier_vehicule())

    # ------------------------------------------------------------------
    # Formatage, saisie et calcul du coût de revient
    # ------------------------------------------------------------------
    @staticmethod
    def _fmt_montant(valeur, signe=False):
        try:
            nombre = float(valeur or 0.0)
        except (TypeError, ValueError):
            nombre = 0.0
        texte = f"{nombre:+,.2f}" if signe else f"{nombre:,.2f}"
        return texte.replace(",", " ").replace(".", ",")

    @staticmethod
    def _lire_photos(valeur):
        if isinstance(valeur, list):
            return [str(v) for v in valeur if v]
        try:
            data = json.loads(valeur or "[]")
        except (TypeError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [str(v) for v in data if v]

    @classmethod
    def _normaliser_date(cls, valeur, libelle="date", obligatoire=False):
        texte = (valeur or "").strip()
        if not texte:
            if obligatoire:
                raise ValueError(f"Le champ {libelle} est obligatoire.")
            return ""
        for format_date in cls.FORMATS_DATE:
            try:
                return datetime.strptime(texte, format_date).date().isoformat()
            except ValueError:
                continue
        raise ValueError(f"{libelle.capitalize()} invalide. Utilisez AAAA-MM-JJ ou JJ/MM/AAAA.")

    @staticmethod
    def _parse_numero(valeur, libelle="montant", silencieux=False):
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
            nombre = float(texte)
        except ValueError:
            if silencieux:
                return 0.0
            raise ValueError(f"Le montant {libelle} doit être un nombre valide.") from None
        if nombre < 0:
            if silencieux:
                return 0.0
            raise ValueError(f"Le montant {libelle} ne peut pas être négatif.")
        return round(nombre, 2)

    @staticmethod
    def _parse_entier(valeur, libelle="valeur", silencieux=False):
        texte = (
            str(valeur or "")
            .replace(" ", "")
            .replace("\u00a0", "")
            .replace("\u202f", "")
            .strip()
        )
        if not texte:
            return 0
        try:
            nombre = int(float(texte.replace(",", ".")))
        except ValueError:
            if silencieux:
                return 0
            raise ValueError(f"Le champ {libelle} doit être un nombre entier valide.") from None
        if nombre < 0:
            if silencieux:
                return 0
            raise ValueError(f"Le champ {libelle} ne peut pas être négatif.")
        return nombre

    @staticmethod
    def _set_entry(entry, valeur):
        entry.delete(0, "end")
        if valeur not in (None, ""):
            entry.insert(0, str(valeur))

    @staticmethod
    def _set_combo(combo, valeur):
        combo.set("" if valeur is None else str(valeur))

    def _maj_photos_label(self):
        nb_initiales = len(self._photos_initiales)
        nb_nouvelles = len(self.photos_selectionnees)
        if nb_initiales and nb_nouvelles:
            texte = f"{nb_initiales} existante(s) + {nb_nouvelles} nouvelle(s)"
        elif nb_initiales:
            texte = f"{nb_initiales} photo(s) existante(s)"
        elif nb_nouvelles:
            texte = f"{nb_nouvelles} nouvelle(s) photo(s)"
        else:
            texte = "0 photo"
        self.lbl_photos.config(text=texte)

    def _supprimer_photos_non_enregistrees(self):
        for nom in self.photos_selectionnees:
            if nom in self._photos_initiales:
                continue
            chemin = db.PHOTOS_DIR / Path(nom).name
            try:
                if chemin.is_file():
                    chemin.unlink()
            except OSError:
                pass
        self.photos_selectionnees.clear()

    def retirer_nouvelles_photos(self):
        if not self.photos_selectionnees:
            messagebox.showinfo(t("Photos"), t("Aucune nouvelle photo à retirer."))
            return
        self._supprimer_photos_non_enregistrees()
        self._maj_photos_label()

    def _maj_resume_cout(self):
        try:
            achat = self._parse_numero(self.ent_somme.get(), "d'achat", silencieux=True)
        except ValueError:
            achat = 0.0
        reparations = float(self._reparations_edition or 0.0)
        cout = achat + reparations
        texte = (
            f"Prix d'achat : {self._fmt_montant(achat)} €"
            f"   +   Réparations : {self._fmt_montant(reparations)} €"
            f"   =   Coût de revient : {self._fmt_montant(cout)} €"
        )
        couleur = "#0f172a"
        if self.vehicule_en_edition and self._status_db(self.cmb_statut_stock.get()) == "Vendu":
            if self._prix_vente_edition > 0:
                marge = self._prix_vente_edition - cout
                texte += (
                    f"\nPrix de vente : {self._fmt_montant(self._prix_vente_edition)} €"
                    f"   |   Marge : {self._fmt_montant(marge, signe=True)} €"
                )
                couleur = "#991b1b" if marge < -0.009 else "#047857"
        self.lbl_cout.config(text=texte, fg=couleur)

    def _sur_selection(self):
        selection = self.tree.selection()
        if not selection:
            self.lbl_selection.config(
                text=t("Sélectionnez un véhicule pour afficher le détail achat + réparations.")
            )
            return
        valeurs = self.tree.item(selection[0], "values")
        if len(valeurs) < 12:
            return
        statut = self._status_db(valeurs[1])
        try:
            achat = float(str(valeurs[7]).replace(" ", "").replace(",", "."))
            reparations = float(str(valeurs[8]).replace(" ", "").replace(",", "."))
            cout = float(str(valeurs[9]).replace(" ", "").replace(",", "."))
        except ValueError:
            achat = reparations = cout = 0.0
        texte = t(
            "Véhicule #{id} — Achat {achat} € + Réparations {rep} € = Coût de revient {cout} €",
            id=valeurs[0], achat=self._fmt_montant(achat), rep=self._fmt_montant(reparations), cout=self._fmt_montant(cout),
        )
        if statut == "Vendu" and valeurs[10] != "-":
            texte += t("   |   Vente {vente} €   |   Marge {marge} €", vente=valeurs[10], marge=valeurs[11])
        elif statut == "Vendu":
            texte += t("   |   Vente non renseignée")
        else:
            texte += t("   |   Véhicule en stock")
        self.lbl_selection.config(text=texte)

    # ------------------------------------------------------------------
    # Modification d'une fiche existante
    # ------------------------------------------------------------------
    def modifier_vehicule(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(
                t("Sélection"),
                t("Sélectionnez un véhicule dans la liste, puis cliquez sur « Modifier la fiche »."),
            )
            return
        vehicule_id = int(self.tree.item(selection[0], "values")[0])
        data = db.obtenir_vehicule_detail(vehicule_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Véhicule introuvable."))
            return
        self._supprimer_photos_non_enregistrees()
        self._charger_vehicule_dans_formulaire(data)
        self.canvas.yview_moveto(0.0)

    def _charger_vehicule_dans_formulaire(self, data):
        self._supprimer_photos_non_enregistrees()
        self._recharger_clients()
        self.vehicule_en_edition = int(data["id"])
        self._reparations_edition = float(data.get("total_reparations") or 0.0)
        self._prix_vente_edition = float(data.get("prix_vente_effectif") or 0.0)
        self._photos_initiales = self._lire_photos(data.get("photos_json"))
        self.photos_selectionnees = []

        self._set_entry(self.ent_date_achat, data.get("date_achat"))
        self._set_entry(self.ent_date_acq, data.get("date_acquisition"))
        self._set_entry(self.ent_immat, data.get("immatriculation"))
        self._set_entry(self.ent_chassis, data.get("num_chassis"))
        self._set_entry(self.ent_marque, data.get("marque"))
        self._set_entry(self.ent_modele, data.get("modele"))
        self._set_entry(self.ent_annee, data.get("annee"))
        self._set_entry(self.ent_origine, data.get("origine"))
        self._set_entry(self.ent_vendeur, data.get("vendeur_coords"))
        self._set_entry(self.ent_achete_par, data.get("achete_par"))
        self._set_entry(self.ent_lieu, data.get("lieu_achat"))
        self._set_entry(self.ent_somme, f"{float(data.get('somme_brute') or 0.0):.2f}")
        self._set_entry(self.ent_km, data.get("kilometrage"))
        self._set_entry(self.ent_coul_ext, data.get("couleur_ext"))
        self._set_entry(self.ent_coul_int, data.get("couleur_int"))
        self._set_entry(self.ent_nb_proprio, data.get("nb_proprietaires_precedents"))
        self._set_entry(self.ent_puissance, data.get("puissance_cv"))
        self._set_entry(self.ent_nb_places, data.get("nb_places"))
        self._set_entry(self.ent_equip, data.get("equipements"))
        self._set_entry(self.ent_desc, data.get("description"))

        self._set_combo(self.cmb_type, data.get("type_vehicule") or "Berline")
        self._set_combo(self.cmb_paiement, data.get("mode_paiement") or "Virement")
        self._set_combo(self.cmb_carburant, data.get("carburant") or "Diesel")
        self._set_combo(self.cmb_boite, data.get("boite") or "Manuelle")
        self._set_combo(self.cmb_mat_int, data.get("materiel_int") or "Tissu")
        self._set_combo(self.cmb_etat, data.get("etat") or "Bon")
        statut_actuel = data.get("statut_stock") or "En stock"
        self.cmb_statut_stock["values"] = (
            ["En stock", "Vendu"] if statut_actuel == "Vendu" else ["En stock"]
        )
        self._set_combo(self.cmb_statut_stock, statut_actuel)
        self.cmb_client.config(state="disabled" if statut_actuel == "Vendu" else "readonly")

        client_id = data.get("client_id")
        libelle_client = next(
            (nom for nom, ident in self.clients_map.items() if ident == client_id),
            "(Aucun client)",
        )
        self._set_combo(self.cmb_client, libelle_client)

        self.lbl_mode.config(
            text=(
                f"Modification de la fiche #{self.vehicule_en_edition} — "
                f"{data.get('marque') or ''} {data.get('modele') or ''}"
            ),
            bg="#1d4ed8",
        )
        self.btn_enregistrer.config(text=t("Mettre à jour le véhicule"))
        self.btn_annuler.grid()
        self._maj_photos_label()
        self._maj_resume_cout()

    def _reinitialiser_formulaire(self, supprimer_photos=True):
        if supprimer_photos:
            self._supprimer_photos_non_enregistrees()
        else:
            self.photos_selectionnees.clear()

        self.vehicule_en_edition = None
        self._reparations_edition = 0.0
        self._prix_vente_edition = 0.0
        self._photos_initiales = []

        for champ in getattr(self, "_champs_simples", ()):
            champ.delete(0, "end")

        today = date.today().isoformat()
        self.ent_date_achat.insert(0, today)
        self.ent_date_acq.insert(0, today)
        self._set_combo(self.cmb_type, "Berline")
        self._set_combo(self.cmb_paiement, t("Virement"))
        self._set_combo(self.cmb_carburant, "Diesel")
        self._set_combo(self.cmb_boite, t("Manuelle"))
        self._set_combo(self.cmb_mat_int, t("Tissu"))
        self._set_combo(self.cmb_etat, t("Bon"))
        self.cmb_statut_stock["values"] = [t("En stock")]
        self._set_combo(self.cmb_statut_stock, t("En stock"))
        self.cmb_client.config(state="readonly")
        if self.cmb_client["values"]:
            self.cmb_client.current(0)
        else:
            self.cmb_client.set("")

        self.lbl_mode.config(text=t("Nouveau véhicule — saisie d'une fiche d'achat"), bg="#0f172a")
        self.btn_enregistrer.config(text=t("Enregistrer le véhicule"))
        self.btn_annuler.grid_remove()
        self._maj_photos_label()
        self._maj_resume_cout()

    def annuler_modification(self):
        if self.vehicule_en_edition or any(
            champ.get().strip() for champ in getattr(self, "_champs_simples", ())
            if champ is not self.ent_date_achat and champ is not self.ent_date_acq
        ):
            if not messagebox.askyesno(
                t("Confirmation"),
t("Abandonner la saisie en cours et vider le formulaire ?"),
            ):
                return
        self._reinitialiser_formulaire()

    # ------------------------------------------------------------------
    # Enregistrement / mise à jour
    # ------------------------------------------------------------------
    def enregistrer(self):
        chassis = self.ent_chassis.get().strip().upper()
        marque = self.ent_marque.get().strip()
        modele = self.ent_modele.get().strip()

        if not chassis or not marque or not modele:
            messagebox.showwarning(
                t("Champs requis"),t("Renseignez au minimum le N° de châssis (VIN), la marque et le modèle."),
            )
            return

        try:
            date_achat = self._normaliser_date(self.ent_date_achat.get(), "la date d'achat")
            date_acquisition = self._normaliser_date(
                self.ent_date_acq.get(), "la date d'acquisition"
            )
            somme_brute = self._parse_numero(self.ent_somme.get(), "d'achat")
            kilometrage = self._parse_entier(self.ent_km.get(), "kilométrage")
            nb_proprio = self._parse_entier(self.ent_nb_proprio.get().strip() or "0", "nombre de propriétaires")
            puissance_cv = self._parse_entier(self.ent_puissance.get().strip() or "0", "puissance (ch)")
            nb_places = self._parse_entier(self.ent_nb_places.get().strip() or "0", "nombre de places")
            annee_txt = self.ent_annee.get().strip()
            annee = self._parse_entier(annee_txt, "année") if annee_txt else None
            if annee is not None and not (1900 <= annee <= date.today().year + 1):
                raise ValueError(
                    f"L'année doit être comprise entre 1900 et {date.today().year + 1}."
                )
        except ValueError as exc:
            messagebox.showerror(t("Valeurs invalides"), str(exc))
            return

        photos_finales = list(dict.fromkeys(self._photos_initiales + self.photos_selectionnees))
        donnees = {
            "client_id": self.clients_map.get(self.cmb_client.get()),
            "date_achat": date_achat,
            "date_acquisition": date_acquisition,
            "immatriculation": self.ent_immat.get(),
            "num_chassis": chassis,
            "marque": marque,
            "modele": modele,
            "annee": annee,
            "type_vehicule": self.cmb_type.get(),
            "origine": self.ent_origine.get(),
            "vendeur_coords": self.ent_vendeur.get(),
            "achete_par": self.ent_achete_par.get(),
            "lieu_achat": self.ent_lieu.get(),
            "somme_brute": somme_brute,
            "kilometrage": kilometrage,
            "mode_paiement": self.cmb_paiement.get(),
            "carburant": self.cmb_carburant.get(),
            "boite": self.cmb_boite.get(),
            "couleur_ext": self.ent_coul_ext.get(),
            "couleur_int": self.ent_coul_int.get(),
            "etat": self.cmb_etat.get(),
            "materiel_int": self.cmb_mat_int.get(),
            "equipements": self.ent_equip.get(),
            "description": self.ent_desc.get(),
            "nb_proprietaires_precedents": max(nb_proprio, 0),
            "puissance_cv": max(puissance_cv, 0),
            "nb_places": max(nb_places, 0),
            "statut_stock": self._status_db(self.cmb_statut_stock.get()) or "En stock",
            "photos": photos_finales,
        }

        action = "enregistré"
        identifiant = self.vehicule_en_edition
        annuler_vente = False

        try:
            if self.vehicule_en_edition:
                conflit = db.obtenir_vehicule_par_chassis(
                    chassis, exclure_id=self.vehicule_en_edition
                )
                if conflit:
                    messagebox.showerror(
                        "VIN déjà utilisé",
                        f"Le VIN « {chassis} » appartient déjà au véhicule #{conflit['id']}.",
                    )
                    return

                actuel = db.obtenir_vehicule_detail(self.vehicule_en_edition)
                if actuel and actuel.get("statut_stock") == "Vendu":
                    donnees["client_id"] = actuel.get("client_id")
                if (
                    actuel
                    and actuel.get("statut_stock") == "Vendu"
                    and donnees["statut_stock"] == "En stock"
                ):
                    if messagebox.askyesno(
                        t("Annuler la vente ?"),
                        t("Ce véhicule est vendu. Le remettre en stock effacera les informations d'acheteur et de règlement. Continuer ?"),
                    ):
                        annuler_vente = True
                    else:
                        donnees["statut_stock"] = "Vendu"

                db.mettre_a_jour_vehicule_complet(self.vehicule_en_edition, donnees)
                if annuler_vente:
                    db.annuler_vente_vehicule(self.vehicule_en_edition)
                identifiant = self.vehicule_en_edition
                action = "mis à jour"
            else:
                existant = db.obtenir_vehicule_par_chassis(chassis)
                if existant:
                    detail_existant = db.obtenir_vehicule_detail(existant["id"])
                    if not messagebox.askyesno(
                        "Véhicule déjà enregistré",
                        (
                            f"Un véhicule avec le VIN « {chassis} » existe déjà "
                            f"(#{existant['id']} — {existant['marque']} {existant['modele']}).\n\n"
                            "Voulez-vous mettre à jour cette fiche avec les informations saisies ?"
                        ),
                    ):
                        return
                    photos_existantes = self._lire_photos(
                        detail_existant.get("photos_json") if detail_existant else "[]"
                    )
                    donnees["photos"] = list(
                        dict.fromkeys(photos_existantes + self.photos_selectionnees)
                    )
                    if detail_existant and detail_existant.get("statut_stock") == "Vendu":
                        donnees["statut_stock"] = "Vendu"
                        donnees["client_id"] = detail_existant.get("client_id")
                    db.mettre_a_jour_vehicule_complet(existant["id"], donnees)
                    identifiant = existant["id"]
                    action = "mis à jour"
                else:
                    identifiant = db.ajouter_vehicule_complet(donnees)
                    action = "enregistré"
        except sqlite3.IntegrityError as exc:
            if "num_chassis" in str(exc).lower() or "unique" in str(exc).lower():
                messagebox.showerror(
                    t("VIN déjà utilisé"),
t("Ce numéro de châssis (VIN) est déjà présent dans la base."),
                )
            else:
                messagebox.showerror(
                    "Erreur d'intégrité",
                    f"Impossible d'enregistrer le véhicule : {exc}",
                )
            return
        except ValueError as exc:
            messagebox.showerror(t("Enregistrement impossible"), str(exc))
            return
        except Exception as exc:
            messagebox.showerror(t("Erreur"), t("Impossible d'enregistrer le véhicule : {err}", err=exc))
            return

        detail = db.obtenir_vehicule_detail(identifiant)
        resume = ""
        if detail:
            resume = (
                f"\n\nAchat : {self._fmt_montant(detail.get('somme_brute'))} €"
                f"\nRéparations : {self._fmt_montant(detail.get('total_reparations'))} €"
                f"\nCoût de revient : {self._fmt_montant(detail.get('cout_revient'))} €"
            )

        self._photos_initiales = []
        self._reinitialiser_formulaire(supprimer_photos=False)
        self.refresh()
        if self.tree.exists(str(identifiant)):
            self.tree.selection_set(str(identifiant))
            self.tree.see(str(identifiant))
        if self.on_data_change:
            self.on_data_change()

        messagebox.showinfo(
            t("Véhicule enregistré"),
            t("Véhicule #{id} ({marque} {modele}) {action}.", id=identifiant, marque=donnees.get('marque',''), modele=donnees.get('modele',''), action=action) + (f"\n{resume}" if resume else ""),
        )

    def ouvrir_details_vehicule(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez un véhicule pour voir sa fiche détaillée."))
            return

        vehicule_id = int(self.tree.item(sel[0], "values")[0])
        data = db.obtenir_vehicule_detail(vehicule_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Véhicule introuvable."))
            return

        interventions = self._recuperer_interventions_vehicule(vehicule_id)
        photos = self._lire_photos(data.get("photos_json"))
        chemins = [db.PHOTOS_DIR / Path(nom).name for nom in photos if (db.PHOTOS_DIR / Path(nom).name).exists()]

        win = tk.Toplevel(self)
        win.title(t("Fiche complète véhicule — {marque} {modele} (#{id})", marque=data.get('marque') or '', modele=data.get('modele') or '', id=vehicule_id))
        win.geometry("920x680")
        win.transient(self)

        outer_canvas = tk.Canvas(win, highlightthickness=0)
        v_scroll = ttk.Scrollbar(win, orient="vertical", command=outer_canvas.yview)
        body = ttk.Frame(outer_canvas, padding=14)

        body.bind("<Configure>", lambda _e: outer_canvas.configure(scrollregion=outer_canvas.bbox("all")))
        fenetre_body = outer_canvas.create_window((0, 0), window=body, anchor="nw")
        outer_canvas.bind(
            "<Configure>",
            lambda e: outer_canvas.itemconfigure(fenetre_body, width=e.width),
        )
        outer_canvas.configure(yscrollcommand=v_scroll.set)

        outer_canvas.pack(side="left", fill="both", expand=True)
        v_scroll.pack(side="right", fill="y")

        # Bandeau titre
        hdr = tk.Frame(body, bg="#0f172a", padx=14, pady=10)
        hdr.pack(fill="x", pady=(0, 10))
        tk.Label(
            hdr,
            text=f"FAUSTIN KOUADIO AUTOMOBILE — {data.get('marque') or '-'} {data.get('modele') or '-'} ({data.get('annee') or '-'})",
            bg="#0f172a",
            fg="#ffffff",
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w")
        tk.Label(
            hdr,
            text=f"Statut : {data.get('statut_stock') or '-'}  |  VIN : {data.get('num_chassis') or '-'}  |  Plaque : {data.get('immatriculation') or '-'}",
            bg="#0f172a",
            fg="#cbd5e1",
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 0))

        barre_actions = ttk.Frame(body)
        barre_actions.pack(fill="x", pady=(0, 8))
        ttk.Button(
            barre_actions,
            text=t("Modifier cette fiche"),
            command=lambda: (
                win.destroy(),
                self._charger_vehicule_dans_formulaire(data),
                self.canvas.yview_moveto(0.0),
            ),
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            barre_actions,
            text=t("PDF Achat / Coût de revient"),
            command=lambda: self.exporter_pdf_vehicule_depuis_data(data, "achat"),
        ).pack(side="left", padx=(0, 6))
        ttk.Button(barre_actions, text=t("Fermer"), command=win.destroy).pack(side="right")

        somme_brute = float(data.get("somme_brute") or 0.0)
        total_rep = float(data.get("total_reparations") or 0.0)
        cout_revient = float(data.get("cout_revient") or (somme_brute + total_rep))
        somme_payee = float(data.get("somme_payee") or 0.0)
        type_reg = (data.get("type_reglement_vente") or "Total").strip()
        prix_total = float(data.get("prix_vente_effectif") or 0.0)
        if prix_total <= 0.0:
            prix_total = somme_payee
        reste = float(data.get("reste_a_payer") or 0.0)
        marge = float(data.get("marge") or 0.0)
        marge_pct = float(data.get("marge_pct") or 0.0)

        # Bandeau de calcul du coût de revient
        bilan = tk.Frame(body, bg="#f8fafc", highlightbackground="#cbd5e1", highlightthickness=1)
        bilan.pack(fill="x", pady=(0, 10))
        for index, (libelle, valeur, couleur) in enumerate(
            [
                ("Prix d'achat", f"{self._fmt_montant(somme_brute)} €", "#1d4ed8"),
                ("+ Réparations", f"{self._fmt_montant(total_rep)} €", "#b45309"),
                ("= Coût de revient", f"{self._fmt_montant(cout_revient)} €", "#7c3aed"),
            ]
        ):
            cellule = tk.Frame(bilan, bg="#f8fafc", padx=12, pady=6)
            cellule.grid(row=0, column=index, sticky="nsew")
            bilan.columnconfigure(index, weight=1)
            tk.Label(cellule, text=libelle, bg="#f8fafc", fg="#475569", font=("Segoe UI", 8)).pack(anchor="w")
            tk.Label(cellule, text=valeur, bg="#f8fafc", fg=couleur, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        if data.get("statut_stock") == "Vendu" and prix_total > 0.0:
            cellule = tk.Frame(bilan, bg="#f8fafc", padx=12, pady=6)
            cellule.grid(row=0, column=3, sticky="nsew")
            bilan.columnconfigure(3, weight=1)
            tk.Label(cellule, text=t("Marge réalisée"), bg="#f8fafc", fg="#475569", font=("Segoe UI", 8)).pack(anchor="w")
            tk.Label(
                cellule,
                text=f"{self._fmt_montant(marge, signe=True)} € ({marge_pct:+.1f} %)",
                bg="#f8fafc",
                fg="#047857" if marge >= -0.009 else "#b91c1c",
                font=("Segoe UI", 12, "bold"),
            ).pack(anchor="w")

        # Grille d'informations détaillées
        infos_frame = ttk.Frame(body)
        infos_frame.pack(fill="x", pady=(0, 10))
        infos_frame.columnconfigure(0, weight=1)
        infos_frame.columnconfigure(1, weight=1)

        bloc_gauche = ttk.LabelFrame(infos_frame, text=t("Origine, Achat & Caractéristiques"), padding=10)
        bloc_gauche.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        lignes_gauche = [
            (t("Date d'achat"), data.get("date_achat") or "-"),
            (t("Date d'acquisition"), data.get("date_acquisition") or "-"),
            (t("Origine"), data.get("origine") or "-"),
            (t("Lieu d'achat"), data.get("lieu_achat") or "-"),
            (t("Acheté par / Vendeur"), data.get("achete_par") or "-"),
            (t("Coordonnées du vendeur"), data.get("vendeur_coords") or "-"),
            (t("Prix / Somme d'achat"), f"{self._fmt_montant(somme_brute)} €"),
            (t("Mode de paiement achat"), t(data.get("mode_paiement") or "-") if data.get("mode_paiement") else "-"),
            (t("Kilométrage"), f"{data.get('kilometrage') or 0} km"),
            (t("Type / Carburant / Boîte"), f"{t(data.get('type_vehicule')) if data.get('type_vehicule') else '-'} / {t(data.get('carburant')) if data.get('carburant') else '-'} / {t(data.get('boite')) if data.get('boite') else '-'}"),
            (t("Nombre de propriétaires précédents"), str(data.get('nb_proprietaires_precedents') or 0)),
            (t("Puissance (ch)"), str(data.get('puissance_cv') or 0)),
            (t("Nombre de places assises"), str(data.get('nb_places') or 0)),
            (t("Couleur extérieure"), data.get("couleur_ext") or "-"),
            (t("Couleur intérieure"), data.get("couleur_int") or "-"),
            (t("Matériel intérieur"), t(data.get("materiel_int") or "-") if data.get("materiel_int") else "-"),
            (t("État"), t(data.get("etat") or "-") if data.get("etat") else "-"),
            (t("Client rattaché"), data.get("client_nom") or "-"),
        ]
        for idx, (label, val) in enumerate(lignes_gauche):
            ttk.Label(bloc_gauche, text=f"{label} :", font=("Segoe UI", 9, "bold")).grid(
                row=idx, column=0, sticky="nw", padx=(0, 8), pady=2
            )
            ttk.Label(bloc_gauche, text=str(val), wraplength=260, justify="left").grid(
                row=idx, column=1, sticky="nw", pady=2
            )

        bloc_droite = ttk.LabelFrame(infos_frame, text=t("Bilan Financier, Vente & Descriptions"), padding=10)
        bloc_droite.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        lignes_droite = [
            (t("Somme brute d'achat (€)"), f"{self._fmt_montant(somme_brute)} €"),
            (t("Cumul réparations"), f"{self._fmt_montant(total_rep)} €"),
            (t("Coût de revient total"), f"{self._fmt_montant(cout_revient)} €"),
            (t("Date de vente"), data.get("date_vente") or "-"),
            (t("Acheteur"), data.get("acheteur_nom_prenom") or "-"),
            (t("Téléphone acheteur"), data.get("acheteur_telephone") or "-"),
            (t("Adresse acheteur"), data.get("acheteur_adresse") or "-"),
            (t("Type de règlement"), t(type_reg) if data.get("statut_stock") == "Vendu" and type_reg else "-"),
            (t("Mode de paiement vente"), t(data.get("mode_paiement_vente") or "-") if data.get("mode_paiement_vente") else "-"),
            (
                t("Prix total vente (€)"),
                f"{self._fmt_montant(prix_total)} €"
                if data.get("statut_stock") == "Vendu" and prix_total > 0
                else "-",
            ),
            (
                t("Somme payée / Acompte"),
                f"{self._fmt_montant(somme_payee)} €" if data.get("statut_stock") == "Vendu" else "-",
            ),
            (t("Reste à payer"), f"{self._fmt_montant(reste)} €" if data.get("statut_stock") == "Vendu" else "-"),
            (t("Marge réalisée"), f"{self._fmt_montant(marge, signe=True)} €" if data.get("statut_stock") == "Vendu" else "-"),
            (t("Équipements"), data.get("equipements") or "-"),
            (t("Description"), data.get("description") or "-"),
        ]
        for idx, (label, val) in enumerate(lignes_droite):
            fg_col = "#991b1b" if (label == t("Reste à payer") and reste > 0.009) else "#111827"
            if label == t("Marge réalisée") and marge < -0.009:
                fg_col = "#991b1b"
            elif label == t("Marge réalisée") and marge > 0.009:
                fg_col = "#047857"
            tk.Label(bloc_droite, text=f"{label} :", fg="#111827", font=("Segoe UI", 9, "bold")).grid(
                row=idx, column=0, sticky="nw", padx=(0, 8), pady=2
            )
            tk.Label(bloc_droite, text=str(val), fg=fg_col, wraplength=260, justify="left").grid(
                row=idx, column=1, sticky="nw", pady=2
            )

        # Réparations du véhicule
        rep_box = ttk.LabelFrame(body, text=t("Réparations / Interventions ({n})", n=len(interventions)), padding=8)
        rep_box.pack(fill="x", pady=(0, 10))
        if interventions:
            cols_rep = ("date", "description", "statut", "montant")
            tv_rep = ttk.Treeview(rep_box, columns=cols_rep, show="headings", height=4)
            tv_rep.heading("date", text=t("Date"))
            tv_rep.heading("description", text=t("Description"))
            tv_rep.heading("statut", text=t("Statut"))
            tv_rep.heading("montant", text=t("Montant (€)"))
            tv_rep.column("date", width=100, anchor="w")
            tv_rep.column("description", width=460, anchor="w")
            tv_rep.column("statut", width=110, anchor="w")
            tv_rep.column("montant", width=110, anchor="e")
            for item in interventions:
                tv_rep.insert(
                    "",
                    "end",
                    values=(
                        item.get("date_intervention") or "-",
                        item.get("description") or "-",
                        item.get("statut") or "-",
                        self._fmt_montant(item.get("montant")),
                    ),
                )
            tv_rep.pack(fill="x")
            tk.Label(
                rep_box,
                text=(
                    f"Total réparations : {self._fmt_montant(total_rep)} €      |      "
                    f"Prix d'achat : {self._fmt_montant(somme_brute)} €      |      "
                    f"Coût de revient : {self._fmt_montant(cout_revient)} €"
                ),
                bg="#f1f5f9",
                fg="#0f172a",
                anchor="w",
                padx=8,
                pady=5,
                font=("Segoe UI", 9, "bold"),
            ).pack(fill="x", pady=(6, 0))
        else:
            ttk.Label(rep_box, text=t("Aucune réparation enregistrée pour ce véhicule.")).pack(anchor="w")

        # Galerie photos
        photos_box = ttk.LabelFrame(body, text=t("Photos du véhicule ({n})", n=len(chemins)), padding=8)
        photos_box.pack(fill="x")

        if chemins:
            idx_photo = [0]
            lbl_img = ttk.Label(photos_box)
            lbl_img.pack(pady=6)
            lbl_nom = ttk.Label(photos_box, text=t(""))
            lbl_nom.pack()

            def afficher_photo(i):
                chemin = chemins[i]
                lbl_nom.config(text=t("Photo {i}/{n} — {name}", i=i + 1, n=len(chemins), name=chemin.name))
                if HAS_PIL:
                    with Image.open(chemin) as img:
                        img.thumbnail((640, 360))
                        photo = ImageTk.PhotoImage(img)
                else:
                    photo = tk.PhotoImage(file=str(chemin))
                win._img_ref = photo
                lbl_img.config(image=photo)

            nav = ttk.Frame(photos_box)
            nav.pack(pady=6)
            ttk.Button(
                nav,
                text=t("Précédente"),
                command=lambda: (idx_photo.__setitem__(0, (idx_photo[0] - 1) % len(chemins)), afficher_photo(idx_photo[0])),
            ).pack(side="left", padx=6)
            ttk.Button(
                nav,
                text=t("Suivante"),
                command=lambda: (idx_photo.__setitem__(0, (idx_photo[0] + 1) % len(chemins)), afficher_photo(idx_photo[0])),
            ).pack(side="left", padx=6)
            afficher_photo(0)
        else:
            ttk.Label(photos_box, text=t("Aucune photo enregistrée pour ce véhicule.")).pack(anchor="w")

    @staticmethod
    def _texte_pdf(texte):
        if texte is None:
            texte = ""
        texte = str(texte)
        remplacements = {
            "€": "EUR",
            "—": "-",
            "–": "-",
            "«": '"',
            "»": '"',
            "’": "'",
            "…": "...",
            "°": "o",
        }
        for src, dst in remplacements.items():
            texte = texte.replace(src, dst)
        return texte.encode("latin-1", errors="replace").decode("latin-1")

    def _pdf_t(self, fr: str, de: str) -> str:
        return de if get_language() == "de" else fr

    def _pdf_val(self, value):
        if get_language() != "de":
            return value
        mapping = {
            "En stock": "Auf Lager",
            "Vendu": "Verkauft",
            "Total": "Gesamt",
            "Acompte": "Anzahlung",
            "Especes": "Bar",
            "Espèces": "Bar",
            "Virement": "Ueberweisung",
            "Carte": "Karte",
            "Cheque": "Scheck",
            "Chèque": "Scheck",
            "Mobile Money": "Mobile Money",
            "Devis": "Kostenvoranschlag",
            "En cours": "In Bearbeitung",
            "Terminé": "Abgeschlossen",
            "Facturé": "Abgerechnet",
        }
        return mapping.get(value, value)

    def _recuperer_interventions_vehicule(self, vehicule_id: int) -> list[dict]:
        with db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT date_intervention, description, montant, statut
                FROM interventions
                WHERE vehicule_id = ?
                ORDER BY date_intervention ASC, id ASC
                """,
                (vehicule_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def _entete_faustin_kouadio_auto(self, pdf: FPDF, titre_doc: str, reference: str, date_doc: str):
        pdf.set_fill_color(15, 23, 42)
        pdf.rect(10, 10, 190, 28, style="F")

        pdf.set_fill_color(245, 158, 11)
        pdf.rect(14, 14, 18, 20, style="F")
        pdf.set_xy(14, 18)
        pdf.set_text_color(15, 23, 42)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(18, 6, "FKA", ln=0, align="C")
        pdf.set_xy(14, 24)
        pdf.set_font("Helvetica", "B", 6)
        pdf.cell(18, 4, "AUTO", ln=0, align="C")

        pdf.set_xy(36, 13)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 15)
        pdf.cell(96, 8, self._texte_pdf("FAUSTIN KOUADIO AUTOMOBILE"), ln=0)

        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(64, 8, self._texte_pdf(reference), ln=1, align="R")

        pdf.set_xy(36, 22)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(203, 213, 225)
        pdf.cell(96, 6, self._texte_pdf(self._pdf_t("Negociant & Atelier Automobile — Gestion PME", "Fahrzeughandel & Werkstatt — KMU-Verwaltung")), ln=0)
        pdf.cell(64, 6, self._texte_pdf(f"{self._pdf_t('Date', 'Datum')} : {date_doc or '-'}"), ln=1, align="R")

        pdf.set_xy(10, 41)
        pdf.set_fill_color(241, 245, 249)
        pdf.set_draw_color(203, 213, 225)
        pdf.rect(10, 41, 190, 10, style="DF")
        pdf.set_xy(10, 42)
        pdf.set_text_color(15, 23, 42)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(190, 8, self._texte_pdf(titre_doc), ln=1, align="C")

        pdf.set_text_color(17, 24, 39)
        pdf.set_y(55)

    def _section_titre(self, pdf: FPDF, libelle: str):
        pdf.set_fill_color(226, 232, 240)
        pdf.set_text_color(15, 23, 42)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, self._texte_pdf(f"  {libelle}"), ln=1, fill=True)
        pdf.ln(2)
        pdf.set_text_color(31, 41, 55)
        pdf.set_font("Helvetica", "", 10)

    def _tableau_reparations(self, pdf: FPDF, interventions: list[dict], total=None):
        self._section_titre(pdf, self._pdf_t("DETAIL DES REPARATIONS & INTERVENTIONS", "DETAILS DER REPARATUREN & ARBEITEN"))
        if not interventions:
            pdf.cell(0, 6, self._texte_pdf(self._pdf_t("Aucune reparation enregistree pour ce vehicule.", "Keine Reparatur fuer dieses Fahrzeug erfasst.")), ln=1)
            pdf.ln(2)
            return

        pdf.set_fill_color(241, 245, 249)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(28, 6, self._texte_pdf(self._pdf_t("Date", "Datum")), border=1, fill=True)
        pdf.cell(104, 6, self._texte_pdf(self._pdf_t("Prestation / Reparation", "Leistung / Reparatur")), border=1, fill=True)
        pdf.cell(28, 6, self._texte_pdf(self._pdf_t("Statut", "Status")), border=1, fill=True)
        pdf.cell(30, 6, self._texte_pdf(self._pdf_t("Montant", "Betrag")), border=1, fill=True, align="R")
        pdf.ln()

        pdf.set_font("Helvetica", "", 9)
        for item in interventions:
            date_i = self._texte_pdf(item.get("date_intervention") or "-")
            desc_i = self._texte_pdf(item.get("description") or "-")
            statut_i = self._texte_pdf(item.get("statut") or "-")
            montant_i = self._texte_pdf(f"{float(item.get('montant') or 0.0):.2f} EUR")
            pdf.cell(28, 6, date_i, border=1)
            pdf.cell(104, 6, desc_i[:62], border=1)
            pdf.cell(28, 6, statut_i, border=1)
            pdf.cell(30, 6, montant_i, border=1, align="R")
            pdf.ln()

        if total is None:
            total = sum(float(item.get("montant") or 0.0) for item in interventions)
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_fill_color(248, 250, 252)
        pdf.cell(160, 6, self._texte_pdf(self._pdf_t("TOTAL DES REPARATIONS", "REPARATUREN GESAMT")), border=1, fill=True)
        pdf.cell(30, 6, self._texte_pdf(f"{float(total):.2f} EUR"), border=1, fill=True, align="R")
        pdf.ln()
        pdf.ln(3)

    def _generer_pdf_vehicule(self, chemin_pdf: Path, data: dict, mode: str):
        if not HAS_FPDF:
            raise RuntimeError(
                "Le module fpdf2 n'est pas installé. Exécutez : pip install -r requirements.txt"
            )

        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_margins(10, 10, 10)
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        vendeur_nom = (data.get("achete_par") or "").strip() or "FAUSTIN KOUADIO AUTOMOBILE"
        if mode == "achat":
            titre_doc = self._pdf_t("DOSSIER D'ACHAT & FICHE DE COUT DE REVIENT", "EINKAUFSAKTE & SELBSTKOSTENBLATT")
            reference = f"ACH-{int(data['id']):04d}"
            date_doc = (
                data.get("date_achat")
                or data.get("date_acquisition")
                or date.today().isoformat()
            )
        else:
            titre_doc = self._pdf_t("FACTURE DE VENTE VEHICULE", "FAHRZEUGVERKAUFSRECHNUNG")
            reference = f"VTE-{int(data['id']):04d}"
            date_doc = data.get("date_vente") or date.today().isoformat()

        self._entete_faustin_kouadio_auto(pdf, titre_doc, reference, date_doc)

        somme_brute = float(data.get("somme_brute") or 0.0)
        total_rep = float(data.get("total_reparations") or 0.0)
        cout_revient = somme_brute + total_rep
        somme_payee = float(data.get("somme_payee") or 0.0)
        type_reg = (data.get("type_reglement_vente") or "Total").strip()
        prix_total = float(data.get("prix_vente_effectif") or data.get("prix_vente_total") or 0.0)
        if prix_total <= 0.0:
            prix_total = somme_payee
        reste = max(prix_total - somme_payee, 0.0) if prix_total > 0.0 else 0.0
        marge = prix_total - cout_revient if prix_total > 0.0 else 0.0

        self._section_titre(pdf, self._pdf_t("PARTIES CONCERNEES", "BETEILIGTE PARTEIEN"))
        if mode == "achat":
            pdf.cell(95, 6, self._texte_pdf(self._pdf_t("Acheteur : FAUSTIN KOUADIO AUTOMOBILE", "Kaeufer: FAUSTIN KOUADIO AUTOMOBILE")), ln=0)
            pdf.cell(
                95,
                6,
                self._texte_pdf(f"{self._pdf_t('Achat realise par', 'Einkauf durch')} : {vendeur_nom}"),
                ln=1,
            )
        else:
            pdf.cell(95, 6, self._texte_pdf(self._pdf_t("Vendeur : FAUSTIN KOUADIO AUTOMOBILE", "Verkaeufer: FAUSTIN KOUADIO AUTOMOBILE")), ln=0)
            pdf.cell(
                95,
                6,
                self._texte_pdf(f"{self._pdf_t('Intermediaire', 'Vermittler')} : {vendeur_nom}"),
                ln=1,
            )

        if mode == "achat":
            pdf.cell(
                95,
                6,
                self._texte_pdf(f"{self._pdf_t("Lieu d'achat", 'Kaufort')} : {data.get('lieu_achat') or '-'}"),
                ln=0,
            )
            pdf.cell(
                95,
                6,
                self._texte_pdf(f"{self._pdf_t('Origine', 'Herkunft')} : {data.get('origine') or '-'}"),
                ln=1,
            )
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(
                0,
                6,
                self._texte_pdf(
                    f"{self._pdf_t('Coordonnees fournisseur / vendeur', 'Lieferanten- / Verkaeuferdaten')} : {data.get('vendeur_coords') or '-'}"
                ),
            )
        else:
            pdf.cell(
                95,
                6,
                self._texte_pdf(f"{self._pdf_t('Acheteur', 'Kaeufer')} : {data.get('acheteur_nom_prenom') or '-'}"),
                ln=0,
            )
            pdf.cell(
                95,
                6,
                self._texte_pdf(f"{self._pdf_t('Telephone', 'Telefon')} : {data.get('acheteur_telephone') or '-'}"),
                ln=1,
            )
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(
                0,
                6,
                self._texte_pdf(f"{self._pdf_t('Adresse acheteur', 'Kaeuferadresse')} : {data.get('acheteur_adresse') or '-'}"),
            )
        pdf.ln(3)

        self._section_titre(pdf, self._pdf_t("IDENTIFICATION & CARACTERISTIQUES DU VEHICULE", "IDENTIFIKATION & FAHRZEUGMERKMALE"))
        pdf.cell(
            95,
            6,
            self._texte_pdf(
                f"{self._pdf_t('Marque / Modele', 'Marke / Modell')} : {data.get('marque') or '-'} {data.get('modele') or '-'}"
            ),
            ln=0,
        )
        pdf.cell(
            95,
            6,
            self._texte_pdf(
                f"{self._pdf_t('Annee', 'Jahr')} : {data.get('annee') or '-'} | {self._pdf_t('Statut', 'Status')} : {self._pdf_val(data.get('statut_stock') or '-') }"
            ),
            ln=1,
        )
        pdf.cell(
            95,
            6,
            self._texte_pdf(f"{self._pdf_t('Immatriculation', 'Kennzeichen')} : {data.get('immatriculation') or '-'}"),
            ln=0,
        )
        pdf.cell(
            95,
            6,
            self._texte_pdf(f"{self._pdf_t('N° Chassis (VIN)', 'Fahrgestellnr. (VIN)')} : {data.get('num_chassis') or '-'}"),
            ln=1,
        )
        pdf.cell(
            95,
            6,
            self._texte_pdf(f"{self._pdf_t('Kilometrage', 'Kilometerstand')} : {data.get('kilometrage') or 0} km"),
            ln=0,
        )
        pdf.cell(
            95,
            6,
            self._texte_pdf(
                f"{self._pdf_t('Energie / Boite', 'Kraftstoff / Getriebe')} : {data.get('carburant') or '-'} / {data.get('boite') or '-'}"
            ),
            ln=1,
        )
        pdf.cell(
            95,
            6,
            self._texte_pdf(
                f"{self._pdf_t('Couleur ext. / int.', 'Farbe aussen / innen')} : {data.get('couleur_ext') or '-'} / {data.get('couleur_int') or '-'}"
            ),
            ln=0,
        )
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Etat', 'Zustand')} : {data.get('etat') or '-'}"), ln=1)
        if data.get("equipements"):
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 6, self._texte_pdf(f"{self._pdf_t('Equipements', 'Ausstattung')} : {data['equipements']}"))
        if data.get("description"):
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 6, self._texte_pdf(f"{self._pdf_t('Observations', 'Bemerkungen')} : {data['description']}"))
        pdf.ln(3)

        if mode == "achat":
            interventions = self._recuperer_interventions_vehicule(int(data["id"]))
            self._tableau_reparations(pdf, interventions, total_rep)

            self._section_titre(pdf, self._pdf_t("RECAPITULATIF DU COUT DE REVIENT", "UEBERSICHT DER SELBSTKOSTEN"))
            pdf.set_font("Helvetica", "", 10)
            pdf.cell(
                0,
                6,
                self._texte_pdf(
                    f"{self._pdf_t("Prix d'achat du vehicule", 'Fahrzeugkaufpreis')} ({self._pdf_val(data.get('mode_paiement') or '-')}) : {somme_brute:.2f} EUR"
                ),
                ln=1,
            )
            pdf.cell(
                0,
                6,
                self._texte_pdf(f"{self._pdf_t('Total des reparations / interventions', 'Gesamte Reparaturen / Arbeiten')} : {total_rep:.2f} EUR"),
                ln=1,
            )
            pdf.set_font("Helvetica", "B", 11)
            pdf.set_fill_color(241, 245, 249)
            pdf.cell(
                0,
                8,
                self._texte_pdf(
                    f"{self._pdf_t('COUT DE REVIENT TOTAL (Achat + Reparations)', 'SELBSTKOSTEN GESAMT (Kauf + Reparaturen)')} : {cout_revient:.2f} EUR"
                ),
                ln=1,
                fill=True,
            )
            if data.get("statut_stock") == "Vendu" and prix_total > 0.0:
                pdf.set_font("Helvetica", "", 10)
                pdf.cell(
                    0,
                    6,
                    self._texte_pdf(f"{self._pdf_t('Prix de vente', 'Verkaufspreis')} : {prix_total:.2f} EUR"),
                    ln=1,
                )
                pdf.set_font("Helvetica", "B", 10)
                pdf.cell(
                    0,
                    7,
                    self._texte_pdf(
                        f"{self._pdf_t('MARGE REALISEE', 'REALISIERTE MARGE')} : {marge:+.2f} EUR "
                        f"({(marge / cout_revient * 100.0) if cout_revient > 0 else 0.0:+.1f} %)"
                    ),
                    ln=1,
                )
        else:
            self._section_titre(pdf, self._pdf_t("SITUATION DU REGLEMENT", "ZAHLUNGSSTATUS"))
            pdf.set_fill_color(248, 250, 252)
            pdf.set_font("Helvetica", "B", 11)
            if prix_total > 0.0:
                pdf.cell(
                    0,
                    7,
                    self._texte_pdf(f"Prix total convenu : {prix_total:.2f} EUR"),
                    ln=1,
                    fill=True,
                )
            pdf.cell(
                0,
                7,
                self._texte_pdf(
                    f"Somme payee ({type_reg} - {data.get('mode_paiement_vente') or '-'}) : {somme_payee:.2f} EUR"
                ),
                ln=1,
                fill=True,
            )
            if reste > 0.009:
                pdf.set_text_color(153, 27, 27)
                pdf.cell(
                    0,
                    8,
                    self._texte_pdf(f"RESTE A PAYER : {reste:.2f} EUR"),
                    ln=1,
                    fill=True,
                )
                pdf.set_text_color(17, 24, 39)
            else:
                pdf.cell(
                    0,
                    8,
                    self._texte_pdf("REGLEMENT : SOLDE EN TOTALITE"),
                    ln=1,
                    fill=True,
                )

        pdf.ln(7)
        pdf.set_font("Helvetica", "", 9)
        y_sig = pdf.get_y()
        pdf.rect(10, y_sig, 90, 22)
        pdf.rect(110, y_sig, 90, 22)
        pdf.set_xy(12, y_sig + 2)
        pdf.cell(86, 5, self._texte_pdf(f"Signature FAUSTIN KOUADIO AUTOMOBILE ({vendeur_nom})"), ln=0)
        pdf.set_xy(112, y_sig + 2)
        autre_partie = (
            "Signature Fournisseur / Vendeur" if mode == "achat" else "Signature Client / Acheteur"
        )
        pdf.cell(86, 5, self._texte_pdf(autre_partie), ln=0)

        pdf.set_y(-18)
        pdf.set_font("Helvetica", "I", 7)
        pdf.set_text_color(100, 116, 139)
        pdf.cell(
            0,
            4,
            self._texte_pdf(
                f"FAUSTIN KOUADIO AUTOMOBILE - Document {reference} - Genere le {date.today().isoformat()}"
            ),
            ln=1,
            align="C",
        )

        pdf.output(str(chemin_pdf))

    def _generer_recu_client_pdf(self, chemin_pdf: Path, data: dict):
        if not HAS_FPDF:
            raise RuntimeError(
                "Le module fpdf2 n'est pas installé. Exécutez : pip install -r requirements.txt"
            )

        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_margins(10, 10, 10)
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        type_reg = (data.get("type_reglement_vente") or "Total").strip()
        mode_reg = (data.get("mode_paiement_vente") or "-").strip()
        vendeur_nom = (data.get("achete_par") or "").strip() or "FAUSTIN KOUADIO AUTOMOBILE"
        date_doc = data.get("date_vente") or date.today().isoformat()
        somme_payee = float(data.get("somme_payee") or 0.0)
        prix_total = float(data.get("prix_vente_effectif") or data.get("prix_vente_total") or 0.0)
        if prix_total <= 0.0:
            prix_total = somme_payee
        reste_a_payer = max(prix_total - somme_payee, 0.0) if prix_total > 0.0 else 0.0

        self._entete_faustin_kouadio_auto(
            pdf,
            self._pdf_t("RECU DE PAIEMENT CLIENT", "KUNDENZAHLUNGSBELEG"),
            f"REC-{data['id']:04d}",
            date_doc,
        )

        self._section_titre(pdf, self._pdf_t("ETABLISSEMENT & VENDEUR", "BETRIEB & VERKAEUFER"))
        pdf.cell(95, 6, self._texte_pdf(self._pdf_t("Societe : FAUSTIN KOUADIO AUTOMOBILE", "Firma: FAUSTIN KOUADIO AUTOMOBILE")), ln=0)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Vendeur', 'Verkaeufer')} : {vendeur_nom}"), ln=1)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Type de reglement', 'Zahlungsart')} : {self._pdf_val(type_reg)}"), ln=0)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Mode de paiement', 'Zahlungsmethode')} : {self._pdf_val(mode_reg)}"), ln=1)
        pdf.ln(3)

        self._section_titre(pdf, self._pdf_t("CLIENT / ACHETEUR", "KUNDE / KAEUFER"))
        pdf.cell(0, 6, self._texte_pdf(f"{self._pdf_t('Nom et prenom', 'Name und Vorname')} : {data.get('acheteur_nom_prenom') or '-'}"), ln=1)
        pdf.cell(0, 6, self._texte_pdf(f"{self._pdf_t('Telephone', 'Telefon')}     : {data.get('acheteur_telephone') or '-'}"), ln=1)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, 6, self._texte_pdf(f"{self._pdf_t('Adresse', 'Adresse')}       : {data.get('acheteur_adresse') or '-'}"))
        pdf.ln(3)

        self._section_titre(pdf, self._pdf_t("VEHICULE CONCERNE", "BETROFFENES FAHRZEUG"))
        pdf.cell(
            0,
            6,
            self._texte_pdf(
                f"{self._pdf_t('Vehicule', 'Fahrzeug')} : {data.get('marque') or '-'} {data.get('modele') or '-'} ({data.get('annee') or '-'})"
            ),
            ln=1,
        )
        pdf.cell(
            0,
            6,
            self._texte_pdf(
                f"{self._pdf_t('Immatriculation', 'Kennzeichen')} : {data.get('immatriculation') or '-'} | {self._pdf_t('N° Chassis (VIN)', 'Fahrgestellnr. (VIN)')} : {data.get('num_chassis') or '-'}"
            ),
            ln=1,
        )
        pdf.ln(4)

        self._section_titre(pdf, self._pdf_t("SITUATION DU REGLEMENT", "ZAHLUNGSSTATUS"))
        pdf.set_fill_color(248, 250, 252)
        pdf.set_font("Helvetica", "", 11)
        if prix_total > 0.0:
            pdf.cell(0, 7, self._texte_pdf(f"{self._pdf_t('Prix total convenu', 'Vereinbarter Gesamtpreis')} : {prix_total:.2f} EUR"), ln=1, fill=True)
        pdf.cell(
            0,
            7,
            self._texte_pdf(f"{self._pdf_t('Somme encaissee', 'Erhaltener Betrag')} ({self._pdf_val(type_reg)}) : {somme_payee:.2f} EUR"),
            ln=1,
            fill=True,
        )

        pdf.set_font("Helvetica", "B", 12)
        if reste_a_payer > 0.009:
            pdf.cell(0, 8, self._texte_pdf(f"{self._pdf_t('RESTE A PAYER', 'RESTBETRAG')} : {reste_a_payer:.2f} EUR"), ln=1, fill=True)
        else:
            pdf.cell(0, 8, self._texte_pdf(self._pdf_t("STATUT : PAYE EN TOTALITE (0.00 EUR RESTANT)", "STATUS: VOLLSTAENDIG BEZAHLT (0,00 EUR REST)")), ln=1, fill=True)

        pdf.ln(7)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(
            0,
            5,
            self._texte_pdf(
                self._pdf_t("Recu delivre par FAUSTIN KOUADIO AUTOMOBILE attestant du versement mentionne ci-dessus.", "Von FAUSTIN KOUADIO AUTOMOBILE ausgestellter Beleg ueber die oben genannte Zahlung.")
            ),
        )

        pdf.ln(6)
        y_sig = pdf.get_y()
        pdf.rect(10, y_sig, 90, 22)
        pdf.rect(110, y_sig, 90, 22)
        pdf.set_xy(12, y_sig + 2)
        pdf.cell(86, 5, self._texte_pdf(f"{self._pdf_t('Signature Vendeur', 'Unterschrift Verkaeufer')} ({vendeur_nom})"), ln=0)
        pdf.set_xy(112, y_sig + 2)
        pdf.cell(86, 5, self._texte_pdf(self._pdf_t("Signature Client", "Unterschrift Kunde")), ln=0)

        pdf.output(str(chemin_pdf))

    def exporter_recu_client_pdf(self):
        if not HAS_FPDF:
            messagebox.showerror(
                "Module PDF manquant",
                "Le module fpdf2 n'est pas installé.\n\n"
                "Exécutez : pip install -r requirements.txt",
            )
            return
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez un véhicule vendu dans la liste."))
            return

        vehicule_id = int(self.tree.item(sel[0], "values")[0])
        data = db.obtenir_vehicule_detail(vehicule_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Véhicule introuvable."))
            return
        if data.get("statut_stock") != "Vendu" or not (data.get("acheteur_nom_prenom") or "").strip():
            messagebox.showwarning(
                t("Véhicule non vendu"), t("Le reçu client ne peut être généré que pour un véhicule vendu avec un acheteur renseigné."),
                "Le reçu client ne peut être généré que pour un véhicule vendu avec un acheteur renseigné.",
            )
            return

        acheteur = (data.get("acheteur_nom_prenom") or "").strip().replace(" ", "_") or "client"
        nom_defaut = f"recu_faustin_kouadio_auto_{acheteur}_{vehicule_id}.pdf"
        chemin_choisi = filedialog.asksaveasfilename(
            title="Enregistrer le reçu de paiement client (PDF)",
            initialfile=nom_defaut,
            defaultextension=".pdf",
            filetypes=[("Fichier PDF", "*.pdf"), ("Tous les fichiers", "*.*")],
        )
        if not chemin_choisi:
            return

        chemin_pdf = Path(chemin_choisi)
        if chemin_pdf.suffix.lower() != ".pdf":
            chemin_pdf = chemin_pdf.with_suffix(".pdf")

        try:
            self._generer_recu_client_pdf(chemin_pdf, data)
        except Exception as e:
            messagebox.showerror(t("Erreur PDF"), t("Impossible de générer le reçu client : {err}", err=e))
            return

        messagebox.showinfo(t("Reçu généré"), t("Le reçu client a été enregistré :\n{path}", path=chemin_pdf))

    def exporter_pdf_vehicule(self, mode: str):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez un véhicule dans la liste."))
            return

        vehicule_id = int(self.tree.item(sel[0], "values")[0])
        data = db.obtenir_vehicule_detail(vehicule_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Véhicule introuvable."))
            return

        if mode == "vente":
            if data.get("statut_stock") != "Vendu":
                messagebox.showwarning(
                    "Véhicule non vendu",
                    "La facture de vente ne peut être générée qu'après l'enregistrement de la vente.",
                )
                return
            if not (data.get("acheteur_nom_prenom") or "").strip():
                messagebox.showwarning(
                    "Acheteur manquant", "Renseignez d'abord l'acheteur avant d'éditer la facture."
                )
                return

        vehicule_id = int(data["id"])
        ident = data.get("immatriculation") or data.get("num_chassis") or f"vehicule_{vehicule_id}"
        ident = str(ident).replace(" ", "_").replace("/", "-")
        nom_defaut = f"faustin_kouadio_auto_{mode}_{vehicule_id}_{ident}.pdf"
        chemin_choisi = filedialog.asksaveasfilename(
            title=f"Enregistrer le PDF {mode}",
            initialfile=nom_defaut,
            defaultextension=".pdf",
            filetypes=[("Fichier PDF", "*.pdf"), ("Tous les fichiers", "*.*")],
        )
        if not chemin_choisi:
            return

        chemin_pdf = Path(chemin_choisi)
        if chemin_pdf.suffix.lower() != ".pdf":
            chemin_pdf = chemin_pdf.with_suffix(".pdf")

        try:
            self._generer_pdf_vehicule(chemin_pdf, data, mode)
        except Exception as e:
            messagebox.showerror(t("Erreur PDF"), t("Impossible d'enregistrer le PDF : {err}", err=e))
            return

        messagebox.showinfo(t("PDF généré"), t("Le document PDF a été enregistré :\n{path}", path=chemin_pdf))

    def exporter_pdf_vehicule_complet(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez un véhicule dans la liste."))
            return
        vehicule_id = int(self.tree.item(sel[0], "values")[0])
        data = db.obtenir_vehicule_detail(vehicule_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Véhicule introuvable."))
            return
        ident = data.get("immatriculation") or data.get("num_chassis") or f"vehicule_{vehicule_id}"
        ident = str(ident).replace(" ", "_").replace("/", "-")
        nom_defaut = f"faustin_kouadio_auto_fiche_complete_{vehicule_id}_{ident}.pdf"
        chemin_choisi = filedialog.asksaveasfilename(
            title=self._pdf_t("Enregistrer la fiche véhicule complète (PDF)", "Vollstaendige Fahrzeugakte speichern (PDF)"),
            initialfile=nom_defaut,
            defaultextension=".pdf",
            filetypes=[("Fichier PDF", "*.pdf"), ("Tous les fichiers", "*.*")],
        )
        if not chemin_choisi:
            return
        chemin_pdf = Path(chemin_choisi)
        if chemin_pdf.suffix.lower() != ".pdf":
            chemin_pdf = chemin_pdf.with_suffix(".pdf")
        try:
            self._generer_pdf_vehicule_complet(chemin_pdf, data)
        except Exception as e:
            messagebox.showerror(t("Erreur PDF"), t("Impossible d'enregistrer le PDF : {err}", err=e))
            return
        messagebox.showinfo(t("PDF généré"), t("Le document PDF a été enregistré :\n{path}", path=chemin_pdf))

    def _generer_pdf_vehicule_complet(self, chemin_pdf: Path, data: dict):
        if not HAS_FPDF:
            raise RuntimeError("Le module fpdf2 n'est pas installé. Exécutez : pip install -r requirements.txt")
        interventions = self._recuperer_interventions_vehicule(int(data["id"]))
        somme_brute = float(data.get("somme_brute") or 0.0)
        total_rep = float(data.get("total_reparations") or 0.0)
        cout_revient = somme_brute + total_rep
        somme_payee = float(data.get("somme_payee") or 0.0)
        prix_total = float(data.get("prix_vente_effectif") or data.get("prix_vente_total") or 0.0)
        if prix_total <= 0.0:
            prix_total = somme_payee
        reste = max(prix_total - somme_payee, 0.0) if prix_total > 0.0 else 0.0
        marge = prix_total - cout_revient if prix_total > 0.0 else 0.0

        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_margins(10, 10, 10)
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()

        titre = self._pdf_t("FICHE VEHICULE COMPLETE (ACHAT / VENTE / REPARATIONS)", "VOLLSTAENDIGE FAHRZEUGAKTE (KAUF / VERKAUF / REPARATUREN)")
        ref = f"VH-{int(data['id']):04d}"
        date_doc = data.get("date_vente") or data.get("date_achat") or date.today().isoformat()
        self._entete_faustin_kouadio_auto(pdf, titre, ref, date_doc)

        self._section_titre(pdf, self._pdf_t("IDENTIFICATION & CARACTERISTIQUES", "IDENTIFIKATION & MERKMALE"))
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Marque / Modele', 'Marke / Modell')} : {data.get('marque') or '-'} {data.get('modele') or '-'}"), ln=0)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Annee', 'Jahr')} : {data.get('annee') or '-'} | {self._pdf_t('Statut', 'Status')} : {self._pdf_val(data.get('statut_stock') or '-')}"), ln=1)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Immatriculation', 'Kennzeichen')} : {data.get('immatriculation') or '-'}"), ln=0)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('N° Chassis (VIN)', 'Fahrgestellnr. (VIN)')} : {data.get('num_chassis') or '-'}"), ln=1)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Kilometrage', 'Kilometerstand')} : {data.get('kilometrage') or 0} km"), ln=0)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Energie / Boite', 'Kraftstoff / Getriebe')} : {data.get('carburant') or '-'} / {data.get('boite') or '-'}"), ln=1)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Couleur ext. / int.', 'Farbe aussen / innen')} : {data.get('couleur_ext') or '-'} / {data.get('couleur_int') or '-'}"), ln=0)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Etat', 'Zustand')} : {data.get('etat') or '-'}"), ln=1)
        if data.get('description'):
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 6, self._texte_pdf(f"{self._pdf_t('Observations', 'Bemerkungen')} : {data['description']}"))
        pdf.ln(2)

        self._section_titre(pdf, self._pdf_t("ACHAT", "EINKAUF"))
        vendeur_nom = (data.get("achete_par") or "").strip() or "FAUSTIN KOUADIO AUTOMOBILE"
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Date d achat', 'Kaufdatum')} : {data.get('date_achat') or data.get('date_acquisition') or '-'}"), ln=0)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Achat realise par', 'Einkauf durch')} : {vendeur_nom}"), ln=1)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Lieu d achat', 'Kaufort')} : {data.get('lieu_achat') or '-'}"), ln=0)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Origine', 'Herkunft')} : {data.get('origine') or '-'}"), ln=1)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Prix d achat', 'Kaufpreis')} : {somme_brute:.2f} EUR"), ln=0)
        pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Mode de paiement', 'Zahlungsmethode')} : {self._pdf_val(data.get('mode_paiement') or '-')}"), ln=1)
        if data.get('vendeur_coords'):
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 6, self._texte_pdf(f"{self._pdf_t('Coordonnees fournisseur / vendeur', 'Lieferanten- / Verkaeuferdaten')} : {data.get('vendeur_coords')}"))
        pdf.ln(2)

        self._section_titre(pdf, self._pdf_t("VENTE", "VERKAUF"))
        if (data.get('statut_stock') or '') == 'Vendu':
            pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Date de vente', 'Verkaufsdatum')} : {data.get('date_vente') or '-'}"), ln=0)
            pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Acheteur', 'Kaeufer')} : {data.get('acheteur_nom_prenom') or '-'}"), ln=1)
            pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Telephone', 'Telefon')} : {data.get('acheteur_telephone') or '-'}"), ln=0)
            pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Mode de paiement', 'Zahlungsmethode')} : {self._pdf_val(data.get('mode_paiement_vente') or '-')}"), ln=1)
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 6, self._texte_pdf(f"{self._pdf_t('Adresse acheteur', 'Kaeuferadresse')} : {data.get('acheteur_adresse') or '-'}"))
            pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Prix total', 'Gesamtpreis')} : {prix_total:.2f} EUR"), ln=0)
            pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Somme payee', 'Bezahlter Betrag')} : {somme_payee:.2f} EUR"), ln=1)
            pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Reste a payer', 'Restbetrag')} : {reste:.2f} EUR"), ln=0)
            pdf.cell(95, 6, self._texte_pdf(f"{self._pdf_t('Marge', 'Marge')} : {marge:+.2f} EUR"), ln=1)
        else:
            pdf.cell(0, 6, self._texte_pdf(self._pdf_t("Véhicule en stock (non vendu).", "Fahrzeug auf Lager (nicht verkauft).")), ln=1)
        pdf.ln(2)

        self._tableau_reparations(pdf, interventions, total_rep)

        self._section_titre(pdf, self._pdf_t("RECAPITULATIF", "ZUSAMMENFASSUNG"))
        pdf.cell(0, 6, self._texte_pdf(f"{self._pdf_t('Prix d achat', 'Kaufpreis')} : {somme_brute:.2f} EUR"), ln=1)
        pdf.cell(0, 6, self._texte_pdf(f"{self._pdf_t('Total reparations', 'Reparaturen gesamt')} : {total_rep:.2f} EUR"), ln=1)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(0, 7, self._texte_pdf(f"{self._pdf_t('Cout de revient total', 'Gesamte Selbstkosten')} : {cout_revient:.2f} EUR"), ln=1)
        if (data.get('statut_stock') or '') == 'Vendu' and prix_total > 0:
            pdf.cell(0, 7, self._texte_pdf(f"{self._pdf_t('Marge realisee', 'Realisierte Marge')} : {marge:+.2f} EUR"), ln=1)

        pdf.output(str(chemin_pdf))

    def ouvrir_fenetre_vente(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez un véhicule à vendre ou dont la vente doit être modifiée."))
            return

        vehicule_id = int(self.tree.item(selection[0], "values")[0])
        vehicule = db.obtenir_vehicule_detail(vehicule_id)
        if not vehicule:
            messagebox.showerror(t("Erreur"), t("Véhicule introuvable."))
            return

        deja_vendu = vehicule.get("statut_stock") == "Vendu"
        cout_revient = float(vehicule.get("cout_revient") or 0.0)
        achat = float(vehicule.get("somme_brute") or 0.0)
        reparations = float(vehicule.get("total_reparations") or 0.0)

        win = tk.Toplevel(self)
        win.title(
            f"{'Modifier la vente' if deja_vendu else 'Vendre'} — "
            f"{vehicule['marque']} {vehicule['modele']} (#{vehicule_id})"
        )
        win.geometry("560x570")
        win.transient(self)
        win.grab_set()

        frame = ttk.Frame(win, padding=16)
        frame.pack(fill="both", expand=True)

        tk.Label(
            frame,
            text=(
                f"Coût de revient : {self._fmt_montant(achat)} € (achat) "
                f"+ {self._fmt_montant(reparations)} € (réparations) "
                f"= {self._fmt_montant(cout_revient)} €"
            ),
            bg="#f1f5f9",
            fg="#0f172a",
            anchor="w",
            padx=10,
            pady=6,
            font=("Segoe UI", 9, "bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="we", pady=(0, 12))

        ttk.Label(frame, text=t("Date de vente *")).grid(row=1, column=0, sticky="w", pady=4)
        ent_date = ttk.Entry(frame, width=32)
        ent_date.insert(0, vehicule.get("date_vente") or date.today().isoformat())
        ent_date.grid(row=1, column=1, pady=4, sticky="we")

        ttk.Label(frame, text=t("Nom vendeur (Faustin Kouadio Automobile)")).grid(row=2, column=0, sticky="w", pady=4)
        ent_vendeur = ttk.Entry(frame, width=32)
        ent_vendeur.insert(0, vehicule.get("achete_par") or "FAUSTIN KOUADIO AUTOMOBILE")
        ent_vendeur.grid(row=2, column=1, pady=4, sticky="we")

        ttk.Label(frame, text=t("Nom et prénom acheteur *")).grid(row=3, column=0, sticky="w", pady=4)
        ent_nom = ttk.Entry(frame, width=32)
        ent_nom.insert(
            0,
            vehicule.get("acheteur_nom_prenom") or vehicule.get("client_nom") or "",
        )
        ent_nom.grid(row=3, column=1, pady=4, sticky="we")

        ttk.Label(frame, text=t("Téléphone acheteur *")).grid(row=4, column=0, sticky="w", pady=4)
        ent_tel = ttk.Entry(frame, width=32)
        ent_tel.insert(
            0,
            vehicule.get("acheteur_telephone") or vehicule.get("client_tel") or "",
        )
        ent_tel.grid(row=4, column=1, pady=4, sticky="we")

        ttk.Label(frame, text=t("Adresse acheteur *")).grid(row=5, column=0, sticky="w", pady=4)
        ent_adr = ttk.Entry(frame, width=32)
        ent_adr.insert(
            0,
            vehicule.get("acheteur_adresse") or vehicule.get("client_adr") or "",
        )
        ent_adr.grid(row=5, column=1, pady=4, sticky="we")

        ttk.Label(frame, text=t("Somme payée (€) *")).grid(row=6, column=0, sticky="w", pady=4)
        ent_somme = ttk.Entry(frame, width=32)
        ent_somme.insert(0, f"{float(vehicule.get('somme_payee') or 0.0):.2f}")
        ent_somme.grid(row=6, column=1, pady=4, sticky="we")

        ttk.Label(frame, text=t("Prix total vente (€)")).grid(row=7, column=0, sticky="w", pady=4)
        ent_total = ttk.Entry(frame, width=32)
        prix_initial = float(vehicule.get("prix_vente_total") or vehicule.get("somme_payee") or 0.0)
        ent_total.insert(0, f"{prix_initial:.2f}")
        ent_total.grid(row=7, column=1, pady=4, sticky="we")

        ttk.Label(frame, text=t("Type de règlement *")).grid(row=8, column=0, sticky="w", pady=4)
        cmb_type = ttk.Combobox(frame, values=[t("Paiement total"), t("Acompte")], state="readonly", width=30)
        raw_type = vehicule.get("type_reglement_vente") or "Total"
        cmb_type.set(t("Paiement total") if raw_type in ("Total", "Paiement total") else (t("Acompte") if raw_type == "Acompte" else t(raw_type)))
        cmb_type.grid(row=8, column=1, pady=4, sticky="we")

        ttk.Label(frame, text=t("Mode de paiement *")).grid(row=9, column=0, sticky="w", pady=4)
        cmb_mode = ttk.Combobox(
            frame,
            values=[t("Virement"), t("Espèces"), t("Chèque"), t("Carte bancaire"), t("Autre")],
            state="readonly",
            width=30,
        )
        cmb_mode.set(vehicule.get("mode_paiement_vente") or "Virement")
        cmb_mode.grid(row=9, column=1, pady=4, sticky="we")

        lbl_solde = tk.Label(
            frame,
            text=t(""),
            bg="#f8fafc",
            fg="#0f172a",
            anchor="w",
            padx=10,
            pady=6,
            font=("Segoe UI", 9, "bold"),
        )
        lbl_solde.grid(row=10, column=0, columnspan=2, sticky="we", pady=(8, 2))

        def maj_solde(*_args):
            total = self._parse_numero(ent_total.get(), "du prix total", silencieux=True)
            paye = self._parse_numero(ent_somme.get(), "de la somme payée", silencieux=True)
            if total <= 0.0:
                total = paye
            reste = max(total - paye, 0.0) if total > 0 else 0.0
            marge = total - cout_revient if total > 0 else 0.0
            couleur = "#991b1b" if (reste > 0.009 or marge < -0.009) else "#047857"
            lbl_solde.config(
                text=(
                    f"Reste à payer : {self._fmt_montant(reste)} €"
                    f"   |   Marge estimée : {self._fmt_montant(marge, signe=True)} €"
                ),
                fg=couleur,
            )

        ent_somme.bind("<KeyRelease>", maj_solde)
        ent_total.bind("<KeyRelease>", maj_solde)
        cmb_type.bind("<<ComboboxSelected>>", maj_solde)
        maj_solde()

        def payer_le_solde():
            total = self._parse_numero(ent_total.get(), "du prix total", silencieux=True)
            ent_somme.delete(0, "end")
            ent_somme.insert(0, f"{total:.2f}")
            maj_solde()

        def fermer():
            try:
                win.grab_release()
            except tk.TclError:
                pass
            win.destroy()

        def valider_vente():
            nom = ent_nom.get().strip()
            tel = ent_tel.get().strip()
            adresse = ent_adr.get().strip()
            if not nom or not tel or not adresse:
                messagebox.showwarning(
                    "Champs requis",
                    "Renseignez le nom, le téléphone et l'adresse de l'acheteur.",
                )
                return

            try:
                date_vente = self._normaliser_date(ent_date.get(), "la date de vente", obligatoire=True)
                somme_payee = self._parse_numero(ent_somme.get(), "de la somme payée")
                prix_total = self._parse_numero(ent_total.get(), "du prix total")
                if prix_total <= 0.0:
                    prix_total = somme_payee
                if prix_total <= 0.0:
                    raise ValueError("Le prix total de vente doit être supérieur à 0.")
                if somme_payee > prix_total + 0.009:
                    raise ValueError("La somme payée ne peut pas dépasser le prix total.")
                if cmb_type.get() == "Total" and somme_payee + 0.009 < prix_total:
                    raise ValueError(
                        "Un règlement « Total » doit être payé intégralement. "
                        "Choisissez « Acompte » pour enregistrer un paiement partiel."
                    )
            except ValueError as exc:
                messagebox.showerror(t("Valeurs invalides"), str(exc))
                return

            try:
                with db.get_connection() as conn:
                    conn.execute(
                        "UPDATE vehicules SET achete_par = ? WHERE id = ?",
                        (ent_vendeur.get().strip() or "FAUSTIN KOUADIO AUTOMOBILE", vehicule_id),
                    )
                    conn.commit()

                db.enregistrer_vente_vehicule(
                    vehicule_id,
                    {
                        "date_vente": date_vente,
                        "acheteur_nom_prenom": nom,
                        "acheteur_telephone": tel,
                        "acheteur_adresse": adresse,
                        "prix_vente_total": prix_total,
                        "somme_payee": somme_payee,
                        "type_reglement_vente": cmb_type.get(),
                        "mode_paiement_vente": cmb_mode.get(),
                    },
                )
            except ValueError as exc:
                messagebox.showerror(t("Vente impossible"), str(exc))
                return
            except Exception as exc:
                messagebox.showerror(t("Erreur"), t("Impossible d'enregistrer la vente : {err}", err=exc))
                return

            fermer()
            self.refresh()
            if self.on_data_change:
                self.on_data_change()
            reste = max(prix_total - somme_payee, 0.0)
            messagebox.showinfo(
                "Vente enregistrée",
                (
                    f"Véhicule #{vehicule_id} vendu à {nom}.\n"
                    f"Prix total : {self._fmt_montant(prix_total)} €\n"
                    f"Payé : {self._fmt_montant(somme_payee)} €\n"
                    f"Reste à payer : {self._fmt_montant(reste)} €"
                ),
            )

        btn_box = ttk.Frame(frame)
        btn_box.grid(row=11, column=0, columnspan=2, pady=(14, 0), sticky="we")
        ttk.Button(btn_box, text=t("Valider la vente"), command=valider_vente).pack(side="left", padx=4)
        ttk.Button(btn_box, text=t("Payer le solde"), command=payer_le_solde).pack(side="left", padx=4)
        ttk.Button(btn_box, text=t("Annuler"), command=fermer).pack(side="right", padx=4)

        frame.columnconfigure(1, weight=1)

    def choisir_photos(self):
        fichiers = filedialog.askopenfilenames(
            title="Sélectionner des photos du véhicule",
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg *.gif *.webp"),
                ("Tous les fichiers", "*.*"),
            ],
        )
        if not fichiers:
            return
        extensions_ok = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
        ignores = []
        for source in fichiers:
            chemin = Path(source)
            if not chemin.exists():
                continue
            if chemin.suffix.lower() not in extensions_ok:
                ignores.append(chemin.name)
                continue
            nom_unique = f"{uuid.uuid4().hex[:10]}_{chemin.name}"
            destination = db.PHOTOS_DIR / nom_unique
            shutil.copy2(chemin, destination)
            if nom_unique not in self.photos_selectionnees:
                self.photos_selectionnees.append(nom_unique)
        self._maj_photos_label()
        if ignores:
            messagebox.showwarning(
                t("Fichiers ignorés"), t("Ces fichiers ne sont pas des images prises en charge :\n"),
                "Ces fichiers ne sont pas des images prises en charge :\n"
                + "\n".join(ignores[:10]),
            )

    def _recharger_clients(self):
        client_id_actuel = self.clients_map.get(self.cmb_client.get())
        clients = db.lister_clients()
        self.clients_map = {"(Aucun client)": None}
        for client in clients:
            self.clients_map[f"{client['nom']} (#{client['id']})"] = client["id"]
        self.cmb_client["values"] = list(self.clients_map.keys())

        libelle = next(
            (nom for nom, ident in self.clients_map.items() if ident == client_id_actuel),
            None,
        )
        if libelle:
            self.cmb_client.set(libelle)
        elif not self.cmb_client.get():
            self.cmb_client.current(0)

    def changer_statut(self, nouveau_statut):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez un véhicule."))
            return
        vehicule_id = int(self.tree.item(selection[0], "values")[0])
        data = db.obtenir_vehicule_detail(vehicule_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Véhicule introuvable."))
            return

        if nouveau_statut == "En stock" and data.get("statut_stock") == "Vendu":
            if not messagebox.askyesno(
                t("Annuler la vente"), t("Ce véhicule est vendu. Le remettre en stock effacera les informations "),
                "Ce véhicule est vendu. Le remettre en stock effacera les informations "
                "d'acheteur, de prix et de règlement. Continuer ?",
            ):
                return
            db.annuler_vente_vehicule(vehicule_id)
        elif data.get("statut_stock") == nouveau_statut:
            messagebox.showinfo(t("Statut"), t("Le véhicule est déjà « {statut} ».", statut=nouveau_statut))
            return
        else:
            db.basculer_statut_stock(vehicule_id, nouveau_statut)

        self.refresh()
        if self.on_data_change:
            self.on_data_change()

    def supprimer(self):
        selection = self.tree.selection()
        if not selection:
            messagebox.showinfo(t("Sélection"), t("Sélectionnez un véhicule à supprimer."))
            return
        vehicule_id = int(self.tree.item(selection[0], "values")[0])
        data = db.obtenir_vehicule_detail(vehicule_id)
        if not data:
            messagebox.showerror(t("Erreur"), t("Véhicule introuvable."))
            return

        details = (
            t("Véhicule #{id} — {marque} {modele}", id=vehicule_id, marque=data.get('marque') or '', modele=data.get('modele') or '') + "\n"
            + t("VIN : {vin}", vin=data.get('num_chassis') or '-') + "\n"
            + t("Achat : {achat} € | Réparations : {rep} € | Coût de revient : {cout} €",
                achat=self._fmt_montant(data.get('somme_brute')),
                rep=self._fmt_montant(data.get('total_reparations')),
                cout=self._fmt_montant(data.get('cout_revient'))) + "\n\n"
            + t("Les {n} réparation(s) et les photos associées seront également supprimées.", n=data.get('nb_reparations') or 0)
            + "\n\n" + t("Confirmer la suppression ?")
        )
        if not messagebox.askyesno(t("Confirmation"), details):
            return

        db.supprimer_vehicule(vehicule_id)
        if self.vehicule_en_edition == vehicule_id:
            self._reinitialiser_formulaire()
        self.refresh()
        if self.on_data_change:
            self.on_data_change()

    def refresh(self):
        selection_id = None
        if self.tree.selection():
            selection_id = str(self.tree.item(self.tree.selection()[0], "values")[0])

        self._recharger_clients()
        for row in self.tree.get_children():
            self.tree.delete(row)

        filtre = self._status_db(self.cmb_filtre_stock.get())
        if filtre == t("Tous"):
            filtre = "Tous"
        # map translated Tous
        if self.cmb_filtre_stock.get() == t("Tous"):
            filtre = "Tous"
        for vehicule in db.lister_vehicules(self.ent_search.get(), filtre):
            statut = vehicule["statut_stock"] or "En stock"
            achat = float(vehicule["somme_brute"] or 0.0)
            reparations = float(vehicule["total_reparations"] or 0.0)
            cout = float(vehicule["cout_revient"] or (achat + reparations))
            somme_payee = float(vehicule["somme_payee"] or 0.0)
            prix_vente = float(vehicule["prix_vente_total"] or 0.0)
            if prix_vente <= 0.0:
                prix_vente = somme_payee
            reste = max(prix_vente - somme_payee, 0.0) if prix_vente > 0.0 else 0.0
            marge = float(vehicule["marge"] or 0.0)

            if statut == "Vendu":
                if prix_vente <= 0.0:
                    tag = "vendu_incomplet"
                elif marge < -0.009:
                    tag = "vendu_perte"
                elif reste > 0.009:
                    tag = "vendu_acompte"
                else:
                    tag = "vendu_ok"
            else:
                tag = "stock"

            self.tree.insert(
                "",
                "end",
                iid=str(vehicule["id"]),
                tags=(tag,),
                values=(
                    vehicule["id"],
                    statut,
                    vehicule["immatriculation"] or "-",
                    vehicule["num_chassis"] or "-",
                    vehicule["marque"] or "-",
                    vehicule["modele"] or "-",
                    vehicule["achete_par"] or "-",
                    self._fmt_montant(achat),
                    self._fmt_montant(reparations),
                    self._fmt_montant(cout),
                    self._fmt_montant(prix_vente) if statut == "Vendu" else "-",
                    self._fmt_montant(marge, signe=True) if statut == "Vendu" else "-",
                    vehicule["acheteur_nom_prenom"] or "-",
                    vehicule["date_achat"] or "",
                ),
            )

        if selection_id and self.tree.exists(selection_id):
            self.tree.selection_set(selection_id)

        resume = db.resume_parc()
        self.lbl_stat_stock.config(text=str(resume["nb_stock"]))
        self.lbl_stat_achat.config(text=f"{self._fmt_montant(resume['achat_stock'])} €")
        self.lbl_stat_rep.config(text=f"{self._fmt_montant(resume['reparations_stock'])} €")
        self.lbl_stat_cout.config(text=f"{self._fmt_montant(resume['cout_stock'])} €")
        self.lbl_stat_marge.config(
            text=f"{self._fmt_montant(resume['marge_vendus'], signe=True)} €",
            fg="#047857" if resume["marge_vendus"] >= -0.009 else "#b91c1c",
        )
        self._sur_selection()
        if self.vehicule_en_edition:
            detail = db.obtenir_vehicule_detail(self.vehicule_en_edition)
            if detail:
                self._reparations_edition = float(detail.get("total_reparations") or 0.0)
                self._prix_vente_edition = float(
                    detail.get("prix_vente_effectif") or 0.0
                )
                statut_db = detail.get("statut_stock") or "En stock"
                self.cmb_statut_stock["values"] = (
                    ["En stock", "Vendu"] if statut_db == "Vendu" else ["En stock"]
                )
                self._set_combo(self.cmb_statut_stock, statut_db)
                if statut_db == "Vendu":
                    libelle_client = next(
                        (
                            nom
                            for nom, ident in self.clients_map.items()
                            if ident == detail.get("client_id")
                        ),
                        "(Aucun client)",
                    )
                    self._set_combo(self.cmb_client, libelle_client)
                elif detail.get("client_id") is None:
                    self._set_combo(self.cmb_client, "(Aucun client)")
                self.cmb_client.config(
                    state="disabled" if statut_db == "Vendu" else "readonly"
                )
                self._maj_resume_cout()
            else:
                self._reinitialiser_formulaire(supprimer_photos=False)
