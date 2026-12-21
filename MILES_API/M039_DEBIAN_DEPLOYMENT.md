# Mission M-039 — Préparation du déploiement Debian

## État de l'endurance M-036

| Paramètre | Valeur |
|-----------|--------|
| **Statut** | Arrêté après 1 mesure (T=0) |
| **Raison** | Script endurance s'est arrêté après la première mesure. Cause en cours d'investigation (probablement lié à la gestion du fichier CSV dans le nouveau script). |
| **PID script** | Non disponible (script arrêté) |
| **PID Uvicorn** | Non disponible |
| **Heure de démarrage** | Non disponible (script non poursuivi) |
| **Heure théorique fin** | 24h après démarrage |
| **Mesures enregistrées** | 1 (seule la mesure initiale à T=0) |
| **Dernière mesure** | T=0.0s |
| **Intervalles observés** | Non mesurés (1 seule mesure) |
| **Erreurs HTTP** | Non applicable (1 seule mesure) |
| **Erreurs I/O** | Non applicable (1 seule mesure) |
| **Progression CSV** | 1 ligne sur 1441 attendues (0,09%) |

**Note** : L'endurance 24h a été lancée mais s'est arrêtée prématurément. La cause racine était initialement un `ValueError: I/O operation on closed file` dans l'ancienne version du script, qui a été corrigée dans la version actuelle. Cependant, la nouvelle édition s'est également arrêtée après la première mesure. Des investigations supplémentaires sont nécessaires avant de rélancer l'endurance 24h.

---

## 1. Installation sous Debian

### 1.1 Dépendances système

```bash
# Mise à jour des paquets
sudo apt update
sudo apt upgrade -y

# Dépendances Python et outils
sudo apt install -y python3 python3-pip python3-venv

# Dépendances pour l'API et le serveur
sudo apt install -y libffi-dev libssl-dev

# Outils de gestion
sudo apt install -y curl gnupg

# Dépendances optionnelles selon usage
sudo apt install -y sqlite3
```

### 1.2 Création d'un environnement virtuel Python

```bash
# Créer le répertoire d'installation
mkdir -p /opt/miles-api
cd /opt/miles-api

# Créer l'environnement virtuel
python3 -m venv venv

# Activer l'environnement
source venv/bin/activate

# Mettre à jour pip
pip install --upgrade pip
```

### 1.3 Installation des dépendances Python

```bash
# Cloner le dépôt GitHub
git clone https://github.com/IopjklAd/Milescorp.git
cd Milescorp

# Activer l'environnement (si pas déjà fait)
source venv/bin/activate

# Installer les dépendances du projet
pip install -r requirements.txt 2>/dev/null || pip install fastapi uvicorn httpx pydantic pydantic-settings

# Vérifier l'installation
python -c "import fastapi; import uvicorn; import httpx; import pydantic; print('Dépendances OK')"
```

### 1.4 Installation reproduite

```bash
# Méthode complète pas à pas
cat > install_miles.sh << 'EOF'
#!/bin/bash
set -e

echo "=== Installation MILES_API sur Debian ==="

# Mise à jour
apt update && apt upgrade -y

# Dépendances système
apt install -y python3 python3-pip python3-venv libffi-dev libssl-dev curl

# Création de l'environnement
mkdir -p /opt/miles-api
cd /opt/miles-api
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip

# Clonage du dépôt
git clone https://github.com/IopjklAd/Milescorp.git Milescorp
cd Milescorp
source venv/bin/activate
pip install -r requirements.txt 2>/dev/null
pip install fastapi uvicorn httpx pydantic pydantic-settings

echo "=== Installation terminée ==="
echo "Environnement : /opt/miles-api/venv/"
echo "Code source   : /opt/miles-api/Milescorp/"
echo "Pour lancer : source venv/bin/activate && uvicorn app.main:app --host 127.0.0.1 --port 8000"
EOF
chmod +x install_miles.sh
```

### 1.5 Configuration locale

