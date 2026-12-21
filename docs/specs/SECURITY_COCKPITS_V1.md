# Sécurité MILES — Porte unique et trois cockpits de validation (V1)

- **Statut** : plan directeur / spécification à valider — aucune intégration système exécutée
- **Date** : 2026-12-21
- **Auteur** : Agent A
- **Décision** : `DEC-073`
- **Périmètre** : box MILES Debian 13 (slots A/B), services MILES/Companion/MILES_API, ESP32, tunnels, site public, ISO et bundles OTA
- **Principe directeur** : une seule porte d'entrée, difficile à franchir ; une fois franchie, un intrus est piégé (aucun retour, aucun privilège) ; les données ne circulent qu'après validation successive de trois cockpits indépendants, placés en arrière de la porte.

> Ce document est un plan. Son exécution (code, unités, ISO, bundle, site, box) attend l'accord explicite de l'utilisateur et, pour l'API, la livraison M048.2-A puis la qualification M048.2-B/C. Le prototype `app/security/cockpits.py` est une base de référence testée hors système, non déployée.

## 1. Objectif et propriétés de sécurité attendues

1. **Une seule porte publique** (« grande porte ouverte où tout passe ») : un seul point d'entrée réseau (domaine/port/tunnel) accepte tout le trafic légitime ; aucun service interne n'est joignable directement depuis l'extérieur, le LAN ou Tailscale.
2. **Difficile à entrer** : pare-feu anti-bot local (limitation de débit, preuve de travail, validation d'en-têtes/tailles, réputation, bannissement temporaire), TLS, authentification forte de l'administrateur, aucun secret par défaut.
3. **Une fois dedans, l'intrus ne peut rien faire** : la porte tourne dans un bac à sable sans secret, sans accès aux données, sans capacité de sortie réseau nouvelle ; elle ne peut que transmettre au premier cockpit par socket Unix. Un attaquant qui compromet la porte ne peut ni rebondir vers Internet/LAN, ni lire les données, ni forger les tickets des cockpits suivants.
4. **Trois cockpits successifs, en arrière** :
   - **C1 — Identification / anti-bot** : vérifie la provenance, le défi anti-bot et l'identité du client ; émet un ticket court `T1`.
   - **C2 — Contrôle administrateur** : exige `T1` + le secret administrateur aléatoire (et un second facteur local) ; applique la politique d'octroi (rôles, portées, durée) ; émet un ticket court `T2`.
   - **C3 — Validation des droits / libération des données** : exige `T2`, applique une politique « tout refuser par défaut », émet une capacité courte et à usage limité `CAP` ; seule C3 dialogue avec les services internes et fait circuler les données.
5. **Pas de retour en arrière** : le flux est strictement `ENTRÉE → C1 → C2 → C3 → SERVICE INTERNE → RÉPONSE`. Aucun saut d'étape, aucun retour vers une étape précédente, aucun accès direct de la porte à C2/C3 ou aux services. Les cockpits C2 et C3 sont « en arrière » (côté interne), jamais exposés.
6. **Défense en profondeur** : chaque cockpit a son propre compte système, son propre processus, ses propres clés de signature, son propre bac à sable systemd ; les sockets Unix sont limités par permissions ; les services internes n'acceptent que les capacités signées par C3 (ou une connexion Unix dont le pair est vérifié).
7. **Traçabilité** : chaque décision est journalisée dans une chaîne d'audit infalsifiable (hash chaîné), sans secret ni donnée sensible en clair.

## 2. Actifs, menaces et limites

### Actifs à protéger
- Intelligence MILES (conversations, mémoire, configuration, `.env`, clés fournisseurs).
- MILES_API (capteurs, SQLite, données matérielles), Companion (comptes, sessions, cockpit), backend boîtier.
- ESP32 et capteurs/actionneurs ; identité et configuration Wi-Fi.
- Secrets système : clés de signature des cockpits, secret admin, jetons de contrôle/update, clés d'hôte SSH.
- Site public et son intégrité (pas de secret, pas de dépendance distante).

### Menaces principales
- Attaquant Internet via tunnel/domaine public (bots, force brute, injection, SSRF, déni de service).
- Attaquant sur le LAN/Wi-Fi (y compris ESP32 compromise ou usurpée — M095).
- Client compromis ou navigateur malveillant ; vol de session ; rejeu de tickets.
- Compromission de la porte d'entrée ou d'un cockpit ; mouvement latéral ; exfiltration.
- Mauvaise configuration / partition persistante absente / schéma incompatible / rollback A/B.
- Fuite de secrets dans Git, l'ISO, les logs ou les rapports.

### Hors périmètre / limites
- Attaquant physique avec accès console/SSH root : traité par le durcissement système, le chiffrement disque optionnel et la politique de secrets (hors V1).
- Attaques matérielles (fault injection, écoute électromagnétique) : hors périmètre.
- Authentification cryptographique ESP32 : mission M095 dédiée ; V1 s'appuie sur le filtrage réseau et l'identité déclarée durcie.

## 3. Architecture cible

```text
Internet / LAN / Tailscale / tunnels
                 │
                 ▼
     ┌──────────────────────────┐
     │  PORTE UNIQUE (SAS)      │  TLS, anti-bot, limites, aucun secret,
     │  bac à sable sans sortie │  aucune route vers LAN/Internet, aucune donnée
     └────────────┬─────────────┘
                  │ socket Unix uniquement (sens unique de progression)
                  ▼
     ┌──────────────────────────┐
     │  COCKPIT 1 — IDENT/ANTIBOT│  défi PoW + rate-limit + identité client
     │  clé K1 (signe T1)        │  → T1 (court, audience C2)
     └────────────┬─────────────┘
                  │ socket Unix (C2 n'accepte que T1 valide)
                  ▼
     ┌──────────────────────────┐
     │  COCKPIT 2 — ADMIN        │  T1 + secret admin aléatoire + 2e facteur
     │  clé K2 (signe T2)        │  → T2 (court, portée accordée)
     └────────────┬─────────────┘
                  │ socket Unix (C3 n'accepte que T2 valide)
                  ▼
     ┌──────────────────────────┐
     │  COCKPIT 3 — DROITS/DONNÉES│  politique deny-by-default, T2 → CAP
     │  clé K3 (signe CAP)       │  seule passerelle vers les services internes
     └────────────┬─────────────┘
                  │ socket Unix / boucle locale (CAP vérifiée)
                  ▼
   Services internes : MILES (IA), Companion, MILES_API (18471), backend
   (aucun port exposé hors boucle locale / sockets Unix)
```

### 3.1 La porte (SAS)
- **Rôle** : terminaison TLS, pare-feu anti-bot, normalisation des requêtes, limite de taille/durée, un seul point d'écoute.
- **Isolation** : unité systemd dédiée (`miles-gate`), compte statique sans privilège, `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`, `PrivateDevices`, `NoNewPrivileges`, `CapabilityBoundingSet=`, `RestrictAddressFamilies=AF_INET AF_UNIX`, `MemoryMax`, `TasksMax`, `CPUQuota`, `SystemCallFilter=@system-service`, rootfs en lecture seule.
- **Sans retour** : aucune connexion sortante nouvelle (règles nftables dédiées : uniquement réponses `ESTABLISHED,RELATED` ; pas de route vers le LAN, les autres services ou Internet), aucun secret, aucun accès à `/var/lib/miles-data`. La porte ne peut qu'écrire sur la socket Unix de C1. En cas de compromission : au pire déni de service, pas de rebond ni de vol de données.
- **Anti-bot local** (aucun service tiers, aucune requête sortante) : limitation de débit par IP/empreinte, défi de preuve de travail (hashcash) à difficulté adaptative, contrôle de taille et de schéma JSON, timeouts lents, chemins leurres, bannissement nftables temporaire, en-têtes de sécurité stricts.
- **Tunnels** : ngrok/Cloudflare/Tailscale pointent uniquement vers la porte ; les en-têtes `X-Forwarded-*` ne sont acceptés que depuis le tunnel local (socket/secret dédié), jamais directement du client. Les ports 8080/8787/18471 ne sont plus publiés.

### 3.2 Cockpit 1 — Identification et anti-bot
- Vérifie le défi anti-bot (preuve de travail + non-rejeu), applique le rate-limit et l'identité (clé d'appareil / certificat / code d'appairage à usage unique, ou session WebAuthn pour l'admin).
- Émet **T1** signé par sa clé K1 (algorithme cible : Ed25519 ou HMAC dédié par cockpit en attendant ; voir §8), contenant `iss=c1`, `aud=c2`, `sub`, `iat`, `exp` (≤ 30 s), `jti`, `stage=c1`, `client_fp`.
- Ne connaît ni le secret admin, ni les données, ni les services internes.

