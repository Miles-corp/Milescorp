# Spécification — IA locale, fournisseurs et abonnement MILES Cloud

- **État :** cadrage produit ; aucun compte fournisseur, paiement ou appel cloud n’a été créé.
- **Auteur :** Agent A
- **Date :** 2026-12-13

## 1. Décisions utilisateur

- Modèle local sur la box en première réponse : Ollama + `qwen3:1.7b`, installé sur la box physique et testé.
- Routage local-first : les questions simples et propositions d’action simples restent locales ; les demandes complexes peuvent être confiées à un fournisseur cloud adapté en qualité, latence et coût.
- L’utilisateur veut un catalogue extensible : Grok/xAI, Gemini, GPT/OpenAI, Claude/Anthropic et autres fournisseurs compatibles.
- Modèle commercial souhaité : hybride, usage local gratuit + abonnement mensuel MILES Cloud géré. Le client paie MILES ; MILES règle le fournisseur.
- Maximum de **trois plans** ; sélectionner des modèles/familles disponibles par cases à cocher ; tarif plancher envisagé : **15,50 €/mois**, variable par palier selon l’usage ; cible annoncée : environ **10 % du prix reste à MILES à l’usage maximal inclus**.
- Une hausse de palier doit demander l’accord du client ; pas de hausse ni de dépassement facturé à son insu.
- Guide fournisseur en un clic souhaité. Le logiciel peut ouvrir la page officielle et guider ; il ne peut pas créer un compte externe, accepter ses conditions ou récupérer une clé sans action humaine.
- En cas d’usage inférieur au quota inclus, le client paie le prix mensuel prévu ; l’usage n’est pas remboursé au token près.

## 2. Situation technique vérifiée

- Box : AMD Athlon PRO 200GE, 2 cœurs / 4 threads, 6,7 GiB RAM, pas de GPU NVIDIA.
- Ollama CPU-only 2.6.4 et Qwen3 1.7B Q4 présents. Première réponse française intégrée ~10,55 s à froid ; après chauffe ~2,8 s pour une réponse simple et ~4 s pour un objet JSON d’action. Le fournisseur local fonctionne dans MILES.
- Fournisseurs explicitement enregistrés dans le code actuel : Groq, OpenAI, Anthropic, Gemini et local. `RemoteProvider` parle le protocole compatible OpenAI ; **Grok/xAI et les fournisseurs génériques ne sont pas encore des options de premier niveau dans la whitelist/configuration UI**. Il faudra ajouter leurs entrées et tests ; l’URL distante personnalisée doit être bornée (HTTPS et hôtes approuvés) pour éviter un SSRF.
- Le Companion box possède déjà `/setup`, page locale de configuration de clés. La clé saisie sur le navigateur via le tunnel ngrok transiterait par le terminateur TLS ngrok : le tunnel ne constitue pas un chiffrement de bout en bout pour les secrets.
- Une vérification réelle a trouvé `/setup` accessible via tunnel parce que le serveur voyait l’agent ngrok comme une connexion loopback. Une règle ngrok bloque maintenant `/setup` à distance ; le correctif serveur et ses tests sont suivis par `TASK-DEV-076`.

## 3. Deux modes distincts

### A. Local (gratuit, première réponse)

- Ollama tourne sur la box ; prompt et réponse restent sur la box.
- Qwen3 1.7B est le premier choix actuel. Il peut traiter les demandes simples et proposer des actions structurées.
- Si Ollama est arrêté, le modèle absent ou les performances insuffisantes, le système annonce l’indisponibilité ; pas de bascule cloud silencieuse.

### B. MILES Cloud (abonnement géré)

- Le client choisit un plan/modèle MILES, **sans saisir de clé fournisseur**.
- Le Companion s’authentifie auprès d’une passerelle MILES par un identifiant box propre, limité et révocable. La box envoie à la passerelle seulement les prompts explicitement autorisés ; celle-ci sélectionne un fournisseur et appelle ses APIs avec les clés de l’entreprise.
- Les clés fournisseur sont détenues par l’entreprise et stockées dans un coffre serveur, jamais dans le navigateur, le PWA, le QR ou le `.env` de chaque box.
- Le client choisit son abonnement MILES et les capacités/modèles permis ; il n’a pas à créer un compte Groq/Gemini/OpenAI/Anthropic ni à gérer leurs factures.
- Cette option est un vrai service cloud : les prompts peuvent être traités par le fournisseur choisi et les métadonnées d’usage transitent par la passerelle. Consentement, politique de confidentialité, suppression, journalisation et conditions des fournisseurs doivent être conçus avant lancement.
- Création des comptes API de l’entreprise : elle nécessite une action humaine fondatrice dans les portails officiels (identité, conditions, moyen de paiement, limites). Le logiciel peut ouvrir le bon portail et guider l’administrateur, mais ne peut pas créer le compte ni récupérer la clé sans action/autorisation du fournisseur.
- L’interface de gestion à deux fondateurs est un **nouveau produit d’administration centrale**, distinct des comptes Companion de chaque box ; aucun écran ni paiement SaaS central n’est encore implémenté.

