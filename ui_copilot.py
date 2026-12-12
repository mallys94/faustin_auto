import json
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
import urllib.request

import database as db
from i18n import t, get_language

SETTINGS = Path(__file__).resolve().parent / "settings.json"

def _load_ai():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    ai = data.get("ai") if isinstance(data, dict) else {}
    if not isinstance(ai, dict):
        ai = {}
    return {
        "endpoint": ai.get("endpoint") or "https://api.openai.com/v1",
        "model": ai.get("model") or "gpt-4o-mini",
        "apiKey": ai.get("apiKey") or "",
        "enabled": bool(ai.get("enabled")),
    }

def _save_ai(ai):
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data["ai"] = ai
    SETTINGS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _fmt(v):
    try:
        n = float(v or 0)
    except Exception:
        n = 0.0
    return f"{n:,.2f}".replace(",", " ").replace(".", ",") + " EUR"


def _snapshot():
    d = db.donnees_tableau_de_bord()
    lines = [
        f"Vehicles: {d['vehicules']} (stock {d['en_stock']}, sold {d['vendus']})",
        f"Purchases: {_fmt(d['depenses_achat'])}",
        f"Repairs: {_fmt(d['depenses_reparations'])}",
        f"Sales revenue: {_fmt(d['ca_ventes'])}",
        f"Sold margin: {_fmt(d['marge_vehicules_vendus'])}",
        f"Net result: {_fmt(d['resultat_net'])}",
        f"Net cash: {_fmt(d['tresorerie_nette'])}",
        f"Stock value: {_fmt(d['valeur_stock'])}",
        f"Remaining to collect: {_fmt(d['reste_a_percevoir'])}",
        "",
        "Vehicles:",
    ]
    for v in db.lister_vehicules()[:25]:
        rep = db.total_reparations_pour_vehicule(int(v["id"]))
        cout = float(v.get("somme_brute") or 0) + float(rep or 0)
        lines.append(f"- #{v['id']} {v.get('marque','')} {v.get('modele','')} {v.get('annee') or ''} | {v.get('statut_stock')} | achat {_fmt(v.get('somme_brute'))} | reparations {_fmt(rep)} | cout {_fmt(cout)}")
    lines.append("")
    lines.append("Interventions:")
    for i in db.lister_interventions()[:25]:
        lines.append(f"- {i.get('date_intervention')} {i.get('marque','')} {i.get('modele','')}: {i.get('description')} {_fmt(i.get('montant'))} ({i.get('statut')})")
    return "\n".join(lines)


def _local_answer(question: str) -> str:
    q = question.lower()
    d = db.donnees_tableau_de_bord()
    if any(k in q for k in ["résum", "resume", "bilan", "situation", "activité", "activite", "zusammen"]):
        return (
            f"Situation garage:\n"
            f"- Stock: {d['en_stock']} véhicule(s), valeur {_fmt(d['valeur_stock'])}\n"
            f"- Vendus: {d['vendus']}, CA {_fmt(d['ca_ventes'])}\n"
            f"- Marge vendus: {_fmt(d['marge_vehicules_vendus'])}\n"
            f"- Résultat net: {_fmt(d['resultat_net'])}\n"
            f"- Reste à percevoir: {_fmt(d['reste_a_percevoir'])}"
        )
    if any(k in q for k in ["stock", "lager", "disponible"]):
        stock = [v for v in db.lister_vehicules() if v.get("statut_stock") == "En stock"]
        if not stock:
            return "Aucun véhicule en stock."
        return "Véhicules en stock:\n" + "\n".join([f"- {v.get('marque','')} {v.get('modele','')} ({v.get('annee') or ''}) {v.get('immatriculation') or v.get('num_chassis') or ''}" for v in stock[:20]])
    if any(k in q for k in ["reste", "percevoir", "impay", "offen"]):
        ventes = [dict(v) for v in d.get("ventes_recentes", [])]
        pending = []
        for v in ventes:
            total = float(v.get("prix_vente_effectif") or v.get("prix_vente_total") or v.get("somme_payee") or 0)
            paye = float(v.get("somme_payee") or 0)
            reste = max(total - paye, 0)
            if reste > 0.009:
                pending.append(f"- {v.get('marque','')} {v.get('modele','')}: reste {_fmt(reste)} ({v.get('acheteur_nom_prenom') or 'acheteur ?'})")
        return ("Reste à percevoir: " + _fmt(d['reste_a_percevoir']) + "\n" + "\n".join(pending)) if pending else "Aucun reste à percevoir."
    if any(k in q for k in ["répar", "repar", "atelier", "werkstatt"]):
        reps = [i for i in db.lister_interventions() if i.get("statut") != "Facturé"]
        if not reps:
            return "Aucune intervention en attente."
        return "Interventions à suivre:\n" + "\n".join([f"- {i.get('marque','')} {i.get('modele','')}: {i.get('description')} ({i.get('statut')})" for i in reps[:20]])
    if any(k in q for k in ["marge", "bénéf", "benef", "résultat", "resultat", "gewinn"]):
        return f"Marge vendus: {_fmt(d['marge_vehicules_vendus'])}\nFactures atelier: {_fmt(d['ca_interventions_facture'])}\nRésultat net: {_fmt(d['resultat_net'])}\nTrésorerie nette: {_fmt(d['tresorerie_nette'])}"
    return (
        f"Résumé: {d['en_stock']} en stock ({_fmt(d['valeur_stock'])}), {d['vendus']} vendus, résultat net {_fmt(d['resultat_net'])}, reste {_fmt(d['reste_a_percevoir'])}.\n"
        "Mode local: posez des questions sur stock, ventes, marges, reste à percevoir, réparations. Configurez une clé API pour des réponses IA."
    )


