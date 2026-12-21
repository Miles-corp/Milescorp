# Mission M-039 — Contrats JSON MILES_API

## Objectif

Proposer des schémas JSON documentés pour l'intégration des capteurs et la communication avec MILES_API v0.1.1.
Les valeurs fictives sont explicitement identifiées comme telles.

---

## 1. Schéma Inventaire des capteurs

```json
{
  "sensors": [
    {
      "id": "sensor_001",
      "reference": "ESP32 MILES_WIFI_TEST v1.2.1",
      "function": "Collecte de données environnementales et statut système",
      "interface": "UART / HTTP",
      "broaching": "GPIO2 (TX), GPIO3 (RX)",
      "library": "Custom firmware MILES_WIFI_TEST",
      "unit": "N/A (données variées)",
      "acquisition_frequency": "5 secondes (sonde moniteur)",
      "state_validation": "Vérification online/offline, RSSI, free_heap",
      "validation_status": "Validé (tests individuels effectués)",
      "missing_info": "Non applicable (déjà validé)"
    },
    {
      "id": "sensor_002",
      "reference": "À confirmer",
      "function": "À définir",
      "interface": "À définir",
      "broaching": "À définir",
      "library": "Non spécifié",
      "unit": "Non spécifié",
      "acquisition_frequency": "Non spécifié",
      "state_validation": "Non applicable",
      "missing_info": "Informations matérielles manquantes - à confirmer avec utilisateur"
    }
  ]
}
```

**Note** : Seule l'ESP32 a été identifiée et validée lors de l'inventaire matériel (Phase C1 de M-038). Les autres capteurs doivent être confirmés par l'utilisateur.

---

## 2. Schéma Mesures

```json
{
  "measurement": {
    "sensor_id": "sensor_001",
    "timestamp_utc": "2026-12-08T08:30:15Z",  // Valeur fictive avec format ISO 8601
    "elapsed_s": 10.5,                              // Valeur fictive en secondes depuis T0
    "api_health_status": 200,                       // Code HTTP status code
    "api_health_latency_ms": 42.3,                  // Latence de la requête API en ms
    "esp32_status_code": 200,                       // Code statut ESP32
    "esp32_rssi": -68,                              // Force signal en dBm (valeur fictive)
    "esp32_uptime": "08:30:15",                     // Format hh:mm:ss ou ms (fictif)
    "esp32_free_heap": 228256,                      // Octets de RAM libre (fictif)
    "esp32_wifi_channel": 11,                       // Canal Wi-Fi (fictif)
    "api_latency_ms": 38.7,                         // Latence HTTP globale en ms
    "reconnections": 0,                             // Nombre de reconnexions consécutives
    "missed_deadlines": 0,                          // Nombre d'échéances manquées
    "processing_time_ms": 25.1                      // Temps de traitement de la mesure en ms
  }
}
```

**Valeurs fictives explicites** : Toutes les valeurs marquées "fictif" sont des exemples et ne correspondent à aucune mesure réelle. Elles servent de modèle pour la structure attendue.

---

## 3. Schéma État individuel (ESP32)

```json
{
  "state": {
    "online": true,                                   // Booléen indicateur de disponibilité
    "ip": "192.0.2.10",                           // Adresse IP locale (fictive)
    "rssi": -68,                                    // Force signal en dBm (fictif)
    "uptime_ms": 34560000,                          // Milliseconds de fonctionnement (fictif : 10h)
    "uptime": "10:00:00",                           // Format lisible "hh:mm:ss" (fictif)
    "free_heap": 228256,                            // Octets de RAM libre (fictif)
    "request_count": 1245,                          // Nombre total de requêtes traitées (fictif)
    "reconnect_count": 3,                           // Nombre de reconnexions réussies (fictif)
    "reconnect_attempts": 5,                        // Nombre de tentatives de reconnexion (fictif)
    "firmware": "MILES_WIFI_TEST v1.2.1",           // Version firmware (validée)
    "chip": "ESP32-S3",                             // Modèle de processeur (fictif)
    "chip_revision": 1,                             // Révision du chip (fictif)
    "wifi_status": "connected",                     // État Wi-Fi (fictif)
    "wifi_channel": 11,                             // Canal Wi-Fi (fictif)
    "mac_address": "02:00:00:00:00:01",             // Adresse MAC (fictive)
    "last_error": null,                             // Dernier message d'erreur (null = aucun)
    "last_success": "2026-12-08T08:30:10Z",         // Horodatage dernière succès (ISO 8601 fictif)
    "last_attempt": "2026-12-08T08:30:14Z"          // Horodatage dernière tentative (ISO 8601 fictif)
  }
}
```

