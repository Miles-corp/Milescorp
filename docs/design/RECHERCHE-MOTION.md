# Recherche — mouvement et animations d'interface

Date : 2026-11-07 · Auteur : Buffy · Statut : validée pour le skill `web-site`

Objectif : définir un système d'animation **fonctionnel**, performant et accessible,
implémentable sans bibliothèque (CSS + Web Animations API).

---

## 1. À quoi sert une animation

Apple (Human Interface Guidelines, *Motion*) : le mouvement sert à **orienter**,
**confirmer une action** et **montrer ce qui a changé**. « Gratuit ou excessif », il
distrait et peut mettre mal à l'aise. Chrome (Modern Web Guidance, *Motion*) ajoute :
animations **fonctionnelles**, jamais décoratives.

Conséquence : une animation qui ne répond pas à une action, ne montre pas un changement
ou n'oriente pas le regard est supprimée.

---

## 2. Durées et courbes

| Usage | Durée | Courbe |
|---|---|---|
| Micro-retour (press, hover, focus) | 90–150 ms | `cubic-bezier(0.2, 0, 0, 1)` |
| Transition d'état (panneau, carte, onglet) | 180–260 ms | `cubic-bezier(0.2, 0, 0, 1)` |
| Entrée de page / grand déplacement | 280–360 ms | `cubic-bezier(0.16, 1, 0.3, 1)` |
| Sortie | 70 % de l'entrée | `ease-in` |
| Stagger de liste | 30–50 ms par élément, 5 max | même courbe que l'entrée |
| Spin (chargement) | 800–1200 ms linéaire | `linear` |

Règles : une seule échelle de durées par projet (tokens), jamais de valeur arbitraire ;
`linear` uniquement pour les rotations continues ; pas d'animation > 500 ms sans
possibilité de l'interrompre.

---

## 3. Performance

- Animer **`transform` et `opacity`** uniquement (composited). Éviter `width`, `height`,
  `top`, `left`, `filter` en boucle.
- `will-change` avec parcimonie et retiré après usage.
- Pas de JS sur `scroll` : utiliser `animation-timeline: scroll()` / `view()`, ou
  `IntersectionObserver` pour les entrées.
- `content-visibility: auto` sur les longues listes si mesuré nécessaire.

---

## 4. Techniques sans dépendance

### 4.1 Entrée de page (CSS)

```css
@media (prefers-reduced-motion: no-preference) {
  .main > * {
    animation: rise 280ms cubic-bezier(0.16, 1, 0.3, 1) both;
  }
  .main > *:nth-child(2) { animation-delay: 40ms; }
  .main > *:nth-child(3) { animation-delay: 80ms; }
  @keyframes rise {
    from { opacity: 0; transform: translateY(8px); }
  }
}
```

### 4.2 Scroll-driven (support partiel, amélioration progressive)

```css
@supports (animation-timeline: view()) {
  @media (prefers-reduced-motion: no-preference) {
    .reveal {
      animation: fade-in linear both;
      animation-timeline: view();
      animation-range: entry 10% cover 30%;
    }
  }
}
```

### 4.3 Modale / popover (nouveaux états discrets)

```css
.modal {
  transition: opacity 180ms ease-out, transform 180ms ease-out,
    display 180ms allow-discrete, overlay 180ms allow-discrete;
  opacity: 1;
}
@starting-style { .modal { opacity: 0; transform: translateY(6px) scale(0.98); } }
```

### 4.4 View Transitions (SPA)

`document.startViewTransition(() => update())` anime un changement d'état ou de route.
Toujours fournir un repli synchrone : sans support, la mise à jour s'applique
instantanément. Ne pas l'utiliser pour des mises à jour haute fréquence.

---

## 5. Accessibilité

- `prefers-reduced-motion: reduce` : supprimer les translations, conserver au plus un
  fondu très court ; ne jamais laisser un spinner clignotant agressif.
- Aucun flash > 3 par seconde (risque photosensible, WCAG 2.3.1).
- Le mouvement ne doit pas être le **seul** porteur d'information (état aussi textuel
  ou iconographique).
- Une animation ne doit jamais bloquer une action : on peut cliquer pendant.

---

## 6. Anti-patterns constatés (et pourquoi ils « font IA »)

| Anti-pattern | Pourquoi c'est un défaut |
|---|---|
| `fade + slide-up` sur chaque section au scroll | Aucune information portée ; ralentit la lecture |
| Hover lift sur toutes les cartes | Suggère que tout est cliquable alors que non |
| Compteurs qui s'incrémentent à l'apparition | Pure décoration, retarde la lecture du chiffre |
| Parallaxe lourde | Coût GPU, mal des transports, contenu qui bouge sous le curseur |
| Animation en boucle sur un état stable | Détourne l'attention d'un vrai problème |
| Transition de page > 500 ms | Latence perçue ajoutée artificiellement |

---

## 7. Décisions retenues pour Miles Companion

- Tokens `--dur-1/2/3` et `--ease-out/--ease-enter` ajoutés aux variables CSS.
- Entrée de page discrète (8 px, 280 ms), stagger limité aux 3 premiers blocs.
- Aucune animation sur les mises à jour de mesures (cécité au changement) : seul un
  repère textuel indique l'heure du relevé.
- Pulsation réservée à l'état « attention » (`.dot-warn`), pas aux états sains.
- `prefers-reduced-motion` déjà présent : conservé et étendu aux nouvelles règles.

---

## 8. Sources

- Apple HIG — *Motion* : developer.apple.com/design/human-interface-guidelines/motion
- MDN — *Scroll-driven animation timelines*, *View Transition API*
- Chrome for Developers — *Modern Web Guidance: Motion*, *Scrollytelling*
- Microsoft Fluent 2 — *Motion* (durées 100/150/200/300/400/500 ms, easing standard)
- anthropics/skills — `frontend-design/SKILL.md` (motion fonctionnel, anti fade-slide)
