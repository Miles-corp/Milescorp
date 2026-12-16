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

## 4. Recherche rendu photoréaliste — synthèse (rapport complet du sous-agent)

**Verdict** : le look « CG/cartoon » vient d’abord du moteur (EEVEE + view transform **Standard** qui coupe les hautes lumières et sature à mort), d’un éclairage plat sans vraie GI/réflexions et de surfaces trop propres. Le passage à **Cycles GPU (OptiX) + AgX ou Khronos PBR Neutral + éclairage softbox hiérarchisé** résout l’essentiel de l’écart.

### 4.1 Moteur et budget de rendu (RTX 3050 Ti 4 Go)
- **Préviz en EEVEE 5.3** (rapide, 1–3 s/image) mais **final en Cycles GPU OptiX** : la scène cumule sol brillant, verre/acrylique, feuilles translucides et volume — les points faibles d’EEVEE (effets screen-space, un seul événement de réfraction, volume en diffusion simple).
- **Réglages Cycles** : 96–128 échantillons adaptatifs (seuil 0,02–0,04), **OpenImageDenoise** (Albedo + Normal, Balanced/High), Seed animée, Blue-Noise ; bounces 8 / diffus 3 / glossy 4 / transmission 8 / volume 1 / transparent 8 ; caustiques off ; clamp indirect 10 ; Filter Glossy 1,0 ; **tuiles 1024** (512 si OOM) ; Texture Cache 5.2+ ; textures ≤ 2K (4K seulement boîte/logo).
- **Temps estimé** : 10–20 s/image en 1080p → **1 h 40 – 3 h 20 pour 600 images** (+10 %), à confirmer par un **test de 3 images clés** (plan large, plan héros, transition) et mesure VRAM (< 3,2 Go). Sortie en **séquence PNG 16 bits**, jamais MP4 direct.
- Si le final reste en EEVEE : 64–128 TAA, raytracing Screen-Trace 1:1, Fast GI, sondes Volume/Plane/Sphere rebakées, overscan, volumetric shadows.

### 4.2 Color management et raccord UI
- Rendu 3D : **AgX** (cinéma, rolloff des highlights) ou **Khronos PBR Neutral** (fidélité couleur produit, à tester en priorité pour le bleu de marque) ; **jamais Standard pour la 3D**. Display sRGB, Look Medium High Contrast ou Base Contrast, exposition réglée dans le color management.
- **Raccord UI** : ne pas chercher à faire correspondre un hex UI à travers AgX. Rendre le 3D sur **fond transparent RGBA** ou terminer par un **flash lumineux du médaillon**, puis composer en **sRGB pur** (Blender VSE/Compositor, Resolve ou FFmpeg) avec le fond `#050912` et le logo UI exacts ; prévoir ~10–12 images de recouvrement (0,2 s).
- Textures : Base Color en sRGB ; Roughness/Metallic/Normal/Bump/Height en **Non-Color**.

### 4.3 Éclairage studio
- **Key** softbox 90×60 cm, 5600 K, 35–45° à gauche, 1,1–1,4 m (~200 W à l’échelle 1) ; **Fill** 120×80 cm à 30–40 % (6000–6500 K) ; **Rim strip** 30×120 cm à 80–100 % derrière ; **Top** 60×60 cm à 25–35 % ; **Fond/wash** 1–2 areas pour le cyclorama ; **HDRI** Poly Haven `studio_small_08` (ou `monochrome_studio_02/03/04`, `white_studio_03`, `cyclorama_hard_light`) en 4K EXR, strength 0,15–0,35, rotation Z pour orienter les reflets.
- **Light linking** : rim → boîte + médaillon seulement ; key → exclure le fond ; spill médaillon → podium/boîte ; fond → cyclorama/claustra. Light Tree activé.
- Températures : contraste léger 300–700 K, pas de split orange/bleu caricatural. Le reflet des softbox sur la boîte, le podium et l’acrylique est le vrai marqueur « photo ».
- **Volume** : en Cycles, cube **Principled Volume** très peu dense (0,003–0,012, anisotropie 0,4–0,6, volume bounces 1) + **vrai spot** motivé + quelques particules ; supprimer les cônes émissifs semi-transparents actuels (signature « fake 3D »).

### 4.4 Matériaux PBR et imperfections
- **PLA bleu imprimé 3D** : same material body/lid, teinte cible mesurée sur photos ≈ `#0C45EC` (H 225–232°, S ≥ 85 %, V ≥ 80 %, ombres vers `#1C2CD7`) ; roughness 0,24–0,55 modulée, coat 0,05–0,12 max, IOR 1,46, SSS 0,05–0,15 ; **stries de couches 0,2 mm** (bump 0,15–0,35, parois verticales seulement), **infill diagonal ±45°** sur le dessus (pas 0,8–1,2 mm), warp 0,15–0,3 mm, blanchiment de tension sur arêtes/cadre/fentes, poussière dans les creux, micro-rayures, Z-seam.
- **Aluminium brossé/anodisé** : metallic 1, roughness 0,25–0,42, anisotropie 0,4–0,7, bump brossage léger, smudges.
- **Verre/acrylique fumé** : transmission 1, IOR 1,49–1,52, roughness 0–0,04, dispersion 0–0,01, smudges, chanfreins ; ombres transparentes via Light Path.
- **Bois** : textures scannées (Poly Haven/ambientCG) + variation par latte ; **pierre/céramique** : roughness 0,12–0,25 + coat ou version mate ; **sol résine** : roughness variable 0,18–0,35 + coat 0,3–0,8 + traces de pas/poussière ; **feuilles** : textures scannées, Thin Wall + SSS/translucide 15–35 %, nervures, variation par feuille.
- **Ressources CC0** : Poly Haven (HDRIs, `potted_plant_01/04`, `calathea_orbifolia_01`, `anthurium_botany_01`, bois, `smooth_concrete_floor`, `terrazzo_tiles`) ; ambientCG (`Metal009/010/011/012`, `Plastic013A`, `SurfaceImperfections003/014/015/016` à brancher sur roughness/coat, `WoodFloor051`, `Terrazzo013`).

