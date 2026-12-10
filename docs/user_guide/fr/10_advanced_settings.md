# Paramètres avancés

*Pour les personnes qui gèrent l'application.*

Au bas de **Paramètres**, activez **Afficher les paramètres avancés**. Cela
ajoute l'interrupteur **Mode économie de données**, les **Flux de révision**,
les cartes **Mise en forme**, **Modèles** et **Dépenses**. Les changements qui
y sont faits touchent tous les utilisateurs de l'application. L'interrupteur
reste activé jusqu'à la fermeture du navigateur.

C'est une protection contre les changements accidentels, pas une mesure de
sécurité.

## Modèles

**Paramètres › Modèles** indique quel modèle d'IA exécute chaque tâche
(révision des traductions, révision des documents unilingues, vérification des
termes privilégiés, résumés et vérifications de mise en forme par IA). Chaque
tâche a un **Modèle rapide** et un **Modèle de haute qualité**, ainsi qu'un
choix **Par défaut** avec lequel les utilisateurs commencent. Sélectionnez
**Enregistrer** une fois terminé.

## Mode économie de données

Le **Mode économie de données** exécute chaque tâche d'IA avec un seul petit
modèle peu coûteux (choisi au bas de la page Modèles), et la révision ne fait
qu'une passe. Utilisez-le pour réduire les coûts. Une bannière avertit chaque
utilisateur quand il est activé.

## Dépenses

**Paramètres › Dépenses** montre le coût des traitements par IA, par mois et par
tâche, et le nombre d'utilisateurs distincts. La page énumère aussi les
dernières **Consignes d'affinement** : une consigne qui revient souvent a sa
place dans une invite ou dans les termes privilégiés.

## Flux de révision

**Paramètres › Flux de révision** contient les flux de travail de révision
(*Translation review* et *Target-only review*). Chacun est une liste
d'**étapes** exécutées de haut en bas; déplacez une étape avec ses flèches. Le
**Type** d'une étape est l'un des suivants :

- **Invite à l'IA** : une passe d'IA qui suit l'invite choisie;
- **Termes privilégiés** : la passe qui applique les termes privilégiés.

L'étape **Termes privilégiés** reste toujours la dernière, car une étape
d'invite placée après pourrait défaire les termes privilégiés. Ses flèches sont
grisées, et les nouvelles étapes sont ajoutées au-dessus.

Cochez **Nécessite un document source** pour les flux qui comparent avec
l'original. Les flux intégrés ne peuvent pas être supprimés, et certains de
leurs champs sont en lecture seule.

## Paramètres de l'application pour les auteurs

**Paramètres › Paramètres de l'application pour les auteurs** :

- **Taille maximale des documents (Mo)** : les auteurs dont le document est plus
  gros se voient offrir un bouton qui réduit ses images.
- **Conserver ce qui a été relevé dans les documents des auteurs** : avec cette
  option, l'enregistrement de chaque vérification d'un auteur conserve aussi les
  mots relevés dans le document.
- **Permettre à l'application des auteurs d'utiliser l'IA** : sans cette option,
  les éléments d'IA sont des cases que l'auteur coche à la main, et rien n'est
  envoyé au modèle.
