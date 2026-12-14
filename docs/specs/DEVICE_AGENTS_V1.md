# Spécification V1 — agents d’appareils MILES

- **État :** périmètre V1 validé ; aucun agent d’appareil n’est encore implémenté.
- **Auteur :** Agent A
- **Date :** 2026-12-13
- **Décisions utilisateur recueillies :** Android + Windows ; Android 16 minimum, Windows 11 minimum ; accès distant via le tunnel HTTPS ; permissions accordées par catégorie ; voix push-to-talk, fournisseur cloud autorisé après consentement ; local Ollama/Qwen3 d’abord, cloud MILES optionnel pour les demandes complexes.

## 1. Objectif

Depuis le centre de contrôle Miles Companion, l’utilisateur adresse une demande textuelle à MILES. MILES peut répondre ou proposer une action typée destinée à un appareil explicitement appairé et autorisé. Première démonstration visée :

> « Ouvre Bing sur mon téléphone. »

L’agent Android ouvre l’application Bing si elle est installée ; sinon, il ouvre `https://www.bing.com` dans le navigateur par défaut. L’agent Windows peut ouvrir la même URL dans le navigateur par défaut.

## 2. Plateformes retenues

| Plateforme | Minimum | Forme proposée | Exécution |
|---|---:|---|---|
| Android | Android 16 | Application native signée + service au premier plan quand le contrôle distant est activé | Utilisateur connecté, permissions Android visibles et révocables |
| Windows | Windows 11 | Agent de zone de notification dans la session de l’utilisateur | Privilèges de l’utilisateur courant ; aucune élévation UAC permanente |

Le PWA existant reste l’interface de contrôle. **Un PWA seul ne peut pas lancer une autre application sur un téléphone ni recevoir de façon fiable des commandes en arrière-plan** : l’agent natif est nécessaire.

Le routeur IA utilise Ollama/Qwen3 localement pour les demandes simples et la préparation d’actions ; les demandes complexes peuvent utiliser MILES Cloud si le compte a un abonnement actif et si l’utilisateur a accepté le transfert du prompt. Le catalogue cible est extensible : Grok/xAI, Gemini, GPT/OpenAI, Claude/Anthropic et endpoints compatibles OpenAI après validation. Leur disponibilité effective dépend du registre d’adaptateurs et du plan (`docs/specs/AI_PROVIDER_ROUTING_V1.md`).

## 3. Parcours utilisateur

1. L’utilisateur ouvre le Companion et sélectionne « Ajouter un appareil ».
2. L’appareil se jumelle avec la box via un code/QR à usage unique ; la box affiche le nom et le type détecté et demande confirmation.
3. Le propriétaire autorise des catégories d’actions pour cet appareil. Toutes les catégories sont refusées par défaut.
4. L’agent établit une connexion sortante TLS vers la box via son URL HTTPS. Aucun port entrant n’est ouvert sur le téléphone ou le PC.
5. L’utilisateur écrit une demande dans le chat MILES. L’IA répond ou produit une proposition structurée, par exemple `open_url(device_id, "https://www.bing.com")`.
6. La box vérifie l’identité, la propriété, la permission de catégorie, l’URL et l’état de l’appareil avant d’envoyer la commande.
7. L’agent exécute uniquement l’action reconnue, puis renvoie un résultat borné (« ouvert », « appareil hors ligne », « permission manquante »).
8. Les appareils, permissions et jumelages sont consultables et révocables depuis le Companion.

## 4. Catégories initiales

Les catégories approuvées pour le cadrage V1 sont :

1. **Ouvrir des URLs** — `https:` uniquement au départ ; `http:` seulement pour des adresses locales expressément autorisées. Refuser `javascript:`, `file:`, `data:`, schémas inconnus, URL avec identifiants intégrés et destinations hors politique.
2. **Lancer des applications autorisées** — identifiants d’applications explicitement sélectionnés dans l’interface de jumelage ; aucune commande, aucun nom d’application transmis librement au shell.
3. **Notifications** — notifications MILES vers l’appareil ; pas de secret ni de contenu sensible dans une notification par défaut.