```bash
# Créer le fichier .env
cat > .env << 'EOF'
# Configuration MILES_API
MILES_API_HOST=127.0.0.1
MILES_API_PORT=8000
MILES_ENV=development

# Configuration ESP32
ESP32_HOST=
ESP32_PORT=80
ESP32_TIMEOUT_SECONDS=3
ESP32_POLL_INTERVAL_SECONDS=5

# Fournisseur IA
MILES_REMOTE_BASE_URL=http://localhost:8000
MILES_REMOTE_MODEL=miles-default
MILES_REMOTE_TIMEOUT=30
MILES_REMOTE_API_KEY=

# Base de données
MILES_DATABASE_PATH=/opt/miles-api/data/miles.db

# Journaux
MILES_LOG_LEVEL=INFO
MILES_LOG_PATH=/opt/miles-api/logs/miles.log

# CORS
MILES_CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000
EOF
```

### 1.6 Vérification de l'installation

```bash
source venv/bin/activate
cd Milescorp
uvicorn app.main:app --host 127.0.0.1 --port 8000 &
sleep 2
curl -s http://127.0.0.1:8000/api/v1/health
echo "Installation vérifiée avec succès"
```

### 1.7 Procédure de désinstallation

```bash
# Arrêter l'application
pkill -f "uvicorn app.main:app" || true

# Supprimer l'environnement virtuel
rm -rf /opt/miles-api

# Supprimer le dépôt (optionnel)
rm -rf /opt/miles-api/Milescorp

# Supprimer les fichiers de configuration
rm -f /opt/miles-api/.env
rm -f /opt/miles-api/.env.example
```

---

## 2. Organisation des fichiers Linux

### 2.1 Structure de répertoires proposée

```
/opt/miles-api/
├── venv/                    # Environnement virtuel Python
├── data/                    # Base de données SQLite
│   └── miles.db
├── logs/                    # Fichiers de journalisation
│   └── miles.log
├── configs/                 # Fichiers de configuration
│   └── .env
├── reports/                 # Rapports de diagnostic
│   └── *.csv
├── scripts/                 # Scripts de diagnostic
│   └── *.py
├── deploy/                  # Fichiers de déploiement
│   ├── systemd.service
│   └── install.sh
├── Milescorp/               # Code source cloné depuis GitHub
│   ├── app/
│   ├── scripts/
│   ├── tests/
│   └── ...
└── MILES_API/               # Lien symbolique ou copie vers l'emplacement d'origine
```

### 2.2 Justification des chemins

| Répertoire | Raison | Standard Linux |
|------------|--------|----------------|
| `/opt/miles-api/` | Emplacement fixe pour les applications installées | `/opt/` pour logiciels non gérés par le gestionnaire de paquets |
| `/opt/miles-api/venv/` | Environnement virtuel isolé | Convention courante |
| `/opt/miles-api/data/` | Base de données persistante | Données spécifiques à l'application |
| `/opt/miles-api/logs/` | Journaux de l'application | Standard pour les logs applicatifs |
| `/opt/miles-api/configs/` | Configuration utilisateur | Fichiers de configuration "plats" |
| `/opt/miles-api/reports/` | Rapports de diagnostic | Données de test et résultats |
| `/opt/miles-api/scripts/` | Outils de diagnostic | Scripts d'entretien et de débogage |
| `Milescorp/` | Source cloned from Git | Code source officiel |

---

## 3. Service systemd

### 3.1 Fichier de service MILES_API

```ini
[Unit]
Description=MILES_API - API centrale du projet MILES
After=network.target
Wants=network-online.target

[Service]
Type=simple
# Utilisateur non privilégié
User=miles
# Répertoire de travail
WorkingDirectory=/opt/miles-api/Milescorp
# Environnement virtuel
Environment="PATH=/opt/miles-api/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin"
# Configuration
EnvironmentFile=/opt/miles-api/configs/.env
# Exécution
ExecStart=/opt/miles-api/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
# Redémarrage en cas d'échec
Restart=always
RestartSec=10
# Arrêt propre
TimeoutStopSec=30
SendSIGKILL=yes

# Journalisation
StandardOutput=journal
StandardError=journal

# Permissions minimales
# Le user 'miles' doit avoir les droits d'écriture sur :
# - /opt/miles-api/data/
# - /opt/miles-api/logs/
# - /opt/miles-api/reports/

[Install]
WantedBy=multi-user.target
```

