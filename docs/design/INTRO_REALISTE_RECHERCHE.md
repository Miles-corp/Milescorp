# MILES — Recherche pour une intro photoréaliste (vidéo + son)

> **Statut** : document de recherche et de décision — **aucune nouvelle intro n’est intégrée tant que ce document et le prototype validé ne sont pas prêts**. L’application fonctionne actuellement **sans vidéo** (voir § 1).

---

## 1. Décision immédiate : application stable sans vidéo

- Les plantages au lancement (« Windows demande de fermer le programme ») coïncidaient avec la lecture de `miles-intro.mp4` dans WebView2/pywebview.
- Correctif appliqué (commit `769ec0c`) :
  - suppression de l’overlay `<video>` et de toute logique de lecture dans `tools/webui/index.html` et `app.js` ;
  - suppression de l’argument WebView2 `--autoplay-policy=no-user-gesture-required` et retour à une fenêtre `resizable=True` ;
  - paquet `Miles Updates a donner` reconstruit **sans `webui/media`** (347 Ko) ;
  - test de lancement réel WebView2 (2 lancements successifs, page chargée, aucune vidéo) OK ; tests Playwright sans erreur.
- Conséquence : le logiciel est utilisable immédiatement par les deux fondateurs. La vidéo ne reviendra qu’après validation d’une architecture d’intégration sûre (§ 5) et d’un rendu réellement photoréaliste (§ 2–4).

---

## 2. Analyse des photos réelles de la boîte

Photos fournies par l’utilisateur (7 vues, `WhatsApp Image 2026-12-16 at 13.45.32…38`) :

- **Objet** : boîte rectangulaire imprimée en 3D en **bleu roi/cobalt très saturé** (aspect plastique PLA/PETG), dimensions STL **207 × 205 × 64 mm** (corps) + couvercle **184,5 × 193,8 × 20 mm** (emboîté).
- **Finition réelle** : traces d’impression 3D très visibles (stries horizontales sur les parois, lignes diagonales/remplissage sur le dessus, petits défauts de bourrelets aux angles), aspect **satiné-mate** avec reflets doux, pas un plastique lisse et parfait.
- **Couvercle** : plaque encastrée avec un léger rebord/pourtour, rainure de jonction avec le corps. **Logo MILES en relief** : disque circulaire surélevé (~Ø 60 mm, +5 mm) avec M, anneau orbital et point gravés/en relief.
- **Découpes** : deux fentes verticales arrondies gauche/droite, un trou rond en haut, une fente rectangulaire en bas, et une **grande ouverture rectangulaire sur la face avant** (boîtier creux, intérieur visible et sombre).
- **Couleur exacte** : bleu électrique profond (proche `#1a3ce0`–`#2448e8` selon la lumière), avec reflets bleu clair sur les arêtes et ombres bleu foncé.
- **Contexte photo** : bureau réel, lumière ambiante froide, tapis noir ; aucune mise en scène studio dans les photos, mais elles donnent la **matière**, la **couleur** et les **détails** à respecter.

### Conséquences pour le modèle 3D
- Pour l’intro demandée, le **couvercle doit rester plat sans logo en relief** (demande utilisateur : le logo est apporté par le médaillon, pas de superposition). Le script actuel aplatit bien le disque surélevé à z=64 mm et ajoute un capuchon plat : à conserver, mais la surface doit ressembler au **même plastique bleu imprimé** (stries, micro-imperfections, légers reflets) et non à une plaque lisse.
- La boîte réelle est **creuse** avec une ouverture avant béante : le modèle actuel (bloc STL plein + plaque sombre) donne une ouverture noire trop propre ; il faut modéliser un intérieur crédible (parois intérieures, profondeur, éventuelle vitre/acrylique fumée, câbles/PCB flous si visibles).
- Ajouter les **imperfections réelles** : légers bourrelets le long des arêtes, stries de couches irrégulières, très légères variations de teinte/brillance, poussière fine, micro-rayures sur le podium.
- Le médaillon logo doit être un **objet physique distinct** crédible (métal anodisé/brossé, verre/enamel, liseré lumineux) et non un disque plat avec une texture collée.

---

## 3. Pourquoi le rendu v3 ne convainc pas encore (autocritique)

