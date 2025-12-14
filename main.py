from flask import Flask, request, render_template, redirect, url_for, session, flash, jsonify
import os
import sqlite3
import hashlib
from datetime import datetime, date
from urllib.parse import urlencode
from werkzeug.security import generate_password_hash

def get_gravatar_url(email, size=80, default='identicon', rating='g'):
    """
    Generates a Gravatar URL for a given email address.

    :param email: The user's email address.
    :param size: The size of the avatar in pixels (default 80).
    :param default: The default image type if no gravatar is found (e.g., 'mm', 'identicon', 'monsterid').
    :param rating: The rating of the avatar (e.g., 'g', 'pg', 'r', 'x').
    :return: The complete Gravatar image URL.
    """
    email_clean = email.strip().lower()
    email_hash = hashlib.sha256(email_clean.encode('utf-8')).hexdigest()
    query_params = urlencode({
        's': str(size),
        'd': default,
        'r': rating
    })
    return f"https://www.gravatar.com/avatar/{email_hash}?{query_params}"

DATABASE = 'static/dk_bdd.db'

app = Flask(__name__)
app.secret_key = "9f6f6bf0b2ff2c66ecfecce096f363dae01313d84891368c423687155451b778"

# =============================
# FONCTIONS UTILITAIRES
# =============================
def recherche_utilisateur(email, mot_de_passe):
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, nom, email, password FROM utilisateurs WHERE email = ? AND password = ?",
        (email, mot_de_passe),
    )
    utilisateur = cursor.fetchone()
    conn.close()
    return utilisateur  # soit un tuple, soit None

def get_user_data_full_tuple(email):
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute("SELECT id, nom, email, password, tags, autorisations FROM utilisateurs WHERE email = ?", (email,))
    user_data = cursor.fetchone() 
    conn.close()
    if user_data:
        gravatar_url = get_gravatar_url(user_data[2])
        return user_data + (gravatar_url,)
    return None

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
        donnees = request.form
        email = donnees.get("email")
        mdp = donnees.get("mdp")

        utilisateur = recherche_utilisateur(email, mdp)

        if utilisateur is not None:
            print("utilisateur trouvé")
            print(utilisateur)
            # utilisateur = (id, nom, email, password)
            session["email_utilisateur"] = utilisateur[2]  # email
            session["nom_utilisateur"] = utilisateur[1] 
            session["gravatar_url"] = get_gravatar_url(email)
            
            # misceleanous (je sais ça sert fondamentalement à rien mais c'est pour me faire plaisir)
            session["devise"] = "eur" # euro ou dollar
            session["langue"] = "fr"  # fr / eng / esp
            return redirect(url_for("index"))
        else:
            print("utilisateur inconnu")
            return render_template("login.html", error="Adresse ou mot de passe incorrect.")
    else:
        print(session)
        if "email_utilisateur" in session:
            return redirect(url_for("index"))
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

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()

        cursor.execute(
            """--sql
            CREATE TABLE IF NOT EXISTS utilisateurs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL
            )
            """
        )
        conn.commit()

        cursor.execute("SELECT * FROM utilisateurs WHERE email = ?", (email,))
        utilisateur = cursor.fetchone()

        if utilisateur is None:
            cursor.execute(
                "INSERT INTO utilisateurs (nom, email, password) VALUES (?, ?, ?)",
                (nom, email, mdp),
            )
            conn.commit()
            conn.close()
            # connexion automatique
            session["email_utilisateur"] = email

            # misceleanous (je sais ça sert fondamentalement à rien mais c'est pour me faire plaisir)
            session["devise"] = "eur" # euro ou dollar
            session["langue"] = "fr"  # fr / eng / esp
            return redirect(url_for("index"))
        else:
            conn.close()
            # on renvoie la page avec un message d'erreur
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
    session.pop("email_utilisateur", None)
    print(session)
    return redirect(url_for("login"))

# =============================
# PAGE DASHBOARD
# =============================
@app.route('/dashboard') # TODO: Cohérence avec l'affichage de base
def dashboard():
    return render_template('dashboard.html', active_page='dashboard')

