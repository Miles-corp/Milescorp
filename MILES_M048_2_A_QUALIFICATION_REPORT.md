# MILES • M048.2-A • Qualification du paquet API

**PASS pour la préparation hors ligne du paquet.** La qualification porte sur Debian 13 en conteneur amd64. La préparation du système et la qualification A/B physique restent ouvertes. Aucun accès au PC MILES, aucune écriture sur le matériel ou l'ISO.

Dépôt Miles-corp/Milescorp, branche Miles-API. Départ vérifié à `f515b2bfcc7f4a34f8d437a389c5025d926a68e2`. Code embarqué issu de `83227fc5f95b2649c38f861363c74b68c20c251b`. La correction ultérieure du banc ne change aucun fichier embarqué.

## Résultats

| Périmètre | Résultat |
|---|---|
| Référence logicielle | 325 + 103 + 47 = 475 réussites |
| Sécurité M048.2-S | 6 réussites |
| Configuration, migrations et conservation M048.2-A | 22 réussites |
| Installation sans réseau | 19 wheels verrouillées, installation et pip check réussis, altération rejetée |
| Démarrage applicatif | 3 processus successifs, santé HTTP par ASGI et événements conservés en SQLite |
| Unité statique | systemd-analyze verify réussi. Aucune exécution par PID 1 |
| Distribution | Archive locale de 3 915 126 octets, reproductible dans le même environnement. Remise à convenir |

Les 503 contrôles logiciels sont comptabilisés séparément des scénarios conteneur. Les contrats HTTP et ESP32 sont couverts par les campagnes logicielles. Aucune acquisition physique pendant cette mission.

## Modifications et limites

- Entrée de production obligatoire, paramètres explicites, lecture sans fichier dotenv local, erreurs de validation sans valeurs d'entrée. Démarrage interrompu si SQLite échoue. En développement, création des répertoires isolés conservée.
- Contrôles de montage distinct du rootfs, identité, permissions, chemins, fichiers annexes, liens et remplacement de la base ouverte. Première création exclusive sur le volume préparé, puis ouverture en écriture sans création. Journaux système via journal et événements SQLite. Pas de repli sur un fichier local.
- DDL et version contrôlés en production avant migration transactionnelle. Schéma de base v2, connecteur v3. Les DDL inconnus, même potentiellement équivalents, nécessitent une revue. Une base absente sans annexe au premier lancement est traitée comme neuve. Vérifier la bonne partition et la présence de la base attendue avant toute remise en service.
- L'unité impose un compte statique, les limites et la boucle locale. Le profil de base bloque aussi le LAN. L'identité réelle du disque, le filtrage effectif et la lecture du fichier privé par systemd restent à vérifier pendant l'intégration.
- L'audit automatisé des fichiers suivis ne signale aucun nouveau secret dans les changements. Les risques historiques M048.2-S subsistent. Les empreintes figent les wheels reçues, sans attester la sécurité de chaque dépendance amont.

[Preuves et empreintes](MILES_M048_2_A_EVIDENCE.md) · [Intégration](MILES_M048_2_A_INTEGRATION.md) · [Coordination](docs/coordination/M048-2-A.md)
