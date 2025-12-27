from flask import Flask, request, render_template, redirect, url_for, session, flash, jsonify, abort, send_file
from collections import Counter
import csv
import os
import sqlite3
import hashlib
from datetime import datetime, date
from urllib.parse import urlencode
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename
import io

UPLOAD_FOLDER = 'static/img'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 Mo
UPLOAD_FOLDER = 'static/uploads/documents'

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def get_avatar(email, size=80, default='identicon', rating='g'):
    """
    Génère l'URL de l'avatar pour un email donné.
    Vérifie d'abord dans la BDD s'il existe un avatar personnalisé.
    Sinon, retourne l'URL Gravatar.
    """
    avatar_custom = None
    try:
        with sqlite3.connect(DATABASE) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT avatar FROM utilisateurs WHERE email = ?", (email,))
            row = cursor.fetchone()
            if row and row[0]:
                avatar_custom = row[0]
    except Exception:
        pass

    if avatar_custom:
        return url_for('static', filename=f'img/{avatar_custom}')

    email_clean = email.strip().lower()
    email_hash = hashlib.sha256(email_clean.encode('utf-8')).hexdigest()
    query_params = urlencode({
        's': str(size),
        'd': default,
        'r': rating
    })
    return f"https://www.gravatar.com/avatar/{email_hash}?{query_params}"

def parse_list_field(raw_value):
    if not raw_value:
        return []
    return [item.strip() for item in raw_value.replace("\n", ",").split(",") if item.strip()]

def parse_id_list(raw_value):
    if not raw_value:
        return []
    ids = []
    for item in raw_value.replace("\n", ",").split(","):
        item = item.strip()
        if not item:
            continue
        try:
            ids.append(int(item))
        except ValueError:
            continue
    return ids

def parse_jalons_text(raw_value):
    jalons = []
    for line in (raw_value or "").splitlines():
        line = line.strip()
        if not line:
            continue
        if "|" in line:
            date_part, nom = line.split("|", 1)
        elif ":" in line:
            date_part, nom = line.split(":", 1)
        else:
            date_part, nom = "", line
        jalons.append({
            "date": date_part.strip(),
            "nom": nom.strip()
        })
    return jalons

def create_jalons_from_text(cursor, raw_value):
    jalons = parse_jalons_text(raw_value)
    jalon_ids = []
    for jalon in jalons:
        if not jalon["nom"]:
            continue
        cursor.execute(
            "INSERT INTO jalon (nom, taches, date_limite) VALUES (?, ?, ?)",
            (jalon["nom"], "", jalon["date"] or None),
        )
        jalon_ids.append(cursor.lastrowid)
    return jalon_ids

DATABASE = 'static/dk_bdd.db'

app = Flask(__name__)
app.secret_key = "9f6f6bf0b2ff2c66ecfecce096f363dae01313d84891368c423687155451b778"
import os
from werkzeug.utils import secure_filename
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# =============================
# FONCTIONS UTILITAIRES
# =============================
def recherche_utilisateur(email, mot_de_passe):
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, nom, email, password, autorisations FROM utilisateurs WHERE email = ? AND password = ?",
        (email, mot_de_passe),
    )
    utilisateur = cursor.fetchone()
    conn.close()
    return utilisateur  # soit un tuple, soit None

