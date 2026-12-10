# Audit MILES — site, box, OTA et exploitation

- **Date** : 2026-12-10
- **Auteur** : Agent A
- **Périmètre** : site Companion (Netlify + box), API Companion, tunnel public, mises à jour OTA, ISO 20261214, sandbox Debian 13, tests automatisés.
- **Méthode** : revue de code, tests unitaires/intégration, Playwright desktop/mobile, Lighthouse mobile, QEMU, injection de fautes OTA.

## Synthèse

Le livrable est fonctionnel : ISO 20261214, OTA signée avec rollback, site mobile testé, tunnel Cloudflare/ngrok pilotable. Les risques restants sont surtout **d'exploitation** (déploiement Netlify, clé de signature, test Cloudflare réel, CI) et de **performance** (LCP 2,63 s).

## Constats prioritaires

| # | Sévérité | Domaine | Constat | Recommandation |
|---|---|---|---|---|
| 1 | **Élevée** | OTA | Le helper root est une surface sensible (téléchargement, extraction, chown, systemctl). Les garde-fous sont bons (socket 0660, `SO_PEERCRED`, signature avant JSON, extraction sûre), mais aucun audit externe/fuzzing. | Audit indépendant du helper, tests de fuzzing sur manifeste/archive, seccomp/AppArmor, revue Agent B. |
| 2 | **Élevée** | Déploiement | Le site Netlify publié est encore l'ancien bundle malgré les pushs ; le pipeline GitHub→Netlify n'est pas vérifié. | Vérifier le build Netlify (logs, branche, `netlify.toml`), ajouter un job CI qui curl le bundle publié et échoue si la version ne correspond pas. |
| 3 | **Élevée** | OTA | La clé privée de signature n'a pas de procédure de sauvegarde/rotation testée ; sa perte bloque toutes les mises à jour. | Sauvegarde hors ligne (gestionnaire de secrets), procédure de rotation avec double clé publique, test de restauration. |
| 4 | **Moyenne** | Tunnel | Le fournisseur Cloudflare est implémenté (wrapper, jeton 0640, ISO) mais **non testé avec un vrai tunnel/token**. | Test réel avec un tunnel Cloudflare et un hostname, vérification HTTPS/CORS/cookies, puis documentation. |
| 5 | **Moyenne** | Performance | LCP mobile 2,63 s (cible 2,5 s), FCP 2,25 s ; CSS principal et Remixicon render-blocking. | CSS critique inline, charger Remixicon en différé, réduire le CSS legacy, HTTP/2, mesure Lighthouse CI. |
| 6 | **Moyenne** | Compatibilité | WebKit iPhone réel non encore rejoué (installation Node/WebKit WSL en cours). | Exécuter Playwright WebKit sur iPhone 13, corriger les écarts Safari, intégrer au CI. |
| 7 | **Moyenne** | OTA | Archive de mise à jour ~24 Mo (assets/images/vidéo inclus), téléchargement complet à chaque version. | Delta updates ou archive séparée pour les assets immuables ; compression Brotli du manifeste. |
| 8 | **Moyenne** | Résilience | Une seule version précédente conservée ; rollback automatique testé mais pas de watchdog après reboot. | Conserver deux versions, ajouter un watchdog qui rollback si `/healthz` échoue après reboot. |
| 9 | **Moyenne** | Qualité | Les tests (120 Companion, 18 Playwright, 8 helper) sont lancés manuellement, pas en CI. | GitHub Actions : `tsc`, Vitest, Playwright, tests Companion, build ISO, contrôle SHA. |
| 10 | **Faible** | Sécurité web | La porte et le login ont une limitation de tentatives, mais pas de rate-limit global par IP sur `/api`. | Ajouter un rate-limit par IP/origine, journaliser les refus, test de charge. |
| 11 | **Faible** | Assets | Remixicon complet (129 Ko), polices multiples, images JPG/WebP dupliquées. | Sous-ensemble d'icônes, `font-display: swap`, supprimer les JPG non utilisés après WebP. |
| 12 | **Faible** | Exploitation | Disque C: saturé pendant les builds/QEMU ; anciennes ISO supprimées. | Build sur volume dédié, rétention des ISO (2 dernières), alerte espace disque. |

## Points forts

- OTA : manifeste signé ECDSA, SHA-256, extraction sans `..`/liens, rollback automatique, timer quotidien, audit.
- Sécurité réseau : CORS limité à l'origine Netlify, cookies contextuels, porte + comptes locaux, aucun secret navigateur.
- Tests : couverture fonctionnelle mobile et desktop, axe 100, cross-origin, injection de fautes, QEMU.
- Documentation : `DEC-039`, `H-025`, `docs/installation/OTA.md`, plan d'exécution.

## Actions rapides (cette semaine)

1. Vérifier/relancer le déploiement Netlify et ajouter un contrôle post-déploiement.
2. Sauvegarder la clé de signature hors ligne et documenter la rotation.
3. Tester un tunnel Cloudflare réel (token + hostname) depuis la box.
4. Rejouer WebKit iPhone et corriger les écarts.
5. Passer le CSS Remixicon en non bloquant ; viser LCP < 2,5 s.

## Roadmap 30/60/90 jours

- **30 j** : CI GitHub Actions, audit indépendant du helper OTA, test Cloudflare réel, WebKit.
- **60 j** : delta updates, watchdog post-reboot, rate-limit API, métriques OTA.
- **90 j** : audit sécurité externe, plan de reprise (clé, ISO, box), tableau de bord de flotte.
