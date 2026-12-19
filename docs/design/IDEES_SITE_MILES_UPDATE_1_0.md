# Idées pour le site MILES — Miles Update 1.0 (version système 1.2.0)

- **Auteur** : Agent A
- **Date** : 2026-12-19
- **Statut** : proposition à discuter — aucune implémentation décidée
- **Contexte** : Agent B construit le site ; ce document rassemble les idées retenues (7, 8, 11, 12, 13, 15, 16, 17) en séparant strictement ce qui relève du **mode utilisateur** et du **mode développeur**.
- **Version système cible** : `1.2.0` (nom affiché : **Miles Update 1.0**), après ab8 (`1.1.0`).

---

## 1. Règles de séparation utilisateur / développeur

### Mode utilisateur (par défaut)
- Tâches quotidiennes : parler à MILES, lancer une mission, consulter la mémoire, les routines, le boîtier, l’état de la box, les mises à jour.
- États clairs et honnêtes : « inconnu », « non disponible », « en attente » plutôt qu’une valeur inventée.
- Confirmation explicite avant toute action sensible ; compte rendu fidèle de ce qui a réellement été fait.
- Aucun détail technique inutile : pas de logs bruts, pas de commandes système, pas de JSON interne.
- **Jamais de secret** : clé API, jeton GitHub, mot de passe, token de session, contenu de `.env`.

### Mode développeur (activé explicitement)
- Réservé au diagnostic, aux tests, à la maintenance et aux réglages avancés (déjà présent dans Companion : bandeau « mode développeur », pages Journal / Outils développeur).
- Peut afficher : logs, métriques détaillées, état des services, tests de fournisseur IA, test OTA, diagnostic tunnel/réseau, capteurs bruts, journal des outils.
- Ne doit **jamais** contenir de secret en clair, ni donner un accès shell arbitraire, ni exécuter une action sensible sans confirmation.
- Tout ce qui n’est pas nécessaire à l’usage quotidien reste ici et n’apparaît pas en mode utilisateur.

### Interdit dans le site (tous modes)
- Clés API et jetons (ils restent sur la box / dans `.env` / fichiers protégés).
- Commandes shell libres ou formulaires permettant d’en saisir.
- Toute valeur inventée ou tout état présenté comme « connecté » sans vérification réelle.

---

## 2. Idées retenues : version utilisateur et version mode développeur

### 7. Accueil vivant du Companion

**Version utilisateur**
- Salutation et heure, carte « Ma box » simple : température CPU, charge, disque (avec « indisponible » si absent).
- Carte « IA » : fournisseur actif et modèle (ex. « Groq — openai/gpt-oss-20b »), jamais la clé.
- Dernière conversation, prochaine mise à jour système, raccourcis : *Parler à MILES*, *Missions*, *Boîtier*, *Routines*.
- Personnalisation : prénom affiché, thème clair/sombre, widgets visibles/masqués.

**Version mode développeur**
- Métriques brutes : uptime, RAM, services systemd, version système/Companion, état contrôleur OTA, dernière erreur.
- Accès direct aux pages Journal, Diagnostic système, Fournisseurs IA (test), OTA (état interne).
- Aucun secret ; les tests réseau/IA sont explicites et bornés.

---

### 8. Routines et rappels MILES

**Version utilisateur**
- Créer une routine simple : heure, jours, action (« rappel », « message à MILES », « résumé », « mission »).
- Liste des routines : activer/pause, modifier, supprimer.
- Résultat affiché dans le Companion et notification ; historique lisible des dernières exécutions.
- Confirmation avant toute action sensible déclenchée par une routine.

**Version mode développeur**
- Vue technique : planification (cron/intervalle), file d’attente, durée d’exécution, erreurs et tentatives.
- Bouton « Tester maintenant » (dry-run), journaux détaillés, limites d’exécution et de coût IA.
- Aucun accès aux clés utilisées par les routines.

---

### 11. Boîtier ESP32 et capteurs

**Version utilisateur**
- Page Boîtier : températures, humidité, état de la box et des capteurs ; « non disponible » motivé si absent.
- Jauges lisibles et graphique 24 h, alertes par seuil (ex. température trop haute).
- Appairage simple (QR/code), état LED/bouton, dernière mesure reçue et son âge.
- Mode muet / volume audio visible et réglable.