class CopilotTab(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=12)
        self.messages = []  # dict role/content
        self._build_ui()
        self._add_assistant(self._welcome())

    def _welcome(self):
        d = db.donnees_tableau_de_bord()
        if get_language() == "de":
            return f"Hallo Faustin. Ich bin Ihr Copilot.\n- {d['en_stock']} Fahrzeug(e) auf Lager\n- {d['vendus']} verkauft\n- Offene Forderungen: {_fmt(d['reste_a_percevoir'])}\n\nFragen Sie mich nach Bestand, Verkaeufen, Marge oder Werkstatt."
        return f"Bonjour Faustin. Je suis votre copilote.\n- {d['en_stock']} véhicule(s) en stock\n- {d['vendus']} vendu(s)\n- Reste à percevoir: {_fmt(d['reste_a_percevoir'])}\n\nPosez-moi une question sur le stock, les ventes, la marge ou l'atelier."

    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0, 8))
        ttk.Label(top, text=t("Assistant IA") + " / Copilot", font=("Segoe UI", 12, "bold")).pack(side="left")
        ttk.Button(top, text=t("Nouveau / Vider"), command=self._clear).pack(side="right")

        settings = ttk.LabelFrame(self, text="API (OpenAI-compatible / Copilot gateway)", padding=8)
        settings.pack(fill="x", pady=(0, 8))
        ai = _load_ai()
        ttk.Label(settings, text="Endpoint").grid(row=0, column=0, sticky="w")
        self.ent_endpoint = ttk.Entry(settings, width=42)
        self.ent_endpoint.insert(0, ai["endpoint"])
        self.ent_endpoint.grid(row=0, column=1, sticky="we", padx=4, pady=2)
        ttk.Label(settings, text="Model").grid(row=0, column=2, sticky="w")
        self.ent_model = ttk.Entry(settings, width=20)
        self.ent_model.insert(0, ai["model"])
        self.ent_model.grid(row=0, column=3, sticky="we", padx=4, pady=2)
        ttk.Label(settings, text="API key").grid(row=1, column=0, sticky="w")
        self.ent_key = ttk.Entry(settings, width=42, show="*")
        self.ent_key.insert(0, ai["apiKey"])
        self.ent_key.grid(row=1, column=1, sticky="we", padx=4, pady=2)
        self.var_enabled = tk.BooleanVar(value=ai["enabled"])
        ttk.Checkbutton(settings, text="Enable API (sinon mode local)", variable=self.var_enabled).grid(row=1, column=2, sticky="w", padx=4)
        ttk.Button(settings, text=t("Enregistrer"), command=self._save).grid(row=1, column=3, sticky="e", padx=4)
        settings.columnconfigure(1, weight=1)
        settings.columnconfigure(3, weight=1)

        self.txt = tk.Text(self, wrap="word", height=22, font=("Segoe UI", 10), bg="#f8fafc")
        self.txt.pack(fill="both", expand=True)
        self.txt.config(state="disabled")

        quick = ttk.Frame(self)
        quick.pack(fill="x", pady=(8, 4))
        for label in ["Résume mon activité", "Quels véhicules sont en stock ?", "Quel est mon reste à percevoir ?", "Quelles réparations sont en cours ?"]:
            ttk.Button(quick, text=label, command=lambda l=label: self._send(l)).pack(side="left", padx=(0, 4))

        bottom = ttk.Frame(self)
        bottom.pack(fill="x")
        self.ent_msg = ttk.Entry(bottom)
        self.ent_msg.pack(side="left", fill="x", expand=True)
        self.ent_msg.bind("<Return>", lambda _e: self._send(self.ent_msg.get()))
        ttk.Button(bottom, text="Envoyer / Senden", command=lambda: self._send(self.ent_msg.get())).pack(side="left", padx=(6, 0))

        self.lbl_status = ttk.Label(self, text="Mode local actif (sans clé API)." if not ai["enabled"] or not ai["apiKey"] else f"API: {ai['model']}", foreground="#475569")
        self.lbl_status.pack(anchor="w", pady=(4, 0))

    def _save(self):
        ai = {"endpoint": self.ent_endpoint.get().strip() or "https://api.openai.com/v1", "model": self.ent_model.get().strip() or "gpt-4o-mini", "apiKey": self.ent_key.get().strip(), "enabled": bool(self.var_enabled.get())}
        _save_ai(ai)
        self.lbl_status.config(text=(f"API: {ai['model']}" if ai['enabled'] and ai['apiKey'] else "Mode local actif (sans clé API)."))

    def _clear(self):
        self.messages = []
        self.txt.config(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.config(state="disabled")
        self._add_assistant(self._welcome())

    def _add(self, role, content):
        self.txt.config(state="normal")
        prefix = "Vous" if role == "user" else "Copilot"
        self.txt.insert("end", f"{prefix}:\n{content}\n\n")
        self.txt.see("end")
        self.txt.config(state="disabled")

    def _add_assistant(self, content):
        self.messages.append({"role": "assistant", "content": content})
        self._add("assistant", content)

    def _send(self, text):
        text = (text or "").strip()
        if not text:
            return
        self.ent_msg.delete(0, "end")
        self.messages.append({"role": "user", "content": text})
        self._add("user", text)
        ai = {"endpoint": self.ent_endpoint.get().strip() or "https://api.openai.com/v1", "model": self.ent_model.get().strip() or "gpt-4o-mini", "apiKey": self.ent_key.get().strip(), "enabled": bool(self.var_enabled.get())}
        if not ai["enabled"] or not ai["apiKey"]:
            answer = _local_answer(text)
            self.messages.append({"role": "assistant", "content": answer})
            self._add("assistant", answer)
            return
        self.lbl_status.config(text="...")
        threading.Thread(target=self._call_api, args=(ai, list(self.messages)), daemon=True).start()

    def _call_api(self, ai, messages):
        try:
            payload = {
                "model": ai["model"],
                "temperature": 0.3,
                "messages": [
                    {"role": "system", "content": "Tu es le copilote de Faustin Kouadio Automobile, garage PME. Reponds en francais ou allemand selon la question, de facon concise et chiffree. Utilise uniquement ces donnees:\n" + _snapshot()},
                ] + messages[-10:],
            }
            req = urllib.request.Request(
                ai["endpoint"].rstrip("/") + "/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {ai['apiKey']}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            answer = raw["choices"][0]["message"]["content"]
        except Exception as e:
            answer = f"Erreur API: {e}\n\nRéponse locale:\n{_local_answer(messages[-1]['content'])}"
        self.after(0, lambda: self._finish_api(answer, ai))

    def _finish_api(self, answer, ai):
        self.messages.append({"role": "assistant", "content": answer})
        self._add("assistant", answer)
        self.lbl_status.config(text=f"API: {ai['model']}")

    def refresh(self):
        pass