1. **Moteur et éclairage** : EEVEE reste un moteur temps réel ; sans HDRI, sans vraies softboxes, sans profondeur de champ physique ni éclairage indirect riche, la scène garde un aspect « jeu vidéo » même avec des matériaux procéduraux.
2. **Matières** : pas de textures PBR scannées (bois, pierre, métal, feuilles, mur) ; shaders procéduraux trop propres ; feuilles et plantes modélisées de façon trop régulière/symétrique.
3. **Géométrie** : boîte issue d’un STL très simplifié (68 triangles), bords et fentes trop nets ; l’intérieur du boîtier n’existe pas.
4. **Set design** : composition studio encore trop minimale ; le fond et le sol manquent de détails réels (imperfections, reflets, profondeur, poussière, props).
5. **Caméra** : mouvements et mise au point encore trop « démo 3D » ; pas de vraie optique (focale, distorsion, aberrations, halation, grain).
6. **Post-production** : pas d’étalonnage type caméra (AgX/Filmic, courbes, LUT, grain, halation, vignettage) ; le bloom seul ne suffit pas.
7. **Son** : synthèse numpy basique sans Foley réel ni mixage aux normes de diffusion ; manque de matière organique (room tone, réverbération, couches).

---

## 4. Recherche rendu photoréaliste (à consolider)

> Synthèse des recherches web + sous-agents à intégrer ici : moteur de rendu (Cycles GPU vs EEVEE), color management (AgX), éclairage studio/HDRI, matériaux PBR, caméra/optique, set design, post-production, références.

*(section en cours de rédaction — résultats de recherche en attente)*

---

## 5. Recherche sound design — synthèse (rapport complet du sous-agent)

