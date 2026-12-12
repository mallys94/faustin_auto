import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from datetime import date
from pathlib import Path
import database as db

from i18n import t, get_language

try:
    from fpdf import FPDF
    HAS_FPDF = True
except ImportError:
    FPDF = None
    HAS_FPDF = False
class DashboardTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=12)
        self._derniere_data = None
        self._build_ui()
        self.refresh()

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
        }
        return mapping.get(value, value)

    @staticmethod
    def _texte_pdf(texte):
        if texte is None:
            texte = ""
        texte = str(texte)
        remplacements = {"€": "EUR", "—": "-", "–": "-", "«": '"', "»": '"', "’": "'", "…": "...", "°": "o"}
        for src, dst in remplacements.items():
            texte = texte.replace(src, dst)
        return texte.encode("latin-1", errors="replace").decode("latin-1")

    def _build_ui(self):
        cards_top = ttk.Frame(self)
        cards_top.pack(fill="x", pady=(0, 8))

        self.lbl_achat = self._creer_carte(cards_top, "Achats de véhicules", "#1d4ed8", 0)
        self.lbl_repar = self._creer_carte(cards_top, "Réparations / Atelier", "#b45309", 1)
        self.lbl_ventes = self._creer_carte(cards_top, "CA ventes (prix convenus)", "#047857", 2)
        self.lbl_solde = self._creer_carte(cards_top, "Résultat net (marge + atelier)", "#0f172a", 3)

        info_bar = ttk.LabelFrame(self, text=t("Trésorerie, stock et règlements"), padding=8)
        info_bar.pack(fill="x", pady=(0, 10))

        self.lbl_detail_reglements = ttk.Label(info_bar, text="", foreground="#334155")
        self.lbl_detail_reglements.pack(side="left")

        self.lbl_parc = ttk.Label(info_bar, text=t("Parc : 0 (En stock : 0 | Vendus : 0)"))
        self.lbl_parc.pack(side="right")

        charts_frame = ttk.Frame(self)
        charts_frame.pack(fill="x", pady=(0, 10))

        box_left = ttk.LabelFrame(
            charts_frame,
            text=t("Analyse financière (dépenses, chiffre d'affaires et atelier)"),
            padding=8,
        )
        box_left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.canvas_fin = tk.Canvas(
            box_left,
            height=195,
            bg="#ffffff",
            highlightthickness=1,
            highlightbackground="#e5e7eb",
        )
        self.canvas_fin.pack(fill="both", expand=True)
        self.canvas_fin.bind("<Configure>", lambda _e: self._dessiner_graphiques())

        box_right = ttk.LabelFrame(
            charts_frame, text=t("Parc, valeur du stock et reste à percevoir"), padding=8
        )
        box_right.pack(side="right", fill="both", expand=True, padx=(6, 0))
        self.canvas_parc = tk.Canvas(
            box_right,
            height=195,
            bg="#ffffff",
            highlightthickness=1,
            highlightbackground="#e5e7eb",
        )
        self.canvas_parc.pack(fill="both", expand=True)
        self.canvas_parc.bind("<Configure>", lambda _e: self._dessiner_graphiques())

        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(0, 8))
        ttk.Button(actions, text=t("Exporter tableau de bord (PDF)"), command=self.exporter_pdf_dashboard).pack(side="left")

        ventes_box = ttk.LabelFrame(
            self,
            text=(
                "Suivi des ventes — coût de revient, marge, acompte et reste à payer "
                "(rouge = vente à perte, orange = non soldé)"
            ),
            padding=8,
        )
        ventes_box.pack(fill="both", expand=True)

        colonnes = (
            "id",
            "date_vente",
            "vehicule",
            "acheteur",
            "telephone",
            "prix_total",
            "acompte_paye",
            "reste_a_payer",
            "cout_revient",
            "marge",
            "etat_paiement",
            "mode_paiement",
        )
        self.tree_ventes = ttk.Treeview(ventes_box, columns=colonnes, show="headings", height=8)
        entetes = [
            ("id", t("ID"), 40),
            ("date_vente", t("Date vente"), 90),
            ("vehicule", t("Véhicule / VIN"), 175),
            ("acheteur", t("Acheteur"), 145),
            ("telephone", t("Téléphone"), 105),
            ("prix_total", t("Prix total (€)"), 100),
            ("acompte_paye", t("Payé / Acompte (€)"), 125),
            ("reste_a_payer", t("Reste (€)"), 100),
            ("cout_revient", t("Coût revient (€)"), 115),
            ("marge", t("Marge (€)"), 95),
            ("etat_paiement", t("État règlement"), 185),
            ("mode_paiement", t("Mode"), 90),
        ]
        for col, titre, largeur in entetes:
            self.tree_ventes.heading(col, text=titre)
            self.tree_ventes.column(
                col, width=largeur, anchor="e" if "(€)" in titre else "w"
            )

        self.tree_ventes.tag_configure(
            "impaye_partiel",
            background="#fffbeb",
            foreground="#92400e",
        )
        self.tree_ventes.tag_configure(
            "perte",
            background="#fee2e2",
            foreground="#991b1b",
        )
        self.tree_ventes.tag_configure(
            "solde_ok",
            background="#ecfdf5",
            foreground="#065f46",
        )
        self.tree_ventes.pack(fill="both", expand=True)

    @staticmethod
    def _creer_carte(parent, titre, couleur, col_index):
        box = tk.Frame(
            parent,
            bg="#ffffff",
            highlightbackground="#d1d5db",
            highlightthickness=1,
            padx=12,
            pady=8,
        )
        box.grid(row=0, column=col_index, sticky="nsew", padx=(0 if col_index == 0 else 6, 0))
        parent.columnconfigure(col_index, weight=1)
        tk.Label(box, text=titre, bg="#ffffff", fg="#4b5563", font=("Segoe UI", 9)).pack(anchor="w")
        lbl_val = tk.Label(box, text=t("0,00 €"), bg="#ffffff", fg=couleur, font=("Segoe UI", 13, "bold"))
        lbl_val.pack(anchor="w", pady=(2, 0))
        return lbl_val

    @staticmethod
    def _fmt(valeur, signe=False):
        try:
            nombre = float(valeur or 0.0)
        except (TypeError, ValueError):
            nombre = 0.0
        texte = f"{nombre:+,.2f}" if signe else f"{nombre:,.2f}"
        return texte.replace(",", " ").replace(".", ",")

    def _dessiner_graphiques(self):
        d = self._derniere_data
        if not d:
            return

        c1 = self.canvas_fin
        c1.delete("all")
        w1 = max(c1.winfo_width(), 340)
        h1 = max(c1.winfo_height(), 170)

        postes = [
            ("Achats véhicules", d["depenses_achat"], "#2563eb"),
            ("Réparations", d["depenses_reparations"], "#d97706"),
            ("CA ventes", d["ca_ventes"], "#059669"),
            ("Factures atelier", d["ca_interventions_facture"], "#0d9488"),
        ]
        max_val = max([p[1] for p in postes] + [1.0])
        marge_g = 125
        marge_d = 95
        barre_max = max(w1 - marge_g - marge_d, 40)
        espace = (h1 - 24) / len(postes)

        for idx, (libelle, val, coul) in enumerate(postes):
            y0 = 12 + idx * espace + 4
            y1 = 12 + (idx + 1) * espace - 6
            longueur = (val / max_val) * barre_max
            c1.create_text(10, (y0 + y1) / 2, text=libelle, anchor="w", font=("Segoe UI", 9), fill="#111827")
            c1.create_rectangle(marge_g, y0, marge_g + max(longueur, 2), y1, fill=coul, outline="")
            c1.create_text(
                marge_g + max(longueur, 2) + 6,
                (y0 + y1) / 2,
                text=f"{val:.0f} €",
                anchor="w",
                font=("Segoe UI", 9, "bold"),
                fill="#111827",
            )

        c2 = self.canvas_parc
        c2.delete("all")
        w2 = max(c2.winfo_width(), 340)
        h2 = max(c2.winfo_height(), 170)

        indicateurs = [
            ("En stock (nb)", float(d["en_stock"]), "#3b82f6"),
            ("Vendus (nb)", float(d["vendus"]), "#10b981"),
            ("Valeur du stock (€)", d["valeur_stock"], "#7c3aed"),
            ("Reste à percevoir (€)", d["reste_a_percevoir"], "#dc2626"),
        ]
        max_v2 = max([p[1] for p in indicateurs] + [1.0])
        marge_g2 = 135
        marge_d2 = 95
        barre_max2 = max(w2 - marge_g2 - marge_d2, 40)
        espace2 = (h2 - 24) / len(indicateurs)

        for idx, (libelle, val, coul) in enumerate(indicateurs):
            y0 = 12 + idx * espace2 + 4
            y1 = 12 + (idx + 1) * espace2 - 6
            longueur = (val / max_v2) * barre_max2
            c2.create_text(10, (y0 + y1) / 2, text=libelle, anchor="w", font=("Segoe UI", 9), fill="#111827")
            c2.create_rectangle(marge_g2, y0, marge_g2 + max(longueur, 2), y1, fill=coul, outline="")
            txt_val = f"{int(val)}" if "(nb)" in libelle else f"{val:.0f} €"
            c2.create_text(
                marge_g2 + max(longueur, 2) + 6,
                (y0 + y1) / 2,
                text=txt_val,
                anchor="w",
                font=("Segoe UI", 9, "bold"),
                fill="#111827",
            )

    def refresh(self):
        d = db.donnees_tableau_de_bord()
        self._derniere_data = d

        self.lbl_achat.config(text=f"{self._fmt(d['depenses_achat'])} €")
        self.lbl_repar.config(text=f"{self._fmt(d['depenses_reparations'])} €")
        self.lbl_ventes.config(text=f"{self._fmt(d['ca_ventes'])} €")

        solde = d["resultat_net"]
        coul_solde = "#047857" if solde >= 0 else "#dc2626"
        self.lbl_solde.config(text=f"{self._fmt(solde, signe=True)} €", fg=coul_solde)

        for row in self.tree_ventes.get_children():
            self.tree_ventes.delete(row)

        for v in d["ventes_recentes"]:
            row_dict = dict(v)
            ident = row_dict.get("immatriculation") or row_dict.get("num_chassis") or ""
            somme_payee = float(row_dict.get("somme_payee") or 0.0)
            prix_total = float(row_dict.get("prix_vente_effectif") or row_dict.get("prix_vente_total") or 0.0)
            if prix_total <= 0.0:
                prix_total = somme_payee
            cout_revient = float(row_dict.get("cout_revient") or 0.0)
            marge = prix_total - cout_revient if prix_total > 0.0 else 0.0
            reste = max(prix_total - somme_payee, 0.0) if prix_total > 0.0 else 0.0

            if prix_total <= 0.0:
                etat_txt = t("VENTE INCOMPLÈTE (prix non renseigné)")
                tag = "impaye_partiel"
            elif marge < -0.009:
                etat_txt = t("VENTE À PERTE ({montant} €)", montant=self._fmt(marge, signe=True))
                tag = "perte"
            elif reste > 0.009:
                etat_txt = t("NON SOLDÉ (Acompte {paye} € / Reste {reste} €)", paye=self._fmt(somme_payee), reste=self._fmt(reste))
                tag = "impaye_partiel"
            else:
                etat_txt = "Payé en totalité"
                tag = "solde_ok"

            self.tree_ventes.insert(
                "",
                "end",
                tags=(tag,),
                values=(
                    row_dict["id"],
                    row_dict.get("date_vente") or "",
                    f"{row_dict.get('marque') or ''} {row_dict.get('modele') or ''} ({ident})",
                    row_dict.get("acheteur_nom_prenom") or "",
                    row_dict.get("acheteur_telephone") or "",
                    self._fmt(prix_total) if prix_total > 0.0 else "-",
                    self._fmt(somme_payee),
                    self._fmt(reste),
                    self._fmt(cout_revient),
                    self._fmt(marge, signe=True) if prix_total > 0.0 else "-",
                    etat_txt,
                    row_dict.get("mode_paiement_vente") or "",
                ),
            )

        self.lbl_detail_reglements.config(
            text=(
                f"Trésorerie nette : {self._fmt(d['tresorerie_nette'], signe=True)} €   |   "
                f"Valeur du stock : {self._fmt(d['valeur_stock'])} €   |   "
                f"Reste à percevoir : {self._fmt(d['reste_a_percevoir'])} €   |   "
                f"Factures atelier : {self._fmt(d['ca_interventions_facture'])} €"
            )
        )
        self.lbl_parc.config(
            text=(
                f"Parc : {d['vehicules']} (En stock : {d['en_stock']} | Vendus : {d['vendus']})"
                f"   |   Marge véhicules vendus : {self._fmt(d['marge_vehicules_vendus'], signe=True)} €"
            )
        )

        self._dessiner_graphiques()

    def exporter_pdf_dashboard(self):
        d = self._derniere_data or db.donnees_tableau_de_bord()
        if not HAS_FPDF:
            messagebox.showerror("PDF", "Le module fpdf2 n'est pas installé. Exécutez : pip install -r requirements.txt")
            return
        nom_defaut = f"faustin_kouadio_auto_dashboard_{date.today().isoformat()}.pdf"
        chemin = filedialog.asksaveasfilename(title="Exporter le tableau de bord (PDF)", initialfile=nom_defaut, defaultextension=".pdf", filetypes=[("Fichier PDF", "*.pdf")])
        if not chemin:
            return
        path = Path(chemin)
        if path.suffix.lower() != ".pdf":
            path = path.with_suffix(".pdf")
        try:
            self._ecrire_dashboard_pdf(path, d)
        except Exception as e:
            messagebox.showerror("PDF", f"Impossible d'enregistrer le PDF : {e}")
            return
        messagebox.showinfo("PDF", f"Le tableau de bord a été exporté :\n{path}")

    def _ecrire_dashboard_pdf(self, path: Path, d: dict):
        pdf = FPDF(orientation="P", unit="mm", format="A4")
        pdf.set_margins(10, 10, 10)
        pdf.set_auto_page_break(auto=True, margin=12)
        pdf.add_page()

        # Header
        pdf.set_fill_color(15, 23, 42)
        pdf.rect(10, 10, 190, 22, style="F")
        pdf.set_xy(14, 13)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 15)
        pdf.cell(120, 8, self._texte_pdf("FAUSTIN KOUADIO AUTOMOBILE"), ln=0)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(70, 8, self._texte_pdf(f"{self._pdf_t('Date', 'Datum')} : {date.today().isoformat()}"), ln=1, align="R")
        pdf.set_xy(14, 21)
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(203, 213, 225)
        pdf.cell(0, 6, self._texte_pdf(self._pdf_t("Tableau de bord — Achats, Ventes, Stock, Réparations", "Dashboard — Einkauf, Verkauf, Bestand, Reparaturen")), ln=1)
        pdf.set_text_color(17, 24, 39)
        pdf.set_y(36)

        def section(title):
            pdf.set_fill_color(226, 232, 240)
            pdf.set_font("Helvetica", "B", 10)
            pdf.cell(0, 7, self._texte_pdf(f"  {title}"), ln=1, fill=True)
            pdf.ln(1)

        def row(label, value, bold=False):
            pdf.set_font("Helvetica", "B" if bold else "", 9)
            pdf.cell(120, 6, self._texte_pdf(label), border=1)
            pdf.cell(70, 6, self._texte_pdf(value), border=1, ln=1, align="R")

        section(self._pdf_t("Résumé financier", "Finanzuebersicht"))
        row(self._pdf_t("Achats véhicules", "Fahrzeugkaeufe"), f"{self._fmt(d['depenses_achat'])} EUR")
        row(self._pdf_t("Réparations / Atelier", "Reparaturen / Werkstatt"), f"{self._fmt(d['depenses_reparations'])} EUR")
        row(self._pdf_t("CA ventes (prix convenus)", "Umsatz Verkaeufe (vereinbart)"), f"{self._fmt(d['ca_ventes'])} EUR")
        row(self._pdf_t("Factures atelier", "Werkstattrechnungen"), f"{self._fmt(d['ca_interventions_facture'])} EUR")
        row(self._pdf_t("Marge véhicules vendus", "Marge verkaufte Fahrzeuge"), f"{self._fmt(d['marge_vehicules_vendus'], signe=True)} EUR")
        row(self._pdf_t("Résultat net", "Nettoergebnis"), f"{self._fmt(d['resultat_net'], signe=True)} EUR", True)
        row(self._pdf_t("Trésorerie nette", "Netto-Kasse"), f"{self._fmt(d['tresorerie_nette'], signe=True)} EUR")
        row(self._pdf_t("Valeur du stock", "Bestandswert"), f"{self._fmt(d['valeur_stock'])} EUR")
        row(self._pdf_t("Reste à percevoir", "Offene Forderungen"), f"{self._fmt(d['reste_a_percevoir'])} EUR")
        pdf.ln(2)

        section(self._pdf_t("Parc véhicules", "Fahrzeugbestand"))
        row(self._pdf_t("Total véhicules", "Fahrzeuge gesamt"), str(d["vehicules"]))
        row(self._pdf_t("En stock", "Auf Lager"), str(d["en_stock"]))
        row(self._pdf_t("Vendus", "Verkauft"), str(d["vendus"]))
        pdf.ln(2)

        section(self._pdf_t("Véhicules en stock", "Fahrzeuge auf Lager"))
        stock = [v for v in db.lister_vehicules() if (v.get("statut_stock") or "") == "En stock"]
        if not stock:
            pdf.set_font("Helvetica", "", 9)
            pdf.cell(0, 6, self._texte_pdf(self._pdf_t("Aucun véhicule en stock.", "Kein Fahrzeug auf Lager.")), ln=1)
        else:
            pdf.set_font("Helvetica", "B", 8)
            for w, label in [(10, "ID"), (45, self._pdf_t("Véhicule", "Fahrzeug")), (35, self._pdf_t("Immat/VIN", "Kennz./VIN")), (20, self._pdf_t("Achat", "Kauf")), (20, self._pdf_t("Répar.", "Repar.")), (20, self._pdf_t("Coût", "Kosten")), (20, self._pdf_t("Date", "Datum")), (20, self._pdf_t("Statut", "Status"))]:
                pdf.cell(w, 6, self._texte_pdf(label), border=1, fill=True)
            pdf.ln()
            pdf.set_font("Helvetica", "", 7)
            for v in stock:
                vid = int(v["id"])
                rep = float(db.total_reparations_pour_vehicule(vid) or 0.0)
                achat = float(v.get("somme_brute") or 0.0)
                cout = achat + rep
                nom = f"{v.get('marque') or ''} {v.get('modele') or ''}".strip()
                ident = v.get("immatriculation") or v.get("num_chassis") or "-"
                vals = [str(vid), nom[:24], ident[:18], f"{achat:.0f}", f"{rep:.0f}", f"{cout:.0f}", (v.get("date_achat") or "-")[:10], self._pdf_t("En stock", "Auf Lager")]
                for w, val in zip([10,45,35,20,20,20,20,20], vals):
                    pdf.cell(w, 5, self._texte_pdf(val), border=1)
                pdf.ln()
        pdf.ln(2)

        section(self._pdf_t("Ventes / Règlements", "Verkaeufe / Zahlungen"))
        ventes = d.get("ventes_recentes", [])
        if not ventes:
            pdf.set_font("Helvetica", "", 9)
            pdf.cell(0, 6, self._texte_pdf(self._pdf_t("Aucune vente.", "Kein Verkauf.")), ln=1)
        else:
            pdf.set_font("Helvetica", "B", 7)
            for w, label in [(8,"ID"),(20,self._pdf_t("Date","Datum")),(34,self._pdf_t("Véhicule","Fahrzeug")),(30,self._pdf_t("Acheteur","Kaeufer")),(18,self._pdf_t("Total","Gesamt")),(18,self._pdf_t("Payé","Bezahlt")),(18,self._pdf_t("Reste","Rest")),(18,self._pdf_t("Coût","Kosten")),(16,self._pdf_t("Marge","Marge")),(10,self._pdf_t("St.","St."))]:
                pdf.cell(w, 6, self._texte_pdf(label), border=1, fill=True)
            pdf.ln()
            pdf.set_font("Helvetica", "", 6.5)
            for v in ventes:
                rowd = dict(v)
                ident = rowd.get("immatriculation") or rowd.get("num_chassis") or ""
                somme_payee = float(rowd.get("somme_payee") or 0.0)
                prix_total = float(rowd.get("prix_vente_effectif") or rowd.get("prix_vente_total") or 0.0)
                if prix_total <= 0.0: prix_total = somme_payee
                cout_revient = float(rowd.get("cout_revient") or 0.0)
                marge = prix_total - cout_revient if prix_total > 0.0 else 0.0
                reste = max(prix_total - somme_payee, 0.0) if prix_total > 0.0 else 0.0
                st = "OK" if reste <= 0.009 and prix_total > 0 else ("PART" if prix_total > 0 else "-")
                nom = f"{rowd.get('marque') or ''} {rowd.get('modele') or ''}".strip()
                vals = [str(rowd.get('id','')), (rowd.get('date_vente') or '')[:10], nom[:20], (rowd.get('acheteur_nom_prenom') or '-')[:17], f"{prix_total:.0f}", f"{somme_payee:.0f}", f"{reste:.0f}", f"{cout_revient:.0f}", f"{marge:+.0f}", st]
                for w, val in zip([8,20,34,30,18,18,18,18,16,10], vals):
                    pdf.cell(w, 5, self._texte_pdf(val), border=1)
                pdf.ln()
        pdf.ln(2)

        section(self._pdf_t("Réparations / Atelier", "Reparaturen / Werkstatt"))
        reps = db.lister_interventions()
        if not reps:
            pdf.set_font("Helvetica", "", 9)
            pdf.cell(0, 6, self._texte_pdf(self._pdf_t("Aucune réparation.", "Keine Reparatur.")), ln=1)
        else:
            pdf.set_font("Helvetica", "B", 7)
            for w, label in [(10,"ID"),(22,self._pdf_t("Date","Datum")),(45,self._pdf_t("Véhicule","Fahrzeug")),(63,self._pdf_t("Description","Beschreibung")),(20,self._pdf_t("Montant","Betrag")),(30,self._pdf_t("Statut","Status"))]:
                pdf.cell(w, 6, self._texte_pdf(label), border=1, fill=True)
            pdf.ln()
            pdf.set_font("Helvetica", "", 7)
            for r in reps[:60]:
                nom = f"{r.get('marque') or ''} {r.get('modele') or ''}".strip()
                vals = [str(r.get('id','')), (r.get('date_intervention') or '')[:10], nom[:24], (r.get('description') or '-')[:38], f"{float(r.get('montant') or 0):.0f} EUR", self._pdf_val(r.get('statut') or '-')]
                for w, val in zip([10,22,45,63,20,30], vals):
                    pdf.cell(w, 5, self._texte_pdf(val), border=1)
                pdf.ln()

        pdf.output(str(path))
