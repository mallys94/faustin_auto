from datetime import date
import hashlib
import hmac
import json
import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "garage_pme.db"
PHOTOS_DIR = BASE_DIR / "photos_vehicules"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


PRIX_VENTE_EFFECTIF_SQL = (
    "CASE WHEN COALESCE(v.prix_vente_total, 0.0) > 0 "
    "THEN v.prix_vente_total ELSE COALESCE(v.somme_payee, 0.0) END"
)
REPARATIONS_JOIN_SQL = (
    "LEFT JOIN ("
    "SELECT vehicule_id, SUM(montant) AS total_reparations "
    "FROM interventions GROUP BY vehicule_id"
    ") r ON r.vehicule_id = v.id"
)


def _texte(donnees, cle):
    return (donnees.get(cle) or "").strip()


def _nombre(donnees, cle, defaut=0.0):
    valeur = donnees.get(cle, defaut)
    if valeur in (None, ""):
        valeur = defaut
    try:
        return round(float(str(valeur).replace(",", ".")), 2)
    except (TypeError, ValueError):
        return round(float(defaut), 2)


def _entier(donnees, cle, defaut=0):
    valeur = donnees.get(cle, defaut)
    if valeur in (None, ""):
        valeur = defaut
    try:
        return int(float(str(valeur).replace(",", ".")))
    except (TypeError, ValueError):
        return int(defaut)


def _photos_json(donnees):
    photos = donnees.get("photos")
    if photos is None:
        return None
    if isinstance(photos, str):
        try:
            photos = json.loads(photos)
        except (TypeError, ValueError):
            photos = [photos]
    if not isinstance(photos, (list, tuple, set)):
        photos = [photos]
    propres = []
    for nom in photos:
        nom = Path(str(nom)).name
        if nom and nom not in propres:
            propres.append(nom)
    return json.dumps(propres, ensure_ascii=False)


def _hash_mot_de_passe(mot_de_passe: str, sel: str | None = None) -> str:
    if sel is None:
        sel = os.urandom(16).hex()
    digest = hashlib.sha256(f"{sel}:{mot_de_passe}".encode("utf-8")).hexdigest()
    return f"{sel}${digest}"


def _verifier_mot_de_passe(mot_de_passe: str, stocke: str) -> bool:
    if not stocke or "$" not in stocke:
        return False
    sel, attendu = stocke.split("$", 1)
    calcule = hashlib.sha256(f"{sel}:{mot_de_passe}".encode("utf-8")).hexdigest()
    return hmac.compare_digest(calcule, attendu)


def verifier_connexion(nom_utilisateur: str, mot_de_passe: str) -> bool:
    nom = (nom_utilisateur or "").strip()
    if not nom or not mot_de_passe:
        return False
    with get_connection() as conn:
        row = conn.execute(
            "SELECT mot_de_passe_hash FROM utilisateurs WHERE nom_utilisateur = ?",
            (nom,),
        ).fetchone()
        if not row:
            return False
        return _verifier_mot_de_passe(mot_de_passe, row["mot_de_passe_hash"])


def _migre_vehicules_si_necessaire(conn):
    colonnes_existantes = {
        row["name"] for row in conn.execute("PRAGMA table_info(vehicules);").fetchall()
    }
    nouvelles_colonnes = {
        "client_id": "INTEGER REFERENCES clients(id) ON DELETE SET NULL",
        "date_achat": "TEXT",
        "date_acquisition": "TEXT",
        "immatriculation": "TEXT",
        "num_chassis": "TEXT",
        "marque": "TEXT",
        "modele": "TEXT",
        "annee": "INTEGER",
        "type_vehicule": "TEXT",
        "origine": "TEXT",
        "vendeur_coords": "TEXT",
        "achete_par": "TEXT",
        "lieu_achat": "TEXT",
        "somme_brute": "REAL NOT NULL DEFAULT 0.0",
        "kilometrage": "INTEGER DEFAULT 0",
        "mode_paiement": "TEXT",
        "carburant": "TEXT",
        "boite": "TEXT",
        "couleur_ext": "TEXT",
        "couleur_int": "TEXT",
        "etat": "TEXT",
        "materiel_int": "TEXT",
        "equipements": "TEXT",
        "description": "TEXT",
        "nb_proprietaires_precedents": "INTEGER DEFAULT 0",
        "puissance_cv": "INTEGER DEFAULT 0",
        "nb_places": "INTEGER DEFAULT 0",
        "statut_stock": "TEXT NOT NULL DEFAULT 'En stock'",
        "photos_json": "TEXT NOT NULL DEFAULT '[]'",
        "date_vente": "TEXT",
        "acheteur_nom_prenom": "TEXT",
        "acheteur_adresse": "TEXT",
        "acheteur_telephone": "TEXT",
        "prix_vente_total": "REAL NOT NULL DEFAULT 0.0",
        "somme_payee": "REAL NOT NULL DEFAULT 0.0",
        "type_reglement_vente": "TEXT",
        "mode_paiement_vente": "TEXT",
    }
    for col, definition in nouvelles_colonnes.items():
        if col not in colonnes_existantes:
            conn.execute(f"ALTER TABLE vehicules ADD COLUMN {col} {definition};")