**Direction artistique** : tactile, mécanique, feutré, aéré ; pas de braam/supersaw/riser « stock ». Objet usiné + studio réel, puis respiration tonale en **D majeur add9** (D–A–D–E–F#) et court mnémonique de 4 notes.

**Structure 10 s (à resynchroniser sur les ancres image réelles : impact 5,16 s, détachement 6,67 s, pose logo 9,05–9,28 s)** :
- 0–0,8 s : room tone studio très discret (−48 à −44 dBFS RMS, HP 60 Hz / LP 5 kHz) + queue d'imprimante 3D ;
- 0–8,7 s : drone sub D1/D2 + nappe Dadd9 (voicing ouvert D2–A2–D3–A3–E4–F#4, scies désaccordées ±6 cents, LP 24 dB/oct animé 350 Hz→3,2–5,5 kHz, attaque 1,3 s, release 2,2 s, HP 160 Hz) ;
- 0,9–5,1 s : riser/aspiration (bruit BP 300→2 400 Hz, enveloppe t^2,2, crête juste avant l'impact, reverse-reverb du chime final, duck −4 à −6 dB dans les 120 ms avant l'impact) + Foley de descente ;
- **5,16 s (impact / emboîtement)** : son héros en 6 couches — A transitoire HF (bruit BP 2,2–7,5 kHz, τ ≈ 1 ms), B click métallique (modes inharmoniques 2 840/4 130/5 890/7 420 Hz, τ 45/30/18/10 ms), C corps plastique (bruit BP 600–1 600 Hz τ 22 ms + sinus 420 Hz τ 30 ms), D sub thump (pitch-drop 140→48 Hz, τ 14 ms, décroissance 70 ms, tanh, HP 28 Hz), E 2e verrou (copie pitch ×0,72–0,85 retardée 18 ms, −10 dB), F queue réverb studio 0,4–0,6 s (wet 15–22 %) ; puis sub drop 73→37 Hz et shimmer D6/A6/D7/E7/F#7 ;
- 5,8–6,6 s : pause/respiration (pad refermé à 2,2 kHz, room tone, éventuel ping de verre discret) ;
- **6,67 s (détachement)** : même recette que le snap pitch ×0,72 sans sub, −9 dB ;
- 6,7–9,1 s : whoosh de transfert en 3 couches (air BP 250→3 200→650 Hz, tonale D4→D5 avec Doppler ±3,5 %, rumble 70–160 Hz, pan equal-power −0,65→+0,55, réverb 1,2–1,6 s wet 15–25 %, saturation douce) ;
- **9,1–9,3 s (pose logo)** : tick tactile doux + sub thump 90→44 Hz + accord Dadd9, puis mnémonique 4 notes E5–F#5–A5–D6 (cloche FM, ratio inharmonique 3,5, décroissances 1,4–2,0 s) ; fondu maître 1,2 s, silence numérique sur les 100 dernières ms.

**Synchro** : caler le **transitoire** (début du pic) sur l'image ; une erreur de 10 ms s'entend (Apple) ; en cas de doute, poser le hit légèrement en retard plutôt qu'en avance (ITU-R BT.1359-1). Durée exacte 10,000 s à 48 kHz (480 000 échantillons).

**Mixage / mastering** : WAV 24 bits 48 kHz ; cible web **−14,0 ± 0,5 LUFS intégré, crête vraie ≤ −1,0 dBTP** (Spotify/YouTube), broadcast −23 LUFS (EBU R128) ; AAC-LC 256 kbps (plancher 192) ; sub mono centré < 120 Hz, pad HP 160 Hz, room tone HP 60 Hz, réverb wet HP 250–300 Hz ; limiteur en dernier maillon (GR ≤ 1,5–2,5 dB) ; vérifier `loudnorm` deux passes + `ebur128=peak=true` sur le WAV et sur l'AAC décodé (la crête peut monter de 0,3–1 dB) ; test mono et haut-parleur de téléphone (le snap doit rester lisible via le corps 300–1 800 Hz).

**Outils** : pipeline Python/numpy + scipy (`butter/sosfilt/fftconvolve`), `soundfile`, `pyloudnorm`, éventuellement `pedalboard` ; ou DAW (REAPER évaluation 60 j / Fairlight gratuit / Audacity) + Valhalla Supermassive, TDR Nova, DC1A, Youlean Loudness Meter (gratuits).

**Banques libres** : Freesound (filtrer CC0 / CC BY, éviter CC BY-NC), Pixabay Content License, Mixkit Sound Effects, Zapsplat Basic (attribution obligatoire, MP3), Sonniss GameAudioGDC (royalty-free média, interdit entraînement IA) ; BBC Sound Effects = non commercial sans licence (RemArc). Pour le clic plastique iconique : référence libre Pixabay « Snapping-closed an AirPods case ».

**Erreurs à éviter** : whoosh = simple fade de bruit blanc ; hit trop tôt ; impact qui disparaît sur téléphone (tout dans le sub) ; clic agressif 2–6 kHz sans coupe ; réverb trop longue sans pré-delay ; pad boueux sans HP ou trop désaccordé ; sur-compression / master trop fort ; clics identiques sans variation (générer 3–6 variantes).

**Sources principales** : Apple WWDC17 « Designing Sound » (developer.apple.com/videos/play/wwdc2017/803/), Spotify Loudness normalization, EBU R128, FFmpeg loudnorm/ebur128, Infinite Creation (whooshes/risers/impacts), Violet Recording (whoosh/pad), Gelato Audio (detune/chorus/space), SonusGearFlow (mechanical UI/patches), Freesound/Pixabay licences, Valhalla Supermassive, TDR Nova, DC1A, Youlean, REAPER, DaVinci Fairlight. (Rapport détaillé du sous-agent : structure complète, recettes numpy, tableau de sources.)

---

## 6. Intégration sûre de l’intro dans l’application — synthèse (rapport WebView2)

**Constat** : sans dump ni journal d’événements Windows, aucune cause unique n’est certaine, mais le contexte (lecture au lancement d’un MP4 H.264/AAC 1080p60 dans WebView2) désigne :
1. régressions du runtime **WebView2 Evergreen** (tickets récents 2026 : crashs renderer/GPU + AudioService) ;
2. **décodage H.264 matériel / pilote GPU** (GPU hybride Intel/NVIDIA, 60 i/s) ;
3. **service audio** de WebView2 ;
4. **deadlocks pywebview 6.x** sur le thread GUI (handlers bloquants, `closing`/`before_show`/`before_load`, `destroy()` depuis un worker) — corrigé seulement en pywebview 7, pas en 6.2.1.

`file://` et la politique d’autoplay provoquent normalement un échec de lecture, pas un crash natif. La taille 3–5 Mo n’est pas un problème mémoire.

**Décision recommandée** :
- **Maintenant** : aucune vidéo dans l’application (fait, paquet stable sans `media`).
- **Plus tard** : lecteur **natif séparé ffplay ou mpv** lancé **avant** `webview.start()` (isolation processus : un crash du lecteur ne tue pas l’app, délai max + repli silencieux + option `--no-intro`, arrêt propre du processus enfant). Ne jamais lancer l’intro en parallèle de l’initialisation WebView2.
  - ffplay : `ffplay.exe -hide_banner -loglevel error -nostats -autoexit -fs -noborder -alwaysontop -exitonkeydown -exitonmousedown "intro.mp4"` (décodage logiciel par défaut, pas de `-hwaccel`).
- **Alternative sans binaire externe** : pré-rendu **WebP/Canvas 24–30 i/s** (720–900p, quelques Mo à quelques dizaines de Mo, double tampon, pas de préchargement des 600 images en RAM) + audio WAV séparé via `winsound`, ou animation CSS/SVG.
- **Si `<video>` dans WebView2 est absolument requis** : servir le MP4 par le **serveur HTTP local** de pywebview (jamais `file://`), démarrer **muet** puis unmute sur geste utilisateur, `play().catch(...)`, gérer `error/stalled/abort`, ne pas utiliser `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` (il écrase les arguments pywebview ; flags non supportés en production), définir un **`storage_path`** explicite (`%LOCALAPPDATA%\MILES\webview`) pour conserver les dumps Crashpad. Cela reste moins robuste qu’un lecteur natif.

**Instrumentation à ajouter** : versions (app, Python, pywebview, runtime WebView2), journal fichier, handler `CoreWebView2.ProcessFailed`, événements `shown/loaded/closing/closed`, dumps Crashpad, journal Windows (Event 1000 Application Error / 1001 WER / 1002 Hang / 4101 Display). Méthodes `js_api` courtes et non bloquantes ; jamais d’appel pywebview bloquant dans `closing`/`before_show`/`before_load` en 6.x ; logique métier dans `webview.start(func)` ou worker ; ne pas utiliser `--disable-gpu`, `--no-sandbox` ni `os._exit()` en production.

**Tests de stabilité avant livraison de l’intro** : 50 lancements à froid + 50 à chaud sans vidéo = 0 crash/hang ; avec intro native : fenêtre principale dans le délai, 0 crash ; intro absente/corrompue/lecteur absent/timeout = l’app s’ouvre quand même ; fermeture pendant l’intro sans processus orphelin ; audio absent/Bluetooth/casque sans crash ; test GPU iGPU/dGPU et runtime WebView2 stable/preview.

**Sources** : pywebview docs/architecture/debugging/changelog, issues #1555, #1699, PR #1844, #1888 ; Microsoft WebView2 (browser flags, performance, ProcessFailed, diagnostics page blanche, vidéo, distribution Evergreen/Fixed Version, release notes 148/155/158) ; WebView2Feedback #5571, #5758, #5759, #5777, #5832 ; MDN Autoplay ; ffplay/mpv docs ; Media Foundation.

---

## 7. Plan de production proposé (à valider avant exécution)

1. **Spécification visuelle** : figer la direction (studio réaliste, boîte fidèle aux photos, médaillon, palette, durées, plans).
2. **Assets** : textures PBR libres (Poly Haven / ambientCG), modélisation boîte creuse + détails impression 3D, props studio, médaillon.
3. **Rendu** : prototype 1–2 images clés en Cycles GPU (ou EEVEE amélioré) validé visuellement avant d’engager les 600 images.
4. **Son** : maquette 10 s (Foley + synthèse + mixage), validation à l’écoute, mastering.
5. **Assemblage** : montage/étalonnage (grain, halation, optique) + encodage H.264/AAC.
6. **Intégration** : architecture sûre sans crash WebView2 (probablement lecteur natif séparé ou pré-rendu), test de stabilité répété (10 lancements), repli automatique sans blocage.
7. **Livraison** : paquet fondateurs mis à jour, doc et coordination.
