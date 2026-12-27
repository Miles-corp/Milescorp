# Prompt prêt à coller — faire voir le site MILES à un ami

- **Auteur** : Agent A
- **Date** : 2026-12-24
- **Objet** : lancer localement le nouveau site public MILES depuis GitHub, avec le système de like fonctionnel, sans toucher au site de contrôle ni à Netlify.

Copie tout le bloc ci-dessous dans l'agent / le terminal de ton ami :

```text
Tu es mon assistant technique. Objectif : récupérer et lancer localement le nouveau site public MILES depuis GitHub pour que je puisse le voir dans mon navigateur. Exécute les commandes toi-même et guide-moi jusqu'à ce que la page s'affiche.

Dépôt public : https://github.com/Miles-corp/miles-companion-site.git
Branche à utiliser : main uniquement.
Version attendue : le nouveau site public cinématique MILES (ouverture 3D MILES bleu/cyan/violet, cadre blanc fin, musique libre Trap/Disco/Bombinsound, vote officiel vérifié en pied de page : soit par e-mail avec bouton de confirmation, soit via un compte du site).
Ne pas utiliser l'ancienne version de présentation : si un ancien dossier local du site existe (sans src/components/opening/CurtainReveal.tsx ou sans Bombinsound dans src/lib/soundtrack.ts), ne le modifie pas : clone le dépôt dans un nouveau dossier propre (par exemple ~/miles-site ou C:\Users\<moi>\Desktop\miles-site).
Le site de contrôle (cockpit Miles Companion : routes protégées, Layout, pages Home/Device/Chat/Settings/Forfaits/Caméra, netlify/functions/api.mjs) doit rester intact : ne supprime aucune route ni aucun fichier de contrôle.

Étapes :
1. Vérifie les prérequis : Node.js 22 LTS (ou plus récent), npm, Git et un navigateur récent (Chrome/Edge/Firefox). Vérifie avec : node -v, npm -v, git --version. Si Node manque, installe Node 22 LTS depuis https://nodejs.org (ou avec winget install OpenJS.NodeJS.LTS sous Windows), puis rouvre le terminal.
2. Place-toi dans un dossier de travail propre et clone le dépôt :
   git clone https://github.com/Miles-corp/miles-companion-site.git
   cd miles-companion-site
   git checkout main
   git pull --ff-only origin main
   Vérifie que git log -1 --oneline ne contient pas une vieille version et que ces fichiers existent : src/components/opening/CurtainReveal.tsx, src/components/opening/CurtainWord3D.tsx, src/lib/soundtrack.ts (avec Bombinsound), public/assets/audio/sub_clair-trap-instrumental.mp3, public/assets/audio/bombinsound-retro-funky-groove-2.mp3.
3. Installe les dépendances : npm ci (si npm ci échoue, utilise npm install).
4. Construis la version publique MILES (ne pas lancer npm run dev : le proxy /api de dev pointe vers la box, pas vers le serveur local de vote) :
   - PowerShell : $env:VITE_PUBLIC_COPY="1"; npm run build
   - cmd.exe : set VITE_PUBLIC_COPY=1 && npm run build
   - macOS/Linux : VITE_PUBLIC_COPY=1 npm run build
   Vérifie que dist/index.html et dist/assets/audio/ contiennent bien les fichiers.
5. Lance le serveur local avec l'API de vote intégrée pour le système de like :
   node e2e/static-server.mjs dist 4181
   Laisse ce terminal ouvert. Si le port 4181 est déjà utilisé, utilise 4182 et adapte l'URL.
6. Vérifie que le serveur répond puis ouvre dans le navigateur :
   http://127.0.0.1:4181/
7. Contrôles visibles à faire :
   - l'ouverture 3D « MILES » s'affiche (lettres bleu/cyan/violet, sans battement), puis le cadre blanc fin s'ouvre en douceur avec le glissement lumineux et le site apparaît ;
   - les pages http://127.0.0.1:4181/, http://127.0.0.1:4181/soutenir et http://127.0.0.1:4181/partenaires s'affichent sans erreur console ;
   - la musique libre se lance après un clic sur « Son » (ou toute interaction) ;
   - en bas de page, la section « Ça vous a plu ? » (vote officiel) : cliquer « J'aime » ouvre le panneau de vérification.
     * Par e-mail : saisir une adresse, cliquer « Envoyer l'e-mail de confirmation » (une pop-up s'ouvre avec les 3 étapes) ; en aperçu local, aucun e-mail réel n'est envoyé : un bouton « Confirmer mon vote (aperçu local) » s'affiche ; l'ouvrir dans un nouvel onglet, confirmer, puis revenir à l'onglet initial (mise à jour automatique) : le compteur passe à 1 et « Vote officiel vérifié » s'affiche. En production, l'onglet s'ouvre directement sur la boîte mail (Gmail/Outlook/Orange/Free/etc.).
     * Par compte : onglet « Mon compte », créer un compte (e-mail + mot de passe de 8 caractères minimum) puis voter : le compteur passe à 1 et « Vote officiel vérifié (compte) » s'affiche ; se déconnecter puis se reconnecter fonctionne.
     * Cliquer à nouveau sur le même pouce retire le vote (retour à 0) ; cliquer sur l'autre change le vote ; recharger la page conserve le vote officiel ;
   - le site de contrôle reste bien présent dans le code (ne rien supprimer).
8. Si quelque chose échoue : donne-moi les commandes exécutées, le message d'erreur complet, la version de Node et le contenu de dist/build-info.json. Ne pousse rien sur GitHub, ne déploie rien sur Netlify et ne supprime aucun fichier du dépôt.
9. Quand tout fonctionne, donne-moi l'URL locale ouverte et laisse le serveur tourner. Pour l'arrêter plus tard : Ctrl+C dans le terminal.
```
