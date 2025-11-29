from flask import Flask, request, render_template, redirect, url_for, session, flash
import os
import sqlite3
import hashlib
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
# FONCTION UTILITAIRE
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


# =============================
# PAGE D'ACCUEIL
# =============================
@app.route("/")
def index():
    # Si l'utilisateur n'est pas connecté, redirection automatique
    if "email_utilisateur" not in session:
        return redirect(url_for("welcome"))
    return render_template("index.html")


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
            """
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

@app.route('/projets') # TODO: Fiche Projet + rendre fonctionnel
def projects():
    return render_template('projects.html', active_page='projects')

@app.route('/propositions') # TODO: Rendre fonctionnel ( + relier a la db)
def proposals():
    return render_template('proposals.html', active_page='proposals')

@app.route('/tinder') # TODO: Rendre fonctionnel ( + relier a la db)
def tinder():
    return render_template('tinder.html', active_page='tinder')

@app.route('/chat') # TODO: Rendre fonctionnel ( + relier a la db)
def chat():
    return render_template('chat.html', active_page='chat')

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

    # --- PARTIE 1 : SAUVEGARDE (Si on clique sur le bouton) ---
    if request.method == 'POST':
        try:
            # 1. Récupération des données du formulaire
            nom = request.form.get('nom')
            email = request.form.get('email')
            tags_str = request.form.get('tags') # "tag1, tag2"
            nouveau_mdp = request.form.get('new_password')
            
            # Données de session uniquement
            langue = request.form.get('langue')
            devise = request.form.get('devise')

            # 2. Nettoyage des tags (transforme " a, b " en "a,b")
            # Si le champ est vide, on stocke une chaîne vide
            tags_clean = ",".join([t.strip() for t in tags_str.split(',') if t.strip()]) if tags_str else ""

            # 3. Mise à jour de la Base de Données (Utilisateurs)
            # On ne touche PAS à la langue/devise ici car elles ne sont pas en DB
            if nouveau_mdp:
                # Si l'utilisateur a écrit un nouveau mot de passe
                hashed_pw = generate_password_hash(nouveau_mdp)
                cursor.execute("""
                    UPDATE utilisateurs 
                    SET nom = ?, email = ?, tags = ?, mot_de_passe = ? 
                    WHERE email = ?
                """, (nom, email, tags_clean, hashed_pw, session['email_utilisateur']))
            else:
                # Sinon on garde l'ancien mot de passe
                cursor.execute("""
                    UPDATE utilisateurs 
                    SET nom = ?, email = ?, tags = ?
                    WHERE email = ?
                """, (nom, email, tags_clean, session['email_utilisateur']))

            conn.commit()

            # 4. Mise à jour de la SESSION (Cookies)
            # C'est ici qu'on stocke les préférences volatiles
            session['langue'] = langue
            session['devise'] = devise
            
            # Si l'email a changé, il faut mettre à jour la session sinon au prochain clic on est déconnecté
            session['email_utilisateur'] = email 
            session['nom_utilisateur'] = nom

            flash("Paramètres mis à jour avec succès !", "success")
        
        except sqlite3.IntegrityError:
            flash("Erreur : Cet email est déjà utilisé.", "danger")
        except Exception as e:
            flash(f"Une erreur est survenue : {e}", "danger")
        finally:
            conn.close()
            
        # On recharge la page pour voir les changements
        return redirect(url_for('settings'))

    # --- PARTIE 2 : AFFICHAGE (GET) ---
    
    # On récupère les infos actuelles de la DB
    cursor.execute("SELECT * FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    row = cursor.fetchone()
    conn.close()

    if row:
        utilisateur = list(row)
        
        # Gestion des tags pour l'affichage (DB stocke "tag1,tag2", Python veut ["tag1", "tag2"])
        # index 4 correspond à la colonne tags (vérifie l'ordre de tes colonnes si besoin)
        if utilisateur[4]:
            utilisateur[4] = utilisateur[4].split(",")
        else:
            utilisateur[4] = []
            
        # On ajoute l'avatar (supposé ne pas être en base mais calculé)
        utilisateur.append(get_gravatar_url(email=utilisateur[2]))

        return render_template('settings.html', active_page='settings', user=utilisateur)
    
    return redirect(url_for('login'))


# =============================
# LANCEMENT SERVEUR
# =============================
if __name__ == "__main__":
    app.run(debug=True)