def get_user_data_full_tuple(email):
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, nom, email, password, tags, autorisations, bio, disponibilite, langues, liens, avatar
        FROM utilisateurs WHERE email = ?
    """, (email,))
    row = cursor.fetchone() 
    conn.close()
    if row:
        user_list = list(row)
        url_avatar = get_avatar(user_list[2])
        user_list.insert(6, url_avatar)
        return tuple(user_list)
    return None

def ensure_project_tables(cursor):
    """Create minimal tables required for project management if they do not exist."""
    cursor.execute(
        """--sql
        CREATE TABLE IF NOT EXISTS client (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom_complet TEXT,
            email TEXT,
            secteur TEXT
        )
        """
    )

    cursor.execute(
        """--sql
        CREATE TABLE IF NOT EXISTS jalon (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT,
            taches TEXT,
            date_limite TEXT
        )
        """
    )

    cursor.execute(
        """--sql
        CREATE TABLE IF NOT EXISTS commandes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            id_intervenants INTEGER,
            id_client INTEGER,
            date_debut TEXT,
            date_fin TEXT,
            objets TEXT,
            tags_intervenants TEXT,
            jalons_id INTEGER,
            status TEXT,
            description TEXT,
            cdp_email TEXT,
            intervenants TEXT,
            FOREIGN KEY (id_intervenants) REFERENCES utilisateurs(id),
            FOREIGN KEY (id_client) REFERENCES client(id),
            FOREIGN KEY (jalons_id) REFERENCES jalon(id)
        )
        """
    )

def ensure_interaction_table(cursor):
    # On ajoute project_id
    cursor.execute("""--sql
        CREATE TABLE IF NOT EXISTS interactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            swiper_id INTEGER,
            target_id INTEGER,
            project_id INTEGER,  -- NOUVEAU : Lien avec le projet
            action TEXT,
            target_type TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(swiper_id, target_id, project_id) -- Unicité par projet
        )
    """)
    
    # Migration "à la volée" si la colonne manque (pour éviter de supprimer ta DB)
    cursor.execute("PRAGMA table_info(interactions)")
    cols = [col[1] for col in cursor.fetchall()]
    if 'project_id' not in cols:
        cursor.execute("ALTER TABLE interactions ADD COLUMN project_id INTEGER")


# =============================
# PAGE D'ACCUEIL
# =============================
@app.route("/")
def index():
    # Si l'utilisateur n'est pas connecté, redirection automatique
    if "email_utilisateur" not in session:
        return redirect(url_for("welcome"))
    return redirect(url_for("dashboard"))


# =============================
# PAGE WELCOME (si pas de session)
# =============================
@app.route("/welcome")
def welcome():
    if "email_utilisateur" in session:
        return redirect(url_for("index"))
    return render_template("welcome.html")


# =============================
# CONNEXION
# =============================
@app.route("/login", methods=["POST", "GET"])
def login():
    if request.method == "POST":
        email = request.form.get("email")
        mdp = request.form.get("mdp")
        
        conn = sqlite3.connect(DATABASE)
        conn.row_factory = sqlite3.Row 
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM utilisateurs WHERE email = ?", (email,))
        user = cursor.fetchone()
        conn.close()

        if user and user['password'] == mdp:
            
            if user['valide'] == 0:
                error = "Votre compte est en attente de validation par un administrateur."
                return render_template("login.html", error=error)
            session["autorisations"] = user['autorisations']
            session["email_utilisateur"] = user['email']  # email
            session["nom_utilisateur"] = user['nom'] 
            session["gravatar_url"] = get_avatar(email)
            session["devise"] = "eur"
            session["langue"] = "fr"
            return redirect(url_for("index"))
        
        else:
            return render_template("login.html", error="Email ou mot de passe incorrect.")
            
    return render_template("login.html")


# =============================
# INSCRIPTION
# =============================
@app.route("/register", methods=["POST", "GET"])
def register():
    if request.method == "POST":
        donnees = request.form
        email = donnees.get("email")
        nom = donnees.get("nom")
        mdp = donnees.get("mdp")
        tags_str = (donnees.get("tags") or "").strip()
        role = donnees.get("role") or "intervenant"

        # Définition des rôles et du statut par défaut
        autorisations = 2 if role == "client" else 1
        tags_value = ",".join([t.strip() for t in tags_str.split(',') if t.strip()]) if tags_str else None
        
        valide = 0 

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        # 1. Mise à jour de la structure de création de table
        cursor.execute(
            """--sql
            CREATE TABLE IF NOT EXISTS utilisateurs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL,
                tags TEXT,
                autorisations INTEGER DEFAULT 1,
                valide INTEGER DEFAULT 0
            )
            """
        )
        conn.commit()

        cursor.execute("PRAGMA table_info(utilisateurs)")
        existing_cols = [col[1] for col in cursor.fetchall()]
        
        if "tags" not in existing_cols:
            cursor.execute("ALTER TABLE utilisateurs ADD COLUMN tags TEXT")
        if "autorisations" not in existing_cols:
            cursor.execute("ALTER TABLE utilisateurs ADD COLUMN autorisations INTEGER DEFAULT 1")
        if "valide" not in existing_cols:
            cursor.execute("ALTER TABLE utilisateurs ADD COLUMN valide INTEGER DEFAULT 0") # Ajout colonne
            
        conn.commit()

        cursor.execute("SELECT * FROM utilisateurs WHERE email = ?", (email,))
        utilisateur = cursor.fetchone()

        if utilisateur is None:
            cursor.execute(
                "INSERT INTO utilisateurs (nom, email, password, tags, autorisations, valide) VALUES (?, ?, ?, ?, ?, ?)",
                (nom, email, mdp, tags_value, autorisations, valide),
            )
            conn.commit()
            conn.close()

            message = "Votre compte a été créé avec succès. Il est en attente de validation par un administrateur."
            
            return render_template("login.html", error=message)
        
        else:
            conn.close()
            error = "Cette adresse e-mail est déjà utilisée."
            return render_template("register.html", error=error)
    else:
        return render_template("register.html", error=None)


# =============================
# DÉCONNEXION
# =============================
@app.route("/logout")
def logout():
    print(session)
    # session.pop("email_utilisateur", None)
    session.clear()
    print(session)
    return redirect(url_for("login"))

# =============================
# PAGE DASHBOARD
# =============================
@app.route('/dashboard')
def dashboard():
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # Récup infos user
    cursor.execute("SELECT id, autorisations, nom FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    user = cursor.fetchone()
    if not user:
        return redirect(url_for('logout'))
    
    my_id, my_auth, my_name = user

    cursor.execute("SELECT COUNT(*) FROM messages WHERE receiver_id = ? AND is_read = 0", (my_id,))
    unread_count = cursor.fetchone()[0]
    
    stats = {
        'projets_actifs': 0,
        'messages_non_lus': unread_count,
        'matchs_potentiels': 0,
        'revenus': "0 €" # TODO
    }

    # --- INTERVENANT ---
    if my_auth == 1:
        cursor.execute("SELECT COUNT(*) FROM commandes WHERE id_intervenants = ? AND status != 'finished'", (my_id,))
        stats['projets_actifs'] = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM commandes WHERE status = 'waiting' AND id_intervenants IS NULL")
        stats['matchs_potentiels'] = cursor.fetchone()[0]

    # --- CLIENT ---
    elif my_auth == 2:
        cursor.execute("SELECT id FROM client WHERE ids_responsables GLOB ?", (str(my_id),))
        client_data = cursor.fetchone()
        
        if client_data:
            client_id = client_data[0]
            cursor.execute("SELECT COUNT(*) FROM commandes WHERE id_client = ?", (client_id,))
            stats['projets_actifs'] = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM utilisateurs WHERE autorisations = 1")
            stats['matchs_potentiels'] = cursor.fetchone()[0]

    conn.close()

    return render_template('dashboard.html', 
                           active_page='dashboard', 
                           my_auth=my_auth, 
                           stats=stats,
                           user_name=my_name)

@app.route('/projets', methods=["GET", "POST"])
def projects():
    # Securite: on doit etre connecte
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # On s'assure que les tables et colonnes existent
    ensure_project_tables(cursor)

    cursor.execute("PRAGMA table_info(commandes)")
    commandes_columns = [col[1] for col in cursor.fetchall()]
    if 'description' not in commandes_columns:
        cursor.execute("ALTER TABLE commandes ADD COLUMN description TEXT")
        conn.commit()
    if 'cdp_email' not in commandes_columns:
        cursor.execute("ALTER TABLE commandes ADD COLUMN cdp_email TEXT")
        conn.commit()
    if 'intervenants' not in commandes_columns:
        cursor.execute("ALTER TABLE commandes ADD COLUMN intervenants TEXT")
        conn.commit()

    # Infos utilisateur courant
    cursor.execute(
        "SELECT id, autorisations, nom, email FROM utilisateurs WHERE email = ?",
        (session['email_utilisateur'],),
    )
    user_data = cursor.fetchone()
    if not user_data:
        conn.close()
        return redirect(url_for('login'))

    user_id, raw_role, user_name, user_email = user_data
    try:
        user_role = int(raw_role)
    except (TypeError, ValueError):
        # compatibilite avec d'anciens comptes
        user_role = 2 if str(raw_role).lower() == "client" else 0

    is_admin = (user_role == 3)

    # Si on ouvre une fiche projet specifique
    project_id = request.args.get('p')
    if project_id:
        # Controle d'acces minimal
        query = """--sql
            SELECT u.email, cl.email FROM commandes c
            LEFT JOIN client cl ON c.id_client = cl.id
            LEFT JOIN utilisateurs u ON c.id_intervenants = u.id
            WHERE c.id = ?
            """

        cursor.execute(query, (project_id,))
        res = cursor.fetchone()

        if not res:
            conn.close()
            flash("Projet introuvable.", "danger")
            return redirect(url_for('projects'))

        cursor.execute(
            "SELECT c.cdp_email, c.intervenants FROM commandes c WHERE c.id = ?",
            (project_id,),
        )
        access_row = cursor.fetchone() or ("", "")
        access_intervenants = parse_list_field(access_row[1])
        is_cdp_access = (user_email == access_row[0])
        is_intervenant_access = (user_email in access_intervenants)

        if (not is_admin) and (session["email_utilisateur"] not in res) and (not is_cdp_access) and (not is_intervenant_access):
            conn.close()
            flash("Accès refusé", "danger")
            return redirect(url_for('projects'))

        # Si on modifie le projet
        if request.method == "POST":
            form_data = request.form
            action = (form_data.get("action") or "edit_project").strip()

            titre = (form_data.get("titre") or "").strip()
            description = (form_data.get("description") or "").strip()
            date_fin = (form_data.get("date_fin") or "").strip() or None
            status = (form_data.get("status") or "draft").strip().lower()
            tags_input = form_data.get("tags") or ""
            tags_list = [t.strip() for t in tags_input.split(',') if t.strip()]
            tags_value = ",".join(tags_list)

            # Mise a jour planning (jalons + intervenants)
            if action == "planning":
                if not (is_admin or is_cdp_access):
                    flash("Accès refusé", "danger")
                    return redirect(url_for('projects', p=project_id))

                intervenants_input = (form_data.get("intervenants") or "").strip()
                intervenants_list = parse_list_field(intervenants_input)
                jalons_raw = (form_data.get("jalons") or "").strip()

                intervenants_value = ",".join(intervenants_list) if intervenants_list else ""
                jalon_ids = create_jalons_from_text(cursor, jalons_raw)
                jalons_id_value = ",".join(str(jid) for jid in jalon_ids) if jalon_ids else None

                update_fields = [
                    "intervenants = ?",
                    "jalons_id = ?",
                ]
                update_values = [intervenants_value, jalons_id_value]

                update_values.append(project_id)
                cursor.execute(
                    "UPDATE commandes SET intervenants = ?, jalons_id = ? WHERE id = ?",
                    (intervenants_value, jalons_id_value, project_id),
                )
                conn.commit()
                flash("Le planning du projet a été mis à jour.", "success")
                return redirect(url_for('projects', p=project_id))

            # Modification generale de projets (dispo pour l'admin uniquement)
            if not is_admin:
                flash("Accès refusé", "danger")
                return redirect(url_for('projects', p=project_id))

            if not titre:
                flash("Merci d'indiquer un intitulé pour le projet.", "danger")
                return redirect(url_for('projects', p=project_id))

            if status not in ["draft", "waiting", "nego", "won"]:
                status = "draft"

            update_fields = [
                "objets = ?",
                "date_fin = ?",
                "tags_intervenants = ?",
                "status = ?",
                "description = ?",
            ]
            update_values = [titre, date_fin, tags_value, status, description]

            update_values.append(project_id)
            cursor.execute(
                f"""--sql
                UPDATE commandes
                SET {", ".join(update_fields)}
                WHERE id = ?
                """,
                update_values,
            )
            conn.commit()
            flash("Les informations du projet ont été mises à jour.", "success")
            return redirect(url_for('projects', p=project_id))

        # Affichage de la fiche projet
        query_detail = """--sql
            SELECT
                c.id, c.objets, c.date_debut, c.date_fin, c.status, c.tags_intervenants, c.description,
                c.cdp_email, c.intervenants, c.jalons_id,
                cl.nom_complet, cl.email, cl.secteur
            FROM commandes c
            LEFT JOIN client cl ON c.id_client = cl.id
            WHERE c.id = ?
        """
        cursor.execute(query_detail, (project_id,))
        row = cursor.fetchone()

        if row:
            tags_list = row[5].split(',') if row[5] else []
            intervenants_list = parse_list_field(row[8])
            jalon_ids = parse_id_list(row[9])

            jalon_rows = []
            if jalon_ids:
                placeholders = ",".join(["?"] * len(jalon_ids))
                cursor.execute(
                    f"SELECT id, nom, taches, date_limite FROM jalon WHERE id IN ({placeholders})",
                    jalon_ids,
                )
                jalon_rows = cursor.fetchall()
                order_map = {jid: idx for idx, jid in enumerate(jalon_ids)}
                jalon_rows.sort(key=lambda r: order_map.get(r[0], 0))

            jalons_list = []
            for jalon_row in jalon_rows:
                taches_list = jalon_row[2].split(',') if jalon_row[2] else []
                jalons_list.append({
                    "nom": jalon_row[1],
                    "date": jalon_row[3],
                    "taches": taches_list,
                })

            jalons_raw = "\n".join(
                f"{j['date']}: {j['nom']}" if j.get("date") else j["nom"]
                for j in jalons_list
            )

            status_map = {
                "draft": "Brouillon",
                "waiting": "En attente",
                "nego": "Négociation",
                "won": "Validé",
            }
            status_key = (row[4] or "draft").lower()
            status_label = status_map.get(status_key, row[4] or "Brouillon")

            project_data = {
                'id': row[0],
                'titre': row[1],
                'date_debut': row[2],
                'date_fin': row[3],
                'status': status_label,
                'status_key': status_key,
                'tags': tags_list,
                'description': row[6] or "",
                'cdp_email': row[7] or "",
                'intervenants': intervenants_list,
                'jalons': jalons_list,
                'jalons_raw': jalons_raw,
                'client': {
                    'nom': row[10],
                    'contact': row[11],
                    'secteur': row[12],
                    'email': row[11],
                }
            }
            is_cdp = (user_email == project_data['cdp_email'])
            conn.close()
            return render_template(
                'project_frame.html',
                active_page='projects',
                p=project_data,
                status_map=status_map,
                is_admin=is_admin,
                is_cdp=is_cdp,
            )

        conn.close()
        return redirect(url_for('projects'))

    # 6) Liste des projets (pas de p=...)
    if is_admin:
        client_id = None
        client_nom = "Admin"
        form_data = {}
        form_error = False

        # 6a) Creation d'un projet par admin
        if request.method == "POST":
            form_data = request.form
            titre = (form_data.get("titre") or "").strip()
            description = (form_data.get("description") or "").strip()
            date_fin = (form_data.get("date_fin") or "").strip() or None
            status = (form_data.get("status") or "draft").strip().lower()
            tags_input = form_data.get("tags") or ""
            tags_list = [t.strip() for t in tags_input.split(',') if t.strip()]
            tags_value = ",".join(tags_list)
            cdp_email = (form_data.get("cdp_email") or "").strip()
            intervenants_input = (form_data.get("intervenants") or "").strip()
            intervenants_list = parse_list_field(intervenants_input)
            jalons_raw = (form_data.get("jalons") or "").strip()

            client_email_input = (form_data.get("client_email") or "").strip()
            if not client_email_input:
                flash("Merci d'indiquer l'email du client.", "danger")
                form_error = True

            if not cdp_email:
                flash("Merci d'indiquer l'email du chef de projet.", "danger")
                form_error = True

            id_intervenant_value = None
            if cdp_email:
                cursor.execute("SELECT id FROM utilisateurs WHERE email = ?", (cdp_email,))
                intervenant_row = cursor.fetchone()
                if not intervenant_row:
                    flash("Chef de projet introuvable. Vérifiez l'email.", "danger")
                    form_error = True
                else:
                    id_intervenant_value = intervenant_row[0]

            if client_email_input:
                cursor.execute("SELECT id FROM client WHERE email = ?", (client_email_input,))
                client_row = cursor.fetchone()
                if not client_row:
                    flash("Client introuvable. Vérifiez l'email saisi.", "danger")
                    form_error = True
                else:
                    client_id = client_row[0]

            if status not in ["draft", "waiting", "nego", "won"]:
                status = "draft"

            if not titre:
                flash("Merci d'indiquer un intitulé pour le projet.", "danger")
                form_error = True

            if not form_error:
                if cdp_email not in intervenants_list:
                    intervenants_list.insert(0, cdp_email)
                intervenants_value = ",".join(intervenants_list) if intervenants_list else ""
                jalon_ids = create_jalons_from_text(cursor, jalons_raw)
                jalons_id_value = ",".join(str(jid) for jid in jalon_ids) if jalon_ids else None

                cursor.execute(
                    """--sql
                    INSERT INTO commandes (
                        id_intervenants,
                        id_client,
                        date_debut,
                        date_fin,
                        objets,
                        tags_intervenants,
                        jalons_id,
                        status,
                        description,
                        cdp_email,
                        intervenants
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        id_intervenant_value,
                        client_id,
                        date.today().isoformat(),
                        date_fin,
                        titre,
                        tags_value,
                        jalons_id_value,
                        status,
                        description,
                        cdp_email,
                        intervenants_value,
                    ),
                )
                conn.commit()
                flash("Votre demande de projet a été enregistrée.", "success")
                conn.close()
                return redirect(url_for('projects'))

        # 6b) Liste des demandes (admin)
        cursor.execute(
            """--sql
            SELECT id, objets, status, tags_intervenants, date_fin, description
            FROM commandes
            ORDER BY id DESC
            """
        )
        raw_projects = cursor.fetchall()

        status_map = {
            "draft": {"label": "Brouillon", "color": "gray"},
            "waiting": {"label": "En attente", "color": "blue"},
            "nego": {"label": "Négociation", "color": "orange"},
            "won": {"label": "Validé", "color": "green"},
        }

        status_board = {key: [] for key in status_map.keys()}
        tag_counter = {}

        for row in raw_projects:
            tags_list = [t for t in (row[3] or "").split(',') if t]
            for tag in tags_list:
                tag_counter[tag] = tag_counter.get(tag, 0) + 1

            status_key = (row[2] or "draft").lower()
            status_key = status_key if status_key in status_board else "draft"

            status_board[status_key].append({
                'id': row[0],
                'titre': row[1],
                'status': status_key,
                'tags': tags_list,
                'date_fin': row[4],
                'description': row[5] or "",
            })

        cursor.execute(
            "SELECT email, nom_complet FROM client ORDER BY nom_complet, email"
        )
        clients_raw = cursor.fetchall()
        client_options = [
            {
                "email": row[0],
                "label": f"{row[1]} ({row[0]})" if row[1] else row[0],
            }
            for row in clients_raw
            if row[0]
        ]

        cursor.execute(
            "SELECT email, nom FROM utilisateurs WHERE autorisations IN (1, 3) ORDER BY nom, email"
        )
        cdp_raw = cursor.fetchall()
        cdp_options = [
            {
                "email": row[0],
                "label": f"{row[1]} ({row[0]})" if row[1] else row[0],
            }
            for row in cdp_raw
            if row[0]
        ]

        conn.close()
        return render_template(
            'projects_client.html',
            active_page='projects',
            status_board=status_board,
            status_map=status_map,
            tag_counter=tag_counter,
            client_nom=client_nom,
            form_data=form_data,
            client_options=client_options,
            cdp_options=cdp_options,
        )

    # 7) Liste pour intervenant (non admin)
    query = """--sql
        SELECT
            c.id,
            c.objets,
            c.date_debut,
            c.date_fin,
            c.tags_intervenants,
            cl.nom_complet
        FROM commandes c
        JOIN client cl ON c.id_client = cl.id
        WHERE c.id_intervenants = ?
           OR (c.intervenants IS NOT NULL AND (',' || c.intervenants || ',') LIKE ?)
        ORDER BY c.date_fin ASC
    """

    cursor.execute(query, (user_id, f"%,{user_email},%"))
    projets_db = cursor.fetchall()
    conn.close()

    projects_list = []

    for p in projets_db:
        fmt = '%Y-%m-%d'
        try:
            d_debut = datetime.strptime(p[2], fmt).date() if p[2] else date.today()
            d_fin = datetime.strptime(p[3], fmt).date() if p[3] else None

            aujourdhui = date.today()

            if d_fin:
                total_days = (d_fin - d_debut).days
                elapsed_days = (aujourdhui - d_debut).days

                if total_days > 0:
                    percent = int((elapsed_days / total_days) * 100)
                else:
                    percent = 100

                percent = max(0, min(100, percent))
                days_left = (d_fin - aujourdhui).days
            else:
                percent = 0
                days_left = 999

        except ValueError:
            percent = 0
            days_left = 0
            d_fin = "Inconnue"

        tags_list = p[4].split(',') if p[4] else []

        project_data = {
            'id': p[0],
            'titre': p[1],
            'client': p[5],
            'tags': tags_list,
            'percent': percent,
            'days_left': days_left,
            'date_fin': d_fin,
            'initiale': p[1][0].upper() if p[1] else "?",
            'color_class': 'green' if percent == 100 else ('blue' if percent > 50 else 'yellow'),
        }

        projects_list.append(project_data)

    return render_template(
        'projects.html',
        active_page='projects',
        projects=projects_list,
        get_avatar=get_avatar,
        is_client=False,
    )


