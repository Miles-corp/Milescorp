# Configuration matérielle de la box MILES (PC + ESP32, LED, capteurs)

État au 2027-01-01 (MILES 1.4.1, ISO ab18). Ce document recense ce qui est
configuré par défaut par l'ISO / `miles-prepare` / `miles-ab-setup`, ce qui
doit être renseigné sur la box, et ce qui reste absent ou non vérifié.
Aucun secret n'est écrit ici.

## 1. Vue d'ensemble des services et ports

| Service | Écoute par défaut | Rôle matériel |
|---|---|---|
| `miles.service` | `127.0.0.1:8080` | Assistant IA (outils matériels via MILES_API) |
| `miles-companion.service` | `0.0.0.0:8787` (LAN/tunnel) | Companion : capteurs du poste + relais backend boîtier |
| `miles-backend-box.service` | `127.0.0.1:8095` | Télémétrie locale + réception `POST /box/ingest` de l'ESP32-S3 |
| `miles-api-m048.service` | `127.0.0.1:18471` | MILES_API 0.2.0 (capteurs/actionneurs ESP32, SQLite persistante) |
| `ollama.service` | `127.0.0.1:11434` | IA locale (`qwen2.5:3b`) |

Filtres : `miles-api-m048` a `IPAddressDeny=any` + `IPAddressAllow=localhost`
(unité) et reçoit au boot un drop-in `/run/systemd/system/miles-api-m048.service.d/20-network.conf`
généré par `miles-api-m048-prepare` avec `IPAddressAllow=<ESP32_HOST>/32`.
`miles-backend-box` n'ouvre le réseau LAN que si `MILES_BOX_HOST` est changé
et qu'une `MILES_BOX_KEY` non vide est présente (refus au démarrage sinon).

## 2. Chaîne A — ESP32-S3 (firmware push) → `backend-box`

Firmware : `hardware/packages/esp32-s3/src/main.cpp` (paquet PC, compilé et
flashé hors box, via PlatformIO).

- **Câblage actuel** : bouton GPIO 0 (BOOT, actif bas) ; LED d'état GPIO 2
  (active haute) ; alimentation GND/3V3. Le README mentionne un DHT22
  optionnel GPIO 4/5 mais **le firmware ne lit pas encore de température ni
  d'humidité** : seuls `bouton` et l'état de la LED sont gérés.
- **LED** : GPIO 2 est allumée quand `GET /box/telemetry` sur le backend
  répond, éteinte sinon ou si la configuration est incomplète. Une seule
  broche LED est pilotée : l'alternance « verte/rouge » suppose une LED
  bicolore ou deux LEDs selon le câblage (non testé sur matériel réel).
- **Bouton** : un appui déclenche immédiatement un envoi (sinon toutes les
  10 s). Le corps JSON contient `cle` et `bouton` (pas de valeurs inventées).
- **Configuration de compilation** (`platformio.local.ini`, non versionné,
  jamais commité) :
  - `WIFI_SSID`, `WIFI_PASS` ;
  - `BACKEND_URL="http://<IP_LAN_DE_LA_BOX>:8095"` (une URL de bouclage
    `127.x`/`localhost`/`0.0.0.0` est refusée au démarrage) ;
  - `BOX_KEY="<MILES_BOX_KEY du backend>"`.
- **Côté box** : `miles-provision.sh` (installation neuve) et
  `miles-prepare.sh` (mise à jour) créent la configuration persistante
  `/var/lib/miles-data/system/miles-backend-box/backend.env` (`root:miles`,
  `0640`) :
  - `MILES_BOX_HOST=127.0.0.1` (boucle locale par défaut, Companion peut
    lire `http://127.0.0.1:8095/box/telemetry`) ;
  - `MILES_BOX_PORT=8095` ;
  - `MILES_BOX_KEY=<jeton aléatoire généré une fois, jamais journalisé>`.
  Pour recevoir un ESP32 sur le LAN, remplacer `MILES_BOX_HOST` par l'adresse
  LAN de la box (ou `0.0.0.0`), puis `sudo systemctl restart
  miles-backend-box.service`, et reporter la clé dans `platformio.local.ini`.
- **Companion** : `sensors.py` lit `COMPANION_BOX_URL` (défaut
  `http://127.0.0.1:8095`) et affiche `injection_esp32.etat` (`aucun`,
  `recu`, `recu mais perime` au-delà de 60 s). Aucune valeur n'est inventée.
- Le fichier d'état `box_state.json` est écrit dans
  `/opt/Milescorp/hardware/packages/backend-box/` (rootfs du slot, non
  persistant entre A/B) ; c'est un simple dernier relevé.

## 3. Chaîne B — `MILES_API` (M048.2-A) → ESP32 serveur

