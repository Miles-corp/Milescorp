# Recherche — psychologie appliquée aux interfaces de contrôle

Date : 2026-11-07 · Auteur : Buffy · Statut : validée pour le skill `web-site`

Objectif : ne pas appliquer des « lois UX » récitées de mémoire, mais des principes
mesurables, avec leur limite et leur test de vérification.

---

## 1. Ce que la recherche dit réellement

| Principe | Ce qui est vrai | Ce qui est faux / abusif | Test vérifiable |
|---|---|---|---|
| Charge cognitive | La mémoire de travail tient ~4 éléments simultanés (Cowan, 2001), pas « 7 ± 2 » | « Il faut 7 menus » | Un écran ne présente pas plus de 4 blocs de sens distincts |
| Divulgation progressive | Réduit la charge au premier rendu en gardant la profondeur accessible (NN/g, 2006) | Cacher ce que l'utilisateur ouvre à chaque visite | Chaque niveau a une affordance explicite ; un élément ouvert tous les jours remonte au niveau 1 |
| Loi de Hick | Le temps de décision croît avec le logarithme du nombre d'options | « Moins de boutons = toujours mieux » | 1 action primaire visible par écran, le reste en secondaire |
| Loi de Fitts | Le temps de visée dépend de la distance et de la taille de la cible | Grossir tous les boutons | Cibles ≥ 44 × 44 px ; actions destructives jamais collées aux actions fréquentes |
| Gestalt | Proximité, similarité, région commune, continuité guident le groupement perçu | Ajouter des cadres partout | Sans les bordures, le regroupement reste lisible (test du flou) |
| Information scent | Les utilisateurs suivent les labels qui promettent l'information cherchée (Pirolli & Card) | Labels « Créatif », « Avancé », « Outils » | Un libellé prédit ce qu'on trouve derrière, sans jargon |
| Seuil de Doherty | Un retour < 400 ms maintient l'attention ; au-delà, il faut un état de chargement | Animer pour masquer une lenteur | Toute action affiche un retour immédiat (état pressé, spinner, squelette) |
| Cécité au changement | Un changement non signalé passe inaperçu | Animer toute la page à chaque rafraîchissement | Seule la valeur modifiée s'anime, avec un repère textuel |
| Prévention de l'erreur | Mieux vaut empêcher que corriger (Nielsen #5) | Confirmation systématique de tout | Confirmation réservée aux actions irréversibles ; le reste est réversible ou annulable |
| Reconnaissance > rappel | L'utilisateur reconnaît plus qu'il ne se souvient | Cacher les valeurs derrière des tooltips | Les états et unités sont lisibles sans survol |

Sources : NN/g *Progressive Disclosure* (nngroup.com/articles/progressive-disclosure),
NN/g *Dashboards: preattentive attributes*, Cowan (2001) *The magical number 4*,
Laws of UX (lawsofux.com), Nielsen *10 Usability Heuristics*.

---

## 2. Ce que cela change pour un cockpit local

Un cockpit n'est pas un site vitrine : l'utilisateur y revient pour **vérifier un état**
et **déclencher une action**. Trois conséquences directes.

1. **Statut d'abord.** La première ligne doit répondre en langage clair : « tout est
   opérationnel », « 2 éléments demandent votre attention ». Pas une grille de cartes
   de tailles égales qui oblige à tout lire.
2. **Une seule action primaire.** Sur l'accueil, une action (ex. lancer une mission) ;
   tout le reste est secondaire. Deux boutons primaires côte à côte annulent la hiérarchie.
3. **L'état vide est un écran, pas un manque.** Il dit ce qui manque, pourquoi, et l'étape
   suivante — jamais « Aucune donnée ».

Enfin, pour un outil qui affiche des mesures réelles : **aucune affirmation sans source**.
Un chiffre sans unité, sans horodatage ou sans état « indisponible » est un défaut,
pas un détail.

---

## 3. Décisions retenues pour Miles Companion

- Bandeau d'état compact (MILES / fournisseur / boîtier) conservé : il est déjà
  la « ligne de statut » recommandée.
- Hiérarchie à trois niveaux sur l'accueil : statut → mesures et missions → applets.
- Une action primaire par carte ; les liens « Tout voir » restent secondaires.
- Les états `loading` / `error` / `empty` existent partout et sont explicites.
- Les valeurs indisponibles sont nommées avec leur raison (page Boîtier), jamais masquées.

---

## 4. Limites

- Ces principes sont des **heuristiques** : ils orientent, ils ne remplacent pas un test
  avec de vrais utilisateurs.
- Les chiffres de durée (400 ms, 44 px) sont des seuils praticables, pas des lois physiques.
- Un cockpit dense peut assumer une charge plus élevée qu'un site grand public **si** la
  hiérarchie reste lisible (test du flou) et si les tâches fréquentes sont à un clic.
