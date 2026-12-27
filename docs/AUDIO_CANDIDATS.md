# Candidats musique MILES — analyse et choix à faire

- **Auteur** : Agent A
- **Date** : 2026-12-24
- **Statut** : analyse seule ; aucun titre n'est encore remplacé dans `public/assets/audio/`.
- **Écoute locale** : `C:\Users\StanC\Desktop\miles-companion-site\_candidats-audio\index.html` (dossier privé, non copié dans `dist/` ni publié).

## 1. Analyse des fichiers fournis

| Titre | Durée | BPM estimé | Loudness | Profil | Droits |
|---|---:|---:|---:|---|---|
| `onizuka - instrumental` (no/vox) | 4:06 | 73 | -12,6 LUFS / -1,1 dBTP | Intro douce, beat lent, feutré | **Commercial** (artiste no/vox) — risque si publié tel quel |
| `Scherp - Instrumental` (Ashafar) | 2:47 | 94 | -10,8 LUFS / -0,8 dBTP | Plus rythmé, plus brillant | **Commercial** (artiste Ashafar) — risque |
| `Sleeping city - Slowed` | 2:46 | 74 | -14,0 LUFS / -1,6 dBTP | Montée lente, fin puissante | Non libre par prudence (pas de métadonnées) |
| `sub_clair-trap-instrumental-629686` | 2:15 | ~163 | -7,1 LUFS (très compressé) | 0–11 s en montée douce, **drop net vers 0:12**, énergie constante, fin nette | **Pixabay Content License** (Sub_Clair, « Trap Instrumental » 2:15) |
| `sub_clair-disco-instrumental-626296` | 2:21 | ~116 | -9,4 LUFS | Beat immédiat, brillant (plus aigu), énergie régulière, fin nette | **Pixabay Content License** (Sub_Clair, « Disco Instrumental » 2:21) |

Les deux morceaux Sub_Clair correspondent aux titres visibles sur Pixabay Music
(`Trap Instrumental` 2:15 et `Disco Instrumental` 2:21 du compte Sub_Clair). La
**Pixabay Content License** autorise l'usage commercial sans attribution obligatoire,
mais interdit la revente du fichier seul ; conserver une capture de la page/licence.

## 2. Orientation proposée (à valider après écoute)

- **Intro « edit TikTok »** : `Trap Instrumental` de Sub_Clair. Le build de 11 s colle à
  l'ouverture MILES (lettres → L → flash) et le drop tombe au moment où la box et le site
  apparaissent. Prévoir une baisse de ~6–7 dB et un fondu de sortie propre vers la suite
  pour éviter l'écrasement (le fichier est à -7,1 LUFS).
- **Section « La Miles Box »** : `Disco Instrumental` de Sub_Clair (immédiat, lumineux,
  116 BPM) ou conserver `Scherp` seulement si les droits sont clarifiés.
- **Fin / « Construire ensemble »** : `Sleeping City` (si autorisé) ou un titre libre plus
  lent à choisir (voir ci-dessous).
- **Remarque droits** : les trois morceaux actuels semblent être des morceaux commerciaux
  (SpotMelo). Pour une publication Netlify publique, il vaut mieux les remplacer par des
  titres libres ou obtenir les autorisations écrites.

## 3. Autres titres libres à écouter (Pixabay Music, Content License)

Recherches vérifiées le 2026-12-24 :

- Trap / énergie : https://pixabay.com/music/search/trap%20instrumental/ — « Rap Trap Instrumental » (Sub_Clair, 1:32), « Trap Instrumental » (Sub_Clair, 2:15), « Trap Instrumental » (APALONBeats, 1:35/1:53/1:57).
- Disco / house : https://pixabay.com/music/search/disco%20instrumental/ — « Lifestyle Instrumental » (Sub_Clair, 2:36), « Disco House » (Aurec, 2:45), « Disco Instrumental » (Sub_Clair, 2:21) ; https://pixabay.com/music/search/tech%20house/ — « Tech House » (Aurec, 3:31), « Tech House » (soundoffreedom, 3:03).
- Cinématique / montée : https://pixabay.com/music/search/cinematic%20build/ — « Cinematic Intro » (ArctSound, 0:55), « Build Up » / « Power Build » (The_Mountain, 2:00/2:04), « Trailer Cinematic » (Sub_Clair, 3:23), « Cinematic » (AtlasAudio, 1:46).

Autres sites sans licence payante (vérifier la licence de chaque titre) :

- **Pixabay Music** — Content License, pas d'attribution obligatoire, usage commercial OK.
- **Chosic** — agrégateur de musiques libres, filtre par humeur/genre.
- **Free Music Archive** — licences variables (CC0, CC-BY, CC-BY-NC : vérifier NC).
- **Incompetech (Kevin MacLeod)** — CC-BY (crédit obligatoire).
- **Uppbeat** — gratuit avec code de crédit pour la formule gratuite.
- **Bensound** — gratuit avec attribution, licences payantes sinon.
- **Mixkit** — musique gratuite, licence Mixkit.
- **YouTube Audio Library** — vérifier si le titre est libre ou avec attribution.