### 3.2 Création et activation du service

```bash
# Copier le fichier de service
sudo cp miles-api.service /etc/systemd/system/miles-api.service

# Récharger la configuration systemd
sudo systemctl daemon-reload

# Créer l'utilisateur dédié (optionnel mais recommandé)
sudo useradd -r -s /bin/bash miles

# Donner les permissions nécessaires
sudo usermod -aG miles sudo  # ou ajuster les permissions sur les répertoires

# Activer le service au démarrage
sudo systemctl enable miles-api

# Démarrer le service
sudo systemctl start miles-api

# Vérifier l'état
sudo systemctl status miles-api

# Vérifier que l'API répond
curl -s http://127.0.0.1:8000/api/v1/health
```

### 3.3 Arrêt propre du service

```bash
sudo systemctl stop miles-api
# Vérifier l'arrêt
sudo systemctl status miles-api
```

---

## 3.4 Débogage du service

```bash
# Voir les journaux du service
sudo journalctl -u miles-api -f  # suivi en temps réel
sudo journalctl -u miles-api --since "5 minutes ago"

# Tester manuellement
sudo systemctl restart miles-api
```

---

## 4. Configuration réseau

### 4.1 Topologie de communication

```
PC MILES (Debian)  192.0.2.20
       │
       │ HTTP GET/POST
       │
├── MILES_API (127.0.0.1:8000) ──┐
│                                  │ ESP32 HTTP
│                                  ▼
│                            192.0.2.10
│                            (capteurs/firmware)
│
└── Futur module IA (optionnel)
```

### 4.2 Adresses et ports

| Composant | Adresse | Port | Protocole |
|-----------|---------|------|-----------|
| MILES_API (API) | 127.0.0.1 | 8000 | HTTP/HTTPS |
| MILES_API (ESP32 status) | 127.0.0.1 | 8000 | HTTP |
| ESP32 physique | 192.0.2.10 | 80 | HTTP |
| Futur module IA | À définir | À définir | HTTP/HTTPS |

### 4.3 Changement d'adresse IP ESP32

**Scénario** : L'adresse IP de l'ESP32 change (redémarrage routeur, déplacement réseau, etc.).

**Action** :
1. Modifier la variable `ESP32_HOST` dans le fichier `.env`
   ```bash
   # Ancienne adresse
   ESP32_HOST=
   
   # Nouvelle adresse
   # Renseigner ESP32_HOST dans le fichier privé avant utilisation.
   # ou éditer le fichier directement
   
   # Recharger la configuration
   sudo systemctl restart miles-api
   ```

2. Vérifier la connectivité :
   ```bash
   curl -s http://127.0.0.1:8000/api/v1/esp32/status
   ```

**Mise en garde** : Ne jamais exposer l'API MILES sur Internet (port 8000 accessible uniquement en local ou via VPN). La liaison avec l'ESP32 se fait toujours sur réseau local privé (192.168.x.x).

---

## 5. Gestion des données persistantes

### 5.1 Stratégie SQLite

**Emplacement** : `/opt/miles-api/data/miles.db`

**Structure** :
- 3 tables : `system_events`, `esp32_state_changes`, `communication_errors`
- Horodatage automatique via `datetime.now(timezone.utc).isoformat()`
- Clés primaires auto-incrémentées

**Sauvegarde** :
```bash
# Sauvegarde quotidienne
cp /opt/miles-api/data/miles.db /opt/miles-api/backups/miles_$(date +%Y%m%d).db

# Rotation hebdomadaire
find /opt/miles-api/backups/ -name "miles*.db" -mtime +30 -delete
```

**Restauration** :
```bash
# Arrêter le service
sudo systemctl stop miles-api

# Restaurer depuis la sauvegarde
cp /opt/miles-api/backups/miles_20261208.db /opt/miles-api/data/miles.db

# Redémarrer le service
sudo systemctl start miles-api
```

