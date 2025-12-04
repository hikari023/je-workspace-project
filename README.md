# Prospector - Guide rapide

## Création d'un compte client pour tester la page "Projets"

La page projets côté client s'affiche dès qu'un utilisateur possède un rôle client (``autorisations > 1``). Vous pouvez créer ce compte de deux manières :

1. **Depuis le formulaire d'inscription** (`/register`)
   - Renseignez le nom, l'e-mail et le mot de passe.
   - Choisissez **"Client (accès demande de projet)"** dans le champ *Type de compte*.
   - (Optionnel) Ajoutez quelques tags séparés par des virgules, par exemple ``marketing, design``.

2. **En SQL direct dans la table `utilisateurs`**
   - Les colonnes clés sont :
     - `email`, `password`, `nom`
     - `tags` : liste de tags séparés par des virgules (ex. `"marketing,design"`)
     - `autorisations` :
       - `1` = intervenant / staff
       - `2` = client (accès à la page projets avec formulaire de demande)
       - `3` = admin
   - Exemple d'insertion :
     ```sql
     INSERT INTO utilisateurs (nom, email, password, tags, autorisations)
     VALUES ('Client Démo', 'client@example.com', 'motdepasse', 'marketing,design', 2);
     ```

Une fois connecté avec un compte dont `autorisations >= 2`, vous serez dirigé vers la page projets version client et pourrez créer des demandes.

## Tables générées automatiquement
- Une visite de la page `/projets` crée automatiquement les tables de base `client`, `jalon` et `commandes` si elles sont absentes d'une base vierge.
- La colonne `description` est ajoutée à `commandes` si elle manque pour stocker le détail de la demande.