### C. BYOK (option ultérieure, facultative)

- Le client peut vouloir utiliser sa propre clé. Le formulaire doit rester local à la box tant qu’un échange E2E robuste et une clé publique authentifiée par appairage ne sont pas implémentés.
- **Aucune saisie de clé via le tunnel ngrok pour l’instant.** Un navigateur distant ne doit pas poster une clé en clair à travers un relais TLS.
- Basic Auth et HTTPS protègent l’accès et le transport, mais ne chiffrent pas le corps au-delà du terminateur TLS ngrok. Cette route reste donc bloquée à distance, même avec Basic Auth valide.
- **Proposition d’onboarding E2E distant (à auditer avant implémentation)** :
  1. La box génère une paire de clés ECDH P-256 dédiée au transfert, stocke la clé privée avec accès root seulement et affiche un QR contenant uniquement sa clé publique et son empreinte.
  2. Depuis le Companion, le navigateur scanne/confirme l’empreinte par ce QR (canal hors bande). Il ne fait jamais confiance à une clé publique reçue seulement via le tunnel.
  3. Le navigateur dérive une clé de session avec ECDH + HKDF-SHA-256, chiffre la clé fournisseur avec AES-GCM et envoie uniquement le chiffré, un nonce à usage unique et l’identifiant du fournisseur via l’API TLS.
  4. La box refuse rejeu, expiration, origine non autorisée ou identifiant de fournisseur hors catalogue ; elle déchiffre localement et écrit atomiquement la clé dans le stockage local, sans la renvoyer, journaliser ni placer dans un message d’erreur.
  5. Le Companion invalide l’état sensible du formulaire après envoi et n’affiche que « enregistré »/« échec » ; rotation/révocation de la clé de transfert se fait depuis la box.
- La surface Web, ses dépendances et la protection XSS doivent être auditées : un script injecté dans l’origine de confiance pourrait lire la clé avant chiffrement. Tant que ce protocole et ses tests multi-navigateurs ne sont pas validés, le formulaire local-only reste la seule voie.

## 4. Catalogue et routage

- Catalogue initial prévu : Ollama local ; Groq ; OpenAI/GPT ; Gemini ; Anthropic/Claude ; xAI/Grok ; autres endpoints OpenAI-compatibles après validation d’hôte et de protocole.
- L’utilisateur choisit des modèles/fournisseurs permis par son plan. Le modèle exact, l’état configuré et le coût doivent être affichés avant envoi.
- Le routage ne doit pas appeler tous les fournisseurs en parallèle pour comparer : chaque tentative peut être facturée. Choisir d’abord local pour simple ; pour le complexe, filtrer par capacité et plan, puis optimiser coût/latence à partir de tarifs et mesures explicites.
- Les modèles/actions ne décident pas eux-mêmes de leurs permissions. Toute action appareil reste validée par l’API typée et le registre de capacités.
- Les clés d’entreprise ne sont jamais renvoyées aux box. Les secrets ne vont ni dans les journaux ni dans les messages d’erreur.

## 5. Tarification — cadre provisoire, pas prix publiable

- **Trois plans maximum**, pas des milliers de combinaisons : plan local gratuit, cloud standard, cloud premium. Des cases à cocher permettent de choisir parmi les modèles/fournisseurs autorisés par le plan, dans un budget borné.
- **15,50 €/mois** est le prix plancher envisagé pour le premier abonnement cloud, sans prix final publié à ce stade. Le client paie le prix mensuel de son plan ; le quota et les paliers déterminent le niveau de service, pas une facture au token.
- Les APIs facturent généralement par modèle et par million de tokens, avec tarifs distincts entrée/sortie ; la formule client doit partir des tarifs officiels vérifiés à la date de lancement. « Crédits » est une unité MILES interne, convertie en coût provider mesuré.
- Le routeur calcule, pour chaque tentative, le coût d’entrée/sortie et l’enregistre par client/box/modèle. Les appels parallèles à plusieurs fournisseurs sont interdits par défaut (coûts démultipliés).
- À l’approche du quota : avertir. Au plafond : proposer le plan suivant et son prix ; **aucun upgrade/charge automatique sans accord**. Sans accord, suspendre les appels cloud et continuer en local si autorisé.
- Cible utilisateur : conserver environ **10 % du prix lorsque le quota est pleinement utilisé** ; quand l’usage est plus faible, la marge brute MILES augmente après paiement du coût API réel. Si la cible est une marge brute API seule, le coût API inclus doit rester ≤ 90 % du prix ; les frais de paiement, hébergement, support, TVA/taxes et remboursements réduisent ensuite la marge nette.
- Un tableau de bord client doit montrer plan, période, coût/usage consommé et seuils 70/90/100 %. Côté administrateurs : coûts fournisseur, revenus, marge agrégée, alertes, gestion des plans et révocation, avec audit et rôles fondateurs.
- Paiement (Stripe ou autre), devise (EUR/USD), pays, facturation, remboursements et exigences légales restent à décider ; aucune facturation réelle avant vérification des contrats fournisseurs et validation du modèle économique.