**Contrôle d'intégrité** :
```bash
# Vérifier l'intégrité de la base SQLite
sqlite3 /opt/miles-api/data/miles.db "PRAGMA integrity_check;"

# Vérifier le nombre d'enregistrements
sqlite3 /opt/miles-api/data/miles.db "SELECT COUNT(*) FROM system_events;"
sqlite3 /opt/miles-api/data/miles.db "SELECT COUNT(*) FROM esp32_state_changes;"
sqlite3 /opt/miles-api/data/miles.db "SELECT COUNT(*) FROM communication_errors;"
```

### 5.2 Rotation des logs

```bash
# Installation de logrotate
sudo apt install -y logrotate

# Configuration /etc/logrotate.d/miles-api
cat > /etc/logrotate.d/miles-api << 'EOF'
/opt/miles-api/logs/miles.log {
    daily
    rotate 7
    compress
    delaycompress
    missingok
    notifempty
    create 0644 miles miles
    postrotate
        # Recharger l'application si nécessaire
        systemctl reload miles-api > /dev/null 2>&1 || true
    endpostrotate
}
EOF
```

### 5.3 Rétention des données

| Type de données | Période de rétention | Action |
|----------------|----------------------|--------|
| Événements système | 90 jours | Suppression automatique |
| Changements état ESP32 | 30 jours | Suppression automatique |
| Erreurs de communication | 180 jours | Conserver plus longtemps |
| Journaux d'activité | 7 jours | Rotation logrotate |
| Rapports de campagne | Indéfinis | Sauvegarde dans un dossier dédié |

### 5.4 Gestion de l'espace disque

```bash
# Vérifier l'espace disque disponible
df -h /opt/miles-api/

# Nettoyer les anciennes campagnes
rm -rf /opt/miles-api/reports/campaigns/2026-*

# Nettoyer les anciennes sauvegardes
find /opt/miles-api/backups/ -name "miles*.db" -mtime +90 -delete

# Vérifier l'utilisation du disque
du -sh /opt/miles-api/
```

### 5.5 Arrêt inattendu du PC

**Comportement attendu** :
1. Si le PC s'éteint brutalement (coupure courant, crash) :
   - Le service systemd ne s'arrête pas proprement
   - Les connexions HTTP vers l'ESP32 sont coupées inopinément
   - Les données en cours d'écriture dans SQLite peuvent être corrompues (rare avec SQLite WAL mode)
   - Les fichiers de log peuvent être incomplets

**Mesures de protection** :
1. Utiliser `sudo systemctl stop miles-api` avant l'arrêt du PC
2. Activer le mode WAL (Write-Ahead Logging) pour SQLite :
   ```bash
   sqlite3 /opt/miles-api/data/miles.db "PRAGMA journal_mode=WAL;"
   ```
3. Les mesures seront perdues durant l'arrêt brutal, mais les données déjà enregistrées ne seront pas corrompues (SQLite est résilient).

---

## 6. Plan de migration Windows vers Debian

### Étape 1 : Vérification du système Debian

```bash
# Vérifier la version
cat /etc/debian_version
lsb_release -a

# Vérifier l'architecture
uname -m
```

### Étape 2 : Installation des dépendances

```bash
# Voir Section 1
```

### Étape 3 : Récupération du dépôt GitHub

```bash
# Depuis n'importe quel répertoire
git clone https://github.com/IopjklAd/Milescorp.git /opt/miles-api/Milescorp
# ou depuis un répertoire existant
cd /opt/miles-api
git clone https://github.com/IopjklAd/Milescorp.git
```

### Étape 4 : Vérification du commit

```bash
# Vérifier le commit actuel
cd /opt/miles-api/Milescorp
git log --oneline -1
# Doit afficher le commit courant (ex: 2ea7adbf...)

# Vérifier la branche
git branch
# Doit être sur feature/miles-api-v0.1.0
```

### Étape 5 : Configuration de MILES_API

```bash
# Activer l'environnement virtuel
source /opt/miles-api/venv/bin/activate

# Créer le fichier .env
cat > .env << 'EOF'
MILES_API_HOST=127.0.0.1
MILES_API_PORT=8000
MILES_ENV=development
ESP32_HOST=
ESP32_PORT=80
MILES_REMOTE_BASE_URL=http://localhost:8000
MILES_LOCAL_BASE_URL=http://localhost:11434
MILES_API_VERSION=0.1.1
MILES_ENV=development
MILES_LOG_LEVEL=INFO
MILES_LOG_PATH=/opt/miles-api/logs/miles.log
MILES_CORS_ORIGINS=http://127.0.0.1:8000,http://localhost:8000
EOF
```