@app.route('/projets')
def projects():
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    project_id = request.args.get('p')
    if project_id:

        # Protection Pour éviter que des chenapants éssaie de consulter un projet sans en faire partie
        query = """--sql
            SELECT u.email, cl.email FROM commandes c
            LEFT JOIN client cl ON c.id_client = cl.id
            LEFT JOIN utilisateurs u ON c.id_intervenants = u.id
            WHERE c.id = ?
            """
        
        cursor.execute(query, (project_id,))
        res = cursor.fetchone()
        
        print(session)
        if not res or session["email_utilisateur"] not in res:
            flash("Accès refusé", "danger")
            return redirect(url_for('projects'))
        

        # On récupère les infos du projet, du client ET du jalon lié
        query_detail = """--sql
            SELECT 
                c.id, c.objets, c.date_debut, c.date_fin, c.status, c.tags_intervenants,
                cl.nom_complet, cl.email, cl.secteur,
                j.nom, j.taches, j.date_limite
            FROM commandes c
            LEFT JOIN client cl ON c.id_client = cl.id
            LEFT JOIN jalon j ON c.jalons_id = j.id
            WHERE c.id = ?
        """
        cursor.execute(query_detail, (project_id,))
        row = cursor.fetchone()
        conn.close()

        if row:
            taches_list = row[10].split(',') if row[10] else []
            
            tags_list = row[5].split(',') if row[5] else []

            project_data = {
                'id': row[0],
                'titre': row[1],
                'date_debut': row[2],
                'date_fin': row[3],
                'status': row[4] if row[4] else 'En cours',
                'tags': tags_list,
                'client': {
                    'nom': row[6],
                    'contact': row[7],
                    'secteur': row[8],
                    'email': row[7]
                },
                'jalon': {
                    'nom': row[9],
                    'taches': taches_list,
                    'date_limite': row[11]
                }
            }
            return render_template('project_frame.html', active_page='projects', p=project_data)
        else:
            return redirect(url_for('projects'))
    else:
        cursor.execute("SELECT id, autorisations FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
        user_data = cursor.fetchone()
        
        # 1 = Intervenant 
        # 2 = Client
        # 3 = Admin
        user_id = user_data[0]
        user_role = user_data[1]

        is_client = (user_role > 1)

        query = """
            SELECT 
                c.id, 
                c.objets,
                c.date_debut, 
                c.date_fin, 
                c.tags_intervenants,
                cl.nom_complet       -- CORRECTION 1 : le champ est 'nom_complet' dans la table client
            FROM commandes c
            JOIN client cl ON c.id_client = cl.id  -- CORRECTION 2 : on lie la FK 'id_client' à l'ID du client
            WHERE c.id_intervenants = ?
            ORDER BY c.date_fin ASC
        """
        
        cursor.execute(query, (user_id,))
        projets_db = cursor.fetchall()
        conn.close()

        projects_list = []
        
        # p = (id, objets, date_debut, date_fin, tags, nom_client)
        for p in projets_db:
            
            fmt = '%Y-%m-%d'
            try:
                d_debut = datetime.strptime(p[2], fmt).date() if p[2] else date.today()
                d_fin   = datetime.strptime(p[3], fmt).date() if p[3] else None
                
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
                # Si les dates sont mal formatées dans la DB
                percent = 0
                days_left = 0
                d_fin = "Inconnue"

            tags_list = p[4].split(',') if p[4] else []

            project_data = {
                'id':        p[0],
                'titre':     p[1],
                'client':    p[5],
                'tags':      tags_list,
                'percent':   percent,
                'days_left': days_left,
                'date_fin':  d_fin,
                'initiale':  p[1][0].upper() if p[1] else "?",
                'color_class': 'green' if percent == 100 else ('blue' if percent > 50 else 'yellow')
            }
            
            projects_list.append(project_data)

        return render_template('projects.html', active_page='projects', projects=projects_list, get_gravatar_url=get_gravatar_url, is_client=is_client)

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

    other_user_id = request.args.get('contact_id')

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

    # --- AFFICHAGE (GET) ---
    contacts = []
    
    if my_auth == 1:
        query_contacts = "SELECT id, nom FROM utilisateurs WHERE autorisations > 1"
    else:
        query_contacts = "SELECT id, nom FROM utilisateurs WHERE autorisations = 1"
        
    cursor.execute(query_contacts)
    users_raw = cursor.fetchall()

    for u in users_raw:
        contacts.append({
            'id': u[0],
            'nom': u[1],
            'initiales': u[1][:2].upper() if u[1] else "?",
            'active': (str(u[0]) == str(other_user_id))
        })

    messages = []
    active_contact_name = "Sélectionnez un contact"

    if other_user_id:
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
                'time': msg[2][11:16]
            })

    conn.close()

    return render_template('chat.html', 
                           active_page='chat', 
                           contacts=contacts, 
                           messages=messages, 
                           active_contact_name=active_contact_name,
                           selected_id=other_user_id)

