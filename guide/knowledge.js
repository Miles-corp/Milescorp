/* Base de connaissances locale du guide MILES.
 * Aucune donnée n'est envoyée sur Internet : l'assistant intégré lit uniquement
 * ces fiches (recherche lexicale + synonymes + intentions).
 */
window.MILES_KB = {
  articles: [
    {
      id: "vue-ensemble",
      category: "Découvrir",
      title: "Vue d’ensemble des outils MILES",
      tags: ["miles", "outils", "architecture", "vue", "ensemble", "miles updates", "companion", "box", "ab", "ota", "iso", "dépôts"],
      summary: "MILES repose sur quatre briques : l’application Windows Miles Updates (les deux fondateurs), les dépôts GitHub (public Milescorp et privé miles-iso-private), les workflows d’approbation à deux, et la box MILES avec son Companion et son contrôleur de mise à jour A/B.",
      steps: [
        "Miles Updates (PC) : application identique pour DripMind et IopjklAd. Chaque PC garde son propre jeton GitHub chiffré en DPAPI. Elle sert à publier ISO/bundles, approuver les demandes de l’autre fondateur, suivre l’avancement et se mettre à jour toute seule (v3.4.0+).",
        "Dépôts GitHub : Miles-corp/Milescorp (public : workflows publish-iso.yml, publish-ab-update.yml, release updates avec les manifestes signés et le paquet de l’application) et Miles-corp/miles-iso-private (privé : release isos pour les ISO, release bundles pour les bundles .raucb).",
        "Approbation à deux : l’environnement protégé ota-production exige l’approbation de l’autre fondateur (prevent_self_review) avant de signer et publier un manifeste.",
        "Box MILES : Companion (site de contrôle, port 8787) + contrôleur A/B (slot A/B, RAUC). Elle télécharge uniquement les bundles OTA privés avec son jeton lecture seule et redémarre à l’heure planifiée (03h00 par défaut).",
        "Deux canaux différents : l’ISO (.iso) sert au flash manuel par clé USB (Rufus mode DD) ; le bundle OTA (.raucb) sert à la mise à jour en ligne automatique d’une box déjà installée.",
        "Miles Update 1.0 (version système 1.2.0, build ISO ab9) est construite avec son bundle OTA et soumise à l’approbation du second fondateur ; ab8 (1.1.0) reste la version de référence déployée tant que 1.2.0 n’est pas approuvée et installée."
      ],
      note: "Règle d’or : approuver une ISO ne flashe jamais la box automatiquement. Seul un bundle .raucb approuvé est installé en ligne par la box.",
      related: ["installer-logiciel", "publier-iso", "publier-bundle", "miles-update-1-0"]
    },
    {
      id: "installer-logiciel",
      category: "Logiciel",
      title: "Installer Miles Updates et créer son jeton",
      tags: ["installer", "installation", "miles updates", "logiciel", "paquet", "zip", "python", "pywebview", "token", "jeton", "github", "permissions", "iopjklad", "collegue"],
      summary: "Chaque fondateur installe le même paquet Miles Updates a donner.zip, puis enregistre son propre jeton GitHub fine-grained dans Réglages. Ne partagez jamais le même jeton entre les deux PC.",
      steps: [
        "En principe rien à télécharger : une application déjà installée se met à jour toute seule via l’onglet Mise à jour. Le paquet Miles Updates a donner.zip (environ 375 Ko, sans vidéo) n’est reconstruit que sur demande, pour une première installation ou un dépannage : l’extraire en entier et garder assets/ et webui/ à côté des fichiers Python.",
        "Double-cliquer sur Installer Miles Updates.cmd (ou clic droit sur install-miles-updates.ps1 > Exécuter avec PowerShell). L’installateur installe pywebview si besoin et crée le raccourci Bureau ; en cas d’échec de pywebview, l’interface Tkinter de secours est utilisée.",
        "Accepter les invitations Write sur Miles-corp/Milescorp et Miles-corp/miles-iso-private (compte IopjklAd pour le collègue).",
        "Créer un jeton fine-grained sur https://github.com/settings/personal-access-tokens/new : Resource owner Miles-corp, dépôts Miles-corp/Milescorp et Miles-corp/miles-iso-private, permissions Contents: Read and write, Actions: Read and write, Deployments: Read and write (sur Milescorp, requis pour approuver), Metadata: Read-only.",
        "Ouvrir Miles Updates, aller dans Réglages et coller le jeton dans Nouveau jeton puis Enregistrer le jeton. Le jeton est chiffré localement par DPAPI Windows et n’est jamais affiché ni journalisé.",
        "Vérifier dans Réglages et Approbations le compte GitHub affiché (ex. IopjklAd) et la mention « dépôt privé OK » ; la ligne « Synchronisé à … » confirme que les approbations se chargent. Depuis la v3.4.1, une demande en attente reste visible et téléchargeable même si le compte connecté ne peut pas approuver (badge « Téléchargement seul »)."
      ],
      note: "Plus de zip à reconstruire ni à renvoyer à chaque version : les applications déjà installées (3.4.4+) se mettent à jour à distance depuis l’onglet Mise à jour. Le paquet zip n’est refait que sur demande (première installation ou dépannage). Le fichier MilesUpdatesApp.zip de la release updates reste indispensable au fonctionnement de l’auto-update : ne pas le supprimer.",
      related: ["maj-logiciel-collegues", "tokens-github", "depannage-app"]
    },
    {
      id: "maj-logiciel-collegues",
      category: "Logiciel",
      title: "Mettre à jour le logiciel des collègues",
      tags: ["mettre", "mise", "jour", "maj", "update", "logiciel", "application", "app", "collegue", "collegues", "fondateur", "recevoir", "automatique", "auto", "version", "3.5.5", "3.4.4", "onglet", "paquet", "release updates", "miles-updates-app.json"],
      summary: "Depuis la version 3.4.4, un onglet dédié « Mise à jour » dans Miles Updates vérifie la dernière version publiée et l’installe en un clic : téléchargement, contrôle SHA-256, remplacement des fichiers au redémarrage et relance. Version publiée actuelle : 3.5.5 (onglet Boxes, actualisation 35 s, fenêtre native F11, sélection multiple/Tout sélectionner, actions groupées, boutons « Forcer MAJ » et « Revenir au slot précédent », approbation « Approuver et pousser », notifications Windows des mises à jour et approbations, poussée automatique après approbation avec redémarrage immédiat si l’installation dure moins de 120 s). Le collègue reçoit donc les nouvelles versions sans zip à renvoyer.",
      steps: [
        "Côté collègue : ouvrir Miles Updates normalement. Au démarrage, le logiciel lit le manifeste public https://github.com/Miles-corp/Milescorp/releases/download/updates/miles-updates-app.json.",
        "S’il existe une version plus récente, un toast « Mise à jour disponible » apparaît, l’onglet « Mise à jour » reçoit un badge « MAJ » et affiche la version installée, la version disponible et le bouton « Installer la version X ».",
        "Cliquer sur « Installer la version X » dans l’onglet Mise à jour : le logiciel télécharge MilesUpdatesApp.zip, vérifie son empreinte SHA-256, prépare les fichiers puis un script PowerShell remplace l’application et la relance automatiquement. Les jetons et le suivi local sont conservés.",
        "Côté développeur (toi) pour publier une nouvelle version : incrémenter APP_VERSION dans tools/miles_web_apps.py, reconstruire le paquet avec powershell -ExecutionPolicy Bypass -File tools/build_miles_updates_package.ps1 -Zip.",
        "Déposer le zip sous le nom MilesUpdatesApp.zip dans la release publique updates (dépôt Miles-corp/Milescorp) avec un fichier miles-updates-app.json contenant version, url, sha256, size et notes.",
        "Plus de zip reconstruit à chaque version : les postes déjà équipés (3.4.4+) reçoivent les suivantes à distance. Seul un poste jamais installé ou cassé a besoin du paquet zip, fourni sur demande.",
      ],
      note: "Ne pas confondre : la mise à jour du logiciel PC (Miles Updates, via la release updates) est différente de la mise à jour de la box (ISO ou bundle OTA .raucb).",
      related: ["maj-box-en-ligne", "tokens-github", "miles-update-1-0"]
    },
    {
      id: "publier-iso",
      category: "Mises à jour",
      title: "Publier / envoyer une ISO MILES",
      tags: ["publier", "envoyer", "iso", "image", "glisser", "deposer", "drag", "drop", "upload", "envoi", "ab8", "workflow", "publish-iso", "flash", "rufus", "usb"],
      summary: "Dans Publier, glisser-déposer une ISO (.iso) : Miles Updates l’analyse (preseed, payload, version, A/B, RAUC, SHA-256), l’envoie dans la release privée isos en parties parallèles puis lance la demande d’approbation publish-iso.yml. L’approbation signe iso-latest.json mais ne flashe pas la box automatiquement.",
      steps: [
        "Ouvrir Miles Updates > Publier, glisser l’ISO (ou cliquer pour choisir un fichier .iso). Les contrôles et le SHA-256 s’affichent ; le bouton reste désactivé si le fichier est invalide.",
        "Cliquer sur « Envoyer l’ISO et demander l’approbation ». Les gros fichiers sont découpés en parties envoyées en parallèle (jusqu’à 8) ; la barre passe par « Assemblage et vérification SHA-256 sur GitHub… » (84–90 %) puis 92 % pour la demande.",
        "La demande d’approbation est envoyée à l’autre fondateur via le workflow publish-iso.yml (environnement ota-production). Sans son approbation, rien n’est signé.",
        "Après approbation, GitHub Actions signe et publie iso-latest.json sur la release publique updates ; l’ISO reste dans la release privée isos.",
        "Pour installer sur la box : télécharger l’ISO depuis la release privée isos, la graver sur clé USB avec Rufus en mode DD, puis flasher la box manuellement (BIOS ou UEFI)."
      ],
      note: "Une ISO ne se flashe jamais en ligne toute seule : c’est un support d’installation manuel. Pour une mise à jour automatique en ligne, utiliser un bundle .raucb.",
      related: ["publier-bundle", "approuver-demande", "depannage-envoi", "flash-ab8"]
    },
    {
      id: "publier-bundle",
      category: "Mises à jour",
      title: "Publier un bundle OTA (.raucb) pour la mise à jour en ligne",
      tags: ["bundle", "raucb", "ota", "en ligne", "box", "mise", "jour", "ab", "slot", "redemarrage", "rauc", "publish-ab-update", "ab-latest.json"],
      summary: "Le bundle RAUC signé (.raucb) est le seul canal de mise à jour automatique en ligne de la box. Tu le déposes dans Publier, l’autre fondateur l’approuve, le manifeste ab-latest.json est signé/publié, puis la box le télécharge et l’installe sur le slot inactif.",
      steps: [
        "Construire un bundle signé miles-ab-X.Y.Z.raucb (compatible miles-x86_64-ab-v1, signature RAUC valide avec rauc-cert.pem).",
        "Dans Miles Updates > Publier, glisser le bundle .raucb, vérifier la version détectée puis cliquer sur « Envoyer le bundle ».",
        "Le bundle est envoyé dans la release privée bundles et le workflow publish-ab-update.yml attend l’approbation de l’autre fondateur.",
        "Après approbation, GitHub Actions signe ab-latest.json et le publie sur la release publique updates.",
        "La box (déjà installée et provisionnée, avec son jeton lecture seule /etc/miles-ab-update/github.token) vérifie à 01h/07h/13h/19h, télécharge le bundle privé, l’installe sur le slot inactif, marque le slot bon au démarrage et planifie le redémarrage à 03h00 (auto_reboot_hour)."
      ],
      note: "La box doit d’abord être provisionnée (ab8 ou correctif SSH) et posséder son jeton GitHub lecture seule, sinon elle ne peut pas télécharger le bundle privé.",
      related: ["box-ssh-jeton", "approuver-demande", "maj-box-en-ligne", "flash-ab8"]
    },
    {
      id: "approuver-demande",
      category: "Approbations",
      title: "Approuver ou refuser une demande (et télécharger en sandbox)",
      tags: ["approuver", "refuser", "approbation", "valider", "accepter", "demande", "sandbox", "tester", "virus", "telecharger", "verifier", "sha256", "details", "piece", "jointe", "iso", "bundle"],
      summary: "Quand l’autre fondateur envoie une ISO ou un bundle, la demande apparaît dans Approbations. La sélectionner charge les détails du fichier (nom, taille, version, SHA-256) et permet de la télécharger, de la vérifier ou de l’ouvrir dans une sandbox avant d’approuver ou refuser.",
      steps: [
        "Ouvrir l’onglet Approbations (un badge indique le nombre de demandes en attente). Si rien n’apparaît, cliquer sur Actualiser ; la demande doit être en statut waiting avec l’environnement ota-production.",
        "Sélectionner la demande : la carte « Détails du fichier à approuver » affiche le nom du fichier, le type (ISO = flash manuel, Bundle OTA = en ligne), la taille, la version et le SHA-256.",
        "Cliquer sur « Télécharger et vérifier » pour enregistrer le fichier dans Téléchargements\\Miles Updates et contrôler taille + SHA-256.",
        "Ou cliquer sur « Télécharger en sandbox » : le fichier va dans un dossier isolé (%LOCALAPPDATA%\\MilesUpdates\\sandbox), il n’est jamais exécuté ni monté automatiquement, Windows Defender l’analyse puis Windows Sandbox l’ouvre en lecture seule si disponible sur Windows.",
        "Si tout est bon, cliquer sur Approuver (ou Refuser). La décision est définitive ; GitHub Actions signe et publie alors le manifeste correspondant.",
        "Si le logiciel n’est pas disponible, la demande peut aussi être approuvée directement sur GitHub (Actions > exécution en attente > Review deployments)."
      ],
      note: "Seul le compte GitHub de l’autre fondateur (IopjklAd) peut approuver une demande envoyée par DripMind : GitHub interdit l’auto-approbation (prevent_self_review).",
      related: ["publier-iso", "publier-bundle", "depannage-envoi", "tokens-github"]
    },
    {
      id: "suivi-ranger",
      category: "Logiciel",
      title: "Suivi, bouton Ranger et notifications",
      tags: ["suivi", "ranger", "ranger dans suivi", "onglet", "progression", "notification", "notifications", "reouverture", "tracking", "box", "etat", "reel", "status.token", "companion"],
      summary: "Après un envoi, un écran « C’est bien envoyé » propose « Ranger dans Suivi » ou « Fermer le logiciel ». L’onglet Suivi n’apparaît que s’il y a une demande active, se révèle avec une animation au clic sur Ranger, et permet de suivre l’approbation puis l’installation réelle sur la box.",
      steps: [
        "Après l’envoi, l’écran de confirmation affiche le type, la version, le fichier, la taille, le SHA-256, l’heure et le statut « En attente d’approbation ».",
        "Cliquer sur « Ranger dans Suivi » : la demande passe dans l’onglet Suivi (révélé avec une animation) et Publier est réinitialisé pour une nouvelle demande. On peut aussi cliquer sur « Fermer le logiciel ».",
        "Le suivi local est enregistré dans %LOCALAPPDATA%\\MilesUpdates\\tracking.json (aucun jeton). À la réouverture, le logiciel ouvre l’onglet Suivi s’il reste une demande active.",
        "Les changements survenus pendant que le logiciel était fermé déclenchent une notification Windows (best effort) et un toast à la réouverture ; aucun processus ne tourne en arrière-plan.",
        "Pour connaître l’avancement réel de la box (téléchargement, installation slot inactif, redémarrage planifié, version installée), configurer Réglages > Suivi de la box : URL du Companion (http://<IP_BOX>:8787) et jeton de lecture box (/etc/miles-ab-update/status.token).",
        "Sans configuration box, le Suivi affiche les étapes GitHub et l’estimation horaire (vérifications à 01h/07h/13h/19h, redémarrage à 03h00)."
      ],
      note: "L’onglet Suivi disparaît lorsqu’il n’y a plus rien à suivre ; les demandes terminées peuvent être effacées avec « Effacer les terminées ».",
      related: ["box-ssh-jeton", "maj-box-en-ligne", "approuver-demande"]
    },
    {
      id: "box-ssh-jeton",
      category: "Box MILES",
      title: "Se connecter en SSH à la box et où se trouve /etc/miles-ab-update/github.token",
      tags: ["ssh", "box", "connecter", "connexion", "miles-box", "cle", "github.token", "etc", "miles-ab-update", "jeton", "token", "lecture", "seule", "status.token", "companion", "8787", "ou", "trouve"],
      summary: "/etc/miles-ab-update/github.token est un fichier situé SUR LA BOX (Linux), pas sur le PC Windows. C’est le jeton GitHub en lecture seule qui permet à la box de télécharger les bundles OTA privés. On le crée par SSH dans /etc/miles-ab-update/ avec les droits root 0600.",
      steps: [
        "Depuis le PC Windows, se connecter : ssh -i \"$env:USERPROFILE\\.ssh\\miles-box\" miles@<IP_BOX> (utilisateur miles, clé uniquement ; la clé ~/.ssh/miles-box correspond à la clé autorisée dans l’ISO).",
        "Créer le jeton côté GitHub : fine-grained token, Resource owner Miles-corp, dépôt uniquement Miles-corp/miles-iso-private, permission Contents: Read-only (Metadata en lecture). Ne jamais réutiliser le jeton du PC.",
        "Sur la box, créer le dossier puis le fichier : sudo install -d -m 0755 /etc/miles-ab-update puis sudo install -m 0600 -o root -g root /dev/stdin /etc/miles-ab-update/github.token, coller le jeton, Entrée puis Ctrl-D.",
        "Vérifier : sudo ls -l /etc/miles-ab-update/github.token doit montrer -rw------- root root ; ne jamais afficher le contenu dans un journal ou un chat.",
        "Pour le suivi réel dans Miles Updates (optionnel) : générer un jeton de lecture avec python3 -c \"import secrets; print(secrets.token_urlsafe(32))\" | sudo tee /etc/miles-ab-update/status.token, puis sudo chown root:miles /etc/miles-ab-update/status.token, sudo chmod 0640, sudo systemctl restart miles-companion, et copier la valeur dans Réglages > Suivi de la box avec l’URL http://<IP_BOX>:8787. Pour le contrôle depuis l’onglet Boxes (Companion 1.2.0), générer de la même façon /etc/miles-ab-update/control.token (0640 root:miles) et le saisir comme jeton de contrôle dans la carte de la box. Lire les jetons depuis Windows : ssh -i \"$env:USERPROFILE\\.ssh\\miles-box\" miles@192.168.1.142 \"cat /etc/miles-ab-update/status.token; echo; cat /etc/miles-ab-update/control.token\" (ou sur la box : cat /etc/miles-ab-update/status.token et cat /etc/miles-ab-update/control.token).",
        "Vérifier l’état : cat /etc/miles-system-version, systemctl is-active miles miles-companion rauc miles-ab-health miles-ab-controller miles-ab-auto.timer, et curl -s -o /dev/null -w '%{http_code}\\n' http://127.0.0.1:8787/."
      ],
      note: "Le jeton box ne sert qu’à lire les releases privées (isos/bundles). Sans ce fichier, la box reste sur sa version actuelle et ne télécharge aucun bundle OTA.",
      related: ["publier-bundle", "suivi-ranger", "tokens-github", "flash-ab8"]
    },
    {
      id: "maj-box-en-ligne",
      category: "Box MILES",
      title: "Mettre à jour la box en ligne (sans clé USB)",
      tags: ["mettre", "mise", "jour", "box", "en", "ligne", "ota", "bundle", "raucb", "sans", "usb", "automatique", "redemarrage", "03h00", "slot", "inactif"],
      summary: "La mise à jour en ligne de la box passe uniquement par un bundle OTA .raucb approuvé et publié (ab-latest.json). La box vérifie périodiquement, télécharge le bundle privé avec son jeton lecture seule, l’installe sur le slot inactif et redémarre à l’heure planifiée (03h00 par défaut).",
      steps: [
        "Prérequis : la box doit être installée et provisionnée (ab8 ou correctif SSH), avec le service miles-ab-auto.timer actif et le jeton /etc/miles-ab-update/github.token en lecture seule.",
        "Avant le premier OTA 1.2.0 depuis ab8 : convertir les clés vers la partition persistante, sinon le jeton github.token disparaît au changement de slot. Créer /var/lib/miles-data/system/miles-ab-update et /var/lib/miles-data/system/miles-update (0755 root), y copier le contenu de /etc/miles-ab-update et /etc/miles-update (sans afficher les secrets), puis remplacer ces deux dossiers /etc par des liens symboliques vers les dossiers persistants. Sur une installation neuve ab9, miles-ab-setup 1.2.0 le fait automatiquement.",
        "Publier un bundle .raucb signé depuis Miles Updates > Publier ; l’autre fondateur l’approuve dans Approbations ; GitHub Actions signe et publie ab-latest.json.",
        "La box vérifie automatiquement à 01h, 07h, 13h et 19h (timer miles-ab-auto.timer) : elle télécharge le bundle depuis la release privée bundles, vérifie la signature RAUC et l’installe sur le slot inactif.",
        "Un redémarrage est planifié à 03h00 (auto_reboot_hour dans /etc/miles-ab-update/config.json). Au boot, le nouveau slot est validé par miles-ab-health ; en cas de problème, rollback vers l’ancien slot.",
        "Suivre l’avancement réel dans l’onglet Suivi de Miles Updates (configurer Suivi de la box) ou sur la box : cat /etc/miles-system-version, sudo journalctl -u miles-ab-auto.service, sudo journalctl -u miles-ab-controller."
      ],
      note: "Une ISO ne peut pas être installée en ligne : elle nécessite un flash USB manuel. Pour que Miles Update 1.0 (version système 1.2.0, bundle miles-ab-1.2.0.raucb) arrive en ligne sur une box déjà sous ab8, convertir d’abord les clés vers la partition persistante puis approuver le bundle OTA.",
      related: ["publier-bundle", "box-ssh-jeton", "flash-ab8", "miles-update-1-0"]
    },
    {
      id: "flash-ab8",
      category: "Box MILES",
      title: "ISO ab8 flashée : vérifier et garder ab8",
      tags: ["ab8", "iso", "flashee", "flash", "verifier", "provisionnement", "miles-provision", "system-version", "1.1.0", "1.1.1", "bundle", "ota", "mise", "en", "ligne"],
      summary: "L’ISO ab8 est la version de référence actuelle (correctif GRUB UEFI + application à jour). Si elle ne montre aucun bug après flash et provisionnement, on la garde comme base stable ; la prochaine version système s’appellera Miles Update 1.0 (ex-ab9).",
      steps: [
        "Après le flash ab8 et le premier démarrage, vérifier que le provisionnement a réussi : cat /etc/miles-system-version doit afficher 1.1.0, et /var/lib/miles-data/system/miles-provision.done doit exister.",
        "Vérifier les services : systemctl is-active miles miles-companion rauc miles-ab-health miles-ab-controller miles-ab-auto.timer ; les six doivent être actifs.",
        "Vérifier les réponses HTTP locales : curl -s -o /dev/null -w '%{http_code}\\n' http://127.0.0.1:8080/ et http://127.0.0.1:8787/ doivent renvoyer 200.",
        "Créer le jeton GitHub lecture seule /etc/miles-ab-update/github.token (voir la fiche dédiée) pour que la box puisse recevoir les bundles OTA.",
        "Si ab8 fonctionne correctement, la conserver comme base : les évolutions suivantes (Miles Update 1.0) seront livrées à la fois en ISO (nouvelle installation) et en bundle OTA (mise à jour en ligne des box déjà sous ab8).",
        "En cas de souci de provisioning, consulter sudo journalctl -t miles-ab-setup -b --no-pager et sudo tail -100 /var/log/miles-provision.log."
      ],
      note: "Ne pas lancer une nouvelle version système tant que la box ab8 n’est pas validée (provisionnement + services + Companion).",
      related: ["box-ssh-jeton", "miles-update-1-0", "depannage-envoi"]
    },
    {
      id: "miles-update-1-0",
      category: "Découvrir",
      title: "Miles Update 1.0 (version système 1.2.0, ex-ab9)",
      tags: ["miles", "update", "1.0", "1.2.0", "ab9", "ab8", "prochaine", "version", "nouvelle", "nom", "renommage", "roadmap", "corrections", "ajouts", "fonctionnalites", "iso", "bundle", "raucb", "miles-ab-1.2.0.raucb", "grub", "uefi", "persistance", "parc", "box", "20261219-ab9"],
      summary: "Miles Update 1.0 est la version système 1.2.0 : ISO d’installation ab9 et bundle OTA miles-ab-1.2.0.raucb. Elle corrige le démarrage UEFI (entrée GRUB MILES prioritaire), rend les jetons persistants, ajoute les actions du Parc de box côté Companion et intègre l’application Miles Updates 3.5.5.",
      steps: [
        "Nom officiel : Miles Update 1.0 ; version système 1.2.0 ; ISO ab9 miles-debian13-autoinstall-20261219-ab9.iso (873 791 488 octets, SHA-256 06e92cd4a9eb8fe3fa9c4117950fc63b93d21080840f920340f2a34d6493c1c5) et bundle OTA miles-ab-1.2.0.raucb.",
        "Contenu : version système et application MILES 1.2.0 ; miles-ab-setup crée l’entrée UEFI MILES et la place en premier, convertit /etc/miles-ab-update et /etc/miles-update en liens vers /var/lib/miles-data/system/..., installe miles-backend-box ; miles-provision génère MILES_WEB_AUTH_TOKEN ; le Companion expose POST /api/companion/box/action protégé par control.token ; le contrôleur A/B détecte le slot robustement, refuse d’installer si le slot est inconnu et ajoute auto_now, reboot_now et restart_services.",
        "Application Windows Miles Updates 3.5.5 : fenêtre native Windows (barre de titre, déplacement par la barre du haut, plein écran F11, éléments sélectionnables à la souris), onglet Boxes (cartes des box avec état en ligne/hors ligne, version, slot, OTA, URL locale et ngrok, actualisation automatique toutes les 35 s sans perturber la saisie, actions Vérifier MAJ, Installer MAJ, Forcer MAJ (installation puis redémarrage immédiat), Redémarrer, Redémarrer services, Couper le tunnel, Lancer une mission), sélection multiple avec « Tout sélectionner » et actions groupées (Vérifier/Installer/Forcer la sélection), bouton « Approuver et pousser », poussée automatique du bundle aux box après approbation (redémarrage immédiat si l’installation dure moins de 120 s, sinon 03h00), notifications Windows pour les approbations, mises à jour disponibles/installées et changements d’état des box, formulaire Ajouter/Modifier, jetons chiffrés DPAPI et message « Version déjà à jour » lorsque la box est à jour.",
        "Avant un OTA 1.2.0 depuis ab8 : convertir /etc/miles-ab-update et /etc/miles-update vers /var/lib/miles-data/system/... (sinon le jeton github.token disparaît au changement de slot) ; les nouvelles installations ab9 le font automatiquement.",
        "Diffusion : ISO pour flash USB manuel (Rufus mode DD) ; bundle OTA .raucb via approbation à deux puis téléchargement par la box avec son jeton lecture seule. L’approbation d’une ISO ne flashe jamais la box.",
        "Statut : ISO et bundle approuvés et publiés ; la box physique a été mise à jour en 1.2.0 (slot A, IA locale qwen2.5:3b (cible Bonsai 2 9B à la prochaine mise à jour, repli granite4.2:3b), contrôles OK) ; l’application Windows est en 3.5.5."
      ],
      note: "Ne pas confondre : ISO = flash USB manuel ; bundle OTA = mise à jour en ligne ; application Windows = 3.5.5.",
      related: ["vue-ensemble", "flash-ab8", "maj-box-en-ligne", "maj-logiciel-collegues"]
    },
    {
      id: "depannage-envoi",
      category: "Dépannage",
      title: "Dépannage : envoi bloqué à 89 %, collègue ne voit pas la demande",
      tags: ["bloque", "bloque", "89", "88", "90", "pourcentage", "envoi", "iso", "assemble", "assemblage", "concurrence", "workflow", "pending", "waiting", "collegue", "voit", "pas", "demande", "notification", "redemarrer", "approbation"],
      summary: "Un envoi qui semble bloquer vers 88–90 % correspond souvent à l’assemblage et à la vérification SHA-256 côté GitHub (quelques minutes). Si la demande n’apparaît pas chez le collègue, vérifier que le run est bien en statut waiting et que son jeton appartient au bon compte GitHub.",
      steps: [
        "Pendant l’envoi, la barre passe par « Assemblage et vérification SHA-256 sur GitHub… » (84–90 %) : c’est normal, les parties sont concaténées et vérifiées dans le dépôt privé avant de lancer la demande d’approbation.",
        "Une ancienne demande en attente (ex. ab7) peut bloquer une nouvelle demande si les workflows partagent le même groupe de concurrence : c’était le cas avant le correctif. Les workflows utilisent maintenant un groupe unique par fichier ; on peut annuler une vieille exécution en attente depuis GitHub.",
        "Vérifier l’état du workflow : https://github.com/Miles-corp/Milescorp/actions — l’exécution doit être en waiting avec l’environnement ota-production et une revue en attente.",
        "Côté collègue : ouvrir la dernière version de Miles Updates (3.4.4+), vérifier Réglages (compte GitHub affiché IopjklAd, « dépôt privé OK »), puis Approbations > Actualiser. Depuis la v3.4.1, la demande en attente s’affiche même en lecture seule avec le badge « Téléchargement seul » et le bouton Télécharger reste actif ; l’onglet Mise à jour installe directement les versions suivantes.",
        "Si la demande reste invisible, approuver directement sur GitHub : ouvrir l’exécution en attente puis Review deployments > ota-production > Approve and deploy.",
        "Erreur 403 « Resource not accessible by personal access token » en cliquant Approuver : le jeton fine-grained n’a pas la permission Deployments: Read and write sur Miles-corp/Milescorp. Modifier le jeton (Repository permissions > Deployments > Read and write), l’enregistrer, puis réessayer ; sinon cliquer sur « Ouvrir sur GitHub » dans les détails de la demande et approuver dans le navigateur (Review deployments > ota-production > Approve and deploy).",
        "Ne pas renvoyer l’ISO inutilement : vérifier d’abord la release privée isos et l’état de l’exécution."
      ],
      note: "DripMind ne peut pas approuver sa propre demande (prevent_self_review) : l’approbation doit venir de IopjklAd.",
      related: ["publier-iso", "approuver-demande", "box-ssh-jeton"]
    },
    {
      id: "depannage-app",
      category: "Dépannage",
      title: "Dépannage : installateur Python, plantage au lancement, vidéo",
      tags: ["installateur", "erreur", "python", "traceback", "webview", "powershell", "plantage", "bug", "fermer", "programme", "lancement", "video", "intro", "crash", "windows"],
      summary: "L’erreur Python de l’installateur venait de l’ancien script (traceback import webview sous PowerShell 5.1) : corrigée dans le paquet 3.4.0. Les plantages au lancement étaient liés à la vidéo d’intro dans WebView2 : elle a été retirée, le logiciel démarre sans vidéo.",
      steps: [
        "Erreur install-miles-updates.ps1 avec Traceback / NativeCommandError : utiliser le paquet 3.4.0 ou plus (l’installateur encapsule les appels Python et retombe sur Tkinter si pywebview manque).",
        "Supprimer l’ancien dossier extrait, extraire entièrement le nouveau zip et relancer Installer Miles Updates.cmd.",
        "Si Miles Updates plante ou que Windows demande de fermer le programme au lancement : installer le paquet 3.4.0+ qui ne charge plus aucune vidéo (la lecture vidéo WebView2 au démarrage a été retirée pour la stabilité).",
        "La future intro vidéo ne reviendra qu’après validation d’un rendu photoréaliste et d’une architecture sûre (lecteur natif séparé ou pré-rendu), avec repli silencieux.",
        "Si l’interface devient inutilisable après une longue session (fenêtre figée ou très lente) : fermer Miles Updates puis le relancer (les jetons et le suivi local sont conservés). Depuis la v3.4.4, l’interface interroge le service local toutes les 250 ms avec un délai de sécurité de 4 s et le suivi se réinitialise proprement après une erreur réseau.",
        "Mise à jour qui ferme l’application sans la relancer et version inchangée au redémarrage : bug de lancement du script PowerShell (DETACHED_PROCESS) corrigé dans la v3.4.4. Installer une dernière fois le paquet 3.4.4 ; le journal apply-update.log se trouve dans %LOCALAPPDATA%\\MilesUpdates\\updates\\. Les mises à jour suivantes s’appliquent et relancent l’application automatiquement.",
        "En cas de souci, ouvrir le Journal dans Miles Updates et noter le message exact avant de redémarrer."
      ],
      note: "Le paquet stable actuel pèse environ 360 Ko et ne contient pas de vidéo.",
      related: ["installer-logiciel", "maj-logiciel-collegues", "intro-video"]
    },
    {
      id: "tokens-github",
      category: "Logiciel",
      title: "Jetons GitHub : PC, box et Companion",
      tags: ["jeton", "token", "github", "fine-grained", "permissions", "contents", "actions", "metadata", "dpapi", "box", "lecture", "seule", "status", "companion", "securite"],
      summary: "Trois jetons différents : le jeton personnel du PC (fine-grained, écriture sur les deux dépôts, chiffré DPAPI), le jeton lecture seule de la box pour télécharger les bundles privés, et le jeton status.token pour que Miles Updates interroge l’état réel de la box via le Companion.",
      steps: [
        "Jeton PC (un par fondateur) : https://github.com/settings/personal-access-tokens/new — Resource owner Miles-corp, dépôts Milescorp et miles-iso-private, Contents: Read and write, Actions: Read and write, Deployments: Read and write (sur Milescorp, requis pour approuver une demande), Metadata: Read-only. À coller dans Miles Updates > Réglages.",
        "Jeton box (lecture seule) : même page, dépôt uniquement miles-iso-private, Contents: Read-only. À déposer sur la box dans /etc/miles-ab-update/github.token (0600 root).",
        "Jeton Companion / suivi box : chaîne aléatoire dans /etc/miles-ab-update/status.token (0640 root:miles), à saisir dans Miles Updates > Réglages > Suivi de la box avec l’URL http://<IP_BOX>:8787.",
        "Aucun jeton n’est écrit dans les documents, les journaux ou les messages ; sur le PC il est chiffré par DPAPI Windows."
      ],
      note: "Ne jamais réutiliser le jeton du PC sur la box ni partager un même jeton entre les deux fondateurs.",
      related: ["box-ssh-jeton", "installer-logiciel", "approuver-demande"]
    },
    {
      id: "intro-video",
      category: "Découvrir",
      title: "Intro vidéo : état et direction réaliste",
      tags: ["video", "intro", "animation", "photorealiste", "rendu", "blender", "son", "webview2", "stabilite", "recherche", "documentation"],
      summary: "L’intro vidéo a été retirée temporairement du logiciel pour garantir un lancement stable. La future intro sera réalisée après une phase de recherche documentée (photos réelles de la boîte, rendu photoréaliste, sound design) et intégrée via une architecture sûre (lecteur natif séparé ou pré-rendu), jamais en <video> au lancement WebView2.",
      steps: [
        "État actuel : le logiciel démarre directement sur l’interface, sans vidéo.",
        "Documentation de recherche : docs/design/INTRO_REALISTE_RECHERCHE.md (analyse des photos, sound design, stabilité WebView2, cahier des charges visuel).",
        "Direction visuelle : studio réaliste, boîte bleue fidèle aux photos (aplatie sans logo), médaillon, transition vers le logo UI.",
        "Direction sonore : snap mécanique multicouche, whoosh, nappe Dadd9, mnémonique 4 notes, mastering -14 LUFS / -1 dBTP.",
        "Intégration future : lecteur natif ffplay/mpv lancé avant pywebview avec timeout et repli silencieux, ou pré-rendu WebP/CSS ; pas de vidéo dans la page d’accueil."
      ],
      note: "Ne pas remettre la vidéo dans Miles Updates avant validation du rendu et des tests de stabilité.",
      related: ["depannage-app", "maj-logiciel-collegues"]
    }
  ]
};
