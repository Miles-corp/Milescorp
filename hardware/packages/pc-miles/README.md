# Paquet PC — Mini-PC Lenovo ThinkCentre M75q (Debian 13)

## Contenu

| Fichier | Rôle |
|---|---|
| `install.sh` | Installe MILES (dépôt, venv, `.env`, tests) et, sur demande, le service systemd |
| `miles.service` | Unité systemd durcie, écoute locale uniquement |
| `.env.example` | Variables `MILES_*`, dérivées de la racine du dépôt — à copier puis personnaliser |
| `box_preflight.sh` | Contrôle matériel **avant** installation (lecture seule, aucun réseau) |
| `cockpit-launcher.sh` | Lance le cockpit local (127.0.0.1:8787) servi par le dépôt |
| `miles-routines.service` + `.timer` | Exemples systemd (non installés ni activés) pour déclencher les routines Companion dues |

## Installation (sur le M75q)

```bash
# 1. Prérequis
sudo apt update && sudo apt install -y python3 python3-venv git

# 2. Diagnostic matériel (lecture seule, rien n'est modifié)
bash box_preflight.sh

# 3. Première passe : clone le dépôt, crée le venv et le .env, puis s'arrête
./install.sh

# 4. Renseigner la configuration (obligatoire avant de continuer)
$EDITOR Milescorp/.env          # permissions 600 déjà appliquées
#   MILES_PROVIDER, MILES_REMOTE_API_KEY, MILES_WEB_AUTH_TOKEN

# 5. Seconde passe : tests du dépôt, puis service si demandé
INSTALL_SERVICE=1 ./install.sh
```

`install.sh` est **idempotent** : le relancer ne supprime ni ne réinitialise
rien. Il refuse de poursuivre tant que `.env` n'existe pas, et n'invente aucune
valeur de configuration.

Le service démarre MILES sur `127.0.0.1:8080`. Journaux : `journalctl -u miles -f`.

## Cockpit

```bash
bash cockpit-launcher.sh        # http://127.0.0.1:8787/cockpit/
```

Le cockpit est `assets/web` du dépôt, servi par le serveur Companion sous
`/cockpit/` (DEC-015 : une seule implémentation). Ce n'est pas un dossier
statique du paquet.

## Routines planifiées (optionnel, non activé par défaut)

Le planificateur de routines du Companion est **passif** : aucun démon. Le
déclencheur externe est `scripts/run_due_routines.py` (bibliothèque standard) :

- ouvre la base Companion (`COMPANION_DB` ou `data/companion.db`, ou `--db`) ;
- prend un verrou de fichier (`<base>.routines.lock`) pour éviter deux
  exécutions simultanées (fichier de verrou inaccessible → code 1, verrou
  déjà détenu → code 3) ;
- appelle `routines.run_due(now, launcher)` avec un lanceur HTTP local
  (`POST /mission` sur `127.0.0.1:8080`, jeton lu dans `.env`, jamais journalisé) ;
- `--dry-run` liste seulement les routines dues, sans lancement : base ouverte
  en **lecture seule** (`mode=ro`, aucun fichier de verrou, base absente
  refusée avec le code 1) ; en mode normal, les contrôles forfait/quota du
  Companion sont court-circuités (le lanceur appelle `POST /mission` direct) ;
- `--now` (tests, borné 1970-2100) et `--timeout` (délai HTTP, 0 < t ≤ 3600 s)
  sont disponibles ; une routine en échec reste due et sera retentée au tick
  suivant (pas de backoff) ;
- journalisation limitée aux identifiants, statuts et types d'erreur.

Exemples fournis, **non installés ni activés par `install.sh`** :
`miles-routines.service` + `miles-routines.timer` (systemd, un tick par minute)
et `scripts/cron/miles-routines.example` (cron). Adapter `/opt/Milescorp` si
`MILES_DIR` diffère.

```bash
# Contrôle sans effet de bord
python3 scripts/run_due_routines.py --dry-run

# Activation manuelle du timer systemd (facultative)
sudo cp hardware/packages/pc-miles/miles-routines.service /etc/systemd/system/
sudo cp hardware/packages/pc-miles/miles-routines.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now miles-routines.timer
journalctl -u miles-routines.service -n 20
# Désactivation : sudo systemctl disable --now miles-routines.timer
```

## Sécurité

- Écoute **strictement `127.0.0.1`** par défaut ; le mode LAN exige `--web-lan`,
  un jeton porteur persistant **et** une adresse privée nommée (DEC-016 §2).
- `.env` en `600`, jamais commité, jamais journalisé.
- Aucun appel réseau sortant n'est requis au démarrage.
- `install.sh` n'écrit que dans le répertoire d'installation du dépôt.