**Valeurs fictives explicites** : `uptime_ms`, `uptime`, `free_heap`, `request_count`, `reconnect_count`, `reconnect_attempts`, `last_success`, `last_attempt` sont des exemples.

---

## 4. Schéma Télémétrie

```json
{
  "telemetry": {
    "telemetry": "offline",                         // Statut télémétrie : "online", "offline", "disabled"
    "counter": 0,                                   // Compteur de paquets (défaut 0)
    "wifi_status": "connected",                     // État Wi-Fi (fictif)
    "ip": "192.0.2.10",                           // IP locale (fictive)
    "rssi": -68,                                    // Force signal en dBm (fictif)
    "uptime_ms": 34560000,                          // Milliseconds (fictif : 10h)
    "uptime": "10:00:00",                           // Format hh:mm:ss (fictif)
    "free_heap": 228256,                            // Octets RAM libre (fictif)
    "simulated": true,                              // Indicateur données simulées (booléen)
    "wifi_channel": 11,                             // Canal Wi-Fi (fictif)
    "last_update": "2026-12-08T08:30:15Z"           // Horodatage dernière mise à jour (ISO 8601 fictif)
  }
}
```

**Note** : Le champ `simulated` par défaut à `false` dans le modèle Pydantic, mais peut être `true` si les données ne proviennent pas du matériel réel.

---

## 4. Schéma Erreurs

```json
{
  "error": {
    "type": "TimeoutError",           // Type d'erreur : TimeoutError, ConnectError, HTTPError, Exception
    "message": "Timeout après 3s",      // Message descriptif
    "timestamp_utc": "2026-12-08T08:30:16Z",     // Horodatage ISO 8601 (fictif)
    "endpoint": "/api/v1/esp32/status",           // Point de terminaison concerné
    "retry_after": 5,                         // Secondes recommandées avant nouvelle tentative
    "severity": "warning",                    // Gravité : info, warning, error, critical
    "recoverable": true                       // Peut-on récupérer sans intervention ?
  }
}
```

**Types d'erreurs** :
- `TimeoutError` : Requête dépassant le timeout de 3s
- `ConnectError` : Connexion refusée ou impossible
- `HTTPError` : Code de statut HTTP >= 400
- `Exception` : Erreur inattendue générique

---

## 5. Schéma Données périmées

```json
{
  "stale_data": {
    "timestamp_utc": "2026-12-08T08:00:00Z",   // Horodatage ancien (fictif : 30 min plus tôt)
    "elapsed_s": 30.0,                          // Temps écoulé ancien (fictif)
    "rationale": "Données non actualisées depuis plus de 5 minutes",  // Raison du statut périmé
    "impact": "statut_enligne_peut_etre_faux",  // Conséquence de l'utilisation de données anciennes
    "recommended_action": "Effectuer une nouvelle mesure manuelle ou attendre la prochaine sonde automatique"
  }
}
```

**Définition** : Des données sont considérées "périmées" lorsqu'elles n'ont pas été mises à jour dans un délai déterminé (seuil configurable, recommandé : 5 minutes pour les sonde ESP32 toutes les 5s).

**Valeurs absentes, invalides et périmées** :
- **Absentes** : Champ inexistant dans le JSON (`null` non présent, clé absente).
- **Invalides** : Champ présent mais en dehors des bornes attendues (ex: RSSI > 0 dBm ou < -100 dBm, free_heap < 1000 octets).
- **Périmées** : Champ présent, valide temporellement, mais plus à jour selon le seuil de fraîcheur.

---

## 5. Contrats API Routes

### 5.1 Route GET /api/v1/health

**Entrées** : Aucune (GET seule)

**Sorties** :
```json
{
  "status": "ok",
  "service": "MILES_API",
  "version": "0.1.1",
  "uptime_seconds": 361.2,
  "esp32_online": true,
  "esp32_error": null,
  "ia_available": false
}
```