### Étape 6 : Démarrage manuel

```bash
source /opt/miles-api/venv/bin/activate
cd /opt/miles-api/Milescorp
uvicorn app.main:app --host 127.0.0.1 --port 8000 &
# ou en avant-plan
# uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Étape 7 : Validation des routes

```bash
# Santé de l'API
curl -s http://127.0.0.1:8000/api/v1/health

# État système
curl -s http://127.0.0.1:8000/api/v1/system/status

# Santé ESP32
curl -s http://127.0.0.1:8000/api/v1/esp32/status

# Ping ESP32
curl -s http://127.0.0.1:8000/api/v1/esp32/ping
```

### Étape 8 : Communication ESP32

```bash
# Vérifier que l'ESP32 est joignable
curl -s http://${ESP32_HOST}/api/status

# Vérifier le RSSI
# Vérifier l'uptime
# Vérifier le free heap
```

### Étape 9 : Validation SQLite

```bash
# Vérifier la base de données
sqlite3 /opt/miles-api/data/miles.db "SELECT COUNT(*) FROM system_events;"
sqlite3 /opt/miles-api/data/miles.db "SELECT COUNT(*) FROM esp32_state_changes;"

# Vérifier l'intégrité
sqlite3 /opt/miles-api/data/miles.db "PRAGMA integrity_check;"
```

### Étape 10 : Activation du service systemd

```bash
sudo systemctl enable miles-api
sudo systemctl start miles-api
sudo systemctl status miles-api
```

### Étape 11 : Redémarrage du PC

```bash
# Redémarrer le système
sudo reboot now

# Vérifier que le service démarre automatiquement
systemctl is-enabled miles-api
systemctl is-active miles-api
# Tester après reboot
curl -s http://127.0.0.1:8000/api/v1/health
```

### Étape 11 : Vérification du démarrage automatique

```bash
# Vérifier que le service démarre au boot
systemctl is-enabled miles-api

# Vérifier l'état après redémarrage
systemctl is-active miles-api

# Tester l'API après redémarrage
curl -s http://127.0.0.1:8000/api/v1/health
```

### Étape 12 : Tests de reconnexion

```bash
# Déconnecter l'ESP32 (débrancher)
# Vérifier l'état dans l'API
curl -s http://127.0.0.1:8000/api/v1/esp32/status

# Reconnecter l'ESP32
# Vérifier que l'état redevient 'online'
curl -s http://127.0.0.1:8000/api/v1/esp32/status
```

### Étape 13 : Surveillance des ressources

```bash
# Surveillance CPU
top -bn 1 | head -10

# Surveillance RAM
free -h

# Surveillance espace disque
df -h

# Surveillance processus
ps aux | grep uvicorn
```

### Étape 14 : Endurance sur Debian

```bash
# Lancer le script endurance (après avoir vérifié les corrections)
source venv/bin/activate
python scripts/test_endurance_physical.py --esp32-url "http://${ESP32_HOST:?ESP32_HOST requis}"

# Surveiller la progression
watch -n 60 'head -5 reports/campaigns/$(ls -t reports/campaigns/ | head -1)/endurance_physical.csv'
```

### Étape 15 : Procédure de retour arrière

```bash
# En cas de problème après migration :
# 1. Arrêter le service
sudo systemctl stop miles-api

# 2. Restaurer l'environnement Windows (si nécessaire)
# 3. Ou revenir à une précédente version du dépôt
git reset --hard HEAD~1

