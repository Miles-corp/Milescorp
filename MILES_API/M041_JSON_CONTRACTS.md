# Mission M-041 — Contrats JSON pour v0.2.0

## Objectif

Consolider les contrats JSON existants de M-039 et ajouter les formats nécessaires à v0.2.0.
Tous les valeurs marquées "fictive" sont explicitement identifiées comme telles.

## 1. Schéma Inventaire des capteurs (v1.1)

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
      "missing_info": "Non applicable (déjà validé)",
      "schema_version": "v1.1",
      "data_origin": "real"
    }
  ]
}
```

**Note** : Seule l'ESP32 a été identifiée et validée lors de l'inventaire matériel. Les autres capteurs doivent être confirmés par l'utilisateur.

## 2. Schéma Mesures (v1.1)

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
    "processing_time_ms": 25.1,                     // Temps de traitement de la mesure en ms
    "data_origin": "real",                          // Origine des données
    "data_validity": "valid"                        // État de validité
  }
}
```

**Valeurs fictives explicites** : Toutes les valeurs marquées "fictive" sont des exemples et ne correspondent à aucune mesure réelle. Elles servent de modèle pour la structure attendue.

## 3. Schéma État individuel (ESP32) (v1.1)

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
    "last_attempt": "2026-12-08T08:30:14Z",          // Horodatage dernière tentative (ISO 8601 fictif)
    "data_origin": "real",                          // Origine des données
    "data_validity": "valid"                        // État de validité
  }
}
```

**Valeurs fictives explicites** : `uptime_ms`, `uptime`, `free_heap`, `request_count`, `reconnect_count`, `reconnect_attempts`, `last_success`, `last_attempt` sont des exemples.

## 4. Schéma Télémétrie (v1.1)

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
    "data_origin": "simulated",                     // Origine des données
    "data_validity": "valid"                        // État de validité
  }
}
```

**Note** : Le champ `simulated` par défaut à `false` dans le modèle Pydantic, mais peut être `true` si les données ne proviennent pas du matériel réel.

## 5. Schéma Erreurs (v1.1)

```json
{
  "error": {
    "type": "TimeoutError",           // Type d'erreur : TimeoutError, ConnectError, HTTPError, Exception
    "message": "Timeout après 3s",      // Message descriptif
    "timestamp_utc": "2026-12-08T08:30:16Z",     // Horodatage ISO 8601 (fictif)
    "endpoint": "/api/v1/esp32/status",           // Point de terminaison concerné
    "retry_after": 5,                         // Secondes recommandées avant nouvelle tentative
    "severity": "warning",                    // Gravité : info, warning, error, critical
    "recoverable": true,                       // Peut-on récupérer sans intervention ?
    "data_origin": "real",                      // Origine des données
    "data_validity": "recoverable"               // État de validité
  }
}
```

**Types d'erreurs** :
- `TimeoutError` : Requête dépassant le timeout de 3s
- `ConnectError` : Connexion refusée ou impossible
- `HTTPError` : Code de statut HTTP >= 400
- `Exception` : Erreur inattendue générique

## 6. Schéma Données périmées (v1.1)

```json
{
  "stale_data": {
    "timestamp_utc": "2026-12-08T08:00:00Z",   // Horodatage ancien (fictif : 30 min plus tôt)
    "elapsed_s": 30.0,                          // Temps écoulé ancien (fictif)
    "rationale": "Données non actualisées depuis plus de 5 minutes",  // Raison du statut périmé
    "impact": "statut_enligne_peut_etre_faux",  // Conséquence de l'utilisation de données anciennes
    "recommended_action": "Effectuer une nouvelle mesure manuelle ou attendre la prochaine sonde automatique",
    "data_origin": "real",                      // Origine des données
    "data_validity": "stale"                    // État de validité
  }
}
```

**Définition** : Des données sont considérées "périmées" lorsqu'elles n'ont pas été mises à jour dans un délai déterminé (seuil configurable, recommandé : 5 minutes pour les sonde ESP32 toutes les 5s).

**Valeurs absentes, invalides et périmées** :
- **Absentes** : Champ inexistant dans le JSON (`null` non présent, clé absente).
- **Invalides** : Champ présent mais en dehors des bornes attendues (ex: RSSI > 0 dBm ou < -100 dBm, free_heap < 1000 octets).
- **Périmées** : Champ présent, valide temporellement, mais plus à jour selon le seuil de fraîcheur.

