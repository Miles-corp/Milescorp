# Mission M-042 — Plan de validation physique MILES_API v0.2.0

## Contexte

Validation physique différée à mercredi 9 décembre 2026 après-midi, conformément au contexte de l'utilisateur ("Aucune manipulation physique complexe ne sera possible avant mercredi 9 décembre 2026 après-midi").

Les capteurs sont volontairement débranchés et ont déjà été testés individuellement.

## 1. Objectifs de validation physique

### 1.1 Validation bout-en-bout

Démontrer la compatibilité complète du matériel ESP32 MILES_WIFI_TEST v1.2.1 avec l'infrastructure MILES_API v0.2.0, depuis la collecte de données jusqu'au stockage et à la consultation via l'API.

### 1.2 Scénarios de validation

#### 1.2.1 Scénario 1 : Collecte de données normale

1. Connecter l'ESP32 au réseau Wi-Fi local
2. Vérifier que l'ESP32 répond sur `http://${ESP32_HOST}:80` (adresse à configurer localement)
3. Effectuer des mesures de température/humidité via l'interface du firmware
4. Vérifier que les mesures sont enregistrées via `POST /api/v1/sensors`
5. Consulter les mesures via `GET /api/v1/sensors/{id}/last`
6. Vérifier la base SQLite `sensor_readings`

#### 1.2.2 Scénario 2 : Gestion de la déconnexion

1. Démarrer l'API MILES_API avec l'ESP32 connecté
2. Surveiller l'état via `GET /api/v1/sensors/availability`
3. Déconnecter l'ESP32 (couper le Wi-Fi)
4. Vérifier que `online` passe à `false`
5. Vérifier que `consecutive_failures` incrémente
6. Reconnecter l'ESP32
7. Vérifier le retour à `online: true` et réinitialisation des failures

#### 1.2.3 Scénario 3 : Gestion des données périmées

1. Effectuer des mesures à intervalle régulier (ex: toutes les 5 secondes)
2. Laisser les données s'accumuler sans nouvelles mesures pendant plus de 5 minutes
3. Vérifier que `is_stale()` retourne `true` pour les anciennes mesures
4. Effectuer une nouvelle mesure
5. Vérifier que les nouvelles mesures sont fraîches et `data_validity: "valid"`

#### 1.2.4 Scénario 4 : Gestion des erreurs

1. Simuler une panne réseau (débrancher le Wi-Fi pendant les requêtes)
2. Vérifier que les erreurs sont journalisées sans faire planter l'API
3. Vérifier que les routes retournent les codes d'erreur appropriés (404, 500, etc.)
4. Restaurer le réseau et vérifier le retour au fonctionnement normal

## 2. Prérequis matériels

### 2.1 Équipement nécessaire

| Équipement | Spécifications | Note |
|------------|---------------|------|
| ESP32 MILES_WIFI_TEST v1.2.1 | Firmware installé, Wi-Fi fonctionnel | Déjà disponible, non modifié |
| réseau Wi-Fi local | Accessible, avec routeur ou point d'accès | Hôte configuré via ESP32_HOST |
| PC hôte | Exécutant MILES_API v0.2.0 | Doit faire tourner l'API et le client |
| Cable USB (optionnel) | Pour le débogage série du firmware | Non requis pour les tests HTTP |

### 2.2 Configuration réseau

- **ESP32 Host** : `ESP32_HOST` (à définir localement)
- **ESP32 Port** : `80` (à définir localement)
- **ESP32 Timeout** : `3` secondes
- **ESP32 Poll Interval** : `5` secondes

Ces valeurs sont configurables via le fichier `.env` ou les variables d'environnement du processus.

## 3. Procédure de validation

### 3.1 Phase de démarrage

1. Démarrer MILES_API :
   ```bash
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
   
2. Vérifier que l'API est accessible :
   ```bash
   curl http://127.0.0.1:8000/api/v1/health
   ```

3. Vérifier l'état ESP32 (peut retourner `online: false` si pas connecté) :
   ```bash
   curl http://127.0.0.1:8000/api/v1/esp32/health
   ```

### 3.2 Phase de collecte de données

1. S'assurer que l'ESP32 est connecté au Wi-Fi
2. Effectuer une mesure manuelle ou attendre la sonde automatique (toutes les 5s)
3. Envoyer la mesure via l'API :
   ```bash
   curl -X POST http://127.0.0.1:8000/api/v1/sensors \
     -H "Content-Type: application/json" \
     -d '{"sensor_id":"esp32_default","sensor_type":"generic","reading":22.5,"unit":"°C","data_origin":"real"}'
   ```

4. Vérifier la réponse de succès
5. Consulter la dernière mesure :
   ```bash
   curl http://127.0.0.1:8000/api/v1/sensors/esp32_default/last
   ```

### 3.3 Phase de validation des scénarios

Exécuter les scénarios définis dans la section 1.2 ci-dessus.

Documenter les résultats à chaque étape (temps de réponse, données stockées, état des capteurs).

### 3.3 Phase de nettoyage

1. S'assurer que toutes les données sont correctement sauvegardées
2. Fermer l'instance Uvicorn proprement
3. Effectuer une sauvegarde de la base de données si nécessaire
   ```bash
   cp miles.db miles_validated_$(date +%Y%m%d).db
   ```

## 4. Résultats attendus

| Scénario | Résultat attendu | Statut |
|----------|-----------------|--------|
| Collecte normale | Mesures stockées, API responsive, base SQLite à jour | À valider |
| Déconnexion | `online: false`, `failures` incrémenté, pas de plantage API | À valider |
| Données périmées | `is_stale(): true` pour anciennes mesures, nouvelles mesures `valid` | À valider |
| Gestion erreurs | Pas de plantage API, codes d'erreur HTTP appropriés | À valider |

## 5. Contraintes et restrictions

### 5.1 Interdictions

- **Ne pas modifier le firmware ESP32** (engagement formel)
- **Ne pas modifier l'ISO Debian**
- **Ne pas modifier le code v0.1.1**
- **Ne pas installer de système d'exploitation supplémentaire**
- **Ne pas publier de secrets ou de données privées**

### 5.2 Limitations matérielles

- L'ESP32 doit rester dans son état d'origine (v1.2.1)
- Le système Debian n'est pas installé sur disque dur (clé USB temporaire)
- Les capteurs sont volontairement débranchés pendant la phase logicielle

### 5.3 Considérations temporelles

- La validation physique est prévue pour mercredi 9 décembre 2026 après-midi
- Avant cette date, toute tentative de connexion matériel annulera la mission en cours
- Les résultats logiciels (M-041 à M-042) sont indépendants de la validation physique

## 5. Documentation des résultats

Après validation physique, compléter :

- `M042_FINAL_REPORT.md` avec les résultats détaillés
- Mises à jour de la matrice de compatibilité des capteurs (passage de "théorique" à "validé" pour les capteurs testés)
- Annotation des niveaux de confiance dans `M041_SENSOR_COMPATIBILITY.md`
- Journal des mesures effectuées (horodatages, valeurs, conditions environnementales)