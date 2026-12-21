# MILES API 0.2.0 • M048.2-A

Paquet hors ligne pour Debian 13 amd64 et CPython 3.13.5 avec python3-venv.
Intégration réservée à l'équipe système. Ce paquet ne provisionne aucun compte ni disque.

1. Comparer le SHA-256 externe au rapport obtenu par un canal authentifié. Extraire dans un dossier vide puis lancer `sha256sum --strict -c SHA256SUMS`. Rejeter tout fichier inattendu.
2. Sur l'image de préparation, installer uniquement `app/` dans `/opt/miles-api-m048/app/`. Créer le venv au chemin définitif, depuis la racine du paquet validé, en tant que constructeur de l'image avec umask 0022.

```sh
python3 -m venv /opt/miles-api-m048/venv
/opt/miles-api-m048/venv/bin/python -I -m pip --isolated install --no-cache-dir --no-index --only-binary=:all: --require-hashes --find-links=wheels -r requirements.lock
/opt/miles-api-m048/venv/bin/python -I -m pip --isolated check
```

3. Conserver code et venv root:root, lisibles et exécutables selon le type de fichier, sans écriture groupe ou autres. L'unité fournie est destinée à `/etc/systemd/system/miles-api-m048.service`. Aucun lancement avant provisionnement M048.2-B.
4. Compte statique miles-api 950:950 sans autre groupe ni sudo, shell nologin. Refuser toute collision. Monter le stockage persistant dédié sur `/var/lib/miles-data`. Créer sur ce volume `miles-api-m048/` en 0700 sous 950:950 et `system/miles-api-m048/` en 0700 root:root. Seul systemd lit le fichier privé `system/miles-api-m048/private.env` en 0600 root:root. Compléter uniquement les champs du modèle hors Git avec IPv4 LAN et identité attendue de la carte. Ne jamais inclure les secrets Wi-Fi.
5. Le profil de base autorise seulement la boucle locale. Le futur drop-in système doit limiter la sortie au seul /32 validé. Vérifier l'application effective des filtres. HTTP local 127.0.0.1:18471. Journal systemd et événements SQLite, aucun fichier de journal local requis.
6. Sauvegarder la base par l'API de sauvegarde SQLite avant migration. Un seul processus à la fois. Schéma connecteur v3. En cas d'échec, arrêter et conserver les fichiers, y compris les annexes. Ne pas initialiser une autre base. Revenir uniquement à un lecteur compatible ou restaurer une sauvegarde validée sous contrôle humain.

Qualification en conteneur uniquement. Les démarrages physiques et la bascule restent à vérifier.