Chaque autorisation est **par compte, par appareil et par catégorie**, accordée à l’appairage ou depuis les réglages, montrée à l’utilisateur, journalisée et révocable. Un appareil ou une catégorie non autorisée refuse l’action. Une action qui sort de la liste de capacités demande une nouvelle autorisation.

## 5. Frontières de sécurité — non négociables

- **Aucun contournement du verrouillage**, code PIN, biométrie ou écran de connexion. MILES ne déverrouille ni Android ni Windows. Appareil verrouillé : l’action est mise en attente ou refusée ; l’utilisateur déverrouille lui-même.
- Aucun shell, PowerShell, ADB, clavier/souris virtuels, injection de frappe, exécution de code, élévation de privilèges, désactivation de protection ou contrôle générique d’écran.
- L’IA ne choisit pas elle-même une permission et ne peut pas modifier la liste d’applications autorisées. Elle ne produit qu’un objet d’action structuré que le serveur valide.
- Le navigateur/PWA n’accède jamais directement aux identifiants Basic Auth, clés de fournisseur, secrets ngrok ou jetons d’appareil.
- En mode local/BYOK, les clés restent sur la box et le modèle distant reçoit le texte de la demande. En mode MILES Cloud géré, les clés fournisseurs de l’entreprise restent dans la passerelle ; les prompts choisis quittent la box après consentement.
- L’ouverture de `/setup` via le tunnel reste interdite : Basic Auth ne protège pas de l’inspection du corps au terminateur TLS. Une saisie distante BYOK ne sera possible qu’après protocole E2E avec clé publique de box authentifiée hors bande, protection anti-rejeu et audit XSS ; détails dans `AI_PROVIDER_ROUTING_V1.md`.
- Le tunnel HTTPS ngrok actuel ajoute Basic Auth ; la box exige ensuite son code de porte et le compte local. L’agent reçoit un jeton **propre à l’appareil**, révocable, stocké dans Android Keystore ou Windows DPAPI.
- Le canal agent doit avoir un scope distinct et minimal : il ne réutilise ni cookie administrateur ni session de navigateur. Les requêtes signées/jetons sont limités à `next`, `ack`, présence et résultat d’action.
- Journal d’audit sur la box : compte, appareil, catégorie, action normalisée, heure, résultat. Pas de mot de passe, clé, audio brut ou jeton dans le journal.
- Limitation de débit, expiration de jumelage, non-réutilisation du code, révocation, protection contre rejeu et fermeture propre d’une session expirée sont des critères de livraison.

### Tunnel et authentification

Le ngrok Basic Auth actuel protège le site et l’API ; ses identifiants ne sont pas inclus dans le binaire agent ni dans le QR. **Avant de bâtir les agents**, l’API dédiée devra soit accepter des jetons d’appareil à scope limité sur une route explicitement exclue du Basic Auth par une Traffic Policy ngrok validée, soit définir une autre solution de transport équivalente. Ne pas supprimer le Basic Auth global ni exposer une route d’agent sans authentification pendant cette migration.

La page ngrok gratuite affiche un interstitiel de confiance sur chaque nouveau navigateur. Ce n’est pas une erreur TLS. La suppression de cet interstitiel n’est pas un critère V1 (elle peut demander un forfait/domaine différent).

## 6. Architecture proposée

- **Box / Companion :** registre des appareils et capacités, jumelage, permissions, audit, file de commandes bornée, client MILES/LLM, validation des résultats.
- **Agent Android :** application native avec permissions Android demandées au moment utile ; `ACTION_VIEW` pour un URL validé ; service au premier plan uniquement quand l’utilisateur active le contrôle à distance ; aucune écoute permanente du micro.
- **Agent Windows :** processus de session utilisateur/tray ; `ShellExecute` d’une URL validée ou lancement d’un AppUserModelId/exécutable préenregistré ; aucun service SYSTEM ni argument arbitraire.
- **Transport V1 :** connexion sortante HTTPS/WebSocket ou long-polling de l’agent vers la box. Le transport et ses règles d’auth doivent fonctionner derrière le tunnel actuel sans ouvrir de port entrant sur les appareils.
- **IA :** réponse texte d’abord ; les propositions d’action utilisent un schéma fermé (nom d’action, appareil, paramètres typés, résumé utilisateur, identifiant anti-rejeu). L’orchestrateur de missions existant ne gagne aucun privilège par ce canal.
- **Présence :** état en ligne / hors ligne, dernière activité ; aucune géolocalisation ou collecte de contenu d’écran.

