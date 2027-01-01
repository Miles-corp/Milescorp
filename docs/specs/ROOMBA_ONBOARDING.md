# MILES — Mise en service automatique d'une Roomba (V1)

Date : 2027-01-01
Statut : V1 implémentée côté module Python, helper Wi-Fi privilégié et API backend Companion (`roomba_api.py` + routes `server.py`), testée en simulation et mocks ; restent l'interface frontend (non modifiée dans ce lot) et la validation réelle sur la box.

Ce document décrit le protocole sourcé, le parcours utilisateur minimal, l'architecture de la box et les limites honnêtes de la V1. Code associé :

- `app/devices/roomba_setup.py` — machine à états, scan LAN renforcé, adaptateurs injectables, simulation, CLI ;
- `tests/test_roomba_setup.py` — tests unitaires sans réseau réel ;
- `tests/test_miles_wifi_helper.py` — tests unitaires du helper Wi-Fi (nmcli/subprocess simulés) ;
- `app/devices/roomba.py` — découverte UDP, client MQTT/TLS, stockage 0600 (inchangé, importé) ;
- `app/interface/companion/wifi.py` — client du helper Wi-Fi (timeouts des six verbes, dont `setup_ap_enter`/`setup_ap_leave`) ;
- `app/interface/companion/roomba_api.py` — registre en mémoire, validation, job unique en arrière-plan, audit, fabrique d'adaptateurs injectable ;
- `app/interface/companion/server.py` — routes admin `/api/companion/roomba/*` (session, CSRF et origine déjà gérés par le Handler) ;
- `tests/test_companion_roomba.py` — tests HTTP avec adaptateurs simulés, aucun réseau réel ;
- `hardware/packages/usb-installer/miles-wifi-helper` — helper root (six verbes fixes : `status`, `scan`, `connect`, `disconnect`, `setup_ap_enter`, `setup_ap_leave`).

---

## 1. Ce qui est automatisé par la box et ce qui exige encore une action physique

| Étape | Automatisable par la box | Action physique minimale restante |
|---|---|---|
| Chercher la Roomba sur le réseau maison | Oui : broadcast `irobotmcs` + broadcast de sous-réseau + balayage unicast + sondage ports 8883/80/443 + indices ARP/OUI | Aucune si la Roomba est déjà associée au Wi-Fi et éveillée |
| Réveiller une Roomba déjà sur le Wi-Fi mais silencieuse | Partiellement : répétition des broadcasts et sondages ; aucune garantie si elle est hors tension, hors Wi-Fi ou en veille profonde | La remettre sur sa base / vérifier son voyant Wi-Fi |
| Ouvrir l'AP de configuration `Roomba-<BLID>` / `iRobot-<BLID>` | Non : la Roomba n'écoute le réseau de configuration qu'après une combinaison de boutons | Poser la Roomba sur sa base, maintenir **HOME+SPOT** (ou **DOCK+SPOT** sur les modèles sans HOME, ex. 675) jusqu'à la mélodie et au clignotement du voyant Wi-Fi |
| Basculer la box sur l'AP de la Roomba | Oui : verbe privilégié `setup_ap_enter` du helper Wi-Fi (profil ouvert temporaire, retour `setup_ap_leave`) | Aucune |
| Créer le mot de passe local et envoyer les réglages Wi-Fi | Oui : TLS 8883 + MQTT/TLS, mot de passe généré et stocké sur la box | Fournir le mot de passe du Wi-Fi maison (saisie masquée) tant que le helper n'expose pas un canal sécurisé pour le réutiliser |
| Revenir sur le Wi-Fi maison | Oui, avec reprises et vérification ; toujours exécuté même en cas d'échec | Aucune ; si le retour échoue, la box le signale explicitement |
| Retrouver la Roomba et vérifier la connexion MQTT locale | Oui : redécouverte UDP puis connexion MQTT/TLS et enregistrement de l'IP | Aucune |

**Limite non contournable en V1** : une Roomba qui n'a jamais été connectée au Wi-Fi est injoignable par le réseau tant que l'utilisateur n'a pas ouvert une fois son mode configuration avec les boutons. La box ne peut pas appuyer sur les boutons à distance ; elle automatise tout le reste (détection de l'AP, bascule, mot de passe local, envoi Wi-Fi, retour maison, vérification, stockage).

---

## 2. Protocole sourcé (consultation du 2027-01-01)

### 2.1 Sources