@app.route('/tinder/action/<int:prospect_user_id>/<action>', methods=['POST'])
def tinder_action(prospect_user_id, action):
    if 'email_utilisateur' not in session:
        return jsonify({'success': False, 'message': 'Non authentifié'}), 401

    if action not in ['LIKE', 'PASS']:
        return jsonify({'success': False, 'message': 'Action non valide'}), 400

    if 'swipable_ids' in session:
        swipable_ids = session['swipable_ids']
        if prospect_user_id in swipable_ids:
            new_ids = [p_id for p_id in swipable_ids if p_id != prospect_user_id]
            session['swipable_ids'] = new_ids
        
    return jsonify({'success': True, 'action': action})

def calcul_match():
    return 0

@app.route('/tinder', methods=['GET'])
def tinder():
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    
    cursor.execute("SELECT id FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    user_id = cursor.fetchone()[0]

    query_all_prospects = """--sql
        SELECT id FROM utilisateurs 
        WHERE autorisations == 1 AND id != ?
    """
    cursor.execute(query_all_prospects, (user_id,))
    session['swipable_ids'] = [row[0] for row in cursor.fetchall()]
        
    swipable_ids = session.get('swipable_ids', [])
    current_prospect = None
    
    if swipable_ids:
        # On prend le premier ID disponible dans la liste de session
        current_prospect_id = swipable_ids[0]
        
        # Récupérer les données de cet utilisateur/client
        cursor.execute("""--sql
            SELECT nom, autorisations 
            FROM utilisateurs WHERE id = ?
        """, (current_prospect_id,))
        user_data = cursor.fetchone()
        
        if user_data:
            current_prospect = {
                'id': current_prospect_id,
                'nom': user_data[0],
                'role': f"Prospecteur",
                'description': "ligne d'information à ajouter dans la BDD", 
                'taux_match': calcul_match(), 
                'initiales': user_data[0][:2].upper() if user_data[0] else "?"
            }
        
    conn.close()
    
    return render_template('tinder.html', current_prospect=current_prospect)


@app.route('/invoices') # TODO: Rendre fonctionnel ( + relier a la db)
def invoices():
    return render_template('invoices.html', active_page='invoices')


@app.route('/settings', methods=['GET', 'POST'])
def settings():
    print(session)
    # Sécurité : on vérifie si connecté
    if 'email_utilisateur' not in session:
        return redirect(url_for('login'))

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    # --- SAUVEGARDE ---
    if request.method == 'POST':
        try:
            nom         = request.form.get('nom')
            email       = request.form.get('email')
            tags_str    = request.form.get('tags')
            nouveau_mdp = request.form.get('new_password')
            
            # Stocké dans session
            langue = request.form.get('langue')
            devise = request.form.get('devise')
            tags_clean = ",".join([t.strip() for t in tags_str.split(',') if t.strip()]) if tags_str else ""

            # MAJ BDD
            if nouveau_mdp:
                cursor.execute(
                """
                    UPDATE utilisateurs 
                    SET nom = ?, email = ?, tags = ?, password = ? 
                    WHERE email = ?
                """, 
                (nom, email, tags_clean, nouveau_mdp, session['email_utilisateur']))
            else:
                cursor.execute(
                """
                    UPDATE utilisateurs 
                    SET nom = ?, email = ?, tags = ?
                    WHERE email = ?
                """, 
                (nom, email, tags_clean, session['email_utilisateur']))

            conn.commit()

            # Cookies
            session['langue'] = langue
            session['devise'] = devise
            session['email_utilisateur'] = email 
            session['nom_utilisateur'] = nom

            flash("Paramètres mis à jour avec succès !", "success")
        
        except sqlite3.IntegrityError:
            flash("Erreur : Cet email est déjà utilisé.", "danger")
        except Exception as e:
            flash(f"Une erreur est survenue : {e}", "danger")
        finally:
            conn.close()
            
        # On recharge la page
        return redirect(url_for('settings'))

    # --- AFFICHAGE ---
    cursor.execute("SELECT * FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    row = cursor.fetchone()
    conn.close()

    if row:
        utilisateur = list(row)
        
        # Gestion des tags
        if utilisateur[4]:
            utilisateur[4] = utilisateur[4].split(",")
        else:
            utilisateur[4] = []
        
        utilisateur.append(get_gravatar_url(email=utilisateur[2]))
        return render_template('settings.html', active_page='settings', user=utilisateur)
    
    return redirect(url_for('login'))


@app.route("/compte")
def compte():
    user_email = session.get("email_utilisateur")
    if not user_email:
        return redirect(url_for("login"))
    
    user_tuple = get_user_data_full_tuple(user_email)
    if user_tuple is None:
        session.pop("email_utilisateur", None)
        return redirect(url_for("login"))
    
    return render_template("compte.html", user=user_tuple, active_page="compte")

# =============================
# LANCEMENT SERVEUR
# =============================
if __name__ == "__main__":
    app.run(debug=True)