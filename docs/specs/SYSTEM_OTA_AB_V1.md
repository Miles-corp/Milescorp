# Spécification V1 — publication distante et OTA système A/B de MILES

- **État :** architecture validée en principe ; implémentation non commencée.
- **Auteur :** Agent A
- **Date :** 2026-12-13
- **Décision liée :** `DEC-043`
- **Tâche :** `TASK-DEV-079`
- **Migration initiale :** préserver l’état existant (choix utilisateur), après
  sauvegarde chiffrée et restauration vérifiée.

## 1. Objectif et portée

Permettre de poursuivre la préparation/publication de MILES depuis n’importe
quel réseau Internet et, à terme, d’installer une nouvelle image Debian complète
sur une box sans intervention locale à chaque version, avec une bascule A/B et
un retour automatique à la version précédente si le nouveau système ne démarre
pas correctement.

Le parcours demandé est **télécharger/préparer, puis confirmer** : aucune
installation du système et aucun redémarrage ne sont déclenchés sans confirmation
explicite d’un administrateur.

Deux fonctions différentes sont visées :

1. **Construire et publier à distance** une ISO d’installation ou une image OTA
   depuis un workflow protégé du dépôt.
2. **Mettre à jour à distance une box déjà installée** en écrivant seulement
   dans son slot système inactif, puis en basculant au redémarrage confirmé.

## 2. État de départ observé

- La box physique fonctionne sous Debian 13 ; racine `/dev/nvme0n1p5`, ext4,
  environ 103 Go, montée comme unique `/`.
- Le disque GPT comprend actuellement une ESP d’environ 487 Mo, une partition
  BIOS GRUB de 1 Mo, `/boot` ext4 d’environ 488 Mo, un swap d’environ 15 Go et
  une seule racine. Il n’existe ni slot A/B, ni partition de données séparée.
- L’OTA actuelle vérifie un manifeste ECDSA et une archive SHA-256, mais met à
  jour `/opt/Milescorp` (l’application) et un petit correctif système en
  allowlist. Elle **ne remplace pas Debian**.
- Le tunnel HTTPS existant permet déjà l’accès distant au Companion lorsque la
  box et son tunnel sont en ligne. L’OTA doit fonctionner par connexions HTTPS
  sortantes de la box ; elle ne doit pas nécessiter de port entrant.
- Le workflow de publication applicative actuel consomme une ISO/tag déjà
  publié ; il ne constitue pas encore une chaîne complète de construction
  distante et de test d’une image OS A/B.

## 3. Cible fonctionnelle

### Publication depuis le dépôt

1. Un administrateur déclenche un workflow protégé depuis GitHub Actions, depuis
   chez lui ou tout autre accès Internet.
2. Le workflow construit l’ISO/image depuis une révision identifiée ; la version,
   l’architecture, le canal, les notes et les empreintes sont enregistrés.
3. La CI valide la signature, les partitions et le démarrage sans interaction
   dans des tests virtuels UEFI et BIOS avant de rendre l’artefact disponible.
4. L’artefact de production est publié uniquement après réussite des contrôles
   et approbation de publication. Les clés privées de signature restent dans un
   environnement/secrets de publication protégé, jamais dans le dépôt, l’ISO
   ou la box.
5. Une ISO destinée à une nouvelle installation et une image OTA destinée à une
   box A/B sont des artefacts distincts, nommés et signés séparément.

### Côté box

1. Un contrôle périodique vérifie un manifeste signé et propose la version.
2. La box télécharge automatiquement l’image en arrière-plan sur une connexion
   HTTPS sortante, puis vérifie signature, empreinte, version, architecture et
   taille. Elle la garde en zone temporaire sûre ; le système actif reste intact.
3. Une prévisualisation admin indique version courante/cible, notes, espace
   nécessaire et résultat des vérifications, puis demande explicitement
   confirmation pour installer sur le slot inactif et redémarrer.
4. Après confirmation, l’image est écrite et vérifiée dans le **slot inactif**,
   puis un prochain démarrage unique le cible. Aucun redémarrage ne se produit
   sans confirmation.
5. Au premier démarrage, un garde-fou borne le nombre de tentatives. Le système
   marque le slot comme valide uniquement après un contrôle de santé défini
   (boot terminé, stockage monté, services MILES essentiels et Companion sains).