### 3.3 Cockpit 2 — Contrôle administrateur et secret aléatoire
- N'accepte que **T1** valide (signature K1, audience C2, non expiré, non rejoué).
- **Secret administrateur** : généré localement sur la box à la première initialisation avec `secrets.token_urlsafe(48)` (≥ 256 bits d'entropie), affiché **une seule fois** en console locale (ou QR local), jamais dans l'ISO, le dépôt, les logs ou les URL. Stockage : sel aléatoire + dérivation `scrypt` (ou Argon2id si disponible), fichier `0600 root:root` dans `/var/lib/miles-data/system/miles-security/`. Aucun mot de passe par défaut, aucune valeur connue.
- Authentification admin : secret aléatoire + second facteur (WebAuthn/passkey ou TOTP local) ; verrouillage progressif après échecs ; rotation possible ; journalisation sans secret.
- **Octroi** : l'admin choisit une portée limitée (`sensors:read`, `chat:write`, `admin:status`, etc.) et une durée ; C2 émet **T2** signé par K2 (`aud=c3`, `sub`, `scope`, `exp` ≤ 30 s, `jti`, `stage=c2`).
- C2 est « en arrière » : jamais joignable directement, aucune interface réseau propre.

### 3.4 Cockpit 3 — Validation des droits et circulation des données
- N'accepte que **T2** valide (signature K2, audience C3, portée, expiration, non-rejeu).
- **Politique deny-by-default** : table explicite (ressource, action, portée requise, quota, classification). Toute combinaison non prévue est refusée.
- Émet une **capacité CAP** signée par K3 (`aud=service`, `resource`, `action`, `sub`, `exp` ≤ 15 s, `jti` à usage unique) et **proxy** la requête vers le service interne via socket Unix / boucle locale. Le service vérifie CAP (signature K3, audience, expiration, non-rejeu) avant de répondre.
- **Aucun flux direct** : la porte, C1 et C2 ne voient jamais les données métier ; seules C3 et la réponse HTTP/SAS les manipulent. Les réponses sont filtrées (pas de secrets, pas de chemins internes, pas de traces).
- Journal d'audit chaîné : `prev_hash`, `hash = sha256(prev_hash + event)`, sans secret.

### 3.5 Services internes
- MILES (IA), Companion, MILES_API, backend : écoute **boucle locale ou socket Unix uniquement** ; aucune exposition LAN/Tailscale/tunnel directe.
- MILES_API reste sur `127.0.0.1:18471` ; l'accès ESP32 est filtré par IP autorisée (`ESP32_HOST/32`) et généré localement (pas d'IP privée dans l'ISO/le dépôt).
- Chaque service garde son propre durcissement systemd et ses propres données persistantes ; séparation stricte IA / matériel.

## 4. Flux de données et politiques

1. Le client n'envoie que des requêtes à la porte (une seule origine).
2. La porte valide la forme, applique l'anti-bot, transmet à C1 par socket Unix.
3. C1 → T1 → C2 (admin + secret + 2FA) → T2 → C3 (politique + portée) → CAP → service interne → réponse via C3 → porte → client.
4. Toute tentative de saut (`C1 → C3`, `porte → C3`, `client → service`), de retour (`C3 → C2`, `C2 → C1`), de rejeu (même `jti`), d'expiration ou de signature invalide est refusée et auditée.
5. Les données publiques du site vitrine restent servies par le site statique (aucune donnée privée) ; le bouton « Contrôler la box » pointera vers la porte unique, jamais vers un port interne.
6. Classification des données : public / télémétrie capteurs / état Companion / conversation-mémoire / admin-config-secrets / caméra-audio ; chaque classe a sa politique C3 et sa durée de rétention (M049.1).

## 5. Comptes, permissions et emplacements persistants

- Convention UID/GID : plage statique MILES **900–979** (`docs/installation/UID_GID_RESERVATIONS.md`). `miles-api` = 950:950. Les comptes de sécurité seront réservés dans cette plage lors de l'exécution (candidats : `miles-gate` 951, `miles-c1` 952, `miles-c2` 953, `miles-c3` 954), déclarés dans `/usr/lib/sysusers.d/miles-security.conf` après vérification d'absence de collision.
- **Code** : `/opt/miles-security/` par slot (root:root, non modifiable par les services).
- **Clés et secrets** : `/var/lib/miles-data/system/miles-security/` (`0700 root:root`), fichiers `0600 root:root` ; clés K1/K2/K3 séparées, chacune lisible uniquement par son cockpit (via `LoadCredential=` ou copie temporaire en `/run` avec permissions strictes). Aucune clé dans l'ISO ni dans Git.
- **État d'audit** : `/var/lib/miles-data/system/miles-security/audit.jsonl` (`0600 root:root`, rotation/retention).
- **Données** : `/var/lib/miles-data/...` inchangées (MILES, Companion, MILES_API) ; la porte et C1 n'y ont aucun accès.
- **Sockets** : `/run/miles-security/` (`0700 root:root`), sockets nommées avec groupes/propriétaires dédiés (`0660`), créées par systemd ou par les cockpits.
- **Secrets générés localement** : à la première initialisation (oneshot root idempotent) : secret admin aléatoire, clés K1/K2/K3, sel ; affichage unique du secret admin sur la console locale ; marqueur de version dans `/var/lib/miles-data/system/`.
- **A/B** : clés/secrets et audit sur `/var/lib/miles-data/system/` → survivent au changement de slot ; unités et code dans chaque slot (ISO/bundle) ; refus de démarrer sans `/var/lib/miles-data` monté (aucun repli rootfs) ; distinction claire entre unité ignorée par condition systemd (partition absente) et état `failed` (configuration/schéma invalide) pour la supervision.

## 6. Défenses systemd et réseau (cible)

- Chaque composant : compte dédié, `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`, `PrivateDevices=yes`, `NoNewPrivileges=yes`, `CapabilityBoundingSet=`, `RestrictSUIDSGID=yes`, `LockPersonality=yes`, `ProtectKernelTunables=yes`, `ProtectKernelModules=yes`, `ProtectControlGroups=yes`, `ProtectClock=yes`, `RestrictNamespaces=yes`, `SystemCallArchitectures=native`, `SystemCallFilter=@system-service`, quotas `CPUQuota`/`MemoryMax`/`TasksMax`/`LimitFSIZE`.
- Porte : `RestrictAddressFamilies=AF_INET AF_UNIX` + nftables namespace (pas de nouvelle sortie) ; C1/C2/C3 : `RestrictAddressFamilies=AF_UNIX` uniquement (aucun port réseau).
- nftables : politique `input drop` sauf porte publique et SSH restreint (clé, Tailscale/local) ; `forward drop` ; `output` de la porte limité aux réponses établies et à la socket Unix ; pas de routage entre zones.
- Pare-feu anti-bot : module local dans la porte, sans dépendance externe ; règles de bannissement gérées localement (nftables set temporaire).

## 7. Plan d'exécution par phases

| Phase | Contenu | Où | Précondition |
|---|---|---|---|
| **S0 — Plan & socle** (fait) | Ce document + prototype `app/security/cockpits.py` + tests unitaires, sans intégration système | Dépôt `Milescorp` | — |
| **S1 — POC isolé** | Porte + C1/C2/C3 en processus séparés, sockets Unix, anti-bot PoW, secret admin aléatoire, politique C3, audit chaîné ; tests d'intrusion simulée (porte compromise, saut d'étape, rejeu, force brute, SSRF) | Dépôt + VM/QEMU jetable | Accord utilisateur pour exécuter la sécurité ; pas de box réelle |
| **S2 — Intégration système** | Unités systemd durcies, `sysusers.d` 951–954, secrets générés au premier boot, rebinding services internes en boucle locale/Unix, nftables, adaptation Companion/MILES/MILES_API, migration tunnels/Tailscale | ISO + bundle OTA (après M048.2-B/C) | S1 validé + M048.2-C terminé + accord fondateurs |
| **S3 — Qualification sécurité** | Scans de ports, tests d'accès direct, tests de compromission de la porte, rejeu/expiration/forgery, charge/anti-bot, redémarrage, bascule A/B, rollback, non-régression MILES/Companion/MILES_API | QEMU + box de test | S2 + fenêtre coordonnée |
| **S4 — Déploiement & site** | Déploiement sur la box après accord des deux fondateurs ; mise à jour du site (bouton cockpit vers la porte, page soutien/contact via porte, en-têtes/CSP) ; documentation | Box + site | S3 + approbation explicite |

