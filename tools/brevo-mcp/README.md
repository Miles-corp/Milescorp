# MCP Brevo — outil local pour MILES

Serveur MCP stdio minimal (sans dépendance) qui permet à l'agent OpenCode de gérer Brevo
pour le vote officiel du site MILES : vérifier le compte, lister/ajouter un expéditeur,
envoyer un e-mail de test, lire les événements de livraison.

## 1. Créer la clé API Brevo (côté utilisateur, une seule fois)

1. Se connecter à https://app.brevo.com/ avec **`milescorp.contact@gmail.com`** (ou le compte
   Brevo existant).
2. Vérifier l'expéditeur **`milescorp.contact@gmail.com`** dans
   *Transactional → Senders / Expéditeurs* (cliquer sur le lien reçu par e-mail).
3. Créer une clé API dans *SMTP & API → API Keys* (nom : `MILES site vote`, droit d'envoi
   transactionnel).
4. Enregistrer la clé **localement uniquement**, une seule ligne, dans :

   `C:\Users\StanC\.config\opencode\brevo-api-key.txt`

   (ou définir la variable d'environnement `BREVO_API_KEY`). **Ne jamais** coller la clé dans
   le chat, un fichier du dépôt, un document ou un commit.

## 2. Configuration OpenCode

L'entrée `brevo` est ajoutée dans `C:\Users\StanC\.config\opencode\opencode.json` :

```json
"brevo": {
  "type": "local",
  "command": ["node", "C:\\Users\\StanC\\Desktop\\Milescorp\\tools\\brevo-mcp\\server.mjs"],
  "enabled": true
}
```

Redémarrer OpenCode (ou ouvrir une nouvelle session) pour charger le serveur MCP. Le serveur
relit la clé à chaque appel : pas besoin de redémarrer après avoir créé le fichier de clé.

## 3. Outils exposés

- `brevo_status` : état du compte Brevo connecté (sans jamais exposer la clé).
- `brevo_list_senders` : liste des expéditeurs et de leur statut `active`.
- `brevo_add_sender` : ajoute un expéditeur (déclenche l'e-mail de validation Brevo).
- `brevo_send_email` : envoie un e-mail transactionnel.
- `brevo_send_test_vote_email` : envoie un e-mail de test du vote officiel MILES.
- `brevo_list_events` : derniers événements transactionnels (livraison, bounce, etc.).

## 4. Utilisation sans MCP (dépannage)

```powershell
node C:\Users\StanC\Desktop\Milescorp\tools\brevo-mcp\server.mjs --call brevo_status '{}'
node C:\Users\StanC\Desktop\Milescorp\tools\brevo-mcp\server.mjs --call brevo_list_senders '{}'
```

## Sécurité

- La clé API n'est jamais imprimée ni renvoyée par le serveur.
- Si elle fuit : la supprimer dans Brevo → API Keys, en créer une nouvelle et remplacer le
  fichier local + la variable Netlify `BREVO_API_KEY`.
- Ne pas commiter `C:\Users\StanC\.config\opencode\brevo-api-key.txt` (hors dépôt).
