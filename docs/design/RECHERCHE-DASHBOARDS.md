# Recherche — anatomie des tableaux de bord professionnels

Date : 2026-11-07 · Auteur : Buffy · Statut : validée pour le skill `web-site`

Objectif : extraire des patterns observables sur les produits de référence
(Vercel, GitHub, Linear, Grafana, Stripe) et les recommandations NN/g, puis les
traduire en règles applicables au cockpit MILES.

---

## 1. Définition opérationnelle

NN/g : un tableau de bord communique « en un coup d'œil » une information sur laquelle
on agit. Ce n'est **pas** un outil d'exploration : l'exploration se fait au niveau
suivant. Un écran qui oblige à lire cinq cartes pour savoir si tout va bien rate sa
fonction.

Test du flou (squint test) : en plissant les yeux, on doit encore distinguer
« tout va bien / quelque chose cloche ». Si tout a le même poids visuel, la hiérarchie
est absente.

---

## 2. Les trois couches

| Couche | Contenu | Temps de lecture |
|---|---|---|
| 1. Statut | une phrase + un indicateur par service | 5 s |
| 2. Facteurs | métriques clés, missions en cours, alertes | 30 s |
| 3. Détail | tables, journaux, historique, configuration | à la demande |

Chaque couche doit être autosuffisante : la couche 1 ne renvoie pas à la couche 3 pour
être comprise.

---

## 3. Patterns de disposition

- **Vue canonique unique** (Vercel, GitHub) : une page qui répond à la question
  « est-ce que tout va bien ? », avec des liens vers le détail. Bon pour un cockpit.
- **Onglets analytiques** (GA4) : à éviter si l'utilisateur doit comparer des domaines.
- **Divulgation progressive / drill-down** : le détail s'ouvre depuis l'élément qui le
  concerne (master-detail), jamais depuis un menu global.

Règles de densité : une zone de respiration autour de chaque groupe ; les nombres
alignés à droite et en chasse fixe dans les tables ; unités toujours visibles ;
pas plus de 4 tuiles de métriques côte à côte sur mobile.

---

## 4. Composants et leurs pièges

| Composant | Ce qui marche | Piège fréquent |
|---|---|---|
| Tuile KPI | valeur + unité + variation + source/heure | 6 tuiles identiques sans priorité |
| Bandeau d'état | un point + un libellé + une raison | couleur seule (daltonisme) |
| Table | tri visible, en-têtes fixes, états vide/chargement | pas de navigation clavier, nombres à gauche |
| Graphique | barres pour comparer, ligne pour une tendance | camembert à 8 parts, axes sans unité |
| Filtre | placé au-dessus de ce qu'il filtre, résumé actif | filtres dans une barre globale lointaine |
| Action destructive | confirmation, libellé explicite, pas de couleur seule | bouton primaire rouge collé à « Enregistrer » |

---

## 5. Ton visuel des outils opérationnels

Recommandation OpenAI (guide frontend) et pratique des produits cités : les outils
métier doivent être **calmes, utilitaires, centrés sur le travail** — pas de hero
géant, pas d'illustrations décoratives, rayons ≤ 8 px sauf système existant, icônes
dans les boutons d'outils, interrupteurs pour le binaire, segments pour les modes.

Ce qui est repris de Vercel/GitHub : statut d'abord, monospace pour les identifiants,
contraste élevé, densité assumée. Ce qui n'est **pas** repris : les effets de marque
(gradients animés, glassmorphism) qui n'aident pas à lire un état.

---

## 6. Anti-patterns

1. **Data dump** : toutes les colonnes et toutes les métriques dès l'ouverture.
2. **Cartes égales** : 8 cartes de même taille, aucune priorité.
3. **Couleur seule** : vert/rouge sans libellé ni icône.
4. **Faux temps réel** : animations permanentes sur des données qui ne changent pas.
5. **Mobile = desktop rétréci** : il faut remplacer (résumé + drill-down), pas compresser.
6. **État vide muet** : « Aucune donnée » sans cause ni action.

---

## 7. Application au cockpit Miles Companion

- Conserver le bandeau d'état compact (3 liens, 1 point + libellé + raison).
- Accueil : statut → mesures (4 max) → missions récentes → applets.
- Page Boîtier : liste de capteurs avec raison d'indisponibilité (déjà en place).
- Tables (missions, journal) : tri, état vide utile, alignement des nombres.
- Actions destructives : confirmation existante (`ConfirmAction`) conservée.

---

## 8. Sources

- NN/g — *Dashboards: Making Charts and Graphs Easier to Understand*
- NN/g — *Progressive Disclosure*
- Chrome/OpenAI — *Frontend prompt instructions* (outils opérationnels sobres)
- Observations produit : Vercel, GitHub, Linear, Stripe, Grafana (patterns publics)
