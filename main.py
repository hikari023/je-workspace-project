from flask import Flask, request, render_template, redirect, url_for, session
import os
import sqlite3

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

@app.route('/settings') # TODO: Je suis en train de m'en occuper
def settings():

    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    print(session)
    print(session['email_utilisateur'])
    cursor.execute("SELECT * FROM utilisateurs WHERE email = ?", (session['email_utilisateur'],))
    utilisateur = cursor.fetchone()
    conn.close()
    print(utilisateur)

    return render_template('settings.html', active_page='settings', user=utilisateur)

# =============================
# LANCEMENT SERVEUR
# =============================
if __name__ == "__main__":
    app.run(debug=True)