| Source | Contenu utilisé |
|---|---|
| `twotaco/dead-reckoning`, `packages/device-agent/roomba_wifi_setup.py` — <https://github.com/twotaco/dead-reckoning> (consulté le 2027-01-01) | Séquence complète testée sur Roomba 960 (SKU `R960060`, firmware 2.4.6-3) : découverte AP, échange `0xf0` + `efcc3b2900` + mot de passe, connexion MQTT `blid/blid/password`, messages `wifictl`/`delta`, options TLS OpenSSL 3, retour réseau maison, vérification locale ; anomalie d'encodage du mot de passe Wi-Fi en texte sur 960. |
| `kumy/Roomba-Wifi-Initial-Provisioning` — <https://github.com/kumy/Roomba-Wifi-Initial-Provisioning> (consulté le 2027-01-01) | `initial-config.py` et `README.md` : format de la trame d'échange (`0xf0 0x23 efcc3b2900` + `:1:<timestamp>:<16 alphanum>`), topics et payloads JSON, SSID hexadécimal, `pass` en clair, `sec: 7`, pause entre messages, mélodie/bip après `delta timezone`. |
| `v6ak/Roomba980-Python-WiFi-only` — <https://github.com/v6ak/Roomba980-Python-WiFi-only> (consulté le 2027-01-01) | `roomba/initwifi.py` et `roomba/password.py` : dernière séquence de provisioning avec `wactivate:false`, `utctime`, `localtimeoffset`, `timezone`, `wlcfg`, `chkssid`, `wactivate:true`, `get:netinfo`, `uap:false` ; encodage `pass` texte si `ver == 2`, hexadécimal sinon ; échange de mot de passe et lecture de la réponse. |
| `koalazak/dorita980`, `README.md` — <https://github.com/koalazak/dorita980> (consulté le 2027-01-01) | Modèles couverts v1/v2/v3 (séries 600/800/900, e/i/j, Combo, Braava m6) ; protocole v4 « Matter-first » non pris en charge ; **une seule connexion client à la fois** sur v2/v3 ; ancienne récupération locale du mot de passe plus fiable sur firmwares récents ; fermer l'application mobile. |
| `macvendors.com` — <https://api.macvendors.com/50%3A14%3A79> et <https://api.macvendors.com/70%3A66%3A55> (consulté le 2027-01-01) | `50:14:79` → iRobot Corporation ; `70:66:55` → AzureWave Technology (module Wi-Fi observé dans les annonces Roomba). Utilisé uniquement comme **indice ARP**, jamais comme preuve d'identité. |
| `docs/specs/MILES_IDENTITY_AND_TRUST_V1.md` (2027-01-01) | Pistes Roomba et contrat de confidentialité : secrets uniquement sur la box, jamais dans le cloud, outils autorisés via MILES Core. |

### 2.2 Découverte LAN renforcée

- Requête UDP `irobotmcs` sur le port **5678** vers : `255.255.255.255`, le broadcast de chaque sous-réseau IPv4, et chaque adresse unicast du sous-réseau (plafonné par défaut à 512 adresses). Réponse JSON attendue : `hostname` `Roomba-<BLID>` / `iRobot-<BLID>`, `ip`, `sku`, `ver`, `proto`, `sw`, `mac`, `robotname`.
- Sondage TCP indicatif des ports **8883, 80, 443** sur les hôtes du sous-réseau.
- Lecture de la table ARP (`/proc/net/arp` sur Linux, `arp -a` sur Windows) : les OUIs `50:14:79` et `70:66:55` signalent un **candidat** ; une Roomba endormie ou filtrée peut apparaître en ARP sans répondre à `irobotmcs`. Inversement, un autre appareil peut utiliser ces puces : l'identité n'est retenue que sur réponse `irobotmcs` valide.
- Le scan est en lecture seule et sans secret. Un sous-réseau plus large que `/24` est tronqué avec une note explicite ; les VLAN/sous-réseaux non routés ne sont pas couverts.

### 2.3 AP de configuration et échange du mot de passe local