**Codes d'erreur** : Aucun code d'erreur spécifique (toujours retourne 200 avec état ESP32 selon disponibilité).

---

### 5.2 Route GET /api/v1/system/status

```json
{
  "status": "ok",
  "uptime_seconds": 361.2,
  "version": "0.1.1",
  "esp32_online": true,
  "esp32_error": null,
  "ia_available": false,
  "database_path": "/opt/miles-api/data/miles.db",
  "database_accessible": true
}
```

---

### 5.3 Route GET /api/v1/esp32/health

```json
{
  "online": true,
  "ip": "192.0.2.10",
  "port": 80,
  "latency_ms": 38.5,
  "last_error": null,
  "firmware_version": "MILES_WIFI_TEST v1.2.1"
}
```

---

### 5.4 Route GET /api/v1/esp32/status

```json
{
  "online": true,
  "device_id": null,          // null si non disponible
  "firmware": "MILES_WIFI_TEST v1.2.1",
  "chip": "ESP32-S3",
  "chip_cores": 2,
  "chip_revision": 1,
  "wifi_status": "connected",
  "ip": "192.0.2.10",
  "gateway": "192.0.2.1",
  "subnet_mask": "255.255.255.0",
  "mac_address": "02:00:00:00:00:01",
  "rssi": -68,
  "wifi_channel": 11,
  "uptime_ms": 34560000,
  "uptime": "10:00:00",
  "connect_time_ms": 120000,
  "free_heap": 228256,
  "request_count": 1245,
  "reconnect_count": 3,
  "reconnect_attempts": 5
}
```

---

### 5.5 Route GET /api/v1/esp32/ping

```json
{
  "online": true,
  "latency_ms": 45.2,
  "error": null,
  "data": null
}
```

---

### 5.6 Route POST /api/v1/echo

```json
{
  "success": true,
  "latency_ms": 28.4,
  "sent": {"source": "test", "destination": "device", "message": "hello"},
  "received": {"echo": "hello"},
  "verified": true,
  "error": null
}
```

---

### 5.7 Route GET /api/v1/esp32/telemetry

```json
{
  "telemetry": "offline",
  "counter": 0,
  "wifi_status": "connected",
  "ip": "192.0.2.10",
  "rssi": -68,
  "wifi_channel": 11,
  "uptime_ms": 34560000,
  "uptime": "10:00:00",
  "free_heap": 228256,
  "simulated": false,
  "wifi_channel": 11
}
```

---

## 6. Versions de schéma

| Version | Date | Modifications |
|---------|------|----------------|
| v1.0 | 2026-12-08 | Version initiale pour l'intégration capteurs |
| v1.1 | À définir | Ajout de nouveaux capteurs |
| v2.0 | À définir | Modifications majeures de structure |

**Toute modification de schéma doit être versionnée et documentée** dans le champ `version` des JSONs échangés, ainsi que dans un fichier de changelog dédié.

---

## 6. Valeurs absentes, invalides et périmées

| Situation | Définition | Exemple | Action |
|-----------|------------|---------|--------|
| **Valeur absente** | Clé présente dans le schéma mais avec valeur `null` ou manquante | `"rssi": null` ou clé `rssi` manquante dans le JSON | Considérer comme `indisponible` |
| **Valeur invalide** | Clé présente mais en dehors des bornes attendues | `"rssi": 45` (plausible mais anormalement fort), `"free_heap": 500` (trop peu) | Considérer comme `erreur de mesure`, ignorer ou alerter |
| **Valeur périmée** | Valide au moment de la mesure, mais dépassé le seuil de fraîcheur | Mesure prise il y a 10 minutes, seuil = 5 min | Considérer comme `données périmées`, ne pas utiliser pour décisions critiques, prévoir nouvelle mesure |

**Règles de gestion** :
1. En cas de valeur absente, considérer l'élément comme `indisponible` et continuer avec les autres données.
2. En cas de valeur invalide, journaliser l'anomalie et ignorer le mesure pour les calculs critiques, mais l'afficher en mode débogage.
3. En cas de valeur périmée, alerter l'opérateur et prévoir une nouvelle mesure dans les plus brefs délais.

---
*Document généré dans le cadre de la mission M-039. Toutes les valeurs marquées "fictive" sont des exemples modèles et ne correspondent à aucune donnée réelle collectée.*