def init_db():
    PHOTOS_DIR.mkdir(exist_ok=True)
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS utilisateurs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom_utilisateur TEXT NOT NULL UNIQUE,
                mot_de_passe_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'admin'
            );
        """)
        existing_admin = conn.execute(
            "SELECT id, role FROM utilisateurs WHERE nom_utilisateur = 'admin'"
        ).fetchone()
        if not existing_admin:
            conn.execute(
                "INSERT INTO utilisateurs (nom_utilisateur, mot_de_passe_hash, role) VALUES (?, ?, ?)",
                ("admin", _hash_mot_de_passe("admin123"), "admin"),
            )
        elif existing_admin["role"] == "admin123":
            # Réparation : ancienne insertion avec mot de passe et rôle inversés.
            conn.execute(
                "UPDATE utilisateurs SET mot_de_passe_hash = ?, role = 'admin' WHERE id = ?",
                (_hash_mot_de_passe("admin123"), existing_admin["id"]),
            )

        conn.execute("""
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom TEXT NOT NULL,
                telephone TEXT NOT NULL,
                email TEXT,
                adresse TEXT
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS vehicules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id INTEGER,
                date_achat TEXT,
                date_acquisition TEXT,
                immatriculation TEXT,
                num_chassis TEXT UNIQUE,
                marque TEXT NOT NULL,
                modele TEXT NOT NULL,
                annee INTEGER,
                type_vehicule TEXT,
                origine TEXT,
                vendeur_coords TEXT,
                achete_par TEXT,
                lieu_achat TEXT,
                somme_brute REAL NOT NULL DEFAULT 0.0,
                kilometrage INTEGER DEFAULT 0,
                mode_paiement TEXT,
                carburant TEXT,
                boite TEXT,
                couleur_ext TEXT,
                couleur_int TEXT,
                etat TEXT,
                materiel_int TEXT,
                equipements TEXT,
                description TEXT,
                nb_proprietaires_precedents INTEGER DEFAULT 0,
                puissance_cv INTEGER DEFAULT 0,
                nb_places INTEGER DEFAULT 0,
                statut_stock TEXT NOT NULL DEFAULT 'En stock',
                photos_json TEXT NOT NULL DEFAULT '[]',
                date_vente TEXT,
                acheteur_nom_prenom TEXT,
                acheteur_adresse TEXT,
                acheteur_telephone TEXT,
                prix_vente_total REAL NOT NULL DEFAULT 0.0,
                somme_payee REAL NOT NULL DEFAULT 0.0,
                type_reglement_vente TEXT,
                mode_paiement_vente TEXT,
                FOREIGN KEY (client_id) REFERENCES clients(id) ON DELETE SET NULL
            );
        """)
        _migre_vehicules_si_necessaire(conn)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS interventions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vehicule_id INTEGER NOT NULL,
                date_intervention TEXT NOT NULL,
                description TEXT NOT NULL,
                montant REAL NOT NULL DEFAULT 0.0,
                statut TEXT NOT NULL DEFAULT 'En cours',
                FOREIGN KEY (vehicule_id) REFERENCES vehicules(id) ON DELETE CASCADE
            );
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_vehicules_statut ON vehicules(statut_stock);"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_vehicules_chassis "
            "ON vehicules(num_chassis) WHERE num_chassis IS NOT NULL;"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_interventions_vehicule "
            "ON interventions(vehicule_id);"
        )
        conn.commit()


def ajouter_client(nom, telephone, email="", adresse=""):
    nom = (nom or "").strip()
    telephone = (telephone or "").strip()
    if not nom or not telephone:
        raise ValueError("Le nom et le téléphone du client sont obligatoires.")
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO clients (nom, telephone, email, adresse) VALUES (?, ?, ?, ?)",
            (nom, telephone, (email or "").strip(), (adresse or "").strip()),
        )
        conn.commit()


def lister_clients(recherche=""):
    with get_connection() as conn:
        if recherche.strip():
            motif = f"%{recherche.strip()}%"
            return conn.execute(
                """
                SELECT * FROM clients
                WHERE nom LIKE ?
                   OR telephone LIKE ?
                   OR COALESCE(email, '') LIKE ?
                   OR COALESCE(adresse, '') LIKE ?
                ORDER BY nom
                """,
                (motif, motif, motif, motif),
            ).fetchall()
        return conn.execute("SELECT * FROM clients ORDER BY nom").fetchall()


def mettre_a_jour_client(client_id, nom, telephone, email="", adresse=""):
    nom = (nom or "").strip()
    telephone = (telephone or "").strip()
    if not nom or not telephone:
        raise ValueError("Le nom et le téléphone du client sont obligatoires.")
    with get_connection() as conn:
        curseur = conn.execute(
            """
            UPDATE clients
            SET nom = ?, telephone = ?, email = ?, adresse = ?
            WHERE id = ?
            """,
            (nom, telephone, (email or "").strip(), (adresse or "").strip(), int(client_id)),
        )
        if curseur.rowcount == 0:
            raise ValueError("Client introuvable.")
        conn.commit()
        return int(client_id)


def supprimer_client(client_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM clients WHERE id = ?", (client_id,))
        conn.commit()


def _valeurs_vehicule(donnees: dict) -> dict:
    """Normalise les champs d'une fiche véhicule (insertion et modification)."""
    statut = _texte(donnees, "statut_stock") or "En stock"
    if statut not in ("En stock", "Vendu"):
        statut = "En stock"

    annee = donnees.get("annee")
    annee = _entier(donnees, "annee", 0) if annee not in (None, "") else None

    valeurs = {
        "client_id": donnees.get("client_id"),
        "date_achat": _texte(donnees, "date_achat"),
        "date_acquisition": _texte(donnees, "date_acquisition"),
        "immatriculation": _texte(donnees, "immatriculation").upper() or None,
        "num_chassis": _texte(donnees, "num_chassis").upper(),
        "marque": _texte(donnees, "marque"),
        "modele": _texte(donnees, "modele"),
        "annee": annee,
        "type_vehicule": _texte(donnees, "type_vehicule"),
        "origine": _texte(donnees, "origine"),
        "vendeur_coords": _texte(donnees, "vendeur_coords"),
        "achete_par": _texte(donnees, "achete_par"),
        "lieu_achat": _texte(donnees, "lieu_achat"),
        "somme_brute": _nombre(donnees, "somme_brute"),
        "kilometrage": max(_entier(donnees, "kilometrage"), 0),
        "mode_paiement": _texte(donnees, "mode_paiement"),
        "carburant": _texte(donnees, "carburant"),
        "boite": _texte(donnees, "boite"),
        "couleur_ext": _texte(donnees, "couleur_ext"),
        "couleur_int": _texte(donnees, "couleur_int"),
        "etat": _texte(donnees, "etat"),
        "materiel_int": _texte(donnees, "materiel_int"),
        "equipements": _texte(donnees, "equipements"),
        "description": _texte(donnees, "description"),
        "nb_proprietaires_precedents": max(_entier(donnees, "nb_proprietaires_precedents"), 0),
        "puissance_cv": max(_entier(donnees, "puissance_cv"), 0),
        "nb_places": max(_entier(donnees, "nb_places"), 0),
        "statut_stock": statut,
    }
    if valeurs["somme_brute"] < 0:
        raise ValueError("Le prix d'achat ne peut pas être négatif.")
    if valeurs["annee"] is not None and not (1900 <= valeurs["annee"] <= date.today().year + 1):
        raise ValueError(
            f"L'année doit être comprise entre 1900 et {date.today().year + 1}."
        )
    return valeurs


