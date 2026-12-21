# Convention UID/GID des comptes système MILES

- **Statut** : convention définitive (M048.2)
- **Date** : 2026-12-21
- **Auteur** : Agent A
- **Décision** : `DEC-071` (complète `DEC-070`)
- **Périmètre** : système Debian 13 x86_64 de la box MILES, slots A/B et partition persistante `/var/lib/miles-data`

## 1. Principes

1. Le compte utilisateur humain `miles` reste **1000:1000** (convention Debian).
2. Les comptes système Debian occupent la plage **101–999** (`/etc/login.defs`, `SYS_UID_MIN/SYS_UID_MAX` par défaut).
3. Les comptes de service MILES **ne doivent pas dépendre d'une allocation dynamique** (`useradd --system`, `groupadd --system` ou `sysusers` sans identifiant numérique) : leurs IDs doivent être **réservés explicitement**, identiques sur les deux slots A/B et sur toute image reconstruite.
4. Un identifiant réservé est déclaré dans ce document **avant** toute utilisation, puis matérialisé par un fichier `sysusers.d` à identifiants numériques.

## 2. Plage réservée MILES

| Plage | Usage | Règle |
|---|---|---|
| `0–100` | Comptes Debian de base (`root`, `users`, `sudo`, etc.) | Ne pas utiliser |
| `101–899` | Comptes système Debian / paquets | Ne pas utiliser |
| **`900–979`** | **Comptes système statiques MILES** | Réservation explicite uniquement, via ce document + `sysusers.d` numérique |
| `980–999` | Comptes système dynamiques (Debian, paquets, `useradd --system`) | Ne pas réserver de nouveau compte MILES ici |
| `≥ 1000` | Comptes humains (`miles` = 1000:1000) | Hors comptes de service |

La zone `900–979` est volontairement placée **sous** la zone d'allocation dynamique observée sur la box (985–999), afin d'éviter qu'un futur `useradd --system` ne récupère un identifiant MILES réservé. Les espaces UID et GID sont distincts dans Linux ; par convention MILES, un service utilise **le même numéro** pour son UID et son GID.

## 3. Table d'allocation

| Compte / groupe | UID | GID | État | Notes |
|---|---:|---:|---|---|
| `miles` | 1000 | 1000 | Existant | Compte humain/admin |
| `miles-api` | **950** | **950** | **Réservé M048.2** | Compte de service MILES_API ; voir ci-dessous |
| `951–979` | — | — | Réservés, non attribués | À affecter par mise à jour de ce document + décision |

### Compte `miles-api` (950:950)

- Type : compte système dédié, sans privilège administrateur.
- Shell : `/usr/sbin/nologin` ; mot de passe verrouillé ; pas de groupe supplémentaire ni d'appartenance `sudo`.
- Répertoire personnel déclaré : `/var/lib/miles-data/miles-api-m048` (répertoire de données `0700 miles-api:miles-api`).
- Déclaration déclarative cible (`/usr/lib/sysusers.d/miles-api.conf`) :
  ```
  g miles-api 950
  u miles-api 950:950 "MILES API" /var/lib/miles-data/miles-api-m048 /usr/sbin/nologin
  ```
- Propriété attendue : données `/var/lib/miles-data/miles-api-m048/` en `0700 miles-api:miles-api` (SQLite et WAL/SHM en `0600`) ; configuration `/var/lib/miles-data/system/miles-api-m048/` en `0700 root:root` + `private.env` en `0600 root:root` ; code/venv `root:root` non modifiables ; unité `0644 root:root`.

## 4. Comptes MILES historiques alloués dynamiquement

Constat sur la box au 2026-12-21 (slot A, 1.2.0) :

| Compte / groupe | UID observé | GID observé | Remarque |
|---|---:|---:|---|
| groupe `miles-update` | — | 986 | Alloué dynamiquement |
| groupe `miles-wifi` | — | 989 | Alloué dynamiquement |
| `miles-tunnel` / groupe `miles-tunnel` | 999 | 988 | Alloué dynamiquement |

Ces identifiants **ne font pas partie de la plage réservée 900–979** et ne doivent pas être réutilisés pour de nouveaux comptes. Dette connue : une image reconstruite indépendamment peut attribuer des IDs dynamiques différents à ces comptes, alors que les répertoires persistants sont typés par ID numérique. Leur passage à des IDs statiques réservés (par exemple 951–953) fera l'objet d'une évolution système coordonnée ultérieure (avec migration `chown` sur `/var/lib/miles-data` et mise à jour des unités), hors périmètre immédiat M048.2.

## 5. Vérification et collisions

Avant tout build ISO ou installation :

```sh
getent passwd 950 && echo "COLLISION UID 950" || echo "UID 950 libre"
getent group 950 && echo "COLLISION GID 950" || echo "GID 950 libre"
```

- Sur la box actuelle (2026-12-21), 950 est libre en UID et en GID (985–999 occupés par ollama/systemd/MILES dynamiques).
- La vérification est refaite sur l'image Debian 13 propre au moment du build : si 950 est occupé, le build échoue et un autre couple libre de la plage 900–979 est proposé après mise à jour de ce document et décision de coordination (`DEC` + message).
- Après création : `getent passwd miles-api` et `getent group miles-api` doivent retourner 950 sur **les deux slots**, et `stat -c '%u:%g %a' /var/lib/miles-data/miles-api-m048` doit retourner `950:950 700`.
- `systemd-sysusers` est disponible sur Debian 13 (`/usr/bin/systemd-sysusers`) ; la création doit être idempotente et réalisée avant le clone A→B (`miles-ab-setup`) pour que le slot B hérite du même compte.

## 6. Modification de la convention

Toute nouvelle réservation dans 900–979 ou tout changement d'identifiant exige : mise à jour de ce document, entrée `DEC` dans `docs/coordination/DECISIONS.md`, message dans `MESSAGES.md`, et vérification d'absence de collision sur l'image cible.
