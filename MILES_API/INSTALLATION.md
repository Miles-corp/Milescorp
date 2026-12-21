# MILES_API - Installation et qualification

Version candidate : 0.2.0.

## Environnement de reference

Windows, Python 3.14.7.

Les versions des dependances directes correspondent
a l'environnement utilise pour la qualification.

## Installation Windows

Depuis le dossier MILES_API :

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip check
```

## Installation Debian 13 - procedure proposee

Cette procedure reste a qualifier sur la machine MILES.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pip check
```

Ne pas installer les dependances dans le Python systeme.

## Qualification logicielle

Windows :

```powershell
.\.venv\Scripts\python.exe tests\qualification\run_qualification.py
```

Debian :

```bash
.venv/bin/python tests/qualification/run_qualification.py
```

Resultat de reference sous Windows : 325/325.

## Demarrage local

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Utiliser le Python de l'environnement virtuel.

Documentation : http://127.0.0.1:8000/docs

## Endurance physique

A effectuer uniquement apres validation de la connexion
entre l'API et l'ESP32.

Définir ESP32_HOST dans le shell avant les commandes Bash suivantes. Le fichier .env de l’API ne configure pas le shell.

Prequalification :

```bash
python scripts/test_endurance_physical.py --esp32-url "http://${ESP32_HOST:?ESP32_HOST requis}" --duration 1200 --interval 60
```

Qualification :

```bash
python scripts/test_endurance_physical.py --esp32-url "http://${ESP32_HOST:?ESP32_HOST requis}" --duration 86400 --interval 60
```

Resultats dans reports/campaigns/.

Les fichiers CSV sont generes dans un nouveau dossier
pour chaque campagne.

## Donnees locales

Ne pas publier les bases SQLite, leurs fichiers WAL,
les journaux ou les resultats physiques non audites.

Ne pas remplacer une base existante sans sauvegarde.
