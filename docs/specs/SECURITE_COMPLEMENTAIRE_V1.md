# Sécurité complémentaire V1 — couches autour de la Porte unique

- **Auteur** : Agent A
- **Date** : 2026-12-24
- **Statut** : proposition documentaire, aucune installation ni modification de la box.
- **Principe** : la **Porte unique + trois cockpits** (`SECURITY_COCKPITS_V1.md`, DEC-073)
  reste le système de défense central. Les outils ci-dessous ne le remplacent pas ;
  ils ajoutent des couches là où elles sont utiles et compatibles avec le local-first.

## 1. Ce qui est conservé tel quel

- Porte unique (SAS) sans secret, sans retour, sans nouvelle sortie réseau.
- Trois cockpits : C1 identification/anti-bot, C2 admin + secret aléatoire, C3 politique
  deny-by-default et circulation des données.
- Comptes locaux, `keyvault`, sessions et forfaits actuels ; aucune dépendance à un
  fournisseur d'identité cloud.

## 2. Outils évalués

| Outil | Rôle | Verdict pour MILES | Condition |
|---|---|---|---|
| **Cloudflare** | Edge, DDoS, WAF, Bot Management, score de risque | **Recommandé** pour le domaine public / Netlify (site vitrine, fonctions publiques) | Domaine personnalisé pointé chez Cloudflare ; règles managées + rate limiting ; ne remplace pas la Porte unique de la box |
| **CrowdSec** | Moteur open-source local + bouncer, signaux collaboratifs | **Recommandé en phase 2** sur la box ou un reverse-proxy dédié | Binaire Go léger ; collecte des logs Companion/tunnel ; partage communautaire désactivable pour la confidentialité ; installation root via OTA validée |
| **BunkerWeb / open-appsec** | WAF open-source (ML / règles) | **Optionnel, hors box** pour l'instant | Trop lourds pour l'Athlon 2 cœurs / 6,7 Go avec Ollama ; à héberger sur un VPS/edge devant le site public si besoin |
| **Arcjet** | SDK Security-as-Code (rate limit, bots, OWASP, prompt injection) | **Optionnel** pour les fonctions Netlify / API publique uniquement | Service SaaS payant (clé + appels sortants) ; incompatible avec une promesse 100 % locale sur la box ; à évaluer juridiquement |
| **Fingerprint** | Empreinte navigateur persistante | **Écarté** | Traceur invasif, contraire au site sans traceur et à la minimisation des données ; coût SaaS |
| **DataDome** | Anti-bot comportemental | **Écarté pour l'instant** | Solution entreprise coûteuse, dépendance externe forte ; Cloudflare + CrowdSec couvrent le besoin actuel |
| **Clerk / Auth0** | Authentification SaaS adaptative, MFA | **Écartés pour la box** | Les comptes doivent rester locaux ; un MFA TOTP local (stdlib) peut être ajouté plus tard dans la Porte unique |

## 3. Plan proposé (sans remplacer la Porte unique)

1. **Phase 0 — local, sans dépendance** : ajouter/renforcer dans le code existant le
   rate limiting des tentatives de connexion et du SAS, la journalisation d'audit des
   échecs, et des en-têtes de sécurité (déjà en place côté Companion à vérifier).
2. **Phase 1 — Edge public** : Cloudflare devant le domaine public (site Netlify) avec
   règles WAF managées, rate limiting et Bot Fight ; la box n'est pas exposée.
3. **Phase 2 — Box** : CrowdSec (moteur + bouncer nftables) installé par OTA après
   validation QEMU, alimenté par les logs du tunnel/Companion ; mode local ou partagé
   selon décision utilisateur.
4. **Phase 3 — si exposition directe** : reverse-proxy BunkerWeb ou open-appsec sur une
   machine séparée devant la box ; jamais à la place des cockpits.

## 4. Contraintes

- Aucune modification de la box physique, de l'ISO ou des bundles sans validation QEMU
  et approbation.
- Aucune donnée personnelle ou clé dans ce document.
- Tailscale ne doit pas être considéré comme un mécanisme d'exposition publique.


## 5. Hébergement hybride Netlify + box (site publié sur Netlify, servi au maximum par la box)

Le mécanisme existe déjà : `src/boxRedirect.ts` sonde `${VITE_BOX_URL}/api/companion/gate`
au chargement ; si la box répond, le navigateur ouvre la **même page** depuis la box
(le site n'est alors plus hébergé par Netlify pour ce visiteur).

### Configuration

1. **Netlify** : définir `VITE_BOX_URL=https://<hôte-public-box>` (HTTPS, sans slash final)
   dans les variables d'environnement du site, à côté de `VITE_PUBLIC_COPY=1`, puis
   redéployer. Ajouter aussi exactement cette origine dans le `connect-src` de la CSP
   (`netlify.toml`) ; les domaines ngrok/trycloudflare sont déjà autorisés.
2. **Box** : `COMPANION_ALLOWED_ORIGINS=https://miles-companion.netlify.app,https://<domaine-public>`
   pour que `/api/companion/gate` et l'API répondent en CORS à l'origine Netlify ;
   conserver la **Porte unique + cockpits** et les cookies `SameSite`/`Secure` existants.
   `COMPANION_CROSS_SITE=1` seulement si le tunnel ne pose pas `X-Forwarded-Proto: https`.
3. **Exposition** : jamais de port ouvert directement sur la box. Utiliser un tunnel
   sortant TLS (Cloudflare Tunnel recommandé, ou ngrok/cloudflared) qui pointe sur
   `127.0.0.1:8787`. Tailscale reste réservé à l'administration, pas aux visiteurs.
4. **Cloudflare devant le domaine public** (option recommandée) : proxy DNS activé,
   WAF managé, rate limiting, Bot Fight ; pour le sous-domaine de la box : Cloudflare
   Access en amont du tunnel peut filtrer les bots **sans remplacer** la Porte unique.
5. **Assets** : la box sert le même `dist/` (`app/interface/companion/dist`) ; conserver
   le service worker limité à la même origine et ne jamais mettre en cache `/api/`.
6. **Contrôles** : depuis Netlify, vérifier que la redirection fonctionne quand la box
   répond et que le site reste utilisable sur Netlify quand elle est hors ligne ; vérifier
   CORS, CSP, certificat TLS, cookies de session et absence de secrets dans le bundle.

### Limites

- La sonde attend 2,5 s maximum ; si la box est lente/hors ligne, le visiteur reste sur
  Netlify (comportement voulu).
- Une page publique doit rester lisible sans compte ; la box ajoute les fonctions locales
  (cockpit, mémoire, contrôle) derrière la Porte unique.