## 8. Choix techniques et prototypes

- **Langage** : Python 3.13 stdlib pour le socle (aucune dépendance nouvelle imposée) ; les primitives de signature cible seront Ed25519 (via `cryptography` ou `openssl`) ou HMAC par cockpit pour le POC ; Argon2id/scrypt pour le secret admin (`hashlib.scrypt` disponible en stdlib, Argon2id si paquet disponible).
- **Transport interne** : sockets Unix + `SO_PEERCRED` en défense en profondeur des tickets signés.
- **Anti-bot** : preuve de travail hashcash + limitation de débit + règles nftables ; WebAuthn/passkey pour l'admin en second facteur (implémentation locale, sans service tiers).
- **Prototype fourni** (`app/security/cockpits.py`) : génération/hash/vérification du secret admin aléatoire, défi PoW anti-rejeu, limitation de débit, tickets signés par cockpit (T1/T2), capacité CAP à usage unique, politique deny-by-default, chaîne d'audit, machine d'état de flux strictement progressive. **Non déployé, non branché sur les services ni sur la box.**
- **Limites du prototype** : clés HMAC symétriques par étage (le vérificateur détient la clé de l'émetteur) ; en production cible, signatures asymétriques (K1/K2/K3 publiques uniquement chez le vérificateur) ou sockets Unix avec contrôle de pair. Aucun secret réel dans les tests.

## 9. Suite bundle, ISO et site (à exécuter quand l'utilisateur le dira)

### Bundle OTA et ISO
- **Après M048.2-A/B/C** : reconstruire ISO et bundle avec MILES_API persistante, puis une évolution sécurité (nouvelle version système, ex. 1.4.0) contenant : `/opt/miles-security/`, unités porte + C1/C2/C3, `sysusers.d`, oneshot d'initialisation des secrets (aucun secret dans l'ISO), règles nftables, adaptation des services en boucle locale/Unix.
- **Contraintes** : payload ISO < 40 Mo (paquet sécurité séparé comme MILES_API), code/unités dans chaque slot, secrets et audit sur `/var/lib/miles-data/system/miles-security/`, validation QEMU, tests A/B (bascule, rollback, persistance des clés/audit), aucune publication sans accord des deux fondateurs.
- **Ordre recommandé** : ne pas mélanger M048.2 (API) et la refonte sécurité dans le même build ; d'abord stabiliser M048.2-B/C, puis S1–S3 sécurité, puis publier une version dédiée.