6. Si le contrôle échoue, si le système ne marque pas le slot comme valide ou
   si l’alimentation est interrompue pendant la préparation, le démarrage revient
   à l’ancien slot. Les données persistantes restent hors des images système.
7. L’interface montre le statut réel : disponible, téléchargement, prêt à
   confirmer, redémarrage demandé, validation en cours, réussi ou revenu à la
   version précédente.

## 4. Architecture retenue pour le prototype

- **RAUC** pour les bundles signés, la sélection du slot inactif, l’état de slot
  et l’intégration bootloader ; backend **GRUB** pour conserver BIOS legacy et
  UEFI sur le PC x86_64.
- Deux partitions racine ext4 A/B indépendantes, chacune avec son propre noyau,
  initramfs et `/boot`. Le bundle met à jour la racine inactive ; il ne remplace
  pas l’ESP ni le chargeur d’amorçage.
- Partition EFI partagée contenant le binaire GRUB, sa configuration de slots et
  `grubenv` partagé. La zone BIOS-GRUB GPT reste installée pour le démarrage BIOS.
- Le GRUB A/B de RAUC utilise les états `A_OK`, `A_TRY`, `B_OK`, `B_TRY` et
  `ORDER`; le backend GRUB amont documente une tentative d’amorçage par slot
  activé. Le premier démarrage est validé par un service de santé MILES qui
  appelle `rauc status mark-good`; en cas d’échec détecté après démarrage de
  systemd, il marque le slot mauvais et redémarre vers le slot précédent.
- Partition de données persistantes distincte des slots : configuration et
  secrets de box, données Companion, journaux utiles, identité/appairage, et
  données locales à migrer explicitement (dont le modèle Ollama si retenu).
  Les chemins `/opt/Milescorp/data`, `.env`, les données de tunnel et les clés
  SSH de box pointent vers cette partition ; les images communes ne contiennent
  aucune identité ni aucun secret individuel.
- L’OTA n’écrit jamais dans le slot actif. Les téléchargements utilisent un
  fichier temporaire, une validation complète et une bascule atomique.
- Le slot cible est toujours identifié par `PARTLABEL`/`PARTUUID`, jamais par un
  `/dev/sdX` supposé. Les noms GPT sont attribués une fois durant le premier
  démarrage et le statut RAUC est stocké sur l’ESP, hors des racines remplaçables.
- Les mises à jour régulières ne remplacent pas le chargeur d’amorçage. Toute
  évolution du bootloader ou du schéma de partitions exige une procédure
  séparée, une ISO de récupération et un consentement explicite.

## 5. Migration initiale et récupération

La box installée ne peut pas acquérir deux slots par une simple OTA : son
partitionnement est monolithique. L’activation de l’A/B demandera une
réinstallation/migration contrôlée depuis une ISO compatible.

L’utilisateur choisit de préserver les comptes Companion, l’identité et
l’appairage de la box, la configuration du tunnel ainsi que Ollama/Qwen3.
Cette préférence ne vaut pas autorisation d’effacer le disque : l’installation
physique reste une action séparée qui exigera une sauvegarde validée et une
confirmation finale.

Avant migration :

- mesurer l’occupation réelle de `/`, les données Companion/Ollama, les
  configurations de tunnel et les espaces libres ;
- produire une sauvegarde chiffrée hors de la box, vérifier son empreinte et
  effectuer un test de restauration sur une cible virtuelle ;
- fournir une clé/ISO de récupération et la procédure de retour à l’installation
  antérieure ;
- préserver les permissions et secrets lors de la restauration ; ne jamais
  embarquer la sauvegarde, le `.env`, les clés ou les jetons de box dans l’ISO,
  un artefact public ou les journaux CI ;
- vérifier le disque cible et obtenir une confirmation humaine juste avant tout
  effacement ; ne jamais déduire le disque cible par défaut en mode récupération ;
- migrer uniquement les données explicitement listées ; ne pas recopier des
  fichiers temporaires, caches ou secrets dans les journaux/artefacts publics.

Le plan de partitions et ses tailles ne sont pas figés ici : ils doivent être
calculés à partir de l’occupation réelle et du modèle de disque. Le système doit
refuser l’installation si deux slots utilisables, les données persistantes, la
zone de récupération et l’espace de mise à jour ne peuvent pas coexister sans
réduire silencieusement les données.

