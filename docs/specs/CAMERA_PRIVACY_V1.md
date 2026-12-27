# Cadrage caméra Companion — DRAFT

- **Auteur :** Agent A
- **Date :** 2026-12-13
- **État :** choix initiaux reçus, capture désactivée ; détails de la zone/personnes, audio et partage encore à préciser.

## Ce que l’utilisateur a demandé

- La caméra sert au Companion et peut proposer surveillance/identification.
- Elle ne reste pas active par défaut ; l’utilisateur choisit d’activer une fonction.
- Détection de mouvement et clips avec une rétention de départ de **3 jours**, modifiable dans l’application.
- Visionnage en direct et accès aux clips dans l’application, via le tunnel HTTPS, pour cette box uniquement.
- Les clips enregistrés peuvent être partagés depuis l’application (destination/mode restant à préciser).
- La LED physique de la caméra et un indicateur visuel dans le Companion doivent signaler l’utilisation.

## Matériel observé, sans capture

- `/dev/video0` et `/dev/video1` présents sur la box.
- Micro USB identifié comme `CyberTrack H6`.
- Aucun flux vidéo/audio n’a été capturé ou enregistré pendant le diagnostic.

## Proposition de règles par défaut

- Caméra et micro **désactivés** tant que l’administrateur n’a pas activé une fonction.
- En mode surveillance : détection de mouvement locale ; clips enregistrés localement, suppression automatique après 3 jours, durée modifiable.
- Audio non enregistré par défaut ; la voix push-to-talk est une fonction distincte et ne laisse pas de fichier audio après transcription.
- Indicateur Companion visible tant que la caméra fonctionne ; utiliser la LED matérielle si le matériel la commande automatiquement. Ne pas essayer de neutraliser son témoin.
- Lecture/export par compte autorisé, journal local des accès/exportations. Pas de lien public de partage par défaut ; partage initial par téléchargement contrôlé.
- L’utilisateur accepte le tunnel pour le visionnage dans l’application ; ce choix ne signifie pas que le fournisseur du relais ne peut pas traiter le flux.
- Détection de présence/mouvement locale en première version ; pas de reconnaissance biométrique des visiteurs ou de personnes non enrôlées.
- Envoi d’image/vidéo à un fournisseur IA cloud désactivé par défaut et distinct de la vidéo de surveillance.

## Risque tunnel à expliquer

Le live vidéo demandé via ngrok sort du réseau privé et transite par l’infrastructure du relais. L’utilisateur accepte ce relais pour la consultation dans l’application. Basic Auth + compte Companion limitent l’accès, et l’inspection ngrok est désactivée ; la vidéo n’est toutefois pas chiffrée de bout en bout jusqu’au téléphone, car ngrok termine TLS côté service. Aucun traitement IA cloud des images/clips n’est inclus.

## Questions ouvertes

1. Quels espaces la caméra couvre-t-elle (pièce privée, entrée, espace partagé/entreprise) ? Des visiteurs, employés, enfants ou autres tiers peuvent-ils apparaître ?
2. « Identification » veut-il dire détection de présence, reconnaissance du propriétaire volontairement enrôlé, ou autre chose ? La V1 ne reconnaîtra pas des tiers non consentants.
3. L’audio de la webcam doit-il rester désactivé dans les clips ? La voix push-to-talk demeure une fonction distincte.
4. Le partage de clips est-il un téléchargement explicite depuis un compte autorisé, ou un lien ? Les liens partageables seraient désactivés tant qu’une expiration/révocation n’est pas définie.

