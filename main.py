from flask import Flask, request, render_template, redirect, url_for, session
import os
import sqlite3

DATABASE = 'prospector.db'

app = Flask(__name__)
app.secret_key = "9f6f6bf0b2ff2c66ecfecce096f363dae01313d84891368c423687155451b778"

# cette fonction est attrocement codé la vérification est bancale elle contient forcément des failles de sécurité
def recherche_utilisateur(nom_utilisateur, mot_de_passe):
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM utilisateurs WHERE nom = ? AND password = ?", (nom_utilisateur, mot_de_passe))
    utilisateur = cursor.fetchone()
    if utilisateur[1] is not None:
        return utilisateur
    return None


@app.route("/")
def index():
    return render_template("index.html")

@app.route("/login", methods=["POST", "GET"])
def login():
    if request.method == "POST":
        donnees = request.form
        nom = donnees.get('nom')
        mdp = donnees.get('mdp')

        utilisateur = recherche_utilisateur(nom, mdp)

        if utilisateur is not None:
            print("utilisateur trouvé")
            print(utilisateur)
            session['nom_utilisateur'] = utilisateur[1]
            session['email_utilisateur'] = utilisateur[2] # c'est pas bien de faire ça
            print(session)
            return redirect(url_for('index'))
        else:
            print("utilisateur inconnu")
            return redirect(request.url)
    else:
        print(session)
        if 'nom_utilisateur' in session:
            return redirect(url_for('index'))
        return render_template("login.html")
        
@app.route("/register", methods=["POST", "GET"])
def register():
    if request.method == "POST":
        donnees = request.form
        email = donnees.get('email')
        nom = donnees.get('nom')
        mdp = donnees.get('mdp')

        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()
        cursor.execute("CREATE TABLE IF NOT EXISTS utilisateurs (id INTEGER PRIMARY KEY, nom TEXT, password TEXT)")
        conn.commit()

        cursor.execute("SELECT * FROM utilisateurs WHERE nom = ? AND email = ? AND password = ?", (nom, email, mdp))
        utilisateur = cursor.fetchone()

        if utilisateur is None:
            cursor.execute("INSERT INTO utilisateurs (nom, email, password) VALUES (?, ?, ?)", (nom, email, mdp))
            conn.commit()
            print("utilisateur enregistré")
            return redirect(url_for('login'))
        else:
            print("utilisateur déjà existant")
            return redirect(request.url)
    else:
        return render_template("register.html")

@app.route('/logout')
def logout():
    print(session)
    session.pop('nom_utilisateur', None)
    print(session)
    return redirect(url_for('login'))

app.run()