**Version mode développeur**
- Télémétrie brute JSON, état de `miles-backend-box`, journal d’ingestion ESP32, version du firmware.
- Diagnostic de portée/dernière trame, test des capteurs, test LEDs/bouton, simulation d’ingestion (sans écraser les données réelles).
- Aucune commande shell libre ; pas de clé d’appairage affichée en clair.

---

### 12. Accès distant simplifié (Cloudflare Tunnel / ngrok)

**Version utilisateur**
- Page Réglages → Accès distant : activer/désactiver, état « connecté / déconnecté », URL publique, QR d’appairage.
- Assistant pas-à-pas pour créer/configurer le tunnel ; désactivé par défaut ; consentement explicite.
- Test de connexion depuis l’extérieur et bouton « Couper l’accès ».

**Version mode développeur**
- État des services helper/tunnel, logs de connexion (sans jeton), diagnostic DNS/HTTPS, redémarrage du tunnel.
- Prévisualisation de configuration sans secrets ; saisie d’un jeton éventuel uniquement sur la box (jamais dans le navigateur distant).
- Compteurs de trafic et erreurs ; aucune exposition de clé.

---

### 13. PWA / téléphone

**Version utilisateur**
- Companion installable sur téléphone (via HTTPS/tunnel), interface mobile adaptée : Accueil, Conversation, Missions, Boîtier.
- Actions rapides : parler à MILES, voir l’état de la box, recevoir les notifications disponibles.
- Connexion par QR / code de la box ; déconnexion à distance possible.

**Version mode développeur**
- Diagnostic PWA : manifeste, service worker, cache, version installée ; test de notification.
- Journal des requêtes mobile ; état de la session ; purge du cache.
- Réservé au mode développeur, sans secret ni jeton visible.

---

### 15. Écran / console de la box

**Version utilisateur**
- Mode « tableau de bord » sur l’écran de la box : heure, météo si configurée, état MILES, température, version, message d’accueil.
- Indicateur micro/volume/muet ; bouton ou raccourci pour ouvrir la conversation.
- Bascule simple vers la conversation MILES.

**Version mode développeur**
- Console de diagnostic : services, réseau, journal système, redémarrage contrôlé, test clavier/écran/audio/LED.
- Outils de test d’affichage et de son ; aucune commande shell libre depuis le site.
- Visible uniquement après activation explicite du mode développeur.

---

### 16. Application Miles Updates

**Version utilisateur**
- Lien direct vers le guide local (`guide/index.html`) et les notes de version.
- Alerte claire lorsqu’un bundle OTA / une nouvelle version système est disponible ; suivi simplifié.
- Publication ISO/bundle toujours avec vérification + approbation à deux ; interface plus guidée.
- Rappel des étapes (jeton, sandbox, téléchargement) sans jargon.

**Version mode développeur**
- Diagnostic du compte GitHub et des permissions du jeton (sans afficher le jeton), URL des runs, manifestes bruts.
- Journal API, test de mise à jour de l’application, vérification SHA-256 détaillée.
- Outils de simulation d’approbation / sandbox ; jamais d’auto-approbation.

---

### 17. Intro vidéo MP4 photoréaliste (séparée)

**Version utilisateur**
- Uniquement le **fichier final MP4** (H.264/AAC, 1080p), soigné et court ; lecture optionnelle, bouton Passer, mode muet respecté.
- Ne jamais exposer les scripts `.py`, Blender, images de travail ou fichiers bruts dans l’interface utilisateur.
- Intégration stable uniquement : lecteur natif séparé (ffplay/mpv) ou lecture hors WebView2, avec repli silencieux et option `--no-intro` ; pas de `<video>` au lancement dans WebView2.

**Version mode développeur**
- Outils de production uniquement côté dépôt/atelier : scripts Blender/Python, images clés, tests de rendu, vérification audio/loudness, comparaison A/B.
- Prévisualisation technique et journaux de rendu ; rien de tout cela n’est publié dans le site utilisateur.
- La vidéo n’entre dans Miles Update 1.0 que si elle est validée visuellement et stable ; sinon elle reste hors version système.

---

## 3. Tableau récapitulatif — où va chaque idée ?

