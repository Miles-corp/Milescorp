# Refonte site 2027-01-02 — site unifié, comptes MILES, cockpit, /carte

## Décisions / livré

- **Site unifié** (dépôt `miles-companion-site`, commit local `9e64dc8`, **NON POUSSÉ** : un push sur `main` déclenche un déploiement Netlify, interdit avant le 2027-01-12 09:00 Paris + validation) :
  - suppression du mode `VITE_PUBLIC_COPY` / bandeau « Copie publique » ; un seul build sert la vitrine, les comptes MILES et l'accès au cockpit ;
  - détection à l'exécution (`AuthProvider`) : Companion joignable → mode box (porte + comptes locaux + cockpit) ; sinon → mode site public (comptes MILES + vitrine à `/`, cockpit via box enregistrée) ;
  - sonde `/api/companion/gate` avec réponse cloud explicite `{companion:false, cloud:true}` (plus de 404 console).
- **Comptes MILES** (Netlify Functions `api-core.mjs`, Blobs `miles-public-v2`) :
  - session opaque `miles_session` (cookie HttpOnly/SameSite=Lax 30 j, jeton haché stocké, révocable) ;
  - Google OAuth `next=account` (upsert compte, `google_sub_hash`, aucun jeton Google conservé) + lien magique e-mail (`/api/auth/email/start|confirm`, Brevo, `localLoginUrl` en aperçu local) ;
  - `/api/account/me`, `profile`, `boxes` (GET/POST/DELETE, URL locale/Tailscale/HTTPS, max 5), `logout` ; legacy `/api/account/register|login|me` conservé ;
  - pages `/connexion` (Google + e-mail + rejoindre une box) et `/compte` (profil, carte de soutien, idées, box enregistrées, installation PWA).
- **PWA** : manifest `start_url=/ ?source=pwa`, raccourcis Cockpit/Carte/Compte, `display_override`, `launch_handler` ; SW versionné au build par `scripts/build-info.mjs` (`miles-<source_hash>`) ; carte d'installation sur `/connexion` et `/compte` + existants cockpit.
- **Refonte cockpit** : direction « Baie d'instrument local » — rail vertical (nav source unique `navigation.ts`, défilement interne, pied fixe), bandeau instrument 4 tuiles réelles, chaîne de confiance Local → Box → Cloud, tokens `--ck-*` clair/sombre, plus de blobs/verre/bento ; pages Home, Device, Chat, Network, Settings, Plans retravaillées, autres pages héritent des tokens ; axe 0 sur les pages testées (clair/sombre), 0 débordement 390/1440.
- **Refonte /carte** : direction « Atlas forestier » — planches d'herbier, registre papier/encre, atelier 2 colonnes, carte redessinée et export PNG 1600×900 ; forêt photo jour/nuit conservée (0 WebGL), contrats API/ancres/événements/format `M-XXXX-XXXX` préservés ; axe 0 desktop/mobile, 0 débordement.
- **Confidentialité** : `public/confidentialite/index.html` mise à jour (compte, box, cookie session, Google).
- **Tests** : `npm run typecheck` OK ; `npm test` **95/95** ; `npm run test:api` **53/53** (nouveau `tests/api-accounts.test.mjs`) ; `npm run build` OK (build-info `source_hash=36005b52…`, 205 fichiers dist) ; e2e `systeme.spec.ts` OK ; Playwright/Axe : 0 violation sur `/connexion`, `/compte`, `/carte`, cockpit clair/sombre ; parcours réel e-mail localPreview → `/compte` → profil → box OK ; vote connecté → carte jour OK.
- **Artefacts** :
  - `miles-companion-site/dist` synchronisé dans `Milescorp/app/interface/companion/dist` (tests `test_companion_dist` 3/3 OK) ;
  - préview locale unifiée : `http://127.0.0.1:4181/` (static-server + API localPreview) ;
  - ISO/bundle 1.4.2 **ab20** reconstruits avec le nouveau Companion/dist (`36005b52…`, 205 fichiers) : ISO `releases/miles-debian13-autoinstall-20270102-ab20.iso` (901 054 464 o, SHA-256 `b70a98fae61ddaecc42a8ccc3df9026f6323e643fd781e2bab627cba5c0cbf21`) ; bundle `releases/updates-1.4.2/miles-ab-1.4.2.raucb` (1 104 582 027 o, SHA-256 `4d436f2cac7a49910f468d4f6d7e5aa7c9da873868bbba50ffa88df078ae4e07`), signature inline vérifiée, manifeste staging re-signé `Verified OK` ; anciennes ISO ab18/ab19 supprimées, 1.4.1 publié intact ; **staging non publié**.
- **Non exécuté / limites** : `npm run test:e2e` Companion réel (pas de box/Companion sur 8787) ; publication GitHub du dépôt site et déploiement Netlify interdits avant le 12/01 09:00 + validation ; ISO/bundle 1.4.2 non publiés ; purge des anciennes versions/branches à faire après validation (« on verra après »).

## Addendum 2027-01-02 — portail d'accès + audit cockpit (commit site `df66827`)

- **Compétence** : nouvelle référence `web-design/references/MILES-COCKPIT.md` (Nexus) + `web-design/SKILL.md` v5 + page wiki `cockpit-miles-controle` (source brute `raw/cockpit-miles-audit-20270102.md`). Méthode : direction « Baie d'instrument local », jetons, motifs, mock Companion, `npm run audit:cockpit`, critique visuelle obligatoire des captures.
- **Portail d'accès « Portail d'instrument »** : `AuthShell.tsx` + bloc `.ck-auth*` dans `cockpit.css` ; `Login.tsx` et `Gate.tsx` migrés (panneau identité sombre MILES + carte papier/encre, responsive ≤ 980/560 px, mouvement réduit).
- **Audit** : `scripts/mock-companion.mjs` (mock Companion déterministe, option `gateRequired`, code `MILES-QA`) + `scripts/audit-cockpit.mjs` (`npm run audit:cockpit`) : **27 vues, score technique 100/100, 0 problème bloquant** (Playwright + Axe ; portail clair/sombre/mobile, porte de la box desktop/mobile avec déverrouillage, 14 routes cockpit, sombre, mobile, mouvement réduit). Captures lues et critiquées.
- **Tests** : `npm test` 95/95 ; `npm run test:api` 53/53 ; build `source_hash=4b06801f…`, `dist_hash=f5c18d09…`, **207 fichiers** ; `test_companion_dist` 3/3 après synchro dans `app/interface/companion/dist` (non suivi par git, ignoré).
- **Limites** : audit avec mock (pas de Companion réel sur 8787) ; depot site non poussé (fenêtre 12/01 09:00 + validation) ; l'ISO/bundle 1.4.2 ab20 en staging embarque encore le dist antérieur `36005b52…` (205 fichiers) — reconstruire l'ISO/bundle avant publication pour inclure le portail.
- **Télégram** : automation `aut_2d2885210001QG9wKUoVwJAp7E` réactivée (« MILES Telegram entrant (réponse proposée, silencieux si vide) », toutes les 2 min, ne fait rien si la file est vide) ; commentaire Telegram `611053754` traité (réponse proposée envoyée, aucun commentaire Reddit publié).