@app.route('/propositions')
def proposals():
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.execute("SELECT id, autorisations FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    user_data = cursor.fetchone()

    user_id = user_data[0]
    user_role = user_data[1]

    is_client = (user_role > 1)

    # recup les commandes + status
    query = """
        SELECT 
            c.id, 
            c.objets, 
            c.tags_intervenants, 
            cl.nom_complet,
            c.date_fin,
            c.status
        FROM commandes c
        JOIN client cl ON c.id_client = cl.id
        WHERE c.id_intervenants = ?
    """
    cursor.execute(query, (user_id,))
    raw_data = cursor.fetchall()
    conn.close()

    kanban_board = {1: [], 2: [], 3: [], 4: []}

    # row = (id, objets, tags, nom_client, date_fin, status)
    for row in raw_data:
        
        tags_str = row[2] if row[2] else ""
        tags_list = tags_str.split(',') if tags_str else []
        
        status_db = row[5].lower() if row[5] else "brouillon"
        
        col_index = 1 # Par défaut : draft
        
        if "won" in status_db:
            col_index = 4
        elif "nego" in status_db:
            col_index = 3
        elif "waiting" in status_db:
            col_index = 2
        
        # Pour le prix pour l'instant c'est po fé
        prix = "0 €"

        card = {
            'id': row[0],
            'titre': row[1],
            'client': row[3],
            'tags': tags_list,
            'prix': prix,
            'initiale': row[3][0].upper() if row[3] else '?',
            'date_fin': row[4]
        }

        kanban_board[col_index].append(card)

    return render_template('proposals.html', 
                           active_page='proposals', 
                           board=kanban_board, is_client=is_client)

@app.route('/chat', methods=['GET', 'POST'])
def chat():
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    
    cursor.execute("SELECT id, autorisations FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    user_data = cursor.fetchone()
    my_id     = user_data[0]
    my_auth   = user_data[1]

    if my_auth == 1:
        query_contacts = "SELECT id, nom FROM utilisateurs WHERE autorisations > 1 AND id != ?"
    elif my_auth == 2:
        query_contacts = "SELECT id, nom FROM utilisateurs WHERE autorisations = 1 AND id != ?"
    else:
        query_contacts = "SELECT id, nom FROM utilisateurs WHERE id != ?"
        
    cursor.execute(query_contacts, (my_id,))
    users_raw = cursor.fetchall()
    allowed_ids = [u[0] for u in users_raw]
    other_user_id = request.args.get('contact_id')
    
    if other_user_id:
        try:
            other_user_id = int(other_user_id)
            if other_user_id not in allowed_ids:
                flash("Vous n'avez pas le droit de contacter cette personne.", "danger")
                other_user_id = None 
        except ValueError:
            other_user_id = None

    if request.method == 'POST' and other_user_id:
        content = request.form.get('message')
        if content:
            cursor.execute(
                """--sql
                INSERT INTO messages (sender_id, receiver_id, content)
                VALUES (?, ?, ?)
                """, (my_id, other_user_id, content))
            conn.commit()
            return redirect(url_for('chat', contact_id=other_user_id))

    contacts = []
    for u in users_raw:
        u_id = u[0]
        u_nom = u[1]
        
        cursor.execute(
            "SELECT COUNT(*) FROM messages WHERE sender_id = ? AND receiver_id = ? AND is_read = 0",
            (u_id, my_id)
        )
        unread_count = cursor.fetchone()[0]
        
        contacts.append({
            'id': u_id,
            'nom': u_nom,
            'initiales': u_nom[:2].upper() if u_nom else "?",
            'active': (u_id == other_user_id),
            'unread_count': unread_count
        })

    messages = []
    active_contact_name = "Sélectionnez un contact"

    if other_user_id:
        cursor.execute(
            "UPDATE messages SET is_read = 1 WHERE sender_id = ? AND receiver_id = ?", 
            (other_user_id, my_id)
        )
        conn.commit()

        cursor.execute("SELECT nom FROM utilisateurs WHERE id = ?", (other_user_id,))
        res = cursor.fetchone()
        if res:
            active_contact_name = res[0]

        query_msg = """--sql
            SELECT sender_id, content, timestamp 
            FROM messages 
            WHERE (sender_id = ? AND receiver_id = ?) 
               OR (sender_id = ? AND receiver_id = ?)
            ORDER BY timestamp ASC
        """
        cursor.execute(query_msg, (my_id, other_user_id, other_user_id, my_id))
        raw_msgs = cursor.fetchall()
        
        for msg in raw_msgs:
            is_me = (msg[0] == my_id)
            messages.append({
                'is_me': is_me,
                'text': msg[1],
                'time': msg[2][11:16] if msg[2] else ""
            })

    conn.close()

    return render_template('chat.html', 
                           active_page='chat', 
                           contacts=contacts, 
                           messages=messages, 
                           active_contact_name=active_contact_name,
                           selected_id=other_user_id)

@app.route('/tinder/action/<int:target_id>/<action>', methods=['POST'])
def tinder_action(target_id, action):
    if 'email_utilisateur' not in session:
        return jsonify({'success': False, 'message': 'Non authentifié'}), 401

    data = request.get_json()
    project_id = data.get('project_id')

    try:
        project_id = int(project_id)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'message': 'Project ID invalide'}), 400

    conn = sqlite3.connect(DATABASE, timeout=10)
    cursor = conn.cursor()
    
    try:
        ensure_interaction_table(cursor)

        cursor.execute("SELECT id FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
        res = cursor.fetchone()
        if not res:
            return jsonify({'success': False, 'message': 'Utilisateur introuvable'}), 404
        
        my_id = res[0]
        cursor.execute("""--sql
            INSERT INTO interactions (swiper_id, target_id, project_id, action, target_type)
            VALUES (?, ?, ?, ?, 'USER')
        """, (my_id, target_id, project_id, action))
        
        conn.commit()
        return jsonify({'success': True})

    except sqlite3.IntegrityError:
        return jsonify({'success': True, 'info': 'Doublon'})

    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

    finally:
        conn.close()

@app.route('/tinder')
def tinder():
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    project_id = request.args.get('p')
    
    if not project_id:
        flash("Aucun projet sélectionné pour le swipe.", "warning")
        return redirect(url_for('intervenants'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    ensure_interaction_table(cursor)

    my_email = session['email_utilisateur']
    cursor.execute("SELECT id, autorisations FROM utilisateurs WHERE email = ?", (my_email,))
    user_data = cursor.fetchone()
    my_id = user_data[0]
    
    cursor.execute("SELECT objets, tags_intervenants FROM commandes WHERE id = ?", (project_id,))
    project_data = cursor.fetchone()
    
    if not project_data:
        conn.close()
        return redirect(url_for('intervenants'))
        
    project_title = project_data[0]
    p_tags_str = project_data[1] if project_data[1] else ""
    p_req_set = set([k.strip().lower() for k in p_tags_str.split(',') if k.strip()])

    candidates = []

    query_users = """--sql
        SELECT id, nom, tags FROM utilisateurs 
        WHERE autorisations = 1
          AND id NOT IN (
              SELECT target_id FROM interactions 
              WHERE swiper_id = ? AND project_id = ?
          )
    """
    cursor.execute(query_users, (my_id, project_id))
    users = cursor.fetchall()

    for u in users:
        u_id, u_nom, u_tags = u
        
        u_tags_str = u_tags if u_tags else ""
        u_tags_set = set([k.strip().lower() for k in u_tags_str.split(',') if k.strip()])

        common = len(u_tags_set.intersection(p_req_set))
        required = len(p_req_set)
        
        match_score = int((common / required) * 100) if required > 0 else 100

        candidates.append({
            'id': u_id,
            'nom': u_nom,
            'role': "Intervenant",
            'description': "Pas de bio renseignée.", # TODO en vra ça peut aussi être un truc à rajouter
            'taux_match': match_score,
            'initiales': u_nom[:2].upper() if u_nom else "?",
            'tags': list(u_tags_set)
        })

    conn.close()

    candidates.sort(key=lambda x: x['taux_match'], reverse=True)

    current_prospect = candidates[0] if candidates else None
    next_prospect = True if len(candidates) > 1 else False
    
    return render_template('tinder.html', 
                           current_prospect=current_prospect, 
                           next_prospect=next_prospect,
                           current_project_id=project_id,
                           current_project_title=project_title)

@app.route('/invoices') # TODO: Rendre fonctionnel ( + relier a la db)
def invoices():
    return render_template('invoices.html', active_page='invoices')



@app.route('/gestion_site', methods=['GET', 'POST']) 
def gestion_site():
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    auth_level = session.get("autorisations")
    if auth_level is None or int(auth_level) != 3:
       abort(403)
    is_error = False # ? bool pour déclencher une erreur (ex avec ajout)

    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    if request.method == 'POST': 
        action = request.form.get('action') 

        # Valider un compte
        if action == 'validate-user':
            user_id = request.form.get('user_id')
            cursor.execute("UPDATE utilisateurs SET valide = 1 WHERE id = ?", (user_id,))
            conn.commit()
            flash("Compte validé")

        # Supprimer utilisateur
        elif action == 'delete-user':
            user_id = request.form.get('user_id')
            cursor.execute("DELETE FROM utilisateurs WHERE id = ?", (user_id,))
            conn.commit()

        # ? Importer CSV
        elif action == 'import-csv':
            fichier = request.files.get('fichier')
            if fichier and fichier.filename != '':
                file_content = fichier.read().decode("utf-8")
                lignes = file_content.splitlines()
                if len(lignes) > 1:
                    header = lignes[0].split(';')
                    idx = {}
                    for i, col in enumerate(header):
                        c = col.lower().strip()
                        if   'nom'   in c: idx['nom'] = i
                        elif 'email' in c: idx['email'] = i
                        elif 'pass'  in c: idx['mdp'] = i
                        elif 'tag'   in c: idx['tags'] = i
                        elif 'auto'  in c: idx['aut'] = i
                    
                    if 'email' in idx and 'nom' in idx and 'mdp' in idx:
                        for ligne in lignes[1:]:
                            data = ligne.split(';')
                            if len(data) >= 3:
                                email = data[idx['email']]
                                cursor.execute("SELECT id FROM utilisateurs WHERE email = ?", (email,))
                                if cursor.fetchone() is None:
                                    nom = data[idx['nom']]
                                    mdp = data[idx['mdp']]
                                    tags = data[idx['tags']] if 'tags' in idx and len(data) > idx['tags'] else ""
                                    aut = data[idx['aut']] if 'aut' in idx and len(data) > idx['aut'] else 1
                                    
                                    cursor.execute(
                                        "INSERT INTO utilisateurs (nom, email, password, tags, autorisations, valide) VALUES (?, ?, ?, ?, ?, 1)",
                                        (nom, email, mdp, tags, aut)
                                    )
                        conn.commit()

        # ? Exporter CSV 
        elif action == 'export-csv':
            selected_ids = request.form.getlist('user-ids')# ? liste des ids sélectionnées
            #print(selected_ids) bon l'erreur vient du html
            if  not selected_ids :
                cursor.execute('SELECT * FROM utilisateurs')
            else :
                sql_liste = ', '.join(['?'] * len(selected_ids)) # ? pour avoir la liste des id an sql (juste plein de ? join)
                cursor.execute(f'SELECT * FROM utilisateurs WHERE id IN ({sql_liste})',selected_ids)
            users_data = cursor.fetchall()
            
            output = io.StringIO()
            writer = csv.writer(output, delimiter=';')
            
            if cursor.description:
                writer.writerow([col[0] for col in cursor.description])
                
            writer.writerows(users_data)

            output.seek(0)
            conn.close()
            
            return send_file(#merci flask quand meme
                io.BytesIO(output.getvalue().encode('utf-8-sig')),
                mimetype='csv',
                as_attachment=True,
                download_name='uutilisateurs.csv'
            )
        
        elif action == 'supprimer':
            selected_ids = request.form.getlist('user-ids')# ? liste des ids sélectionnées
            if  not selected_ids :
                error = "Sélectionner la personne à supprimer"
                is_error = True 
            else :
                sql_liste = ', '.join(['?'] * len(selected_ids)) # ? pour avoir la liste des id an sql (juste plein de ? join)
                cursor.execute(f'DELETE FROM utilisateurs WHERE id IN ({sql_liste})',selected_ids)
                conn.commit()
            

        # ? Ajout d'un utilisateur
        elif action == 'ajout-utilisateur':
            donnees = request.form
            email = donnees.get("email")
            nom = donnees.get("nom")
            mdp = donnees.get("mdp")
            role = donnees.get("role") 
            val_r = 1
            if role == "cdp" :
                val_r =2
            elif role == "admin" :
                val_r=3

            cursor.execute("SELECT * FROM utilisateurs WHERE email = ?", (email,))
            utilisateur = cursor.fetchone()

            if utilisateur is None:
                cursor.execute(
                "INSERT INTO utilisateurs (nom, email, password,autorisations) VALUES (?, ?, ?, ?)",
                (nom, email, mdp, val_r),
                )
                conn.commit()
            else:
                error = "Cette adresse e-mail est déjà utilisée."
                is_error = True

        elif action == 'add-selected':
            new_id = request.get()

    # Affichage
    cursor.execute('SELECT * FROM utilisateurs') 
    user_list = cursor.fetchall()
    conn.close()
    if is_error :
        return render_template('gestion_site.html', active_page='gestion_site', users=user_list, error=error)
    return render_template('gestion_site.html', active_page='gestion_site', users=user_list,error=None)


@app.route('/settings', methods=['GET', 'POST'])
def settings():
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # --- MIGRATION AUTOMATIQUE (Sécurité colonne avatar) ---
    cursor.execute("PRAGMA table_info(utilisateurs)")
    cols = [col[1] for col in cursor.fetchall()]
    if 'avatar' not in cols:
        cursor.execute("ALTER TABLE utilisateurs ADD COLUMN avatar TEXT")
        conn.commit()

    # --- SAUVEGARDE (POST) ---
    if request.method == 'POST':
        try:
            nom = request.form.get('nom')
            email = request.form.get('email')
            tags_str = request.form.get('tags')
            bio = request.form.get('bio', '')
            disponibilite = request.form.get('disponibilite', 'Disponible')
            langues = request.form.get('langues', '')
            liens = request.form.get('liens', '')
            nouveau_mdp = request.form.get('new_password')
            
            tags_clean = ",".join([t.strip() for t in tags_str.split(',') if t.strip()]) if tags_str else ""
            avatar_filename = None

            # --- GESTION DE L'AVATAR ---
            if 'avatar' in request.files:
                file = request.files['avatar']
                if file and file.filename != '':

                    # Vérification de la taille du fichier
                    file.seek(0, os.SEEK_END)
                    file_length = file.tell()
                    file.seek(0)

                    if file_length > MAX_FILE_SIZE:
                        flash("Erreur : L'image dépasse 5 Mo.", "danger")
                    elif allowed_file(file.filename):
                        ext = file.filename.rsplit('.', 1)[1].lower()
                        cursor.execute("SELECT id FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
                        res_uid = cursor.fetchone()
                        uid = res_uid[0] if res_uid else "unknown"
                        
                        import time
                        filename = f"user_{uid}_{int(time.time())}.{ext}"
                        
                        if not os.path.exists(UPLOAD_FOLDER):
                            os.makedirs(UPLOAD_FOLDER)
                            
                        file.save(os.path.join(UPLOAD_FOLDER, filename))
                        avatar_filename = filename
                    else:
                        flash("Format d'image non supporté.", "danger")

            query = """UPDATE utilisateurs 
                       SET nom = ?, email = ?, tags = ?, bio = ?, disponibilite = ?, langues = ?, liens = ?"""
            params = [nom, email, tags_clean, bio, disponibilite, langues, liens]

            if nouveau_mdp:
                query += ", password = ?"
                params.append(nouveau_mdp)
            
            if avatar_filename:
                query += ", avatar = ?"
                params.append(avatar_filename)

            query += " WHERE email = ?"
            params.append(session['email_utilisateur'])
            
            cursor.execute(query, tuple(params))
            conn.commit()

            session['email_utilisateur'] = email
            session['nom_utilisateur'] = nom
            
            flash("Profil mis à jour !", "success")
            return redirect(url_for('compte'))

        except Exception as e:
            print(f"Erreur settings: {e}")
            flash(f"Erreur lors de la mise à jour : {e}", "danger")
        finally:
            conn.close()
            
        return redirect(url_for('settings'))

    # --- AFFICHAGE (GET) ---
    user = get_user_data_full_tuple(session['email_utilisateur'])
    
    if user:
        utilisateur_liste = list(user)
        return render_template('settings.html', 
                               active_page='settings', 
                               user=utilisateur_liste, 
                               avatar_url=user[6])
    
    return redirect(url_for('login'))

@app.route("/compte")
def compte():
    if "email_utilisateur" not in session:
        return redirect(url_for("login"))
    
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row 
    cursor = conn.cursor()

    cursor.execute("SELECT id, autorisations, email FROM utilisateurs WHERE email = ?", (session["email_utilisateur"],))
    me = cursor.fetchone()
    if not me:
        conn.close()
        session.pop("email_utilisateur", None)
        return redirect(url_for("login"))

    my_id, my_auth, my_email = me
    target_id_param = request.args.get('id')

    if target_id_param:
        try:
            target_id = int(target_id_param)
        except ValueError:
            target_id = my_id
    else:
        target_id = my_id
    
    can_view = (target_id == my_id)

    if not can_view:
        cursor.execute("SELECT autorisations FROM utilisateurs WHERE id = ?", (target_id,))
        res = cursor.fetchone()
        
        if res:
            target_auth = res["autorisations"]
            
            if my_auth == 3:
                can_view = True
            elif my_auth == 2 and target_auth == 1:
                can_view = True
            
        else:
            conn.close()
            flash("Profil introuvable.", "danger")
            return redirect(url_for("compte"))

    if not can_view:
        conn.close()
        flash("Vous n'avez pas la permission d'accéder à ce profil.", "danger")
        return redirect(url_for("compte"))

    if target_id == my_id:
        target_email = my_email
    else:
        cursor.execute("SELECT email FROM utilisateurs WHERE id = ?", (target_id,))
        target_email = cursor.fetchone()["email"]

    user_tuple = get_user_data_full_tuple(target_email)
    target_role = user_tuple[5]
    

    unread_count = 0
    waiting_count = 0
    overdue_count = 0
    opp_count = 0
    projects_list = []
    documents = [] 
    
    aujourdhui = date.today().isoformat()
    is_me = (target_id == my_id)


    if is_me:
        cursor.execute("SELECT COUNT(*) FROM messages WHERE receiver_id = ? AND is_read = 0", (my_id,))
        unread_count = cursor.fetchone()[0]
        
        cursor.execute("SELECT * FROM documents WHERE user_id = ? ORDER BY date_upload DESC", (my_id,))
        documents = cursor.fetchall()

        if my_auth == 2:
            cursor.execute("SELECT * FROM commandes WHERE id_client = (SELECT id FROM client WHERE email = ?)", (my_email,))
            projects_list = cursor.fetchall()
            
            cursor.execute("SELECT COUNT(*) FROM commandes WHERE id_client = (SELECT id FROM client WHERE email = ?) AND status = 'waiting'", (my_email,))
            waiting_count = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM commandes WHERE id_client = (SELECT id FROM client WHERE email = ?) AND status = 'won' AND date_fin < ?", (my_email, aujourdhui))
            overdue_count = cursor.fetchone()[0]
        else:
            cursor.execute("SELECT * FROM commandes WHERE id_intervenants = ?", (my_id,))
            projects_list = cursor.fetchall()
            
            cursor.execute("SELECT COUNT(*) FROM commandes WHERE id_intervenants IS NULL AND status = 'waiting'")
            opp_count = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM commandes WHERE id_intervenants = ? AND status = 'won' AND date_fin < ?", (my_id, aujourdhui))
            overdue_count = cursor.fetchone()[0]

    else:
        if target_role == 1: 
             cursor.execute("SELECT * FROM commandes WHERE id_intervenants = ?", (target_id,))
             projects_list = cursor.fetchall()

    conn.close()

    return render_template(
        "compte.html", 
        user=user_tuple, 
        unread_messages=unread_count, 
        projects=projects_list,
        waiting_projects=waiting_count,
        opportunities=opp_count,
        overdue_invoices=overdue_count,
        active_page="compte",
        documents=documents,
        is_me=is_me
    )

@app.route('/intervenants')
def intervenants():
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute("SELECT id, autorisations, tags FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    user_data = cursor.fetchone()
    
    if not user_data:
        conn.close()
        return redirect(url_for('login'))

    my_id = user_data[0]
    my_auth = user_data[1]
    my_tags_raw = user_data[2] if user_data[2] else ""
    my_competencies_set = set([k.strip().lower() for k in my_tags_raw.split(',') if k.strip()])
    suggested_projects = []

    # --- INTERVENANT ---
    if my_auth == 1:
        query_projects = """--sql
            SELECT 
                c.id, 
                c.objets, 
                c.tags_intervenants, 
                c.description, 
                u.nom 
            FROM commandes c
            LEFT JOIN utilisateurs u ON c.id_client = u.id
            WHERE c.id_intervenants IS NULL 
              AND c.status = 'waiting'
        """
        cursor.execute(query_projects)
        available_projects = cursor.fetchall()
        
        for project in available_projects:
            p_id, p_objet, p_tags, p_desc, client_name = project
            p_tags_str = p_tags if p_tags else ""
            project_tags_set = set([k.strip().lower() for k in p_tags_str.split(',') if k.strip()])
            
            # --- ALGORITHME DE MATCHING ---
            common_tags_set = my_competencies_set.intersection(project_tags_set)
            nb_common = len(common_tags_set)
            nb_required = len(project_tags_set)

            if nb_required > 0:
                match_score = int((nb_common / nb_required) * 100)
            else:
                match_score = 100 
            
            suggested_projects.append({
                'id': p_id,
                'title': p_objet,
                'client_name': client_name if client_name else "Client Inconnu",
                'description': p_desc if p_desc else "Pas de description disponible.",
                'score': match_score,
                'common_tags': ", ".join(list(common_tags_set)) 
            })
        suggested_projects.sort(key=lambda x: x['score'], reverse=True)

    client_view_data = []

    # --- CLIENT ---
    if my_auth == 2:
        my_id_str = str(my_id)
        
        query_managed_clients = """
            SELECT id, nom_complet
            FROM Client
            WHERE ids_responsables = ? 
            OR ids_responsables LIKE ? 
            OR ids_responsables LIKE ?
            OR ids_responsables LIKE ?
        """
        params = (
            my_id_str,
            my_id_str + ',%',
            '%,' + my_id_str + ',%',
            '%,' + my_id_str
        )

        cursor.execute(query_managed_clients, params)
        res = cursor.fetchall()
        clients_map = {row[0]: row[1] for row in res}
        managed_client_ids = list(clients_map.keys())

        if managed_client_ids:

            placeholders = ','.join('?' for _ in managed_client_ids)
            
            query_my_projects = f"""--sql
                SELECT id, objets, tags_intervenants, id_client
                FROM commandes 
                WHERE id_client IN ({placeholders}) 
                AND status = 'waiting' 
                AND id_intervenants IS NULL
            """
            
            cursor.execute(query_my_projects, tuple(managed_client_ids))
            my_projects = cursor.fetchall()
            query_intervenants = "SELECT id, nom, tags FROM utilisateurs WHERE autorisations = 1"
            cursor.execute(query_intervenants)
            all_intervenants = cursor.fetchall()
            
            for project in my_projects:
                p_id, p_objet, p_tags_str, p_client_id = project
                
                current_company_name = clients_map.get(p_client_id, "Entreprise Inconnue")
                p_tags_str = p_tags_str if p_tags_str else ""
                required_tags_set = set([k.strip().lower() for k in p_tags_str.split(',') if k.strip()])
                candidates_for_this_project = []
                
                for inter in all_intervenants:
                    i_id, i_nom, i_tags_str = inter
                    
                    i_tags_str = i_tags_str if i_tags_str else ""
                    intervenant_tags_set = set([k.strip().lower() for k in i_tags_str.split(',') if k.strip()])
                    
                    common_tags = required_tags_set.intersection(intervenant_tags_set)
                    nb_common = len(common_tags)
                    nb_required = len(required_tags_set)
                    
                    if nb_required > 0:
                        score = int((nb_common / nb_required) * 100)
                    else:
                        score = 100 
                    
                    candidates_for_this_project.append({
                        'id': i_id,
                        'nom': i_nom,
                        'initiales': i_nom[:2].upper() if i_nom else "?",
                        'score': score,
                        'common_tags': ", ".join(list(common_tags)) if common_tags else "Aucun"
                    })
                
                candidates_for_this_project.sort(key=lambda x: x['score'], reverse=True)
                client_view_data.append({
                    'project_id': p_id,
                    'project_title': p_objet,
                    'client_name': current_company_name,
                    'required_tags': p_tags_str,
                    'candidates': candidates_for_this_project
                })
    conn.close()

    return render_template('intervenants.html', 
                            active_page='intervenants', 
                            my_auth=my_auth,
                            projects=suggested_projects,
                            client_data=client_view_data)

@app.route("/delete_account", methods=["POST"]) 
def delete_account():
    if "email_utilisateur" not in session:
        return redirect(url_for("login"))
    
    mot_verification = request.form.get("verification")
    
    if mot_verification != "Je souhaite supprimer mon compte":
        flash("La phrase de confirmation était incorrecte.", "error")
        return redirect(url_for("settings"))

    # 3. Suppression
    email = session["email_utilisateur"]
    try:
        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM utilisateurs WHERE email = ?", (email,))
        conn.commit()
        conn.close()

        session.clear()
        return redirect(url_for("index"))

    except Exception as e:
        print(f"Erreur lors de la suppression : {e}")
        return redirect(url_for("settings"))

import os

@app.route("/upload_document", methods=["POST"])
def upload_document():
    if 'email_utilisateur' not in session: return redirect(url_for('login'))
    
    file = request.files.get('file')
    
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    res = cursor.fetchone()
    
    if not res:
        conn.close()
        return redirect(url_for('login'))
        
    user_id = res[0]

    if file and file.filename != '':

        file.seek(0, os.SEEK_END)
        file_length = file.tell()
        file.seek(0)

        if file_length > MAX_FILE_SIZE:
            conn.close()
            flash("Le fichier dépasse la limite de 5 Mo.", "danger")
            print("Erreur : Fichier > 5Mo") 
            return redirect(url_for('compte', id=user_id))
        # -----------------------------------------

        filename = secure_filename(file.filename)

        if not os.path.exists(app.config['UPLOAD_FOLDER']):
            os.makedirs(app.config['UPLOAD_FOLDER'])
            
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
    
        cursor.execute("INSERT INTO documents (user_id, nom, chemin) VALUES (?, ?, ?)", 
                       (user_id, filename, filename)) 
        conn.commit()
        
    conn.close()     
    return redirect(url_for('compte', id=user_id))

@app.route("/delete_document/<int:doc_id>")
def delete_document(doc_id):
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    user = cursor.fetchone()
    
    if not user:
        conn.close()
        return redirect(url_for('login'))
    
    current_user_id = user['id']

    cursor.execute("SELECT * FROM documents WHERE id = ?", (doc_id,))
    document = cursor.fetchone()

    if document:

        if document['user_id'] == current_user_id:
            full_path = os.path.join(app.config['UPLOAD_FOLDER'], document['chemin'])
            
            if os.path.exists(full_path):
                try:
                    os.remove(full_path)
                except Exception as e:
                    print(f"Erreur lors de la suppression du fichier : {e}")
            
            cursor.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            conn.commit()
            flash("Document supprimé avec succès.", "success")
        else:
            flash("Vous n'avez pas le droit de supprimer ce document.", "danger")
            
    conn.close()
    return redirect(request.referrer)

@app.route("/download_document/<int:doc_id>")
def download_document(doc_id):

    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM documents WHERE id = ?", (doc_id,))
    document = cursor.fetchone()

    cursor.execute("SELECT id, autorisations FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    me = cursor.fetchone()

    conn.close()

    if document and me:
        if document['user_id'] == me['id'] or me['autorisations'] == 3:
            
            full_path = os.path.join(app.config['UPLOAD_FOLDER'], document['chemin'])

            if os.path.exists(full_path):
                return send_file(
                    full_path,
                    as_attachment=True,
                    download_name=document['nom']
                )
            else:

                flash("Erreur : Le fichier n'existe plus sur le serveur.", "danger")
                return redirect(request.referrer)
        else:
            flash("Accès refusé. Vous n'avez pas la permission.", "danger")
            return redirect(url_for('compte'))
    
    return redirect(request.referrer)

@app.route('/stats')
def stats():
    # ... (Début identique : sécurité et connexion BDD) ...
    if 'email_utilisateur' not in session: return redirect(url_for('login'))
    if session.get('autorisations') != 3: return redirect(url_for('dashboard'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # 1. UTILISATEURS
    cursor.execute("SELECT autorisations, COUNT(*) FROM utilisateurs GROUP BY autorisations")
    users_raw = cursor.fetchall()
    users_stats = {1: 0, 2: 0, 3: 0} 
    total_users = 0
    for role, count in users_raw:
        if role in users_stats: users_stats[role] = count
        total_users += count
    
    # LISTE PROPRE POUR CHART.JS (Intervenant, Client, Admin)
    # On force l'ordre pour que les couleurs correspondent
    users_chart_data = [users_stats[1], users_stats[2], users_stats[3]]

    cursor.execute("SELECT COUNT(*) FROM utilisateurs WHERE valide = 0")
    pending_users = cursor.fetchone()[0]

    # 2. PROJETS
    cursor.execute("SELECT status, COUNT(*) FROM commandes GROUP BY status")
    projects_raw = cursor.fetchall()
    projects_stats = {'draft': 0, 'waiting': 0, 'nego': 0, 'won': 0, 'finished': 0}
    total_projects = 0
    for status, count in projects_raw:
        s_key = (status or 'draft').lower()
        if s_key in projects_stats: projects_stats[s_key] += count
        total_projects += count

    # LISTE PROPRE POUR CHART.JS
    # Ordre : Brouillon, En attente, Nego, Validé, Terminé
    projects_chart_data = [
        projects_stats['draft'], 
        projects_stats['waiting'], 
        projects_stats['nego'], 
        projects_stats['won'], 
        projects_stats['finished']
    ]

    # 3. SKILLS (Offre vs Demande)
    from collections import Counter # S'assurer que c'est importé
    
    # Offre
    cursor.execute("SELECT tags FROM utilisateurs WHERE autorisations = 1")
    tags_supply = []
    for row in cursor.fetchall():
        if row[0]: tags_supply.extend([t.strip().lower() for t in row[0].split(',') if t.strip()])
    supply_counter = Counter(tags_supply)

    # Demande
    cursor.execute("SELECT tags_intervenants FROM commandes")
    tags_demand = []
    for row in cursor.fetchall():
        if row[0]: tags_demand.extend([t.strip().lower() for t in row[0].split(',') if t.strip()])
    demand_counter = Counter(tags_demand)

    # Fusion des clés pour le graphique
    top_10_supply = dict(supply_counter.most_common(10))
    top_10_demand = dict(demand_counter.most_common(10))
    
    # On prend tous les tags présents dans le top 10 offre OU demande
    all_skills_keys = list(set(list(top_10_supply.keys()) + list(top_10_demand.keys())))
    all_skills_keys.sort() # On trie par ordre alphabétique

    # On prépare les valeurs correspondantes
    skills_supply_data = [supply_counter[k] for k in all_skills_keys]
    skills_demand_data = [demand_counter[k] for k in all_skills_keys]

    # 4. AUTRES KPI
    cursor.execute("SELECT COUNT(*) FROM messages")
    total_messages = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM documents")
    total_documents = cursor.fetchone()[0]

    # 5. INTERACTIONS
    try:
        cursor.execute("SELECT action, COUNT(*) FROM interactions GROUP BY action")
        interactions_raw = cursor.fetchall()
        interactions_stats = {'like': 0, 'dislike': 0}
        for action, count in interactions_raw:
            interactions_stats[action] = count
    except:
        interactions_stats = {'like': 0, 'dislike': 0}
    
    conn.close()

    return render_template('stats.html', 
                           active_page='stats',
                           total_users=total_users,
                           pending_users=pending_users,
                           total_projects=total_projects,
                           total_messages=total_messages,
                           total_documents=total_documents,
                           interactions_stats=interactions_stats,
                           users_chart_data=users_chart_data,
                           projects_chart_data=projects_chart_data,
                           skills_labels=all_skills_keys,
                           skills_supply_data=skills_supply_data,
                           skills_demand_data=skills_demand_data
                           )

# =============================
# LANCEMENT SERVEUR
# =============================
if __name__ == "__main__":
    app.run(debug=True)