## 6. Assistant d’onboarding

- Le parcours client explique clairement local, MILES Cloud géré et éventuellement BYOK ; pour le plan MILES Cloud, l’utilisateur s’abonne à MILES, pas au fournisseur tiers.
- « Un clic » signifie choisir un plan/modèle MILES et afficher un assistant court ; le client ne crée pas une clé provider. L’interface admin montre un état de connexion sans secret.
- Une page fournisseur admin affiche nom, protocole, capacités, modèles, tarifs source/date, statut et lien officiel. Les fondateurs créent manuellement les comptes d’entreprise et leurs clés.
- Le secret d’entreprise se configure par un administrateur fondateur dans une interface centrale sécurisée (saisie masquée, vault, test de connexion, rotation) ; aucun secret n’est copié à travers le navigateur client.
- Pour BYOK distant, le client doit voir un indicateur E2E ; le chemin reste fermé jusqu’à une conception cryptographique auditée et testée.

### 6.1 Catalogue et pages officielles (liens publics)

| Fournisseur | Clé / console officielle | Usage prévu |
|---|---|---|
| Ollama (local) | `https://ollama.com/library` | Première réponse, actions simples, hors ligne |
| OpenAI | `https://platform.openai.com/api-keys` | Complexe généraliste |
| Anthropic | `https://console.anthropic.com/settings/keys` | Complexe, rédaction longue |
| Google Gemini | `https://aistudio.google.com/app/apikey` | Complexe, multimodal futur |
| xAI / Grok | `https://console.x.ai/` | À ajouter au registre, non disponible aujourd’hui |
| Groq | `https://console.groq.com/keys` | Latence faible, modèles ouverts |

Le logiciel ouvre ces pages et explique quoi copier ; il ne crée pas de compte,
n’accepte pas les conditions et ne récupère jamais la clé à la place de
l’utilisateur. Un endpoint « compatible OpenAI » générique ne sera accepté
qu’après validation d’hôte, de schéma et de certificat.

### 6.2 Assistant guidé (mode local, sans tunnel)

1. Détecter l’état : fournisseur local disponible, clés déjà configurées,
   redémarrage requis.
2. Proposer « Rester local » ou « Ajouter un fournisseur cloud ».
3. Pour un fournisseur cloud, afficher le lien officiel, la procédure de création
   de clé et le format attendu, sans demander de mot de passe de compte.
4. Saisir la clé uniquement sur la page locale de la box (`127.0.0.1`), puis
   écrire atomiquement et proposer le test de connexion et le redémarrage.
5. En cas d’échec, afficher un message générique et journaliser la cause sans la
   clé. Ne jamais réafficher la valeur saisie.
6. Le mode distant chiffré E2E reste désactivé par défaut, avec un libellé
   explicite et une empreinte de clé vérifiable hors bande.

## 7. Questions bloquantes avant facturation et activation

1. Confirmer si les 10 % visés sont la marge brute après facture API ou la marge nette après paiement, hébergement, TVA/taxes et support.
2. Définir le quota/coût API maximum inclus dans le plan d’entrée à 15,50 €/mois et les tarifs des deux paliers supérieurs (3 plans maximum).
3. Créer manuellement les comptes/API d’entreprise nécessaires et valider les conditions commerciales de chaque fournisseur avant d’activer MILES Cloud.
4. Choisir paiement, devise, pays de facturation et traitement des taxes ; faire vérifier l’offre par une personne compétente en droit/comptabilité avant vente.
5. Valider l’écran de consentement qui informe que les prompts cloud quittent la box ; caméras, images et clips restent exclus du routage IA.

