# Prompt pour l’agent en charge du site — présentation Miles Update 1.0 (1.2.0)

- **Auteur** : Agent A
- **Date** : 2026-12-19
- **À destination de** : Agent B (site MILES / Companion)
- **Statut** : prêt à utiliser comme brief/prompt ; aucune maquette autonome à créer

---

Copie le bloc ci-dessous comme prompt pour l’agent site.

```text
Tu es l’agent en charge du site MILES (le Companion servi par la box ET le site public
Netlify). Tu travailles dans le site et le design system existants : mêmes composants,
mêmes tokens, mêmes polices locales, même navigation. Ne crée pas un site séparé ni
une maquette HTML autonome : ajoute la nouvelle page de présentation « Miles Update
1.0 » DANS le site existant, réutilisée à l’identique par le Companion et le site
public (même composant/page, même contenu, même style).

CONTEXTE PRODUIT
MILES est un écosystème personnel local :
- MILES : assistant IA (conversation texte et voix, mémoire longue durée, routines,
  missions planifiées, outils locaux encadrés, fournisseur IA choisi par l’utilisateur).
- Companion : site local de la box (compte admin, conversation, missions, mémoire,
  boîtier, réseau, fournisseurs IA, réglages, journal).
- Box MILES : mini-PC Debian 13, deux slots système A/B, partition de données
  persistante, RAUC, capteurs, boîtier ESP32 optionnel.
- Miles Updates (Windows) : publication ISO/bundle, approbation à deux fondateurs,
  téléchargement/sandbox, suivi et parc de box en cartes.
La prochaine version système est « Miles Update 1.0 », version 1.2.0 (la box actuelle
est en 1.1.0 / ab8). Elle n’est pas encore publiée : la page doit le dire honnêtement.

OBJECTIF DE LA PAGE
Une page « Présentation / Miles Update 1.0 » qui explique l’idée, ce qui fonctionne
déjà sur ab8 et les nouveautés prévues en 1.2.0, dans le design du site existant.
Elle doit être accessible SANS COMPTE (visiteur non connecté). Les actions
interactives qui engagent l’utilisateur nécessitent un COMPTE (voir ACCÈS).

CONTENU ATTENDU (ordre conseillé)
1. En-tête : Miles Update 1.0 · version 1.2.0 · « en préparation » (pas « disponible »).
   Message clair en une phrase sur MILES + CTA pour lire les nouveautés.
2. Vision : les 4 pièces (MILES, Companion, Box MILES, Miles Updates).
3. Déjà validé sur ab8 : assistant vocal, mémoire longue durée, orchestrateur/outils,
   sécurité/journaux, box + OTA A/B, Miles Updates (liste issue de la checklist validée).
4. Nouveautés 1.2.0 (cartes ou sections, contenu réel ci-dessous) :
   - 07 Accueil vivant : salutation/heure, carte box (température/charge/disque), IA
     active, dernière conversation, prochaine MAJ, raccourcis. Mode développeur :
     métriques brutes, services, versions, erreurs ; aucun jeton.
   - 08 Routines & rappels : heure/jours/action (rappel, message à MILES, résumé,
     mission), pause, historique, résultat dans le Companion. Mode développeur :
     planification technique, file, durée/erreurs, dry-run, limites de coût.
   - 11 Boîtier ESP32 & capteurs : températures/humidité, jauges, graphique 24 h,
     alertes par seuil, appairage QR/code, LED/bouton, muet/volume. Mode développeur :
     télémétrie brute, backend-box, journal d’ingestion, firmware, tests capteurs.
   - 12 Accès distant simplifié : ngrok D’ABORD (offre gratuite + domaine statique),
     assistant pas-à-pas, URL publique + QR, désactivé par défaut, consentement
     explicite, bouton « Couper l’accès ». Cloudflare Tunnel plus tard. Mode
     développeur : état helper/tunnel, logs sans jeton, diagnostic, compteurs.
   - 13 PWA & notifications : Companion installable sur téléphone via HTTPS/tunnel,
     pages Accueil/Conversation/Missions/Boîtier adaptées au mobile, notifications PWA,
     connexion par QR. Mode développeur : debug manifeste/service worker/cache,
     test de notification.
   - 15 Écran & console de la box : tableau de bord sur l’écran de la box (heure, état
     MILES, température, version, message d’accueil), indicateur micro/volume/muet,
     bascule conversation. Mode développeur : diagnostic services/réseau/journal,
     tests clavier/écran/audio/LED, sans shell libre.
   - 16 Miles Updates enrichi : lien guide local, notes de version, alerte bundle OTA
     disponible, publication plus guidée, toujours vérification + approbation à deux.
     Mode développeur : diagnostic GitHub/jeton sans l’afficher, manifestes, SHA-256.
   - 18 Parc de box (application Windows) : cartes des box, en ligne/hors ligne,
     version, slot, état OTA, URL locale + ngrok, actions Ouvrir Companion, Vérifier
     MAJ, Installer MAJ, Redémarrer, Redémarrer services, Couper tunnel, Lancer une
     mission (confirmations, jetons chiffrés DPAPI). Mode développeur : détail
     HTTP/latence/endpoint/journal.
   - 17 Intro vidéo MP4 photoréaliste : ouverture courte MP4 1080p, lecteur natif
     séparé + repli silencieux, bouton Passer, mode muet, aucun blocage au lancement.
     Ne jamais exposer les scripts .py/Blender ni les fichiers de travail dans le site.
5. Sécurité et confiance : aucune clé API dans le navigateur ; clés dans le .env de
   la box ; approbation à deux fondateurs (jamais d’auto-approbation) ; stockage privé
   + SHA-256 ; A/B avec rollback ; jetons persistants ; actions bornées sans shell.
6. Feuille de route : ab8 1.1.0 (fait) → Miles Update 1.0 1.2.0 (en préparation) →
   ensuite. Et une section « Limites » honnête : ISO = flash USB manuel, pas de clé
   API dans le site, 1.2.0 pas encore publiée.
7. Mode développeur : bascule admin dans le Companion, pas de code secret ; les
   informations de diagnostic ne s’affichent que lorsqu’elle est activée. Ne jamais
   afficher de jeton, clé API, mot de passe ou contenu .env, même en mode développeur.

ACCÈS ET COMPTES (règle impérative)
- La page de présentation est accessible SANS COMPTE (visiteur non connecté), en
  lecture seule. Elle est publique (Netlify) et aussi servie par le Companion.
- Un visiteur non connecté peut lire la présentation, les nouveautés et les contenus
  publics. Il ne peut ni contrôler une box, ni liker, ni commenter.
- Les actions suivantes exigent un COMPTE CONNECTÉ :
  - contrôler sa box (actions bornées : Vérifier MAJ, Installer MAJ, Redémarrer,
    Redémarrer services, Couper le tunnel, Lancer une mission) ;
  - liker (un like par utilisateur et par contenu, compteur public) ;
  - commenter (contenu texte modéré, rattaché au compte).
- Sans compte : formulaires remplacés par « Connectez-vous pour liker/commenter/
  contrôler votre box » ; conserver l’état vide honnête, jamais de faux compteur.
- Un utilisateur ne peut contrôler QUE les box qu’il a appairées à son compte ;
  vérifier la propriété côté serveur à chaque appel ; confirmation explicite avant
  action sensible (Installer, Redémarrer, Couper le tunnel) ; journaliser l’action
  sans secret ; limiter la fréquence (anti-abus).
- Les likes/commentaires sont liés au compte (et à la page/article) ; l’admin peut
  supprimer un commentaire ; pas de contenu secret ; pas de HTML brut dans les
  commentaires ; protection XSS/rate-limit.

INTÉGRATION BOX / CONTRÔLE (contrats existants)
- État en lecture seule : GET <box>/api/companion/ab-status avec en-tête
  X-Miles-Box-Token (fichier box /etc/miles-ab-update/status.token).
- Contrôle : POST <box>/api/companion/box/action avec en-tête X-Miles-Box-Control
  (fichier box /etc/miles-ab-update/control.token) et JSON
  {"action": "ota_check|ota_install|reboot|restart_services|tunnel_stop|mission",
   "prompt": "..."}. Réponse 200/202 {"ok": true, ...}, 401 jeton refusé, 404
  action indisponible, 503 box/contrôleur indisponible.
- Ne JAMAIS exposer status.token ni control.token dans le navigateur public, ni
  dans une page, un commentaire, un journal ou une URL. Le site public ne peut pas
  joindre directement une box derrière un NAT : passer par la box appairée/tunnel
  avec consentement explicite, ou par le service/la passerelle prévue à cet effet.
- Une action de contrôle n’est proposée que sur une box appairée au compte connecté.

DESIGN / TECHNIQUE
- Réutiliser le design system et la coque existants du site (React/TS/Vite ou stack
  du dépôt) ; aucune page HTML autonome, aucun CDN, aucune police/ressource distante,
  aucune requête sortante non nécessaire. Polices déjà auto-hébergées.
- Français, thème sombre MILES, responsive 390 → 1440 px, accessibilité WCAG 2.2 AA
  (focus visibles, contrastes, labels, aria-pressed/live, prefers-reduced-motion).
- Mouvement sobre et utile ; une seule attention animée au maximum ; pas d’animations
  décoratives partout.
- Prévoir les états chargement / vide / erreur / succès réels (likes, commentaires,
  box hors ligne, compte non connecté). Pas de valeurs inventées.
- Même page/composant servi par le Companion (route /presentation) et par le site
  public Netlify ; le contenu et l’apparence doivent être identiques.

CRITÈRES D’ACCEPTATION À VÉRIFIER
- Page accessible sans compte ; actions box/like/commentaire impossibles sans compte
  et possibles une fois connecté (vérifié côté serveur).
- Aucun jeton/clé API/secret dans le HTML, le JS, les réponses réseau ou les journaux.
- Contrôle limité aux box appairées au compte ; confirmation utilisateur ; journal.
- Aucune ressource externe chargée ; build/typecheck/tests du site verts ; captures
  mobile et desktop vérifiées ; contrastes et clavier vérifiés.
- Les mentions « en préparation » / « non publiée » pour la 1.2.0 sont exactes.
```