### Site public
- **État actuel** : site vitrine cinématique v3 construit et vérifié en local (`miles-companion-site`, build OK, 50 tests, QA 0 erreur console), non commité/poussé/déployé.
- **À faire quand l'utilisateur validera** : finaliser README/rapport local, commit/push, aperçu puis déploiement ; bouton « Contrôler la box » pointant vers l'URL publique de la **porte** (jamais un port interne) ; formulaire de contact/soutien via la porte si endpoint validé ; en-têtes de sécurité/CSP, aucune ressource distante, aucun secret ; page ou mention explicite du parcours de sécurité sans divulguer l'architecture interne.

## 10. Tests et critères d'acceptation

### Invariants de sécurité
- Un seul port externe joignable (scan externe/LAN/Tailscale) ; 8080/8787/18471/etc. uniquement en boucle locale/Unix.
- Requête directe à C1/C2/C3 ou aux services impossible depuis l'extérieur.
- Saut d'étape, retour arrière, rejeu, ticket expiré, signature forgée, mauvaise audience → refus + audit.
- Porte compromise : aucune sortie réseau nouvelle, aucun secret lisible, aucun accès à C2/C3/services, impossibilité de forger T1/T2/CAP.
- C1 compromise : pas d'accès admin sans secret aléatoire + 2e facteur ; pas de forge de T2.
- Secret admin : ≥ 256 bits, unique par box, jamais dans l'ISO/Git/logs/URL, rotation et verrouillage après échecs.
- Politique C3 deny-by-default, capacités courtes et à usage unique, données uniquement via C3.
- Chaîne d'audit vérifiable ; toute altération détectée.
- Partition persistante absente : aucun repli rootfs, unité ignorée par condition systemd clairement distincte d'un état `failed` (config/schéma invalide) pour la supervision.
- Bascule A/B et rollback : clés, secret admin, audit et politiques conservés ; services MILES/Companion/MILES_API non régressés.