## 6. Sécurité et limites

- Manifeste signé vérifié avant parsing ; SHA-256 de l’image vérifié avant toute
  écriture ; version/canal/architecture strictement validés ; pas de downgrade
  par défaut.
- Clé privée uniquement dans un environnement de publication protégé avec
  approbation ; clé publique de vérification embarquée dans l’image installée.
- TLS protège le transport ; la signature protège l’authenticité même si le
  miroir ou le tunnel est compromis. Aucun secret de box ni donnée utilisateur
  n’est inclus dans les artefacts communs.
- Le helper privilégié reste minimal, indépendant du compte `miles`, avec une
  API bornée ; le Companion ne reçoit jamais de privilège root direct.
- Aucune commande arbitraire, script fourni par le serveur ou archive non
  signée n’est exécutée sur la box.
- Le retour A/B couvre la partition système, pas une mise à jour incompatible
  des données utilisateur. Les migrations de schéma doivent être rétrocompatibles
  ou disposer d’une sauvegarde transactionnelle restaurable.
- Une panne réseau laisse le système courant intact. Une panne matérielle ou la
  corruption simultanée des deux slots/du chargeur nécessite une intervention
  physique avec média de récupération ; l’OTA ne promet pas de réparer ce cas.

## 7. Politique de téléchargement et installation

- Vérification de disponibilité périodique, sans installation automatique.
- Téléchargement et vérification de l’artefact en arrière-plan, sans modifier
  les slots ; notification à l’administrateur lorsque la version est prête.
- Confirmation explicite avant écriture du slot inactif et redémarrage.
- Pas de facturation, de changement d’accès/tunnel ou d’effacement de données
  induit implicitement par une mise à jour système.
- En l’absence de confirmation, l’image préparée peut rester en attente ou être
  supprimée selon la politique d’espace ; le système actif ne change pas.

## 8. Plan de validation obligatoire

### CI et construction

- Build propre à partir d’un commit/tag fixé ; aucun secret dans l’artefact.
- Signature correcte, manifeste altéré, image altérée, version rétrograde,
  mauvaise architecture et taille incohérente : tous les cas invalides sont
  refusés avant écriture.
- Démarrage ISO en VM QEMU UEFI et BIOS, interface d’installation et choix du
  disque vérifiés ; installation de test sur disque virtuel uniquement.

### Mises à jour A/B en VM

- A vers B et B vers A ; préparation ne modifie pas le slot actif.
- Coupure simulée pendant téléchargement, validation, écriture et avant reboot :
  l’ancien slot reste démarrable.
- Nouveau système sain : version cible marquée valide, ancien slot conservé.
- Boot cassé, health check en échec ou validation expirée : rollback vérifié.
- Persistance des données et configuration ; restauration de sauvegarde.
- Tests sur disques virtuels de tailles limites et espace insuffisant.
- Chaque résultat inclut commandes, versions, empreintes et logs expurgés.

### Déploiement physique

Aucune installation physique avant réussite documentée des essais virtuels,
sauvegarde restaurable, clé de récupération, procédure de retour et confirmation
explicite de l’utilisateur. Le premier passage A/B est une migration planifiée,
pas une commande lancée sur le tunnel.

## 9. Éléments restant à décider après prototype

1. Taille minimum des disques et espace minimum réservé aux données persistantes.
2. Délai du contrôle de santé et politique de remise en service d’un slot défaillant.
3. Rétention des bundles téléchargés et durée de conservation des artefacts.
4. Emplacement et méthode de sauvegarde chiffrée pour les migrations.
5. Qui peut approuver une publication de production et une migration physique.

**Compatibilité confirmée :** la nouvelle ISO doit prendre en charge BIOS legacy
et UEFI ; les tests QEMU doivent couvrir les deux.

## 10. État d’implémentation

- L’accès Companion à distance et le canal OTA applicatif existent déjà.
- Le canal de correctif système actuellement présent est limité à des fichiers
  clavier en allowlist ; ce n’est pas l’OTA A/B décrite ici.
- Aucun slot A/B n’est présent sur la box physique observée.
- Aucun repartitionnement, téléchargement d’image OS, flash ni redémarrage n’a
  été effectué dans le cadre de cette tâche.