## 7. Versions de schéma

| Version | Date | Modifications |
|---------|------|----------------|
| v1.0 | 2026-12-08 | Version initiale pour l'intégration capteurs |
| v1.1 | 2026-12-08 | Ajout de champ data_origin et data_validity |
| v2.0 | À définir | Modifications majeures de structure |

**Toute modification de schéma doit être versionnée** et documentée dans le champ `version` des JSONs échangés, ainsi que dans un fichier de changelog dédié.

## 8. Valeurs absentes, invalides et périmées (v1.1)

| Situation | Définition | Exemple | Action |
|-----------|------------|---------|--------|
| **Valeur absente** | Clé présente dans le schéma mais avec valeur `null` ou manquante | `"rssi": null` ou clé `rssi` manquante dans le JSON | Considérer comme `indisponible` |
| **Valeur invalide** | Clé présente mais en dehors des bornes attendues | `"rssi": 45` (plausible mais anormalement fort), `"free_heap": 500` (trop peu) | Considérer comme `erreur de mesure`, ignorer ou alerter |
| **Valeur périmée** | Valide au moment de la mesure, mais dépassé le seuil de fraîcheur | Mesure prise il y a 10 minutes, seuil = 5 min | Considérer comme `données périmées`, ne pas utiliser pour décisions critiques, prévoir nouvelle mesure |

**Règles de gestion** :
1. En cas de valeur absente, considérer l'élément comme `indisponible` et continuer avec les autres données.
2. En cas de valeur invalide, journaliser l'anomalie et ignorer le mesure pour les calculs critiques, mais l'afficher en mode débogage.
3. En cas de valeur périmée, alerter l'opérateur et prévoir une nouvelle mesure dans les plus brefs délais.

## 9. Nouvelles routes API v0.2.0

### 9.1 POST /api/v1/sensors (enregistrement mesure)

**Entrées** :
```json
{
  "sensor_id": "sensor_001",          // Identifiant unique du capteur
  "sensor_type": "temperature",       // Type de capteur (temperature, humidity, etc.)
  "reading": 23.5,                    // Valeur mesurée
  "unit": "°C",                       // Unité de mesure
  "location": "room_1",               // Emplacement du capteur
  "metadata": {"status": "ok"},       // Métadonnées optionnelles
  "data_origin": "real",              // Origine des données (real/simulated)
  "data_validity": "valid"            // Validité des données
}
```

**Sorties** :
```json
{
  "success": true,
  "message": "Mesure enregistrée avec succès",
  "sensor_id": "sensor_001",
  "recorded_at": "2026-12-08T10:30:00Z",
  "storage_location": "/opt/miles-api/data/miles.db",
  "data_origin": "real",
  "data_validity": "valid"
}
```

**Codes d'erreur** :
- `400` : Données invalides (champ manquant, unité non reconnue, origine invalide)
- `422` : Erreurs de validation Pydantic
- `409` : Capteur en double (déjà existant dans la base)

### 9.2 GET /api/v1/sensors (lister capteurs)

**Entrées** : Aucune (optionnel : `?sensor_id=sensor_001` ou `?type=temperature` ou `?origin=real`)

**Sorties** :
```json
{
  "sensors": [
    {
      "id": "sensor_001",
      "type": "temperature",
      "last_reading": 23.5,
      "last_reading_at": "2026-12-08T10:30:00Z",
      "unit": "°C",
      "location": "room_1",
      "total_measurements": 42,
      "online": true,
      "data_origin": "real"
    }
  ],
  "total": 1,
  "data_origin": "real"
}
```

**Codes d'erreur** : `200` avec tableau vide si aucun capteur n'est enregistré.

### 9.3 GET /api/v1/sensors/{id} (détails capteur)

**Entrées** : `sensor_id` dans l'URL

**Sorties** :
```json
{
  "sensor": {
    "id": "sensor_001",
    "type": "temperature",
    "last_reading": 23.5,
    "last_reading_at": "2026-12-08T10:30:00Z",
    "unit": "°C",
    "location": "room_1",
    "total_measurements": 42,
    "online": true,
    "data_origin": "real",
    "consecutive_failures": 0,
    "schema_version": "v1.1"
  }
}
```