### Tests à produire
- Unitaires (socle) : `tests/test_security_cockpits.py` (déjà fournis avec le prototype).
- POC : tests de flux complet, d'intrusion simulée, de charge/anti-bot, de rejeu, de mauvais secret/verrouillage, de politique, de chaîne d'audit.
- Système : scans de ports, tests nftables/namespaces, systemd-analyze security, tests A/B, redémarrage, absence de partition, configuration invalide, schéma incompatible.
- Site : QA Playwright existante + vérification des liens cockpit/contact et en-têtes de sécurité.

## 11. Risques et points à décider avec l'utilisateur

1. **Périmètre exact de la porte** : reverse proxy local (Caddy/nginx) + module anti-bot, ou gateway Python dédiée ? Le prototype privilégie Python stdlib pour le socle ; le terminateur TLS pourra être un composant système mince devant la porte.
2. **Second facteur admin** : WebAuthn/passkey (recommandé) ou TOTP local ; stockage local uniquement.
3. **Tunnels** : conserver ngrok/Cloudflare/Tailscale comme simples transporteurs vers la porte, ou retirer les fournisseurs non nécessaires.
4. **Calendrier** : S1 après M048.2-C ou en parallèle en VM/QEMU (sans toucher la box) ; S2/S4 après validation des fondateurs.
5. **UID/GID** : réserver 951–954 dans `UID_GID_RESERVATIONS.md` au moment de S1/S2 (vérification de collision sur l'image propre).

## 12. Coordination

- Décision : `DEC-073`.
- Message : `M-042`.
- Tâches : `TASK-DEV-110` (sécurité — phases S1 à S4) ; dépend de M048.2-C et d'un accord explicite pour l'exécution.
- État actuel : plan + socle prototype uniquement ; aucune modification de la box, de l'ISO, du bundle, du firmware ou du site ; attente du paquet M048.2-A du coéquipier.