def obtenir_vehicule_par_chassis(num_chassis: str, exclure_id: int | None = None):
    """Retrouve un véhicule déjà enregistré à partir de son VIN."""
    chassis = (num_chassis or "").strip().upper()
    if not chassis:
        return None
    with get_connection() as conn:
        requete = (
            "SELECT * FROM vehicules "
            "WHERE UPPER(TRIM(num_chassis)) = ? "
        )
        params = [chassis]
        if exclure_id is not None:
            requete += "AND id <> ? "
            params.append(int(exclure_id))
        requete += "LIMIT 1"
        return conn.execute(requete, params).fetchone()


def ajouter_vehicule_complet(donnees: dict):
    valeurs = _valeurs_vehicule(donnees)
    if not valeurs["num_chassis"]:
        raise ValueError("Le numéro de châssis (VIN) est obligatoire.")
    if not valeurs["marque"] or not valeurs["modele"]:
        raise ValueError("La marque et le modèle sont obligatoires.")

    photos_str = _photos_json(donnees) or "[]"
    colonnes = list(valeurs.keys()) + ["photos_json"]
    placeholders = ", ".join("?" for _ in colonnes)
    with get_connection() as conn:
        curseur = conn.execute(
            f"INSERT INTO vehicules ({', '.join(colonnes)}) VALUES ({placeholders})",
            list(valeurs.values()) + [photos_str],
        )
        conn.commit()
        return curseur.lastrowid