## 4. Questions avant intégration

1. Quel titre pour l'ouverture « edit TikTok » : Trap Sub_Clair, Disco Sub_Clair, ou un autre de la liste ?
2. Garde-t-on les trois morceaux actuels (et les droits sont-ils réglés) ou on passe 100 % libre ?
3. Veut-on synchroniser les rebondissements du carré et l'apparition de la box sur le drop du titre choisi ?

## 5. Mise à jour du 2026-12-24 — chargement des musiques

- La page d'écoute privée `_candidats-audio/index.html` a été fiabilisée : `preload="auto"`,
  chargement explicite en JavaScript, badge de durée (« Prêt — 2:15 ») et lien direct vers
  chaque MP3 si le navigateur bloque le fichier local. Les 5 pistes se chargent
  (2:15, 2:21, 4:06, 2:47, 2:45).
- Sur le site en ligne `https://miles-companion.netlify.app`, l'ancien build déployé ne
  contient pas encore `public/assets/audio/` : la requête MP3 renvoie la coque HTML
  (`text/html`) et le lecteur affiche 0 s. Le nouveau build local renvoie `audio/mpeg`
  (206) et charge les 3 morceaux. Pour corriger en ligne : commiter/pousser
  `public/assets/audio/` et le nouveau build, puis redéployer Netlify.
- Le choix des titres libres à intégrer (Trap Sub_Clair pour l'intro, Disco Sub_Clair pour
  la suite, ou autres) reste à valider par l'utilisateur.

## 6. Décision utilisateur du 2026-12-24 — intégration et autres propositions

- **Choix acté** : uniquement des morceaux libres. Pour l'instant le site part sur
  **Trap Instrumental — Sub_Clair** pour l'intro / le récit et **Disco Instrumental —
  Sub_Clair** pour la Miles Box et la suite (Pixabay Content License). Les trois titres
  commerciaux (Onizuka, Scherp, Sleeping City) sont retirés de `public/assets/audio/` et ne
  sont plus servis par le site.
- **Intégration faite** : fichiers normalisés (`loudnorm` deux passes, -15,2 LUFS,
  MP3 192 kbit/s 48 kHz) dans `public/assets/audio/sub_clair-trap-instrumental.mp3` et
  `sub_clair-disco-instrumental.mp3` ; `src/lib/soundtrack.ts` passe à 2 pistes / 8 sections ;
  `TRACK_VERSION = 20261224a`. `/partenaires` et `/soutenir` utilisent Disco.
- **Aucun push Netlify** effectué (demande explicite), `VITE_BOX_URL` reste vide tant que
  l'URL publique de la box n'est pas connue.

### Autres musiques libres à écouter (Pixabay Content License)

Ces pistes sont des propositions pour un futur remplacement/ajout (aucune n'est intégrée ni
téléchargée pour l'instant) :

- **Outro / moment plus posé** : « Lifestyle Instrumental » (Sub_Clair, 2:36), « Cinematic
  Intro » (ArctSound, 0:55), « Trailer Cinematic » (Sub_Clair, 3:23), « Cinematic »
  (AtlasAudio, 1:46).
- **Énergie box / tech** : « Disco House » (Aurec, 2:45), « Tech House » (Aurec, 3:31),
  « Tech House » (soundoffreedom, 3:03), « Italo Disco » (Aurec, 2:34).
- **Montée / edit court** : « Rap Trap Instrumental » (Sub_Clair, 1:32), « Build Up » et
  « Power Build » (The_Mountain, 2:00 / 2:04).

Recherches : https://pixabay.com/music/search/trap%20instrumental/ ,
https://pixabay.com/music/search/disco%20instrumental/ ,
https://pixabay.com/music/search/tech%20house/ ,
https://pixabay.com/music/search/cinematic%20build/ .
Autres banques sans licence payante : Chosic, Mixkit, Free Music Archive (vérifier CC0/CC-BY/NC),
Incompetech (CC-BY, crédit obligatoire), Uppbeat, Bensound, YouTube Audio Library.

## 7. Mise à jour du 2026-12-24 — musique de fin Bombin intégrée

- L'utilisateur a fourni `bombinsound-retro-funky-groove-version-2-lightwight-funk-622860.mp3`
  (Pixabay 622860, 63,97 s) pour la **musique de fin** : elle est normalisée
  (-15,2 LUFS, crête -4,1 dBFS, MP3 192 kbit/s 48 kHz) dans
  `public/assets/audio/bombinsound-retro-funky-groove-2.mp3` et utilisée pour
  « Construire ensemble », l'outro et `/soutenir`. Le site utilise donc trois
  morceaux libres : Trap Sub_Clair (intro/récit), Disco Sub_Clair (box/écosystème),
  Bombinsound (fin). Les autres propositions de §6 restent à écouter.

