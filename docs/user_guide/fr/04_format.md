# Vérifier et corriger la mise en forme

La page **Mise en forme** vérifie un document Word selon une liste de
vérification de mise en forme, appelée *flux de travail*. Elle corrige ce qui
peut l'être automatiquement et vous remet un rapport de ce qui est réussi, de
ce qu'il faut regarder et de ce qu'il faut confirmer à la main.

## Choisir un flux de travail

Choisissez le flux de travail qui correspond au document et à son étape, par
exemple *SCAS : mise en forme avant la traduction*. Le texte sous la liste décrit
le flux choisi. Les personnes qui gèrent l'application décident des flux offerts
et de leur ordre.

**Nettoyer et appliquer un modèle** est un nettoyage général pour tout document
Word. Il rétablit les couleurs appliquées à la main, fusionne le texte
fragmenté et peut appliquer un modèle du SCAS et le format des nombres anglais
ou français.

Il peut aussi **Enlever les polices et les tailles définies à la main**, une
option désactivée au départ. Le texte reprend la police et la taille de son
style; l'option donne donc de meilleurs résultats avec un modèle. Le gras,
l'italique et les symboles restent, et le texte des tableaux garde sa taille. Les
notes réduites à la main reprennent leur pleine taille; vérifiez-les.
L'alignement et l'espacement définis à la main ne changent pas.

**Paragraphes vides, espaces superflues et puces tapées**, aussi désactivée au
départ, enlève les suites de deux paragraphes vides ou plus et les titres sans
texte, transforme les puces tapées en éléments de liste, et enlève les espaces
superflues et la ponctuation après les titres. Les pages avant le premier titre
gardent leurs paragraphes vides.

**Appliquer la mise en forme du modèle**, sous les autres flux, exécute d'abord ce
nettoyage avec un modèle. L'option apparaît quand les corrections sont activées.
Pour les publications du SCAS, elle est activée au départ et le modèle dépend du
type et de la langue du document; pour les publications secondaires, elle est
désactivée au départ et vous choisissez le modèle. Elle n'apparaît pas quand le
nettoyage fait déjà partie de la vérification.

## Exécuter plusieurs flux de travail à la fois

**Exécuter aussi**, sous la liste des flux de travail, ajoute d'autres flux à
la même vérification, par exemple *SCAS : mise en forme finale* après *SCAS :
mise en forme avant la traduction*. Sont offerts les flux pour le même
type de document et ceux pour tout document : *Nettoyer et appliquer un modèle*
peut accompagner n'importe quel autre flux, et s'exécute avant lui. Ils s'exécutent dans l'ordre de la liste, avec un seul
rapport et un seul document corrigé : **Éléments à vérifier** et le rapport
indiquent le nom de chaque flux au-dessus de ses sections.

Une case que deux flux demandent, comme le numéro de document DM Apps, n'est
demandée qu'une fois. Un élément commun à deux flux est vérifié deux fois et
apparaît sous chacun. Par exemple, *SCAS : mise en forme avant la traduction*
comprend déjà la liste de contrôle régionale; l'ajouter l'exécute donc deux
fois.

**Enregistrer cette combinaison** donne un nom au choix et l'ajoute à la liste
des flux de travail pour tout le monde, avec la mention *(combinaison)*. Les
personnes ayant les paramètres avancés peuvent renommer ou supprimer les
combinaisons sous Paramètres › Mise en forme › **Combinaisons**.

## Le genre de document

La plupart des flux de travail demandent ensuite le genre de document, par
exemple la **Collection** et la **Langue du rapport**. Certains éléments sont
vérifiés différemment selon le cas; **Vérifier le document** reste donc grisé
tant que les deux ne sont pas choisis.

## Éléments à vérifier

**Éléments à vérifier** énumère les sections (étapes) du flux de travail. La
boîte est fermée pour gagner de la place, et son titre indique combien de
sections sont choisies, par exemple *9 sections sur 9*. Ouvrez-la pour décocher
celles dont vous n'avez pas besoin cette fois-ci.

Certaines sections ne font quelque chose qu'une fois un choix fait, comme le
modèle à appliquer ou le format des nombres. Elles affichent ce choix au lieu
d'une case à cocher, et ne s'exécutent que si vous choisissez autre chose que
*Ne pas modifier*.