### 4.5 Caméra, optique, montage
- Plein format 36 mm ; **50 mm f/5,6–f/8** pour le plan héros produit entier (DOF ~13–18 cm), **85 mm f/4** pour le plan serré (fond fondu, boîte nette), 35 mm seulement pour l’ouverture large ; **jamais f/2,3–2,8 à 45 mm sur boîte de 25 cm** (DOF ~3,4 cm = moitié floue, tell majeur du rendu v3).
- **Obturateur 180°** = Shutter 0,5 frame à 60 i/s (1/120 s), Center on Frame ; bokeh 7–9 lames.
- **Mouvements lents** (motion control) : push-in 15–25 cm sur 8–10 s, arc 5–10°, < 10°/s et < 3 cm/s ; micro-drift très discret (0,2–0,5 Hz, ±0,2–0,5 cm, ±0,02–0,06°) sans shake handheld marqué ; **2–3 plans coupés** sur 10 s (large 0–3,5 s, héros 3,5–7,5 s, macro/transition 7,5–10 s) plutôt qu’un long fly-through.
- **Post** : Lens Distortion 0,005–0,015, dispersion 0,005–0,015, vignette 0,15–0,3, **Fog Glow/Bloom** seuil 1,0–1,5, taille 0,6–0,8, force 0,05–0,2, halation discrète, **Film Grain** Super 35 mm 0,1–0,25 animé, courbe en S légère, noirs 2–4 IRE, protection du bleu de marque. Rendu : Resolve gratuit ou compositor Blender 5.3 ; encodage **FFmpeg libx264 CRF 15, preset slow, High@L4.2, BT.709 tagué, faststart**.

### 4.6 Set design et erreurs à bannir
- Ajouter : imperfections boîte (stries, Z-seam, warp, chanfreins 0,4–0,8 mm, poussière), podium chanfreiné à l’échelle (~Ø 32–36 cm), plantes scannées avec variation/une feuille abîmée, claustra bois à 1–2 m avec variation, pratiques visibles/floues en fond, premier plan flou, haze fine, contact physique boîte/podium.
- Retirer : symétrie parfaite, sol/fond infinis, monde noir absolu, arêtes vives, rugosité constante, lumières égales, ombres dures, glow sans source, logo flottant, cône de faisceau émissif, plantes clonées, focale < 28 mm, orbite rapide, bloom/grain/CA excessifs.
- **Validation** : test aveugle sur 3–5 images clés (≥ 80 % « photo/plausible ») + test de pause toutes les 0,5 s (aucun bord rail CAO, feuille caoutchouc, fond de fente beige, moitié floue, tache émissive, boîte coupée).

**Sources principales** : doc Blender 5.3/5.2/5.0 (Cycles sampling/GPU/performance/light paths, AgX/Khronos, compositor, EEVEE limites, Principled, Light Linking) ; Open Data (RTX 3050 Ti ≈ 1 267 samples/min vs 4060 Laptop 3 276) ; Poly Haven / ambientCG (CC0) ; tutoriels produit Apple/Nothing/AirPods (BrokenEdge, Kaizen, Derek Elliott, JAYANT) ; articles StudioBinder/Cambridge in Colour/Bevelfish ; FFmpeg filters ; DaVinci Resolve.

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

> Recherche terminée (photos/boîte, son, WebView2, rendu photoréaliste). Étape suivante : maquette/pratique sur 3 images clés Cycles + tests son, puis création de la vidéo seulement une fois le rendu validé.

1. **Spécification visuelle** : figer la direction (studio réaliste, boîte fidèle aux photos, médaillon, palette, durées, plans).
2. **Assets** : textures PBR libres (Poly Haven / ambientCG), modélisation boîte creuse + détails impression 3D, props studio, médaillon.
3. **Rendu** : prototype 1–2 images clés en Cycles GPU (ou EEVEE amélioré) validé visuellement avant d’engager les 600 images.
4. **Son** : maquette 10 s (Foley + synthèse + mixage), validation à l’écoute, mastering.
5. **Assemblage** : montage/étalonnage (grain, halation, optique) + encodage H.264/AAC.
6. **Intégration** : architecture sûre sans crash WebView2 (probablement lecteur natif séparé ou pré-rendu), test de stabilité répété (10 lancements), repli automatique sans blocage.
7. **Livraison** : paquet fondateurs mis à jour, doc et coordination.
