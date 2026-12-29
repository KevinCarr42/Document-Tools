# Réviser un document

La page **Réviser** fait lire et corriger votre document par une IA. Elle
applique les termes privilégiés de l'équipe, corrige la grammaire et la
formulation, et énumère chaque correction pour que vous puissiez les passer en
revue.

## Choisir un flux de travail

Un *flux de travail* de révision est la suite d'étapes que le correcteur
exécute.

- **Translation review** (révision d'une traduction) compare une traduction
  avec son original. Téléversez les deux : le document traduit et le document
  source.
- **Target-only review** (révision d'un document seul) révise un document sans
  original.

La page s'ouvre sur **Translation review**. Le texte sous la liste des flux de
travail décrit le flux choisi.

## Lancer la révision

1. Choisissez le flux de travail et téléversez le document (et le document
   source, s'il est demandé).
2. Au besoin, choisissez le **Modèle** :
   - **Rapide** est plus rapide et moins coûteux, et convient à la plupart des
     documents.
   - **Haute qualité** est plus lent et fait des corrections plus soignées.
3. **Nombre maximal de passes de révision** :
   le correcteur relit le document jusqu'à ce qu'il ne trouve plus rien à
   changer, au plus ce nombre de fois. La valeur par défaut convient à la
   plupart des documents. En mode économie de données, une seule passe est
   permise.
4. **Langue des notes** : la langue utilisée pour expliquer les corrections, dans
   le journal des corrections et dans les commentaires. Au départ, c'est la langue
   du document source (ou celle du document, s'il n'y a pas de source). Elle ne
   change pas la langue des corrections. Choisissez avant de commencer : les notes
   sont rédigées pendant la révision.
5. Vérifiez le **coût estimé**, puis sélectionnez **Réviser**.

La barre de progression montre l'avancement, et la minuterie à côté indique le
temps écoulé. La barre peut prendre une minute avant de bouger. Les longs
documents prennent plusieurs minutes.

## Les résultats

- **Télécharger le document corrigé** : votre document, corrections faites.
- **Inclure des commentaires sur les changements dans le document** : activez
  cette option avant de télécharger pour obtenir un commentaire Word sur chaque
  paragraphe modifié, qui indique ce qui a changé et pourquoi. Le nom du fichier
  se termine alors par `_with_comments.docx`. Supprimez les commentaires après
  les avoir lus.
- **Télécharger le journal des corrections** : chaque correction, passe par
  passe, avec le paragraphe où elle se trouve. Passez-le en revue avant
  d'utiliser le document. *Aucune correction.* signifie que le correcteur n'a rien
  trouvé à corriger.

Si la page indique que certaines parties ont été sautées, la section
*Avertissements* du journal des corrections précise lesquelles et pourquoi.

## Corriger un point précis (Affiner)

S'il reste un problème, utilisez **Affiner** sous les résultats au lieu de
réviser de nouveau tout le document :

1. Écrivez une seule **Consigne**, par exemple : *Toujours traduire « stock
   assessment » par « évaluation des stocks »*.
2. Indiquez les paragraphes à examiner, de l'une de deux façons :
   - Mettez les termes entre "guillemets droits" dans la consigne. Les
     paragraphes qui les contiennent sont choisis pour vous.
   - Ou entrez des numéros de paragraphe tirés du journal des corrections sous
     **Paragraphes (facultatif)**, par exemple `12, 40-45`.
3. Sélectionnez **Affiner**. Seuls ces paragraphes sont révisés de nouveau, et
   les téléchargements sont mis à jour.

**Annuler le dernier affinement** rétablit la version précédente.

Quand une consigne associe un terme anglais et un terme français, la page offre
**Ajouter cette paire aux termes privilégiés**. Le terme est alors appliqué à
chaque document à venir, et la même consigne ne sera plus nécessaire. Voir
[Termes privilégiés et invites](help?topic=terms_and_prompts).
