# Guide MILES — documentation interactive

Ouvre `index.html` dans un navigateur (double-clic, aucun serveur requis) :

- navigation par catégories et recherche dans les fiches ;
- **assistant local intégré** (barre de chat) qui lit uniquement `knowledge.js` et répond aux questions du type « Comment mettre à jour les logiciels des collègues ? », « Où se trouve /etc/miles-ab-update/github.token ? », « Comment approuver une ISO en sandbox ? » ;
- aucun appel réseau, aucune donnée envoyée, aucun secret stocké.

Fichiers : `index.html`, `styles.css`, `app.js` (moteur de recherche lexicale + intentions + réponses), `knowledge.js` (fiches d'aide).

Pour ajouter une information : compléter un objet dans `knowledge.js` (id, category, title, tags, summary, steps, note, related).