def mettre_a_jour_vehicule_complet(vehicule_id: int, donnees: dict):
    """Met à jour une fiche existante sans toucher aux informations de vente."""
    valeurs = _valeurs_vehicule(donnees)
    if not valeurs["num_chassis"]:
        raise ValueError("Le numéro de châssis (VIN) est obligatoire.")
    if not valeurs["marque"] or not valeurs["modele"]:
        raise ValueError("La marque et le modèle sont obligatoires.")

    affectations = [f"{colonne} = ?" for colonne in valeurs]
    params = list(valeurs.values())
    photos_str = _photos_json(donnees)
    if photos_str is not None:
        affectations.append("photos_json = ?")
        params.append(photos_str)
    params.append(int(vehicule_id))

    with get_connection() as conn:
        existe = conn.execute(
            "SELECT id FROM vehicules WHERE id = ?", (int(vehicule_id),)
        ).fetchone()
        if not existe:
            raise ValueError("Véhicule introuvable.")
        conn.execute(
            f"UPDATE vehicules SET {', '.join(affectations)} WHERE id = ?",
            params,
        )
        conn.commit()
        return int(vehicule_id)


def enregistrer_vente_vehicule(vehicule_id: int, vente: dict):
    """Enregistre ou modifie une vente. La modification d'une vente existante est autorisée."""
    somme_payee = _nombre(vente, "somme_payee")
    prix_total = _nombre(vente, "prix_vente_total", somme_payee)
    if prix_total <= 0:
        prix_total = somme_payee
    if prix_total <= 0:
        raise ValueError("Le prix total de vente doit être supérieur à 0.")
    nom_acheteur = _texte(vente, "acheteur_nom_prenom")
    tel_acheteur = _texte(vente, "acheteur_telephone")
    adr_acheteur = _texte(vente, "acheteur_adresse")
    email_acheteur = _texte(vente, "acheteur_email")

    if not nom_acheteur:
        raise ValueError("Le nom de l'acheteur est obligatoire.")
    if somme_payee < 0 or prix_total < 0:
        raise ValueError("Les montants de vente ne peuvent pas être négatifs.")
    if somme_payee > prix_total + 0.009:
        raise ValueError(
            "La somme payée ne peut pas dépasser le prix total de vente."
        )

    type_reglement = _texte(vente, "type_reglement_vente") or "Total"
    if type_reglement not in ("Total", "Acompte"):
        type_reglement = "Total"
    if type_reglement == "Total" and somme_payee + 0.009 < prix_total:
        raise ValueError(
            "Un règlement de type « Total » doit être payé intégralement. "
            "Choisissez « Acompte » pour un paiement partiel."
        )
    mode_paiement = _texte(vente, "mode_paiement_vente") or "Virement"

    with get_connection() as conn:
        vehicule = conn.execute(
            "SELECT id, statut_stock FROM vehicules WHERE id = ?", (int(vehicule_id),)
        ).fetchone()
        if not vehicule:
            raise ValueError("Véhicule introuvable.")

        client_id = None
        existant = conn.execute(
            """
            SELECT id
            FROM clients
            WHERE LOWER(TRIM(nom)) = LOWER(TRIM(?))
              AND (
                    (? != '' AND TRIM(telephone) = TRIM(?))
                    OR (? = '' AND (telephone IS NULL OR TRIM(telephone) = ''))
                  )
            LIMIT 1
            """,
            (nom_acheteur, tel_acheteur, tel_acheteur, tel_acheteur),
        ).fetchone()

        if existant:
            client_id = existant["id"]
            conn.execute(
                """
                UPDATE clients
                SET telephone = CASE WHEN ? != '' THEN ? ELSE telephone END,
                    email = CASE WHEN ? != '' THEN ? ELSE email END,
                    adresse = CASE WHEN ? != '' THEN ? ELSE adresse END
                WHERE id = ?
                """,
                (
                    tel_acheteur,
                    tel_acheteur,
                    email_acheteur,
                    email_acheteur,
                    adr_acheteur,
                    adr_acheteur,
                    client_id,
                ),
            )
        else:
            curseur = conn.execute(
                """
                INSERT INTO clients (nom, telephone, email, adresse)
                VALUES (?, ?, ?, ?)
                """,
                (nom_acheteur, tel_acheteur or "-", email_acheteur, adr_acheteur),
            )
            client_id = curseur.lastrowid

        date_vente = _texte(vente, "date_vente") or date.today().isoformat()
        conn.execute(
            """
            UPDATE vehicules
            SET statut_stock = 'Vendu',
                client_id = COALESCE(?, client_id),
                date_vente = ?,
                acheteur_nom_prenom = ?,
                acheteur_adresse = ?,
                acheteur_telephone = ?,
                prix_vente_total = ?,
                somme_payee = ?,
                type_reglement_vente = ?,
                mode_paiement_vente = ?
            WHERE id = ?
            """,
            (
                client_id,
                date_vente,
                nom_acheteur,
                adr_acheteur,
                tel_acheteur,
                prix_total,
                somme_payee,
                type_reglement,
                mode_paiement,
                int(vehicule_id),
            ),
        )
        conn.commit()
        return int(vehicule_id)


