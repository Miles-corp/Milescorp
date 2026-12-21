# M048.2-S · Inventaire et preuves expurgées

21 décembre 2026 · Codex · [Rapport](MILES_M048_2_S_SECURITY_REPORT.md)

## Portée

Comparaison des 12 têtes de branches de Miles-corp/Milescorp et des 16 de IopjklAd/Milescorp au démarrage. Parcours des objets Git accessibles depuis ces branches, avec rapprochement par branche et examen distinct de l’index candidat. Les deux fichiers signalés ont été exclus du checkout d’audit. La copie de travail préexistante n’a pas servi à construire le commit.

L’analyse initiale a parcouru 2 266 blobs Git distincts. Contrôles sur les noms et extensions, en-têtes SQLite, fichiers d’environnement, journaux, affectations sensibles, formats usuels de jetons, marqueurs de clé privée et correspondances exactes avec les paramètres signalés. Les valeurs sont restées en mémoire pour la comparaison. Les diagnostics publiés ne contiennent ni extraits sensibles, ni empreintes de secrets.

## Inventaire par branche

| Dépôt | Branche au relevé initial | Exposition ou signal | Suite |
|---|---|---|---|
| Organisation | Miles-API | MILES_WIFI_TEST/wifi_config.h, MILES_API/data/miles.db et 15 fichiers contenant l’adresse de référence | Corrigés dans le nouvel arbre. Les objets antérieurs restent accessibles. |
| Organisation | main | Adresse de référence dans docs/coordination/DECISIONS.md et docs/coordination/MESSAGES.md | Faire examiner les mentions par les responsables de la coordination. Aucun changement ici. |
| Personnel | feature/miles-api-v0.1.0 | Les deux fichiers signalés et 12 chemins avec l’adresse | Sauvegarde privée, retrait du suivi et adaptation des exemples à planifier. |
| Personnel | feature/miles-api-v0.2.0-sensors | Les deux fichiers signalés et 15 chemins avec l’adresse | Porter la correction après autorisation séparée. |
| Personnel | feature/miles-firmware-v0.1.0 | Les deux fichiers signalés et 15 chemins avec l’adresse | Assainissement dédié sans changer le firmware qualifié. |
| Personnel | audit/agent-b-task-dev-055 | Adresse dans MILES_API/.env.example, README.md, app/config.py, scripts/test_integration.py, tests/test_providers.py et MILES_WIFI_TEST/wifi_test_results.csv | Expurger les valeurs et retirer le relevé matériel dans une intervention autorisée. |
| Les deux | fix/miles-d1-web-authorization | Marqueur de clé dans hardware/packages/esp32-s3/build-output/firmware.bin | Aucun bloc PEM complet reconnu par le contrôle. Signal à qualifier séparément, aucune clé privée confirmée. |

Le fichier Wi-Fi et la base sont accessibles dans l’historique des quatre branches qui les suivaient au début. Après correction, sur Miles-API, ces deux chemins ne sont plus présents au sommet. Leurs données restent dans l’historique. Les trois branches personnelles les conservent au sommet. Aucun autre historique des 28 branches examinées n’a livré ces deux chemins. L’adresse de référence apparaît aussi dans des versions antérieures de fichiers. Sa présence est un risque de divulgation de topologie, distinct d’un mot de passe.

Les autres correspondances comprennent des noms de paramètres, des états d’autorisation, des données de tests et un certificat public dans hardware/packages/updates/rauc-cert.pem sur d’autres références. Aucun autre secret opérationnel confirmé sur l’arbre candidat. Les règles ne constituent pas une preuve d’absence universelle. Les références hors branches, copies externes, données chiffrées, contenu applicatif de la base et services de stockage tiers ne sont pas couverts.

## Vérifications ciblées

| Contrôle | Résultat |
|---|---|
| pytest sur test_m048_2_s.py, test_providers.py et test_m046.py::test_bad_config | 22 réussites, 102 avertissements |
| Sous-ensemble historique campaign_endurance.py avec horloge et HTTP simulés | 30/30, aucune endurance physique |
| Git check-ignore --no-index et contrôle du suivi | 20 chemins privés exclus et non suivis, 5 témoins autorisés |
| Exemple Wi-Fi | Double inclusion C++17 et assertions de champs vides réussies, sans compilation du firmware |
| Exemple API | Chargé par Settings sans cible matérielle. Activation sans hôte refusée, configuration explicite fictive acceptée |
| Client historique | Cinq opérations hors ligne, aucune création de transport sans hôte |
| Scripts physiques sans cible | Refus attendus avant acquisition, codes 1 et 2, messages explicites |
| run_validation.ps1 | Analyse syntaxique réussie sans exécuter la campagne |

Les tests ont utilisé une configuration locale de travail isolée. Aucun test de persistance ajouté, aucun accès au banc Debian et aucune campagne complète de 475 contrôles. Les résultats M048 antérieurs demeurent ceux du code testé à l’époque.

## Confirmation de révocation

Le 21 décembre 2026, après la publication du correctif 280db91, le propriétaire a confirmé la révocation de l’ancien mot de passe Wi-Fi. Déclaration de l’opérateur, sans accès au routeur ni essai de connexion. Les copies historiques et les branches non corrigées restent à traiter.