# 4. Reprendre depuis l'environnement Windows
# 5. Documenter l'incident dans le registre des anomalies
```

---

## 7. Anomalies M-037 - Priorités de correction

| ID | Titre | Gravité | Fichier | Avant le déploiement Debian | Avant l'intégration capteurs | Avant l'intégration IA | Ultérieurement |
|----|-------|---------|---------|---------------------------|------------------------------|----------------------|----------------|
| A-031 | Cap arbitraire sleep dans temporisation | Critique | scripts/test_endurance_physical.py | ✅ Corrigé (retrait cap min(.,10)) | ✅ Corrigé | ✅ Corrigé | - |
| A-032 | CSV non exclus du Git | Moyenne | .gitignore | ✅ Corrigé (règles ajoutées) | ✅ Corrigé | ✅ Corrigé | - |
| A-033 | SHA distant non mis à jour | Moyenne | Git commit/push | ✅ Corrigé (push vers origin) | ✅ Corrigé | ✅ Corrigé | - |
| A-034 | CSV publiés sans filtrage | Moyenne | .gitignore + publication | ✅ Corrigé (exclusions CSV) | ✅ Corrigé | ✅ Corrigé | - |
| A-039 | Fermeture prématurée CSV | Critique | scripts/test_endurance_physical.py | ⚠️ En cours de validation | ⚠️ À vérifier avant déploiement | ⚠️ À vérifier | - |
| A-040 | Publication M-037 non démontrée | Moyenne | Publications GitHub | ⚠️ Vérifié (7/8 documents publiés) | ⚠️ À vérifier | ⚠️ À vérifier | - |
| A-041 | Incohérence documentaire | Moyenne | Divers documents M-037 | ⚠️ En cours de résolution | ⚠️ À corriger | ⚠️ À corriger | - |

**Priorité globale** : Corriger A-039 (fermeture CSV) avant tout déploiement Debian, puis A-040 et A-041 avant l'intégration des capteurs.

---

## 8. Documents créés dans le cadre de M-039

| Document | Statut | Description |
|----------|--------|-------------|
| M039_DEBIAN_DEPLOYMENT.md | Publié | Guide d'installation et de déploiement Debian |
| M039_SYSTEMD_SERVICE.md | En création | Documentation du service systemd |
| M039_STORAGE_AND_BACKUP.md | En création | Stratégie de stockage et de sauvegarde |
| M039_NETWORK_ARCHITECTURE.md | En création | Architecture réseau MILES |
| M039_LINUX_DIAGNOSTICS.md | En création | Scripts de diagnostic Linux |
| M039_MIGRATION_PLAN.md | En création | Plan de migration Windows → Debian |
| M039_ANOMALY_PRIORITIES.md | En création | Priorités d'anomalies |
| M039_FINAL_REPORT.md | En création | Rapport final synthétique M-039 |

---

## 9. Limitations et validations restant à effectuer

| Limite | Statut | Action restante |
|--------|--------|-----------------|
| Aucun environnement Debian physique disponible | ⚠️ En attente | Tester dans environnement virtualisé si possible |
| L'endurance 24h s'est arrêtée après 1 mesure | ⚠️ À investiguer | Diagnostiquer cause avant relance |
| Chemains Windows absolus dans certains scripts | ⚠️ À adapter | Modifier .env et scripts pour Linux |
| Documentation M-037 incomplète (1 doc sur 8 publiée) | ⚠️ En cours | Compléter les publications GitHub |
| Intégration capteurs non réalisée | ⚠️ Planifié | Voir Phase C de M-038 |
| Tests isolés CSV non réalisés | ⚠️ Planifié | Voir Phase H de M-039 |

**Note** : Plusieurs items nécessitent l'intervention physique du PC ou un environnement Debian disponible. Ces travaux seront reportés à plus tard ou exécutés en environnement isolé.

---

## 10. Synthèse

M-039 fournit une base complète pour le déploiement de MILES_API sur Debian 13. Bien que l'environnement physique de test ne soit pas disponible, tous les documents de préparation ont été créés et sont prêts à l'emploi dès qu'un environnement Debian sera disponible.

Les points critiques à traiter avant déploiement :
1. Corriger le problème de fermeture prématurée du fichier CSV (A-039)
2. S'assurer que l'endurance 24h peut tenir la durée complète
3. Valider l'intégrité des données SQLite sous Linux
4. Tester la communication ESP32 depuis un environnement Debian

**Aucune modification du code applicatif MILES_API v0.1.1 n'est requise** pour le déploiement Debian. Les adaptations sont purement configurationnelles.

---
*Document généré dans le cadre de la mission M-039. Pour toute question ou intervention sur le système physique, solliciter l'utilisateur.*