**Codes d'erreur** :
- `404` : Capteur introuvable

### 9.3 GET /api/v1/sensors/type/:type (filtrer par type)

**Entrées** : `type` dans l'URL (ex: `temperature`, `humidity`)

**Sorties** :
```json
{
  "sensors": [...],
  "type": "temperature",
  "total": 1,
  "data_origin": "real"
}
```

## 10. Gestion des capteurs indisponibles

### 10.1 Schéma SensorStatus (v1.1)

```json
{
  "sensor_id": "sensor_001",
  "online": false,          // Indicateur de disponibilité
  "last_seen": "2026-12-08T10:00:00Z",  // Dernier horodatage visible
  "last_error": "Capteur déconnecté", // Description de l'erreur
  "consecutive_failures": 5,  // Nombre d'échécs consécutifs
  "type": "temperature",
  "unit": "°C",
  "data_origin": "real",
  "data_validity": "unavailable"
}
```

**Logique** :
- `online : false` : Capteur déconnecté ou non joignable
- `consecutive_failures` : Incrémenté à chaque échec, réinitialisé à 0 dès qu'une mesure réussie est enregistrée
- `last_seen` : Horodatage du dernier succès (même si online est false, peut être le dernier succès précédent)
- `data_origin` : Doit correspondre à l'origine réelle du capteur

## 11. Gestion des valeurs invalides (v1.1)

### 11.1 Schéma ValidationRésultat (v1.1)

```json
{
  "is_valid": false,
  "reason": "unité_non_reconnue",
  "expected_units": ["°C", "hPa", "m"],
  "received_unit": "mm",
  "suggested_action": "Vérifier la configuration du capteur ou convertir l'unité",
  "retry_allowed": true,
  "data_origin": "real"
}
```

**Règles de validation** :
1. L'unité doit être dans la liste des unités reconnues (`UNITS_RECOGNIZED`).
2. La valeur numérique doit être dans des bornes raisonnables selon le type de capteur (ex: température entre -50°C et +100°C).
3. Si le capteur est en ligne mais renvoie une valeur hors limites, journaliser comme anomalie mais tout de même enregistrer la mesure (ne pas bloquer l'API).

**Valeurs absentes, invalides et périmées** :
- **Absentes** : Champ inexistant dans le JSON (`null` non présent, clé absente).
- **Invalides** : Champ présent mais en dehors des bornes attendues (ex: RSSI > 0 dBm ou < -100 dBm, free_heap < 1000 octets).
- **Périmées** : Champ présent, valide temporellement, mais plus à jour selon le seuil de fraîcheur (5 min).

## 12. Versionnage des contrats

| Version | Date | Modifications |
|---------|------|----------------|
| v1.0 | 2026-12-08 | Version initiale pour l'intégration capteurs |
| v1.1 | 2026-12-08 | Ajout de data_origin et data_validity |
| v2.0 | À définir | Modifications majeures de structure |

**Toute modification de contrat doit** :
1. Incrémenter le numéro de version.
2. Être documentée dans ce fichier.
3. Être signalée aux consommateurs de l'API (éventuellement via un point de terminaison `/api/v1/contracts` en lecture seule).

## 13. Sécurité v0.2.0

### 13.1 Limitation de taux (Rate Limiting)

**Recommandation** : Appliquer un rate limiting de 100 requêtes/minute par IP pour les routes d'enregistrement de capteurs (`POST /api/v1/sensors`) afin d'éviter les abus ou les floods de données.

### 13.2 Validation d'entrée

**Toutes les entrées utilisateur** (via `POST /api/v1/sensors`) doivent être validées via le modèle Pydantic `SensorRegistration` avant tout traitement. Toute entrée non valide doit retourner `422 Unprocessable Entity` avec les détails des erreurs.

### 13.3 Pas d'exposition Internet

**Rappel** : L'API MILES_API n'est pas conçue pour être exposée sur Internet.
- Écoute locale par défaut (`127.0.0.1:8000`).
- L'accès distant n'est pas prévu dans la version v0.1.1.
- Toute exposition sur un réseau local doit passer par un VPN ou un tunnel SSH.

---

*Document généré dans le cadre de la mission M-041. Toutes les valeurs marquées "fictive" sont des exemples modèles et ne correspondent à aucune donnée réelle collectée.*