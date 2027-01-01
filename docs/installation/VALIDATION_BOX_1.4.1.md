# Validation de la box MILES 1.4.1 (ab18) — procédure au retour en ligne

Date : 2027-01-01. Box de référence : `miles-box` (Tailscale `100.91.145.90`, port Companion 8787), hors ligne au moment de la rédaction. Aucun secret dans ce document.

## 1. Artefacts de référence
- ISO : `releases/miles-debian13-autoinstall-20270101-ab18.iso`, 901 054 464 o, SHA-256 `8d3d1b35c0536e76083dc99395fd89efdb546545dc8c55884402508b5792117a` (Companion `dist` `ddf392b5…`, Roomba UI/API, `roomba_tools`, thème bleu `/systeme`, `miles-wifi-helper` setup AP).
- Bundle OTA : `releases/updates/miles-ab-1.4.1.raucb`, 1 104 471 412 o, SHA-256 `a35a0f941979bb917cd2b5cfe47fdea20008a4eec783dc8d86a344199c300553` (publié release privée `Miles-corp/miles-iso-private` tag `bundles` + manifeste public `Miles-corp/Milescorp` tag `updates`).
- Rapport : `releases/BUILD-1.4.1-AB18-REPORT.md` ; preuve QEMU : `releases/QEMU-1.4.1-AB18-CHECK.txt`.

## 2. Avant de toucher la box
1. Vérifier qu'elle répond (`http://100.91.145.90:8787` ou Tailscale). Ne rien flasher si elle est déjà sur un slot sain 1.3.1/1.4.0 : préférer l'OTA A/B (bascule de slot + rollback possible).
2. Noter l'état : version système (`/etc/miles-system-version`), slot actif (`rauc status`), marqueurs `/var/lib/miles-data/system/miles-prepare-*.done`, `.env` local, sortie `ollama list`.
3. Attention : si la box a déjà exécuté le **1.4.1 défectueux** avec le marqueur `miles-prepare-1.4.1.done`, le script de préparation ne rejouera pas la migration `.env`. Vérifier `.env` et corriger si besoin :
   - `MILES_PROVIDER=local`
   - `MILES_LOCAL_MODEL=qwen2.5:3b`
   - `MILES_LOCAL_BASE_URL=http://127.0.0.1:11434`
   - `MILES_LOCAL_TIMEOUT=120`
   Puis redémarrer `miles.service`.
4. RAUC refuse de réinstaller la même version 1.4.1 si elle est déjà appliquée : mise à jour manuelle/rsync du Companion ou version 1.4.2 nécessaire dans ce cas.

## 3. Application du bundle corrigé
- Voie auto : au prochain passage de `miles-ab-auto.timer`, la box vérifie le manifeste public signé (maintenant `a35a0f94…`), télécharge le bundle privé depuis `bundles` et l'installe sur le slot inactif. Vérifier la signature, le slot cible et le redémarrage.
- Voie manuelle (si timer inactif ou pas de jeton GitHub) : déposer le bundle sur la box et l'installer avec le mécanisme RAUC/`miles-ab-controller` habituel ; ne jamais écraser le slot actif.

## 4. Vérifications post-mise à jour (box en 1.4.1)
1. **Version et services** :
   ```bash
   cat /etc/miles-system-version          # 1.4.1
   systemctl --failed --no-pager           # aucun service en échec
   systemctl is-active miles miles-companion miles-backend-box miles-api-m048 rauc ollama miles-ab-health miles-ab-auto.timer
   ```
2. **IA locale** :
   ```bash
   cat /var/lib/miles-data/miles/.env      # 4 clés locales, sans afficher de jeton
   curl -s http://127.0.0.1:11434/api/tags  # seul qwen2.5:3b
   ```
3. **Companion** :
   - `curl -s http://127.0.0.1:8787/healthz` → OK.
   - `GET /api/companion/providers` → `mode=local`, `provider=local`, `model=qwen2.5:3b`.
   - Connexion admin sur Companion → `/reseau` : le panneau **Aspirateur Roomba** est présent ; `/systeme` s'affiche en thème bleu MILES.
4. **Test « hello » réel** : dans Companion, ouvrir une conversation et envoyer « hello » ; vérifier une réponse française via `local`/`gratuit` (pas « pas de modèle connecté »). Mesurer le temps de réponse sur CPU natif (la VM QEMU TCG 2 Go n'a pas permis d'attendre la fin du chargement du modèle 3B).
5. **Mises à jour A/B** : vérifier le slot cible, le noyau associé (alias 6.12.122→6.12.123 si première bascule), redémarrage sur le bon slot et `miles-ab-health`.
6. **Roomba** (si le robot est allumé et sur le Wi-Fi 2,4 GHz) : Companion → Réseau → Aspirateur Roomba → « Chercher sur le réseau » ; si absente, suivre le mode configuration HOME+SPOT / DOCK+SPOT proposé par le panneau, puis confirmer avec le mot de passe Wi-Fi (jamais journalisé). Vérifier la bascule AP, le retour Wi-Fi maison et l'état Roomba via les outils `roomba_list`/`roomba_state`.

## 5. Limites connues
- `miles-prepare.sh` ne rejoue pas `rsync` vers `MILES_SITE` si le marqueur `miles-prepare-1.4.1.done` existe déjà ; si le site embarqué manque, copier le `companion/dist` courant vers `MILES_SITE` ou utiliser une version 1.4.2.
- Le firmware ESP32-S3 du dépôt est un client push (bouton GPIO0, LED GPIO2) ; la chaîne `MILES_API` attend un firmware serveur absent du dépôt. `backend.env` et `private.env` sont créés avec des valeurs d'exemple (192.168.1.50) à adapter au matériel réel.
- Le durcissement « frontière cloud message courant » (`DEC-106`, commit `a986313`) est postérieur au bundle publié : il sera dans le prochain build/1.4.2.