## 7. Voix — phase suivante, consentement explicite

- Bouton « Parler » (push-to-talk) uniquement ; aucun mot déclencheur/écoute permanente en V1.
- Indicateur visible pendant l’enregistrement ; arrêt explicite ; durée maximale et suppression de l’audio brut après transcription.
- Le traitement local est préférable lorsqu’il est disponible. Un fournisseur cloud peut être utilisé seulement après activation explicite de la fonction et affichage clair du fournisseur avant le premier envoi audio. L’utilisateur peut désactiver la voix cloud.
- La sortie vocale est lue sur l’appareil demandeur ; contrôle volume/arrêt fourni.
- La voix ne change pas les règles d’action : une commande reconnue suit le même schéma, la même allowlist et les mêmes permissions que le texte.

## 8. Plan de livraison

1. **Cadrage (présente tâche)** : valider cette spécification et la politique ngrok/API agent.
2. **Fondations box** : schéma du registre agent, jetons individuels, jumelage à usage unique, révocation, permissions par catégorie, audit, API dédiée et tests de sécurité. Aucun lancement d’application encore.
3. **Prototype texte Android + Windows** : uniquement URL web (`https://www.bing.com`) et accusé de réception ; agents en session utilisateur ; démo et tests sur les appareils réels.
4. **Liste d’applications autorisées + notifications** : permissions OS séparées, tests de révocation et d’appareil hors ligne.
5. **Voix push-to-talk** : STT/TTS local ou cloud avec consentement explicite.

Pas de déploiement sur la box de production ni d’OTA avant tests de sécurité et validation utilisateur de chaque jalon.

## 9. Critères d’acceptation V1

- Jumelage d’un Android 16+ et d’un Windows 11+ réels ; appareils listés avec noms choisis par l’utilisateur.
- Appairage et jeton révocables ; un ancien jeton est refusé immédiatement après révocation.
- Depuis le chat, « ouvre Bing sur mon téléphone » génère une proposition bornée et ouvre Bing/le navigateur seulement sur le téléphone choisi, déjà déverrouillé et online.
- Une URL invalide, un appareil inconnu/hors ligne, une catégorie non autorisée ou un payload forgé est refusé ; aucun shell n’est invoqué.
- Les permissions sont distinctes par appareil et catégorie ; l’utilisateur peut les retirer depuis le Companion.
- Les secrets (Basic Auth, jeton agent, clés IA) ne figurent ni dans les bundles web, ni dans les QR publics, ni dans l’historique/logs.
- Pas de navigation, frappe ou déverrouillage à l’insu de l’utilisateur ; pas de microphone ouvert sans push-to-talk visible.
- Les actions fonctionnent en Wi-Fi local et via le tunnel HTTPS depuis un réseau extérieur ; tunnel arrêté = message hors ligne sans basculement vers une cible inconnue.
- Tests automatiques de validation/auth/rejeu/révocation et essais Android/Windows réels avant mise en production.

## 10. Décisions confirmées et limites à garder

1. Premier cas d’usage : ouvrir l’application Bing si installée, sinon `https://www.bing.com` dans le navigateur par défaut.
2. Les catégories URL, apps autorisées et notifications sont accordées par appareil ; l’utilisateur peut les révoquer. Aucune action hors catégorie n’est acceptée.
3. Android 16+ et Windows 11+ sont les planchers assumés ; agents natifs Android et Windows sont dans le périmètre.
4. Les commandes ne contournent jamais le verrouillage : l’utilisateur déverrouille manuellement l’appareil.
5. Voix push-to-talk ; un fournisseur cloud vocal ne reçoit pas d’audio avant activation et consentement explicites.
6. Qwen3/Ollama est le premier routeur local ; MILES Cloud est optionnel pour le complexe. Les coûts, tiers et données transmises sont décrits dans `AI_PROVIDER_ROUTING_V1.md`.

