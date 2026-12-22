# Termes privilégiés et invites

Deux paramètres orientent le travail de l'IA, et tout le monde peut les modifier
dans **Paramètres** : les **termes privilégiés** (les paires de termes
anglais-français que le correcteur applique) et les **invites** (les
instructions écrites que l'IA suit).

## Termes privilégiés

**Paramètres › Termes privilégiés** contient les termes anglais et français
privilégiés par l'équipe. Chaque révision les applique, pour que la
terminologie reste la même d'un document à l'autre.

Les termes sont répartis en cinq onglets : **Acronymes**, **Termes
techniques**, **Noms de lieux**, **Noms d'espèces** et **Variables de
tableau**.

## Ajouter, modifier ou supprimer un terme

1. Ouvrez l'onglet et utilisez **Rechercher** pour trouver un terme.
2. Modifiez une cellule directement dans le tableau.
3. Pour ajouter un terme, écrivez dans la ligne vide du bas.
4. Pour supprimer des termes, sélectionnez leurs lignes et appuyez sur la
   touche Suppr du clavier.
5. Sélectionnez **Enregistrer les modifications**. Si des lignes sont
   supprimées, une confirmation vous est demandée, car une suppression est
   irréversible.

Si vous quittez la page avec des modifications non enregistrées, l'application
vous le demande d'abord.

Les variables de tableau contiennent de la notation mathématique (LaTeX), comme
`x_{i}` pour un indice. Un aperçu à côté du tableau montre leur
apparence et suit la ligne que vous modifiez.

Vous pouvez aussi ajouter un terme pendant une révision : voir *Corriger un
point précis* dans [Réviser un document](help?topic=proofread).

## Invites

Une invite est l'instruction écrite que suit une étape d'IA. Modifier une
invite change le comportement du correcteur ou du générateur de résumé pour
tout le monde.

Toutes les invites se trouvent sur une seule page, **Invites pour l'IA**, avec
une section par outil. Les cartes **Invites du correcteur** et **Invites de
résumé** de **Paramètres** l'ouvrent sur leur section :

- **Révision** : les instructions des étapes de révision.
- **Résumés** : chaque invite est un style de résumé, offert comme choix dans
  la page Résumer.
- **Mise en forme** *(paramètres avancés)* : les instructions générales
  derrière les éléments d'IA des flux de mise en forme.

## Modifier une invite

1. Ouvrez l'invite. La ligne du haut indique les flux de travail qui
   l'utilisent; quand il y en a plusieurs, une modification les touche tous.
2. Modifiez le texte.
3. Sélectionnez **Enregistrer comme nouvelle version**. L'application utilise
   toujours la version la plus récente, et l'**Historique des versions**
   conserve les précédentes.

Pour ajouter une invite, remplissez **Ajouter une nouvelle invite** au bas de
la page : un nom et le texte. Les flux de travail désignent l'invite par son
nom; gardez-le court et ne le changez pas par la suite.

Supprimer une invite utilisée par un flux de travail fait échouer ce flux
jusqu'à ce qu'il soit mis à jour. La confirmation nomme ces flux.

## Conseils pour rédiger des invites

- Changez une chose à la fois, puis essayez-la sur un vrai document.
- Une consigne qui revient souvent dans **Affiner** a sa place dans une invite
  ou dans les termes privilégiés.
- Gardez telle quelle la dernière partie d'une invite, qui indique à l'IA
  comment répondre.