def annuler_vente_vehicule(vehicule_id: int):
    """Remet un véhicule en stock et efface les informations de vente."""
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE vehicules
            SET statut_stock = 'En stock',
                client_id = NULL,
                date_vente = NULL,
                acheteur_nom_prenom = NULL,
                acheteur_adresse = NULL,
                acheteur_telephone = NULL,
                prix_vente_total = 0.0,
                somme_payee = 0.0,
                type_reglement_vente = NULL,
                mode_paiement_vente = NULL
            WHERE id = ?
            """,
            (int(vehicule_id),),
        )
        conn.commit()


def lister_vehicules(recherche="", filtre_statut="Tous"):
    with get_connection() as conn:
        base_sql = f"""
            SELECT v.*, c.nom AS client_nom,
                   COALESCE(r.total_reparations, 0.0) AS total_reparations,
                   COALESCE(v.somme_brute, 0.0) + COALESCE(r.total_reparations, 0.0) AS cout_revient,
                   CASE
                       WHEN v.statut_stock = 'Vendu' THEN
                           {PRIX_VENTE_EFFECTIF_SQL}
                           - (COALESCE(v.somme_brute, 0.0) + COALESCE(r.total_reparations, 0.0))
                       ELSE 0.0
                   END AS marge
            FROM vehicules v
            LEFT JOIN clients c ON v.client_id = c.id
            {REPARATIONS_JOIN_SQL}
            WHERE 1=1
        """
        params = []
        if filtre_statut and filtre_statut != "Tous":
            base_sql += " AND v.statut_stock = ?"
            params.append(filtre_statut)

        if recherche.strip():
            motif = f"%{recherche.strip()}%"
            base_sql += """
                AND (
                    COALESCE(v.immatriculation, '') LIKE ?
                    OR COALESCE(v.num_chassis, '') LIKE ?
                    OR v.marque LIKE ?
                    OR v.modele LIKE ?
                    OR COALESCE(v.achete_par, '') LIKE ?
                    OR COALESCE(v.lieu_achat, '') LIKE ?
                    OR COALESCE(v.acheteur_nom_prenom, '') LIKE ?
                    OR COALESCE(c.nom, '') LIKE ?
                )
            """
            params.extend([motif] * 8)

        base_sql += " ORDER BY v.id DESC"
        return conn.execute(base_sql, params).fetchall()


def obtenir_vehicule_detail(vehicule_id: int):
    with get_connection() as conn:
        vehicule = conn.execute(
            """
            SELECT v.*, c.nom AS client_nom, c.telephone AS client_tel,
                   c.email AS client_email, c.adresse AS client_adr
            FROM vehicules v
            LEFT JOIN clients c ON v.client_id = c.id
            WHERE v.id = ?
            """,
            (vehicule_id,),
        ).fetchone()
        if not vehicule:
            return None

        reparations_row = conn.execute(
            """
            SELECT COALESCE(SUM(montant), 0.0) AS total_rep,
                   COUNT(*) AS nb_reparations
            FROM interventions WHERE vehicule_id = ?
            """,
            (vehicule_id,),
        ).fetchone()
        total_reparations = float(reparations_row["total_rep"]) if reparations_row else 0.0
        nb_reparations = int(reparations_row["nb_reparations"]) if reparations_row else 0

        data = dict(vehicule)
        data["total_reparations"] = total_reparations
        data["nb_reparations"] = nb_reparations
        data["cout_revient"] = float(data.get("somme_brute") or 0.0) + total_reparations

        prix_total = float(data.get("prix_vente_total") or 0.0)
        somme_payee = float(data.get("somme_payee") or 0.0)
        if prix_total <= 0.0:
            prix_total = somme_payee
        data["prix_vente_effectif"] = prix_total
        data["reste_a_payer"] = (
            max(prix_total - somme_payee, 0.0) if prix_total > 0.0 else 0.0
        )
        data["marge"] = (
            prix_total - data["cout_revient"]
            if (data.get("statut_stock") == "Vendu" and prix_total > 0.0)
            else 0.0
        )
        data["marge_pct"] = (
            (data["marge"] / data["cout_revient"] * 100.0)
            if data["cout_revient"] > 0.0 and data.get("statut_stock") == "Vendu"
            else 0.0
        )
        return data


def resume_parc():
    """Indicateurs consolidés du stock : achats, réparations et coût de revient."""
    with get_connection() as conn:
        row = conn.execute(
            f"""
            SELECT
                COALESCE(SUM(CASE WHEN v.statut_stock = 'En stock' THEN 1 ELSE 0 END), 0) AS nb_stock,
                COALESCE(SUM(CASE WHEN v.statut_stock = 'Vendu' THEN 1 ELSE 0 END), 0) AS nb_vendus,
                COALESCE(SUM(CASE WHEN v.statut_stock = 'En stock' THEN v.somme_brute ELSE 0 END), 0) AS achat_stock,
                COALESCE(SUM(CASE WHEN v.statut_stock = 'En stock' THEN COALESCE(r.total_reparations, 0.0) ELSE 0 END), 0) AS reparations_stock,
                COALESCE(SUM(CASE WHEN v.statut_stock = 'En stock' THEN COALESCE(v.somme_brute, 0.0) + COALESCE(r.total_reparations, 0.0) ELSE 0 END), 0) AS cout_stock,
                COALESCE(SUM(CASE WHEN v.statut_stock = 'Vendu' THEN COALESCE(v.somme_brute, 0.0) + COALESCE(r.total_reparations, 0.0) ELSE 0 END), 0) AS cout_vendus,
                COALESCE(SUM(CASE WHEN v.statut_stock = 'Vendu' THEN {PRIX_VENTE_EFFECTIF_SQL} ELSE 0 END), 0) AS ca_ventes
            FROM vehicules v
            {REPARATIONS_JOIN_SQL}
            """
        ).fetchone()
    data = dict(row)
    for cle in (
        "achat_stock",
        "reparations_stock",
        "cout_stock",
        "cout_vendus",
        "ca_ventes",
    ):
        data[cle] = float(data[cle] or 0.0)
    data["nb_stock"] = int(data["nb_stock"] or 0)
    data["nb_vendus"] = int(data["nb_vendus"] or 0)
    data["marge_vendus"] = data["ca_ventes"] - data["cout_vendus"]
    return data


def basculer_statut_stock(vehicule_id, nouveau_statut):
    if nouveau_statut not in ("En stock", "Vendu"):
        raise ValueError("Statut de stock invalide.")
    with get_connection() as conn:
        conn.execute(
            "UPDATE vehicules SET statut_stock = ? WHERE id = ?",
            (nouveau_statut, vehicule_id),
        )
        conn.commit()


def supprimer_vehicule(vehicule_id):
    """Supprime le véhicule, ses interventions (cascade) et ses photos."""
    photos = []
    with get_connection() as conn:
        row = conn.execute(
            "SELECT photos_json FROM vehicules WHERE id = ?", (vehicule_id,)
        ).fetchone()
        if not row:
            return False
        try:
            photos = json.loads(row["photos_json"] or "[]")
        except (TypeError, ValueError):
            photos = []
        conn.execute("DELETE FROM vehicules WHERE id = ?", (vehicule_id,))
        conn.commit()

    for nom in photos:
        chemin = PHOTOS_DIR / Path(str(nom)).name
        try:
            if chemin.is_file():
                chemin.unlink()
        except OSError:
            pass
    return True


def _statut_intervention(statut):
    statut = str(statut or "En cours").strip()
    return statut if statut in ("En cours", "Terminé", "Facturé") else "En cours"


def ajouter_intervention(vehicule_id, date_intervention, description, montant, statut="En cours"):
    montant = _nombre({"montant": montant}, "montant")
    if not str(description or "").strip():
        raise ValueError("La description de la réparation est obligatoire.")
    if montant < 0:
        raise ValueError("Le montant de la réparation ne peut pas être négatif.")
    statut = _statut_intervention(statut)
    with get_connection() as conn:
        existant = conn.execute(
            "SELECT id FROM vehicules WHERE id = ?", (int(vehicule_id),)
        ).fetchone()
        if not existant:
            raise ValueError("Véhicule introuvable.")
        curseur = conn.execute(
            """
            INSERT INTO interventions (vehicule_id, date_intervention, description, montant, statut)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                int(vehicule_id),
                str(date_intervention).strip() or date.today().isoformat(),
                str(description).strip(),
                montant,
                statut,
            ),
        )
        conn.commit()
        return curseur.lastrowid


