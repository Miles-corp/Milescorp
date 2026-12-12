# Application d'administration et mises à jour système

## Objectif

Permettre à deux fondateurs nommés de publier, depuis une application locale
Tkinter, une mise à jour applicative (avec ou sans ISO) ou un correctif système
clavier, avec double validation et notification e-mail.

## Décisions

- **Application Tkinter** identique sur le PC de chaque fondateur, sans domaine,
  sans serveur public.
- **Deux comptes nominatifs** : e-mail + mot de passe (scrypt) + TOTP gratuit.
- **Gmail** configurable, `starcrasher372@gmail.com` par défaut, mot de passe
  d'application stocké chiffré (DPAPI Windows).
- **État partagé** : draft release GitHub. Aucun LAN, VPN ou domaine requis.
- **Double validation procédurale** : A dépose, B reçoit un e-mail, télécharge
  l'ISO, vérifie le SHA-256, approuve. Les deux fondateurs ont les droits
  Write ; le journal et la release gardent la trace. Limite assumée : un
  fondateur peut contourner l'app via GitHub.
- **Modes de publication** : `iso`, `app` (tag/commit Git déjà poussé),
  `system` (correctif clavier).
- **Clé de signature** : uniquement dans le secret GitHub Actions.
- **PAT GitHub** : fine-grained, `Contents: Read and write`, stocké chiffré
  localement.
- **Canal système limité au clavier** : `/etc/default/keyboard`,
  `/etc/vconsole.conf`, `miles-keyboard.service` et son activation. Aucun
  script, aucun autre service.

## Flux de publication

1. Fondateur A ouvre l'app, se connecte (e-mail + mot de passe + TOTP).
2. A choisit le mode, la version, les notes et le fichier (ISO ou tag Git).
3. L'app crée un **draft release** GitHub et y inscrit un marqueur JSON :
   mode, version, SHA-256, auteur, date.
4. L'app envoie un e-mail à B avec le tag, la version et le SHA-256.
5. B ouvre sa propre app, voit le draft, télécharge l'ISO si nécessaire,
   recalcule le SHA-256, vérifie la version et approuve.
6. L'app publie la release ; le workflow GitHub signe et publie les assets
   OTA sur la release `updates`.
7. Les box voient la mise à jour au contrôle quotidien ; l'administrateur
   confirme l'installation dans Réglages → Mises à jour.

## Manifestes

### Application (existant)

`latest.json`, `latest.json.sig`, `miles-box-X.Y.Z.tar.gz`.

### Système (nouveau)

`system-latest.json`, `system-latest.json.sig`, `miles-system-X.Y.Z.tar.gz`.

Champs système : `version`, `kind: "system"`, `sha256`, `size`, `tarball`,
`notes`, `files` (liste fermée). Le helper refuse toute entrée hors allowlist.

## Helper système

Le helper root `miles-update-helper` est étendu avec un chemin système :

- vérification de la signature ECDSA **avant** lecture du JSON ;
- vérification SHA-256 et taille ;
- extraction dans un staging sans `..`, sans lien, sans absolu ;
- allowlist stricte : uniquement les fichiers clavier et l'unité
  `miles-keyboard.service` ;
- sauvegarde des fichiers actuels, application, `daemon-reload`,
  activation/redémarrage du service, vérification du clavier ;
- rollback automatique en cas d'échec ;
- version système strictement supérieure, downgrade refusé.

## Bootstrap ISO

Le helper root n'est **pas** mis à jour par l'OTA. Le nouveau helper doit être
présent dans une **ISO 20261218**. Une box installée avec une ISO antérieure ne
peut pas recevoir le canal système tant qu'elle n'a pas été réinstallée avec
20261218.

La 20261217 contient déjà le service `miles-keyboard.service` et corrige le
clavier à l'installation ; elle ne contient pas le helper système étendu.

## Sécurité

- Aucun secret dans le navigateur, le site ou Git.
- Clé de signature dans GitHub Actions uniquement.
- PAT GitHub et mot de passe Gmail chiffrés localement (DPAPI).
- Double validation procédurale, journal local et marqueur de release.
- Canal système volontairement étroit ; toute extension exige une revue.
- Les deux fondateurs sont de confiance ; la séparation cryptographique
  complète (serveur ou partage de clé) n'est pas retenue.

## Étapes manuelles

1. Ajouter le secret GitHub `MILES_UPDATE_SIGNING_KEY` (contenu de
   `releases/update-signing-key.pem`).
2. Créer un PAT GitHub fine-grained `Contents: Read and write` pour l'app.
3. Créer un mot de passe d'application Gmail pour l'adresse d'envoi.
4. Créer les deux comptes dans l'app (e-mail, mot de passe, TOTP).
5. Flasher l'ISO 20261217 pour le clavier immédiat, puis 20261218 pour le
   canal système en ligne (ou attendre 20261218 et flasher une seule fois).

## Plan de mise en œuvre

1. Document de conception et décision (ce fichier, DEC-041).
2. Application Tkinter : comptes, TOTP, Gmail, GitHub draft release, audit.
3. Workflow GitHub : modes `iso`, `app`, `system`.
4. Helper système + client/Companion + carte Mises à jour.
5. ISO 20261218 avec le helper étendu.
6. Tests : unitaires app, actionlint, helper, scénario double validation,
   publication réelle sur une release de test.