Service : `miles-api-m048.service` (code+venv `/opt/miles-api-m048`, SQLite
`/var/lib/miles-data/miles-api-m048/qualification.db`, écoute
`127.0.0.1:18471`). Configuration privée :
`/var/lib/miles-data/system/miles-api-m048/private.env` (`root:root 0600`),
créée par `miles-provision.sh` et complétée si besoin par `miles-prepare.sh`
(jamais écrasée si déjà remplie) :

```
ESP32_HOST=192.168.1.50          # IPv4 LAN privée de l'ESP32 (à adapter)
ESP32_PORT=8080                  # port HTTP du firmware ESP32 serveur
MILES_ESP32_DEVICE_ID=02:00:00:00:00:01
MILES_ESP32_SENSORS_ENABLED=true
MILES_SENSOR_INTERVAL=5
MILES_SENSOR_TIMEOUT=2
MILES_SENSOR_BACKOFF_MAX=60
```

- `miles-api-m048-prepare.service` (oneshot à chaque boot) vérifie le volume
  `MILES_DATA`, les permissions, la validité de `private.env` et génère le
  filtre réseau `/32` vers `ESP32_HOST` ; toute erreur bloque le service.
- MILES expose 7 outils lecture seule (`app/tools/miles_hardware.py`) qui
  interrogent `http://127.0.0.1:18471` : `hardware_status`, `list_sensors`,
  `read_distance`, `read_motion`, `read_button`, `actuator_status`,
  `sensor_history`.
- **Attention compatibilité firmware** : `MILES_API` interroge un ESP32
  **serveur HTTP** (`GET /api/health`, `/api/status`, `/api/telemetry`,
  `/api/sensors`, `/api/actuators`) avec capteurs VL53L3CX/PIR/bouton et
  actionneurs LED/IR. Le firmware `hardware/packages/esp32-s3` de ce dépôt
  est un **client push** vers `backend-box` (port 8095) : il n'expose pas
  ces routes. Aucun firmware serveur compatible n'est présent dans ce dépôt
  (l'ancien `MILES_WIFI_TEST` est hors dépôt et a été écarté pour secrets
  Wi-Fi). Tant qu'un firmware serveur compatible n'est pas flashé et
  `ESP32_HOST`/`MILES_ESP32_DEVICE_ID` adaptés, MILES_API démarre mais les
  capteurs/actionneurs répondent indisponibles/timeout (jamais de valeurs
  inventées).

## 4. Autres entrées matérielles de la box

- **Clavier console** : AZERTY (`/etc/vconsole.conf`, `/etc/default/keyboard`,
  `miles-keyboard.service`).
- **Caméra** : opt-in explicite via Companion/`camera.py` (venv persistant
  `miles-data/miles/camera`, OpenCV + imageio-ffmpeg) ; la LED de confidentialité
  n'est pas pilotée matériellement (mention textuelle dans `camera.py`).
- **Voix hors ligne** : Vosk/Piper dans `/var/lib/miles-data/miles/voice`
  (pas de coupure micro matérielle).
- **Réseau** : Wi-Fi géré par `miles-wifi-helper`/NetworkManager ; Tailscale
  avec état persistant dans `/var/lib/miles-data/system/tailscale`.

## 5. Vérifications rapides sur la box

```bash
# Backend boîtier local
systemctl is-active miles-backend-box miles-api-m048
curl -s http://127.0.0.1:8095/box/telemetry | python3 -m json.tool
# Configuration persistante (sans afficher la clé)
sudo grep -E '^MILES_BOX_(HOST|PORT)=' /var/lib/miles-data/system/miles-backend-box/backend.env
stat -c '%U:%G %a %n' /var/lib/miles-data/system/miles-backend-box/backend.env
# MILES_API : config, filtre réseau, santé
sudo stat -c '%U:%G %a %n' /var/lib/miles-data/system/miles-api-m048/private.env
cat /run/systemd/system/miles-api-m048.service.d/20-network.conf
curl -s http://127.0.0.1:18471/api/v1/sensors/connector/status | python3 -m json.tool
```

## 6. Limites connues (non vérifié en réel)

- Aucun ESP32-S3 physique flashé/testé ; LED, bouton, DHT22 et liaison Wi-Fi
  réelle restent à confirmer.
- Le DHT22 du README ESP32-S3 n'est pas implémenté dans `main.cpp`.
- Le firmware serveur attendu par `MILES_API` (VL53L3CX/PIR/bouton, LED/IR)
  n'est pas dans ce dépôt ; `private.env` contient des valeurs d'exemple
  (`192.168.1.50:8080`, `02:00:00:00:00:01`) à adapter.
- `MILES_BOX_HOST` reste en boucle locale par défaut : l'ESP32-S3 ne peut
  pousser vers `backend-box` qu'après avoir défini l'adresse LAN (ou
  `0.0.0.0`) et recompilé le firmware avec `BACKEND_URL` et `BOX_KEY`.
- Companion affiche les capteurs du poste et le relevé `backend-box` ; il
  n'affiche pas directement les capteurs de `MILES_API` (ceux-ci sont
  exposés à MILES via les outils matériels).