def mettre_a_jour_intervention(
    intervention_id, date_intervention, description, montant, statut="En cours"
):
    montant = _nombre({"montant": montant}, "montant")
    if not str(description or "").strip():
        raise ValueError("La description de la réparation est obligatoire.")
    if montant < 0:
        raise ValueError("Le montant de la réparation ne peut pas être négatif.")
    statut = _statut_intervention(statut)
    with get_connection() as conn:
        curseur = conn.execute(
            """
            UPDATE interventions
            SET date_intervention = ?, description = ?, montant = ?, statut = ?
            WHERE id = ?
            """,
            (
                str(date_intervention).strip() or date.today().isoformat(),
                str(description).strip(),
                montant,
                statut,
                int(intervention_id),
            ),
        )
        if curseur.rowcount == 0:
            raise ValueError("Intervention introuvable.")
        conn.commit()
        return int(intervention_id)


def lister_interventions(statut_filtre="Tous"):
    with get_connection() as conn:
        base_sql = """
            SELECT
                i.*,
                v.immatriculation,
                v.num_chassis,
                v.marque,
                v.modele,
                COALESCE(c.nom, COALESCE(v.achete_par, 'Stock PME')) AS client_nom
            FROM interventions i
            JOIN vehicules v ON i.vehicule_id = v.id
            LEFT JOIN clients c ON v.client_id = c.id
        """
        if statut_filtre and statut_filtre != "Tous":
            return conn.execute(
                base_sql + " WHERE i.statut = ? ORDER BY i.date_intervention DESC, i.id DESC",
                (statut_filtre,),
            ).fetchall()
        return conn.execute(base_sql + " ORDER BY i.date_intervention DESC, i.id DESC").fetchall()


