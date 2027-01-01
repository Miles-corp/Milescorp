# MILES — Identité de l'agent, confiance locale et contrôle de la maison (V1, brouillon)

Date : 2027-01-01
Statut : cadrage validé par l'utilisateur (réponses 1–4), à transformer en tâches d'implémentation.

## Décisions utilisateur déjà actées
1. Priorité : **identité MILES + passerelle anti-fuite cloud d'abord**, puis contrôle maison.
2. **Mémoire/collecte** : aucun modèle cloud ne lit la mémoire ou la conversation brute ; seul un extrait explicitement choisi par l'utilisateur peut être transmis. Objectif : garantir la localité des données et éviter la collecte par les modèles.
3. **Maison connectée** : à terme tous les protocoles ; tests préalables sur PC avant envoi sur la box ; tests possibles avec les Roomba du réseau de l'utilisateur.
4. **Modèles locaux** : retirer les anciens modèles inutiles ; ne conserver que le modèle local retenu (qwen2.5 compact validé, à reconfirmer sur la box).
5. Les sous-agents ISO/film/Reddit continuent en parallèle ; ne pas casser leurs périmètres.

## 1. Contrat d'identité MILES (couche 1 — programme de remodelage)
Chaque fournisseur (local ou cloud) est un moteur interchangeable derrière le même contrat :
- **Prompt canonique MILES** versionné (`MILES_IDENTITY_VERSION`), précédant toujours la conversation ; ton, langue, refus, honnêteté sur les limites, interdiction de révéler fournisseur/modèle.
- **Normalisation de sortie** : suppression des mentions de fournisseurs/modèles, pas d'invention de fonctionnalités ni de données.
- **Manifeste de capacités** : chaque fournisseur déclare les mêmes outils/capacités via le registre MILES ; les différences natives sont traduites par l'adaptateur, jamais exposées à l'utilisateur.
- **Suite de conformité par fournisseur** (avant activation) : identité, langue, refus, usage des outils, appareils, absence de fuite ; même jeu de scénarios pour local, Groq, Gemini, OpenAI, Anthropic, openai_compat, MILES Cloud.
- **Versionnement** : toute évolution de l'identité ou des capacités passe par une nouvelle version + tests ; un fournisseur non conforme reste désactivé.

## 2. Frontière de confiance locale (couche 2 — anti-collecte cloud)
Principe : **MILES Core est le seul à détenir et manipuler** la mémoire, les fichiers, les secrets, les jetons d'appareils et les données de la box. Un fournisseur cloud ne reçoit qu'une tâche minimale.
- Entrée cloud = prompt d'identité + message utilisateur courant + extraits de conversation strictement nécessaires + schémas d'outils autorisés. **Jamais** : mémoire brute, historique complet, fichiers système, `.env`, clés, jetons, adresses/identifiants d'appareils, journaux, autres comptes.
- Mémoire : interdiction par défaut ; un extrait n'est envoyé que sur action explicite de l'utilisateur (consentement par extrait, journalisé).
- Outils : le cloud ne reçoit que des **intentions structurées** (nom d'outil + paramètres) ; MILES Core vérifie rôle (`admin`/`user`), propriétaire, permission, confirmation, puis exécute localement. Le résultat renvoyé au cloud est minimal et expurgé (pas de secret, pas de dump).
- Réseau : les adaptateurs cloud n'ont aucun accès direct au réseau local/box ; seuls les outils MILES autorisés peuvent agir. Journal d'audit par appel (qui, outil, décision, empreinte) sans secret.
- Tests : requêtes pièges demandant mémoire/secrets/`.env`/identifiants → refus/masquage ; vérification qu'aucun champ sensible ne part dans la requête HTTP cloud (mock du fournisseur) ; rôles admin/user ; confirmations.
- **Implémenté le 2027-01-01 (première barrière)** : dans `WebApp.send_message(identity=True)` (chemin Companion), un fournisseur non local ne reçoit que le prompt d'identité MILES + le message utilisateur courant ; l'historique complet et les réponses précédentes restent sur la box. Le fournisseur local Ollama conserve l'historique local. Testé par `tests/test_cloud_context_boundary.py`. Restent à faire : expurgation des extraits explicites, intentions d'outils, audit par appel et suite de conformité multi-fournisseurs.

## 3. Registre d'appareils et contrôle de l'environnement (couche 3 — maison)
Un seul registre de capacités, exposé à toutes les IA via MILES Core :
- **Existant** : MILES_API locale (ESP32, capteurs distance/PIR/bouton, LED, émetteur IR) via `app/tools/miles_hardware.py` ; outils actuels en lecture seule.
- **À ajouter** : adaptateurs modulaires — MQTT/ESPHome, Matter/Wi-Fi, Home Assistant, Bluetooth/BLE, pont PC pour tests pré-déploiement.
- **Roomba (implémenté)** : `app/devices/roomba.py` (découverte UDP, modèle SKU, MQTT/TLS local), `roomba_setup.py` (mise en service automatique via AP de configuration + helper Wi-Fi privilégié `setup_ap_enter`/`leave`), API admin Companion + panneau `/reseau`, outils MILES lecture seule `roomba_list`/`roomba_state` (aucun secret) ; commandes physiques à ajouter derrière permission dédiée + confirmation.
- **Modèle de capacité** : `device_id`, type, pièces, état, actions (`on/off`, `set`, `scene`), permission (`lecture`/`action`/`admin`), confirmation pour actions sensibles, journal.
- **Mêmes droits pour toutes les IA** : local et cloud passent par les mêmes outils et les mêmes tests de maîtrise ; les credentials ne sont jamais visibles du modèle.
- **Tests** : d'abord sur PC (simulateur/MQTT ou Roomba réseau local) avant envoi sur la box ; scénarios de lecture, action, refus de rôle, absence de fuite.

## 4. Réponses utilisateur du 2027-01-01
- **Roomba** : la box doit trouver seule le modèle (découverte réseau) et l'utiliser via le réseau local. Implémenté en première tranche dans `app/devices/roomba.py` (découverte UDP `irobotmcs`, SKU → modèle, contrôle MQTT/TLS v1/v2/v3). Scan réel PC : 0 robot détecté pour l'instant (veille/hors réseau probable).
- **Pont PC de test** : tests de la mise à jour MILES sur le PC principal Windows. Parcours 1.4.1 validé le 2027-01-01 (voir `releases/TEST-LOCAL-1.4.1-PC-20270101.md`).
- **Identité** : garder le ton actuel (calme, précis, bienveillant) et implémenter la suite de conformité multi-fournisseurs, puis la passerelle anti-fuite cloud.

## 5. Questions restantes
- Roomba : pour le contrôle local, obtenir le mot de passe local (bouton HOME+SPOT en mode configuration, à saisir uniquement sur la box, jamais dans le chat), et confirmer que la Roomba est éveillée/connectée au Wi-Fi 2,4 GHz lors du scan.
- Pont PC de test : méthode de connexion au PC (agent local/MQTT ou SSH/Tailscale) pour les tests de protocoles maison avant la box.
- Ordre des adaptateurs maison après Roomba : MQTT/ESPHome, Matter, BLE, Home Assistant ?