| # | Idée | Mode utilisateur | Mode développeur | Priorité proposée 1.2.0 |
|---|------|------------------|------------------|--------------------------|
| 7 | Accueil vivant | Oui — tableau de bord simple | Oui — métriques brutes, liens diagnostic | Haute |
| 8 | Routines & rappels | Oui — création et suivi | Oui — planification, dry-run, logs | Haute |
| 11 | Boîtier ESP32 | Oui — jauges, historique, alertes | Oui — télémétrie brute, test capteurs | Haute |
| 12 | Accès distant | Oui — activation guidée, état | Oui — logs, diagnostic tunnel | Haute |
| 13 | PWA / téléphone | Oui — mobile, installation | Oui — debug SW/manifest, notifications | Moyenne |
| 15 | Écran / console box | Oui — dashboard simple | Oui — diagnostic matériel | Moyenne |
| 16 | App Miles Updates | Oui — guide, notes, alertes | Oui — diagnostic GitHub/OTA | Moyenne |
| 17 | Intro vidéo MP4 | Oui — MP4 final seulement | Atelier/dépôt uniquement (pas le site) | Plus tard / séparé |

---

## 4. Capacités validées (checklist) — visibilité site

| Domaine | Mode utilisateur | Mode développeur uniquement |
|---------|------------------|------------------------------|
| Reconnaissance vocale | Bouton micro, état d’écoute, mode muet | Diagnostic micro, niveau, latence, test |
| Synthèse vocale | Lecture des réponses, volume, muet, voix | Test voix, logs audio, diagnostic |
| Conversation vocale complète | Parler / écouter / interrompre, transcription | Traces d’étapes, latence, erreurs |
| Mémoire long terme | Page Mémoire, recherche, édition, suppression | Inspection DB/JSON, audit des accès |
| Contradictions / faits / hypothèses | Badges « confirmé », « hypothèse », « inconnu » | Détail des sources, résolution, journal |
| Personnalisation durable | Prénom, préférences, thème, voix | Stockage et migration des préférences |
| Orchestrateur / plan / étapes | Page Mission : étapes, progression, résultat | Plan brut, outils, reprises, journaux |
| Outils & fichiers | Actions autorisées avec confirmation | Journal des outils, permissions, sandbox |
| Sécurité / secrets | Messages sûrs sans détail technique | Audit expurgé, tests de filtrage |
| Limites / coûts IA | Message « limite atteinte » clair | Compteurs, durée, coût, boucles |
| Diagnostic automatique | État simple « OK / à vérifier » | Rapport complet, services, réseau |
| Box physique | État, capteurs, audio, micro, version | Tests matériels, services, télémétrie brute |

---

## 5. Navigation proposée du site

**Mode utilisateur (toujours visible)**
- Accueil (idée 7)
- Conversation
- Missions
- Mémoire
- Routines (idée 8)
- Boîtier (idée 11)
- Réseau / Accès distant (idée 12)
- Réglages (profil, IA actif, voix, écran, sécurité)
- Aide / À propos (version, notes, guide, idée 16)

**Mode développeur (visible seulement si activé)**
- Journal
- Outils développeur / Diagnostic système
- Fournisseurs IA — test et détail
- Mises à jour système — état interne OTA
- Réseau — logs tunnel / Wi-Fi
- Boîtier — télémétrie brute, tests capteurs
- Écran/console — tests matériels (idée 15)
- PWA — debug (idée 13)
- Intro vidéo — aperçu/outils de production (idée 17, côté dépôt uniquement)

**Jamais visible dans le site**
- Clés API, jetons GitHub, `status.token`, mots de passe, contenu `.env`.
- Commandes shell libres.
- Scripts `.py`/Blender et fichiers de travail de la vidéo.

---

## 6. Questions à trancher avant l’ISO 1.2.0

1. Quelles idées garder pour 1.2.0 : toutes (7, 8, 11, 12, 13, 15, 16) ou prioriser 7, 8, 11, 12 ?
2. L’idée 17 (intro vidéo MP4) : l’intégrer dans 1.2.0 si le rendu est validé, ou la livrer séparément plus tard ?
3. Le mode développeur : activable par l’admin du Companion (bascule explicite) ou réservé au fondateur/développeur avec code ?
4. Notifications mobiles : simples notifications PWA ou autre canal (e-mail/push) ?
5. Boîtier ESP32 : disponible physiquement pour tester l’idée 11 avant l’ISO ?
6. Fournisseur d’accès distant préféré : Cloudflare Tunnel en priorité, ngrok en secours ?