## Options

- **Appliquer les corrections automatiques** : les corrections sont faites dans
  une copie que vous pouvez télécharger. Le fichier téléversé n'est jamais
  modifié.
- **Utiliser l'IA pour les éléments qui en ont besoin** : certains éléments (un
  titre, les auteurs, une page couverture) sont vérifiés en interrogeant une IA
  sur de courts passages du document. Ce qu'elle relève est toujours présenté
  comme un point à vérifier. Sans cette option, ces éléments figurent dans
  le rapport, à confirmer à la main.
- Certains flux de travail demandent plus, comme un **numéro de document DM
  Apps** ou un deuxième document (l'autre version linguistique).

## Lancer la vérification

Téléversez le document et sélectionnez **Vérifier le document**. Pour le
vérifier de nouveau, par exemple selon une autre collection, changez le choix
et sélectionnez **Vérifier de nouveau**.

## Lire le rapport

La ligne de sommaire compte chaque type de résultat, par exemple *15 réussis ·
2 à vérifier · 0 problèmes · 6 à confirmer à la main*. Une courte légende
dessous explique chaque type :

- **Problème** : dit ce qui ne va pas, par exemple *La page couverture ne nomme
  aucune des sept collections de rapports*. Corrigez-le.
- **À vérifier** : dit quoi regarder, par exemple *Vérifiez que la page
  couverture nomme l'une des sept collections de rapports*. Quelque chose est
  peut-être fautif; regardez et décidez.
- **Corrigé** : corrigé automatiquement dans la copie à télécharger.
- **À confirmer à la main** : l'application ne peut pas vérifier cet élément.
  Ces éléments figurent, avec un `[ ]` vide, dans le rapport à télécharger. Seuls
  ceux qui ont une valeur à copier s'affichent aussi dans la page.
- Les éléments **réussis** sont regroupés et fermés sous chaque section.

*Trouvé :* montre les mots du document visés par l'élément, pour vous aider à
trouver l'endroit.

Le rapport couvre ce que l'application peut voir dans le fichier Word. Elle ne
voit pas la mise en page ni l'apparence du PDF final.

## Le document correspond-il à son modèle ?

Les listes de vérification du SCAS ont une section, **Mise en forme conforme au
modèle**, qui compare le document au modèle en usage pour son type et sa langue,
tiré de Paramètres › Mise en forme › Modèles. Elle porte sur :

- le format de page et les marges;
- l'apparence de chaque style : police, taille, couleur, alignement, retraits et
  espacement;
- le texte dans un style que le modèle n'a pas, ou dans le style *Normal*;
- les polices, tailles et couleurs définies à la main dans le texte;
- l'alignement, les retraits et l'espacement définis à la main sur les
  paragraphes.

Ces points sont toujours présentés comme **À vérifier**, car un rapport publié
comporte souvent de petites différences voulues. Le rapport énumère une même
différence une seule fois, avec le nombre de paragraphes où elle se trouve; dans
la copie avec commentaires, chacun de ces paragraphes a le sien. Les en-têtes,
les pieds de page et la taille du texte des tableaux ne sont pas comparés.

**Mise en forme résiduelle** cherche les paragraphes vides servant d'espacement,
les titres sans texte, les espaces superflues, les puces tapées, le texte en gras
utilisé comme titre, le soulignement, les paragraphes entièrement en italique et
le surlignage.

## Téléchargements

- **Télécharger le document corrigé** : apparaît quand quelque chose a été
  corrigé. Sinon, la page l'indique.
- **Inclure des commentaires sur les changements dans le document** : activez
  cette option pour télécharger le document avec des commentaires Word. Chaque
  paragraphe corrigé indique ce qui a changé et pour quel élément, et chaque
  problème ou point à vérifier figure sur son paragraphe. L'option fonctionne
  aussi quand rien n'a été corrigé. Supprimez les commentaires avant que le
  document aille plus loin.
- **Télécharger le rapport** : la liste complète en fichier texte : ce qui a été
  relevé et les éléments à confirmer à la main.

## Vérifications antérieures

**Vérifications antérieures**, au bas de la page, énumère les vérifications
faites dans ce navigateur. Les documents ne sont jamais conservés; une
vérification antérieure, c'est donc seulement son rapport.