- SSID de l'AP : `Roomba-<BLID>` (ou `iRobot-<BLID>` selon modèle), adresse de la Roomba : **192.168.10.1** (passerelle DHCP du réseau de configuration).
- Découverte sur l'AP : UDP `irobotmcs` port 5678 vers `192.168.10.1`, `192.168.10.255`, `255.255.255.255`. Source dead-reckoning : toucher successivement les ports 80/443/1883/8080/8443 aide empiriquement certains modèles à ouvrir 8883 ; implémenté en repli optionnel (`wake_touches`).
- TLS sur **192.168.10.1:8883**, certificat auto-signé (pas de vérification d'autorité), options compatibilité anciens firmwares : `OP_LEGACY_SERVER_CONNECT`, `SECLEVEL=0`, TLS 1.0 minimum autorisé (déjà présent dans `roomba.py` pour le contrôle local).
- Trame d'échange du mot de passe local (paquet MQTT réservé `0xF0`) :
  - charge utile : `ef cc 3b 29 00` + mot de passe encodé UTF-8 ;
  - en-tête : `F0` + longueur restante MQTT (35 = `0x23` pour un mot de passe de 30 caractères) ;
  - mot de passe généré au format `:1:<epoch>:<16 caractères alphanumériques>` (30 caractères) ;
  - réponse : la Roomba renvoie la trame (37 octets) si accepté. `len(réponse) > 7` = mot de passe accepté ; `7` octets = la Roomba possède déjà un mot de passe et refuse d'en définir un nouveau (source dead-reckoning). Une réponse vide est traitée comme un échec réseau, pas comme un refus.
  - **La réponse contient le mot de passe en clair** : elle n'est jamais journalisée ni renvoyée.

### 2.4 Provisioning Wi-Fi (MQTT/TLS sur l'AP)

Connexion MQTT 3.1.1 sur `192.168.10.1:8883` : `client_id = BLID`, `username = BLID`, `password = mot de passe local`, session propre (`flags 0xC2`), keepalive 60 s. Attendre `CONNACK` code 0. Puis publier dans l'ordre (pause ~1,5 s) :

| # | Topic | Payload `state` |
|---|---|---|
| 1 | `wifictl` | `{"wactivate": false}` |
| 2 | `wifictl` | `{"utctime": <epoch>}` |
| 3 | `wifictl` | `{"localtimeoffset": <minutes>}` (`-time.timezone // 60`) |
| 4 | `delta` | `{"timezone": "<IANA>"}` (ex. `Europe/Paris` ; peut provoquer un bip) |
| 5 | `wifictl` | `{"wlcfg": {"pass": <mot de passe Wi-Fi>, "sec": 7, "ssid": <hex UTF-8 du SSID>}}` |
| 6 | `wifictl` | `{"chkssid": true}` |
| 7 | `wifictl` | `{"wactivate": true}` |
| 8 | `wifictl` | `{"get": "netinfo"}` |
| 9 | `wifictl` | `{"uap": false}` |

Chaque message est publié sous la forme `{"state": {...}}`.

**Encodage du mot de passe Wi-Fi dans `wlcfg.pass`** :
- `ver == "2"` : texte en clair (v6ak, kumy) ;
- `ver != "2"` : hexadécimal UTF-8 par défaut (v6ak, cas i3) ;
- **anomalie connue** : dead-reckoning a dû forcer le texte clair sur une Roomba 960 dont `ver` annonçait « 3 » (un hexadécimal a échoué, voyant Wi-Fi rouge clignotant). Le module expose donc `wifi_password_encoding = auto | plain | hex` (CLI `--password-encoding`). `auto` suit v6ak ; en cas d'échec sur un modèle 900, réessayer avec `plain`. Ce point reste à valider sur les Roomba réelles de l'utilisateur.

Après le dernier message : `DISCONNECT` (`E0 00`), fermeture TLS. La Roomba quitte l'AP et tente de rejoindre le Wi-Fi maison (2,4 GHz WPA2 ; `sec: 7`).

### 2.5 Retour maison et vérification locale

1. La box réactive son profil Wi-Fi maison via le verbe `setup_ap_leave` (qui ne touche pas `autoconnect`, contrairement à `disconnect`) et vérifie que le SSID connecté est bien le réseau maison, avec reprises.
2. Redécouverte UDP `irobotmcs` sur le réseau maison jusqu'à retrouver le BLID attendu (délai par défaut 120 s).
3. Connexion MQTT/TLS locale sur l'IP trouvée avec BLID + mot de passe local, abonnement `#` et lecture de l'état (via `RoombaLocalClient.get_state`), puis enregistrement de l'IP dans le fichier d'identifiants.

Si la Roomba ne revient pas : causes probables = mot de passe Wi-Fi erroné, réseau 5 GHz/WPA3, encodage `wlcfg.pass` inadapté, ou mauvaise portée. Le mot de passe local déjà accepté par la Roomba est conservé sur la box : la prochaine tentative le réutilise (il ne faut pas le régénérer puisque la Roomba refuse d'en changer en mode configuration).

---

## 3. Parcours utilisateur minimal (3 étapes maximum)

1. **Lancer la mise en service dans Companion** (admin) — MILES cherche la Roomba sur le réseau maison (scan renforcé). Si elle y est déjà et que la box connaît son mot de passe local, elle est prête sans autre action.
2. **Si MILES le demande : préparer la Roomba** — la poser sur sa base, puis maintenir **HOME+SPOT** (ou **DOCK+SPOT** sur les modèles sans HOME) jusqu'à la mélodie et au voyant Wi-Fi clignotant. C'est la seule action physique ; elle est inutile pour une Roomba déjà configurée et en ligne.
3. **Confirmer** — l'admin valide l'opération dans Companion (confirmation explicite) et saisit une fois le mot de passe du Wi-Fi maison dans un champ masqué si la box ne peut pas le réutiliser autrement. MILES fait le reste : bascule sur l'AP Roomba, création du mot de passe local, envoi des réglages Wi-Fi, retour automatique au réseau maison, redécouverte, vérification MQTT/TLS et stockage local.

En cas d'échec, l'utilisateur ne voit qu'un message clair et une action concrète (ex. « vérifier que le Wi-Fi maison est en 2,4 GHz WPA2, puis remettre la Roomba en mode configuration »), jamais un secret ni une trace technique. Le mode `dry-run` permet à l'admin de voir le plan sans rien modifier.

---

## 4. Architecture box

```
Companion (utilisateur miles, sans privilège)
  ├─ UI frontend (à brancher, non modifiée) → routes backend server.py + roomba_api.py
  │    └─ admin obligatoire + CSRF + confirmation explicite ; job unique en mémoire
  ├─ MILES Core : RoombaOnboarding (app/devices/roomba_setup.py)
  │    ├─ SocketLanScanner      (lecture seule : UDP 5678, unicast, ports, ARP/OUI)
  │    ├─ CompanionWifiControl  (status/scan/setup_ap_enter/setup_ap_leave via wifi.call)
  │    ├─ TlsSetupTransport     (TLS 8883 + MQTT/TLS, trame 0xF0, séquence wifictl)
  │    └─ FileCredentialStore   (roomba.save_credentials/load_credentials, 0600)
  └─ client JSON sur socket Unix /run/miles-wifi/control.sock (root:miles-wifi 0660)
        └─ Helper Wi-Fi privilégié (root, commandes fixes, sans shell)
             ├─ status, scan, connect, disconnect (existant inchangé)
             └─ setup_ap_enter, setup_ap_leave (bascule AP Roomba / retour maison)
```

### 4.1 Helper Wi-Fi privilégié : verbes Roomba implémentés

Le helper `miles-wifi-helper` (root, socket Unix `root:miles-wifi` 0660 avec contrôle `SO_PEERCRED` uid 0/miles) conserve ses quatre verbes historiques (`status`, `scan`, `connect`, `disconnect`) et ajoute deux verbes dédiés, sans secret en argv ni en journal :

- **`setup_ap_enter`** (champ `ssid` uniquement, rejet de tout champ supplémentaire) : SSID validé par `^(Roomba|iRobot)-[A-Za-z0-9]{4,32}$` avec `fullmatch` (refuse notamment les sauts de ligne) ; écriture atomique du profil NetworkManager temporaire `/etc/NetworkManager/system-connections/miles-roomba-setup.nmconnection` (id `miles-roomba-setup`, UUID fixe, `autoconnect=false`, mode infrastructure, **aucune section `[wifi-security]` ni PSK**, permissions 0600 via `os.open` + `fchmod`, fichier temporaire `O_NOFOLLOW` puis `os.replace`) ; activation par `nmcli connection reload` puis `nmcli --wait 45 connection up uuid <UUID fixe>` (le SSID n'est **jamais** passé en argv nmcli) ; vérification que le Wi-Fi est connecté sur ce SSID via le profil temporaire ; en cas d'échec (activation, timeout ou vérification), suppression du profil (`connection down`/`delete` par UUID, unlink du keyfile, reload) et erreur `CommandFailed` expurgée ;
- **`setup_ap_leave`** (aucun champ autre que `cmd`) : idempotent ; désactive/supprime le profil temporaire s'il existe (down/delete par UUID, unlink keyfile et fichier temporaire, reload) ; si le Wi-Fi n'est pas déjà connecté au profil maison `miles-wifi` (vérification état connecté + connexion `miles-wifi` + SSID non-Roomba), exécute `nmcli --wait 45 connection up uuid <UUID miles-wifi>` **sans modifier `autoconnect`** (contrairement à `disconnect`) ; vérifie le retour et échoue explicitement sinon ; un appel répété déjà sur le réseau maison ne relance pas inutilement la connexion et réussit.

**Service systemd** : `miles-wifi-helper.service` couvre déjà les besoins — `ReadWritePaths=/etc/NetworkManager/system-connections` autorise l'écriture des deux profils (`miles-wifi` et `miles-roomba-setup`), `RuntimeDirectory=miles-wifi` couvre le socket, `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK` couvre le D-Bus/nmcli existant, `CapabilityBoundingSet=` reste vide. **Aucune modification du service n'est nécessaire** (et il n'a pas été touché).

Côté Python, `app/interface/companion/wifi.py` déclare les timeouts `setup_ap_enter` et `setup_ap_leave` (75 s), et `CompanionWifiControl` appelle directement `wifi.call("setup_ap_enter", ssid=...)` / `wifi.call("setup_ap_leave")` ; l'injection reste possible pour les tests via `CompanionWifiControl(call=...)`. Le `restore_home` reste appelé dans un `finally` de la machine à états : il s'exécute même après une erreur, un refus ou une interruption (`KeyboardInterrupt`). Le helper n'expose toujours ni la fréquence/bande Wi-Fi dans `scan`, ni le PSK du profil maison : ces points restent hors de ce lot.

### 4.2 Secrets et confidentialité

| Secret | Où il vit | Jamais |
|---|---|---|
| Mot de passe local Roomba (`:1:<epoch>:<16 alnum>`) | Généré par la box (`secrets.choice`), transmis à la Roomba sur TLS 8883, enregistré uniquement via `roomba.save_credentials` dans `/var/lib/miles-data/devices/roomba.json` (dossier 0700, fichier 0600) | Journalisé, renvoyé par l'API, placé en argv/environnement, inclus dans un rapport/événement, envoyé au cloud |
| Clé Wi-Fi maison (PSK) | Mémoire du processus le temps de la mise en service ; champ masqué Companion (saisie admin) ; envoyée uniquement à la Roomba via TLS local | Journalisée, en argv (le CLI utilise `getpass`), en environnement, persistée par ce module, incluse dans le rapport. Le helper existant la garde de son côté dans `miles-wifi.nmconnection` 0600 |
| Événements / erreurs | `RoombaOnboarding._emit` expurge récursivement les secrets connus (`redact`) ; les exceptions d'adaptateurs sont remplacées par des messages génériques avec code | Toute trace brute d'exception, de trame ou de réponse TLS (qui renvoie le mot de passe en écho) |

Conformité au contrat `MILES_IDENTITY_AND_TRUST_V1.md` : aucun fournisseur cloud ne reçoit ces secrets ni les identifiants d'appareils ; seul MILES Core les manipule localement. Les événements d'audit Companion devront journaliser l'action (`roomba.onboarding`, admin, résultat) sans secret.

### 4.3 Confirmation administrateur

- En mode application réelle (`dry_run=False`), `RoombaOnboarding.run()` refuse sans `confirm=True` (`reason_code = confirmation_required`) **avant tout appel d'adaptateur**.
- L'appelant Companion devra vérifier le rôle `admin` (même mécanisme d'autorisation que les autres actions sensibles) et la confirmation explicite de l'utilisateur avant de transmettre `confirm=True` et le PSK saisi en champ masqué.
- Le mode `simulate` et le mode `simulate` des tests n'utilisent que des adaptateurs simulés (aucun accès réseau réel) ; `dry-run` n'exécute que les opérations lecture seule (`scan`, `status`, `verify_local` éventuel) et s'arrête avant toute mutation (`would_execute`).

### 4.4 Intégration faite et restante

Fait dans les lots successifs :
- helper `miles-wifi-helper` : verbes `setup_ap_enter` et `setup_ap_leave` implémentés (profil ouvert temporaire 0600, UUID fixe sans SSID en argv, nettoyage en cas d'échec, retour maison idempotent sans toucher `autoconnect`) ;
- client `app/interface/companion/wifi.py` : timeouts des nouveaux verbes ;
- `CompanionWifiControl` : appels directs `wifi.call` vers `setup_ap_enter` / `setup_ap_leave`, injection `call` conservée pour les tests ;
- **API backend Companion** : `app/interface/companion/roomba_api.py` (registre en mémoire, job unique, jeton/verrou, validation stricte, expurgation PSK/mot de passe, audit) et routes dans `server.py` (voir § 4.5) ;
- tests unitaires du helper avec `subprocess.run` simulé (aucun nmcli réel), tests adaptés du module et tests HTTP `tests/test_companion_roomba.py` avec adaptateurs simulés ;
- **interface admin Companion** (dépôt site `miles-companion-site`) : panneau « Aspirateur Roomba » dans la page Réseau (`src/components/RoombaCard.tsx`, `src/pages/Network.tsx`) branché sur les routes § 4.5 : statut, recherche LAN, préparation (plan dry-run avec action physique HOME+SPOT / DOCK+SPOT affichée), formulaire de confirmation avec PSK masqué (vidé après envoi, jamais journalisé), suivi de progression par interrogation de `GET /roomba/onboarding`, options d'encodage avancées ; `dist` recopié dans `Milescorp/app/interface/companion/dist` et vérifié par `tests/test_companion_dist.py`.

- **outils MILES lecture seule** : `app/tools/roomba_tools.py` expose `roomba_list` (métadonnées sans mot de passe) et `roomba_state` (état local filtré : batterie, mission, bac, réglages ; jamais `wlcfg`/secrets) via `roomba.list_credential_metadata()` ; enregistrés LOW avec permission `lecture_systeme`, disponibles pour tous les fournisseurs derrière le même registre MILES. Aucun outil de commande physique (`roomba_command`) n'est exposé tant que la permission dédiée et la confirmation humaine ne sont pas arbitrées.

Reste à faire :
1. **Réutilisation du PSK maison** : aujourd'hui l'admin le saisit une fois dans un champ masqué (conservé en mémoire le temps du job seulement) ; un canal privilégié côté helper pourrait ensuite éviter la saisie. Décision d'architecture à prendre.
2. **Validation réelle sur la box** avec les Roomba de l'utilisateur (2,4 GHz WPA2) : bascule AP réelle via nmcli/NetworkManager (`setup_ap_enter`/`setup_ap_leave`), scan LAN, mode configuration, encodage `auto` puis `plain` si échec, retour maison, vérification MQTT. Non exécutée sur le PC de développement (interdiction de modifier le réseau réel) ; les tests du helper simulent `subprocess.run` et ne touchent pas NetworkManager. La Roomba réelle n'a pas répondu au scan PC le 2027-01-01 (probablement en veille ou hors Wi-Fi) : le parcours box reste à confirmer avec le robot allumé/connecté.

### 4.5 API backend Companion (`roomba_api.py` + routes `server.py`)

Toutes les routes sont sous `/api/companion/roomba/...`, exigent une session **admin** (403 sinon, 401 sans session) ; les POST exigent en plus le jeton CSRF et la même origine (gérés par le Handler). Erreurs renvoyées : `{"error": "<message court>"}` générique, jamais de valeur secrète (400 validation, 403 rôle/CSRF, 409 job en cours, 503 adaptateur indisponible).

| Méthode et route | Corps | Réponse |
|---|---|---|
| `GET /api/companion/roomba/status` | — | `200 {"devices": [appareils publics du dernier scan en mémoire], "credentials": [{"blid","name","model","ip"}], "job": null | {"id","state","progress","message"}, "last_scan_at": null | nombre}`. Aucun réseau, aucune bascule, jamais le mot de passe ; nom/modèle viennent du scan ou du fichier d'identifiants, l'IP seulement si stockée. |
| `POST /api/companion/roomba/scan` | aucun | `200 {"ok": true, "devices": [...public_device...], "count": N, "probed": {...}, "arp_candidates": [...], "notes": [...], "targets_udp": N}`. Scan LAN renforcé lecture seule via `SocketLanScanner` (ou le scanner injecté), timeout borné à `SCAN_TIMEOUT_MAX = 15 s` (8 s par défaut), mémorisé pour `status`. |
| `POST /api/companion/roomba/plan` | optionnel `{"ssid"?, "target_blid"?}` (corps absent accepté) | `200` rapport public `OnboardingReport.to_public_dict()` (`state`, `ok`, `dry_run`, `device`, `message`, `action_required`, `next_step`, `planned_steps`, `warnings`, `events`). Dry-run `RoombaOnboarding` : aucune bascule Wi-Fi, aucune écriture. |
| `POST /api/companion/roomba/onboarding` | `{"confirm": true, "ssid": "...", "psk": "...", "target_blid"?, "password_encoding"?: "auto"|"plain"|"hex"}` ; champs inconnus refusés | `202 {"job_id": "...", "state": "running"}` ; `409` si un job tourne déjà ; `400` si `confirm` n'est pas exactement `true` ou validation invalide. Un seul job en arrière-plan, adaptateurs de production (ou fabrique injectée), PSK en mémoire éphémère effacé à la fin, jamais dans les réponses/audit/job. |
| `GET /api/companion/roomba/onboarding` | — | `200 {"job": null | {"id","state","progress","message","steps","report","ok","reason_code","action_required","device","started_at","finished_at"}}`. Pendant le job : `state = "running"`, `report = null`, `steps` = états traversés. À la fin : `state` = état final (`done`, `failed`, `needs_setup_mode`, `needs_credentials`, `unsupported`), `progress = 100`, `report` = `to_public_dict()` expurgé du PSK et du mot de passe local. |

Journal d'audit (`audit.log_event`) : `roomba.scan` (cible BLID ou nombre d'appareils), `roomba.plan` (cible BLID/`auto`, résultat = état), `roomba.onboarding.start` (cible `target_blid` ou `auto`, détail `job_id`), `roomba.onboarding.done` (cible BLID/`auto`, résultat = état final, détail `job_id`, `state`, `ok`, `provisioned`, `reason_code`), `roomba.onboarding.refused` en cas de conflit. Jamais de SSID, PSK ni mot de passe Roomba dans la cible, le détail ou le journal JSONL.

Tests : `roomba_api.set_adapters_factory(fabrique)` injecte des adaptateurs simulés (`build_simulated_setup`) et `roomba_api.reset_state()` remet le registre à zéro ; `tests/test_companion_roomba.py` utilise cette fabrique pour tous les scénarios, sans aucun accès réseau réel ni nmcli. Le stockage des identifiants est lu via `MILES_ROOMBA_CREDENTIALS` pour les tests de métadonnées.

---

## 5. Limites assumées

- **Modèles Matter-first / protocole v4** : non couverts (ex. Combo Max 705 et modèles récents équivalents). Détectés par `ver == 4` / `proto == matter|v4` dans l'annonce et par `roomba.control_protocol` ; la machine à états s'arrête en `unsupported` (`v4_matter_unsupported`), restaure le Wi-Fi maison et ne modifie aucun identifiant. L'utilisateur doit passer par l'application iRobot ou Matter.
- **Ancien protocole local v1/HTTP** : non couvert (`protocol_not_supported`).
- **Wi-Fi 2,4 GHz WPA2 uniquement** : la Roomba ne rejoint pas un réseau 5 GHz ; le payload utilise `sec: 7` (WPA2-PSK). WPA3-only/open non pris en charge. Le scan du helper n'exposant pas la bande, la box ne peut pas vérifier elle-même que le SSID fourni est 2,4 GHz. Une clé brute 64 hex est acceptée par validation mais son encodage Roomba n'a pas été testé sur robot réel.
- **Une seule connexion MQTT/TLS à la fois** (v2/v3) : l'application iRobot ou un autre contrôleur doit être fermé pendant l'échange et la vérification. Le client `roomba.py` ferme ses connexions après chaque opération.
- **Action physique incompressible** : la combinaison de boutons pour ouvrir l'AP de configuration ne peut pas être automatisée par la box ; une Roomba totalement éteinte/hors de portée ne peut pas être réveillée à distance.
- **Mot de passe local déjà défini et inconnu de la box** : la Roomba refuse d'en changer en mode configuration (réponse 7 octets). Il faut réinitialiser la Roomba (maintenir CLEAN ~20 s) ou restaurer les identifiants MILES. La récupération du mot de passe via le cloud iRobot n'est volontairement pas utilisée (anti-fuite cloud et anciennes méthodes devenues non fiables sur firmwares récents).
- **Encodage `wlcfg.pass` ambigu selon firmware/modèle** : `auto` (texte pour `ver == 2`, hex sinon) peut échouer sur certains modèles annonçant `ver == 3` (cas 960 de dead-reckoning) ; surcharge `plain` nécessaire, ce qui implique une nouvelle action physique pour rouvrir l'AP si la Roomba a quitté le mode configuration.
- **Délais et portée** : la redécouverte après provisioning attend jusqu'à 120 s ; le retour maison est retenté 3 fois par défaut. Un sous-réseau plus large que `/24` ou des VLAN séparés peuvent empêcher le scan de voir la Roomba.
- **Plusieurs Roomba** : le scan retient la première par défaut (avertissement) ; `target_blid` permet de cibler un BLID précis. La sélection interactive multi-appareils n'est pas encore dans Companion.
- **Vérification réelle non exécutée** : seuls les tests unitaires (dont helper avec nmcli simulé), la simulation et un faux serveur UDP en boucle locale ont été exécutés sur le PC. La bascule Wi-Fi réelle via NetworkManager, TLS 8883 et MQTT/TLS vers une vraie Roomba restent à valider sur la box.

---

## 6. Commandes de test et d'utilisation

Depuis la racine du dépôt (`C:\Users\StanC\Desktop\Milescorp` ou équivalent Linux) :

```powershell
# Tests unitaires de la mise en service (simulation, aucun réseau réel)
python -m unittest tests.test_roomba_setup -v

# Tests unitaires du helper Wi-Fi (importlib + subprocess/nmcli simulés, aucun réseau)
python -m unittest tests.test_miles_wifi_helper -v

# Compilation syntaxique du helper (sans extension .py)
python -m py_compile hardware/packages/usb-installer/miles-wifi-helper

# Tests HTTP des routes Companion Roomba (adaptateurs simulés, aucun réseau)
python -m unittest tests.test_companion_roomba -v

# Non-régression avec les tests Roomba et client Wi-Fi existants
python -m unittest tests.test_companion_wifi tests.test_miles_wifi_helper tests.test_roomba_setup tests.test_roomba -v

# Non-régression Companion demandée (routes, serveur, fournisseur local)
python -m unittest tests.test_companion_roomba tests.test_companion_server tests.test_companion_local_provider -q

# Simulations CLI (aucun accès réseau)
python -m app.devices.roomba_setup simulate --scenario fresh
python -m app.devices.roomba_setup simulate --scenario needs_button
python -m app.devices.roomba_setup simulate --scenario already_on_lan
python -m app.devices.roomba_setup simulate --scenario unsupported_v4
python -m app.devices.roomba_setup simulate --scenario wifi_join_failure
```

Sur la box uniquement (lecture seule ou action réelle) :

```bash
# Scan LAN renforcé, lecture seule, sans secret
python -m app.devices.roomba_setup scan --timeout 8

# Dry-run : scan + détection éventuelle de l'AP, aucune bascule Wi-Fi
python -m app.devices.roomba_setup dry-run --ssid "Maison-2.4G"

# Mise en service réelle (admin, mot de passe Wi-Fi demandé masqué, confirmation explicite)
python -m app.devices.roomba_setup provision --ssid "Maison-2.4G" --confirm
# Si le mot de passe Wi-Fi doit être envoyé en clair (ex. Roomba 960 ver 3) :
python -m app.devices.roomba_setup provision --ssid "Maison-2.4G" --confirm --password-encoding plain
```

Notes CLI :
- `provision` n'accepte jamais la clé Wi-Fi en argv (saisie `getpass` masquée) ; `--ssid` n'est pas un secret. Sans `--confirm`, la commande s'arrête avec `confirmation_required`.
- Sur la box équipée du helper étendu, `provision` utilise les verbes `setup_ap_enter`/`setup_ap_leave` via `wifi.call` pour le parcours AP ; sans helper disponible (PC de développement), l'échec est propre (`wifi_helper_unavailable` / `wifi_helper_refused`) sans toucher au réseau.
- `dry-run` et `provision` nécessitent le helper Wi-Fi et le matériel de la box ; ils n'ont pas été exécutés sur le PC de développement.

### Résultats des tests exécutés (2027-01-01, PC Windows, Python 3.12.10)

- `python -m py_compile hardware/packages/usb-installer/miles-wifi-helper` : **OK**.
- `python -m unittest tests.test_miles_wifi_helper -v` : **14 tests OK** — validation du SSID Roomba (dont refus saut de ligne/SSID hors motif avant tout nmcli), contenu et permissions du keyfile ouvert temporaire sans PSK, `setup_ap_enter` (succès sans SSID en argv, échec nmcli nettoyé, échec de vérification nettoyé), `setup_ap_leave` (retour `miles-wifi` sans modifier `autoconnect`, idempotence, absence de profil, échec retour), dispatch des nouveaux verbes, non-régression des 4 verbes existants et expurgation.
- `python -m unittest tests.test_roomba_setup -v` : **39 tests OK** — trames et séquences protocolaires, validation SSID/PSK, encodages `plain`/`hex`, helpers de scan (sous-réseaux, ARP/OUI, ports TCP), scan UDP en boucle locale, 19 scénarios de machine à états simulée, adaptateurs production avec fakes (dont appels `wifi.call` `setup_ap_enter`/`setup_ap_leave`), stockage fichier via `roomba.py`, CLI simulate et absence de secrets dans les sorties.
- `python -m unittest tests.test_miles_wifi_helper tests.test_roomba_setup tests.test_roomba -q` : **62 tests OK** (14 + 39 + 9 existants).
- `python -m unittest tests.test_companion_wifi tests.test_miles_wifi_helper tests.test_roomba_setup tests.test_roomba -q` : **66 tests OK**.
- `python -m unittest tests.test_companion_roomba -v` : **10 tests OK** — accès non-admin 403 sur toutes les routes, CSRF requis, validation stricte 400, scan/plan/status via adaptateurs simulés sans secret, job onboarding réussi et échoué, échec de fabrique générique, 409 si job en cours + status non bloquant, audit expurgé (aucun PSK/mot de passe/SSID), timeout de scan borné ≤ 15 s.
- `python -m unittest tests.test_companion_roomba tests.test_companion_server tests.test_companion_local_provider -q` : **38 tests OK** (10 nouveaux + tests Companion existants).
- `python -m app.devices.roomba_setup simulate --scenario fresh` et `unsupported_v4` : sorties JSON vérifiées sans secret.
