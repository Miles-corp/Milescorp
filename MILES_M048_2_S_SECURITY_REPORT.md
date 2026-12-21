# M048.2-S · Sécurisation de Miles-API

21 décembre 2026 · Codex · **PARTIAL** · [Preuves et inventaire](MILES_M048_2_S_EVIDENCE.md) · [Coordination](docs/coordination/M048-2-S.md)

La correction vise uniquement la branche Miles-API de Miles-corp/Milescorp, à partir de `aa11ccba161188a4aac58632a3341cc2486caf81`. Le retrait des fichiers du dernier arbre laisse les versions précédentes accessibles dans les anciens commits, y compris via le parent du correctif. Le secret Wi-Fi doit être considéré comme exposé. Le propriétaire a confirmé la révocation de l’ancien mot de passe Wi-Fi le 21 décembre 2026. Aucune vérification sur le routeur.

## Arbre corrigé

| Chemin | Risque | Action |
|---|---|---|
| MILES_WIFI_TEST/wifi_config.h | Identifiants Wi-Fi en clair | Retrait du suivi et exclusion. Exemple vide dans wifi_config.h.example. |
| MILES_API/data/miles.db | Base de travail SQLite | Retrait du suivi. Le contenu métier n’a pas été extrait. |
| .gitignore | Réintroduction de données locales | Protection des configurations, bases et annexes SQLite, exports, clés locales et résultats du test Wi-Fi. |
| MILES_API/app/config.py et MILES_API/.env.example | Adresse de carte personnalisée par défaut | Hôte vide. Le connecteur réel exige une adresse locale explicite et une identité configurée. |
| MILES_API/app/services/esp32_client.py | Requête involontaire sans configuration | Aucune ouverture de client HTTP sans hôte. Retour hors ligne avec erreur de configuration. |
| MILES_API/scripts/diagnose_timing.py et test_endurance_physical.py | Cible matérielle implicite | Diagnostic par variable de processus, endurance par option obligatoire. |
| MILES_API/scripts/run_validation.ps1 et diagnose_timing.py | Chemin de profil personnel | Chemins relatifs aux scripts et sortie CSV ignorée. |
| Tests, contrats, guides et rapports API | Reproduction de paramètres locaux | Exemples fictifs ou vides, chemins abrégés et consignes de lancement adaptées. |

Les modifications ont été préparées dans une copie séparée. Les originaux locaux du fichier Wi-Fi et de la base existent toujours dans le dépôt de travail antérieur. Les modifications de TASKS et HANDOFF et les fichiers non suivis y sont restés intacts. Aucun accès au PC MILES, au routeur ou au matériel pendant cette mission. Aucun changement de l’ISO ou du firmware.

## Avant de récupérer la correction

1. Sur chaque poste, sauvegarder hors du dépôt le fichier Wi-Fi et la base locale avant de changer de branche ou de mettre à jour une ancienne copie. Git peut retirer les fichiers jusque-là suivis. Pour une base ouverte, utiliser une sauvegarde SQLite cohérente.
2. Pour un nouveau banc, copier localement `MILES_WIFI_TEST/wifi_config.h.example` vers `MILES_WIFI_TEST/wifi_config.h`. Compléter en privé avec les données autorisées après rotation. Ne pas réutiliser le secret exposé.
3. Copier `MILES_API/.env.example` vers `MILES_API/.env` uniquement en l’absence de configuration locale. Définir ESP32_HOST pour les lectures matérielles. Pour le connecteur réel, renseigner également MILES_ESP32_DEVICE_ID avant d’activer MILES_ESP32_SENSORS_ENABLED. Un environnement sans carte peut rester vide et désactivé.
4. Le diagnostic temporel lit ESP32_HOST dans l’environnement du processus. Le lanceur physique exige --esp32-url. Vérifier les exclusions avec git check-ignore avant tout ajout. L’exclusion ne protège pas contre un ajout forcé.

## Décisions restant aux responsables

- Propriétaire du réseau · révocation confirmée. Planifier la remise en service des équipements autorisés avec leur configuration privée. Aucune opération sur le routeur ou le firmware dans M048.2-S.
- Responsables des deux dépôts · traiter les autres branches selon l’inventaire, restreindre les copies exposées et évaluer séparément l’historique, les clones, forks, caches, artefacts et sauvegardes. Aucune réécriture ni suppression de référence effectuée.
- Responsable des données · évaluer sous accès restreint la sensibilité de la base historique, les accès antérieurs et la nécessité de révoquer d’autres identifiants. La présence d’une base ne démontre ni sa consultation par des tiers ni sa nature exacte.

## Passage à M048.2-A

Repartir du SHA de correction vérifié sur l’organisation, avec arbre propre et configuration privée hors Git. Avant tout essai réel, tenir compte de la révocation confirmée et vérifier l’identité du banc après remise en service autorisée. Isoler les données de test. Garder les 475 contrôles complets et les nouveaux essais de persistance pour M048.2-A. Aucun lancement de cette mission ici.