def obtenir_intervention_detail(intervention_id):
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT
                i.id,
                i.vehicule_id,
                i.date_intervention,
                i.description,
                i.montant,
                i.statut,
                v.immatriculation,
                v.num_chassis,
                v.marque,
                v.modele,
                v.annee,
                v.kilometrage,
                COALESCE(c.nom, COALESCE(v.achete_par, 'Client / Stock PME')) AS client_nom,
                COALESCE(c.telephone, '') AS client_telephone,
                COALESCE(c.email, '') AS client_email,
                COALESCE(c.adresse, COALESCE(v.lieu_achat, '')) AS client_adresse
            FROM interventions i
            JOIN vehicules v ON i.vehicule_id = v.id
            LEFT JOIN clients c ON v.client_id = c.id
            WHERE i.id = ?
            """,
            (intervention_id,),
        ).fetchone()
    return dict(row) if row else None


def mettre_a_jour_statut_intervention(intervention_id, nouveau_statut):
    statut = _statut_intervention(nouveau_statut)
    if statut != str(nouveau_statut or "").strip():
        raise ValueError("Statut d'intervention invalide.")
    with get_connection() as conn:
        conn.execute(
            "UPDATE interventions SET statut = ? WHERE id = ?",
            (statut, intervention_id),
        )
        conn.commit()


def supprimer_intervention(intervention_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM interventions WHERE id = ?", (intervention_id,))
        conn.commit()


def donnees_tableau_de_bord():
    resume = resume_parc()
    with get_connection() as conn:
        nb_clients = conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
        nb_vehicules = conn.execute("SELECT COUNT(*) FROM vehicules").fetchone()[0]
        nb_en_stock = conn.execute(
            "SELECT COUNT(*) FROM vehicules WHERE statut_stock = 'En stock'"
        ).fetchone()[0]
        nb_vendus = conn.execute(
            "SELECT COUNT(*) FROM vehicules WHERE statut_stock = 'Vendu'"
        ).fetchone()[0]

        depenses_achat = conn.execute(
            "SELECT COALESCE(SUM(somme_brute), 0.0) FROM vehicules"
        ).fetchone()[0]
        depenses_reparations = conn.execute(
            "SELECT COALESCE(SUM(montant), 0.0) FROM interventions"
        ).fetchone()[0]
        ca_interventions_facture = conn.execute(
            "SELECT COALESCE(SUM(montant), 0.0) FROM interventions WHERE statut = 'Facturé'"
        ).fetchone()[0]

        recettes_ventes_totales = conn.execute(
            "SELECT COALESCE(SUM(somme_payee), 0.0) FROM vehicules WHERE statut_stock = 'Vendu'"
        ).fetchone()[0]
        montant_acomptes = conn.execute(
            """
            SELECT COALESCE(SUM(somme_payee), 0.0)
            FROM vehicules
            WHERE statut_stock = 'Vendu' AND type_reglement_vente = 'Acompte'
            """
        ).fetchone()[0]
        montant_soldes_complets = conn.execute(
            """
            SELECT COALESCE(SUM(somme_payee), 0.0)
            FROM vehicules
            WHERE statut_stock = 'Vendu' AND type_reglement_vente != 'Acompte'
            """
        ).fetchone()[0]

        reste_row = conn.execute(
            f"""
            SELECT COALESCE(SUM(
                CASE
                    WHEN {PRIX_VENTE_EFFECTIF_SQL} > COALESCE(v.somme_payee, 0.0)
                    THEN {PRIX_VENTE_EFFECTIF_SQL} - COALESCE(v.somme_payee, 0.0)
                    ELSE 0.0
                END
            ), 0.0) AS reste
            FROM vehicules v
            WHERE v.statut_stock = 'Vendu'
            """
        ).fetchone()

        ventes_recentes = conn.execute(
            f"""
            SELECT
                v.id, v.marque, v.modele, v.immatriculation, v.num_chassis,
                v.date_vente, v.acheteur_nom_prenom, v.acheteur_telephone,
                v.acheteur_adresse, v.prix_vente_total, v.somme_payee,
                v.type_reglement_vente, v.mode_paiement_vente,
                COALESCE(v.somme_brute, 0.0) AS somme_brute,
                COALESCE(r.total_reparations, 0.0) AS total_reparations,
                COALESCE(v.somme_brute, 0.0) + COALESCE(r.total_reparations, 0.0) AS cout_revient,
                {PRIX_VENTE_EFFECTIF_SQL} AS prix_vente_effectif
            FROM vehicules v
            {REPARATIONS_JOIN_SQL}
            WHERE v.statut_stock = 'Vendu'
            ORDER BY v.id DESC
            LIMIT 15
            """
        ).fetchall()

        total_depenses = float(depenses_achat) + float(depenses_reparations)
        total_recettes = float(recettes_ventes_totales) + float(ca_interventions_facture)
        tresorerie_nette = total_recettes - total_depenses
        resultat_net = resume["marge_vendus"] + float(ca_interventions_facture)

        return {
            "clients": nb_clients,
            "vehicules": nb_vehicules,
            "en_stock": nb_en_stock,
            "vendus": nb_vendus,
            "depenses_achat": float(depenses_achat),
            "depenses_reparations": float(depenses_reparations),
            "total_depenses": total_depenses,
            "recettes_ventes": float(recettes_ventes_totales),
            "ca_ventes": resume["ca_ventes"],
            "cout_revient_vendus": resume["cout_vendus"],
            "marge_vehicules_vendus": resume["marge_vendus"],
            "valeur_stock": resume["cout_stock"],
            "achat_stock": resume["achat_stock"],
            "reparations_stock": resume["reparations_stock"],
            "reste_a_percevoir": float(reste_row["reste"] or 0.0),
            "montant_acomptes": float(montant_acomptes),
            "montant_soldes_complets": float(montant_soldes_complets),
            "ca_interventions_facture": float(ca_interventions_facture),
            "total_recettes": total_recettes,
            "tresorerie_nette": tresorerie_nette,
            "resultat_net": resultat_net,
            "ventes_recentes": ventes_recentes,
        }
