# Créer des flux de mise en forme

*Pour les personnes qui gèrent l'application. Activez d'abord **Afficher les
paramètres avancés** au bas de **Paramètres**.*

Les flux de travail de mise en forme se créent et se modifient dans
**Paramètres › Flux de mise en forme**, sans programmation.

## S'y retrouver

- En haut : la liste **Flux de travail**, avec à côté **Nouveau flux de
  travail**, **Ordre dans les listes** et (s'il y en a) **Rétablir un flux de
  travail supprimé**.
- Dessous, une boîte avec l'**état** du flux (version publiée, modifications non
  publiées, **Publier**, **Historique**) et **Offert à**.
- Puis quatre onglets : **Étapes et éléments** (où se fait l'essentiel du
  travail), **Nom et description**, **Cases et options** et **Tester sur un
  document**.

## L'organisation d'un flux de travail

- Un **flux de travail** est une liste de vérification, comme *SCAS : mise en
  forme avant la traduction*.
- Il est divisé en **étapes** (sections), comme *Titre*, *Tableaux* ou
  *Références*. Les utilisateurs peuvent décocher une étape pour la sauter.
- Chaque étape contient des **éléments**. Un élément est l'un des suivants :
  - **un élément à cocher à la main** : l'application ne peut pas le vérifier;
    l'utilisateur le confirme;
  - **une vérification** : l'application examine le document et signale;
  - **une correction** : l'application corrige le document;
  - **une vérification par IA** : l'application interroge une IA sur un court
    passage du document.

## Créer un flux de travail

Ouvrez **Nouveau flux de travail** et choisissez le point de départ :

- **Une copie d'un flux de travail existant** : la façon la plus rapide de
  créer une variante.
- **Une liste de vérification dans un document Word** : les titres deviennent
  des étapes, et chaque ligne à case à cocher, numérotée ou à puce devient un
  élément à cocher à la main. Le flux peut servir de liste de vérification tout
  de suite, et les éléments peuvent être automatisés un à un.
- **Rien (vide)**.

Donnez-lui un nom en anglais, en français ou dans les deux langues, puis
sélectionnez **Créer le flux de travail**. Un nouveau flux n'est offert à personne tant qu'il n'est pas
publié.

## Modifier des éléments

L'onglet **Étapes et éléments** énumère chaque étape en gras, avec ses éléments
en retrait dessous. Choisissez un élément, et son formulaire s'ouvre à droite :

- **Titre** et **Texte d'aide**, en anglais et en français : ce que voient les
  utilisateurs.
- **Paramètres** : ce que l'élément recherche. Ils dépendent du type
  d'élément.
- **Si ce n'est pas le cas, signaler** : **Problème**, ou le plus doux **À
  vérifier**.
- **Exécuter seulement pour** : limite l'élément à certains types de documents
  ou à certaines langues. Laissez *Tous* pour l'exécuter sur chaque document.
- **Désactivée** : garde l'élément dans le flux sans l'exécuter.

Sélectionnez **Enregistrer l'élément**. Les motifs de recherche (expressions
régulières) se trouvent sous **Avancé**; n'y touchez pas à moins de les
connaître.

Utilisez **Monter** et **Descendre**, sous la liste, pour déplacer ce qui est
choisi, un élément ou une étape, et **Supprimer** pour l'enlever. **Déplacer
vers une autre étape**, sous le formulaire d'un élément, le déplace ailleurs.
Un élément supprimé peut être récupéré avec
**Abandonner les modifications non publiées**, qui annule tout depuis la
dernière publication.

## Ajouter des éléments et des étapes

**Ajouter un élément** demande *Que doit faire cet élément?* et propose des
points de départ, comme *Vérifier qu'un texte est présent ou absent*,
*Vérifier par rapport à une liste*, *Demander à l'IA* ou *Corriger quelque
chose automatiquement*. Vous pouvez aussi **Copier un élément d'un autre flux
de travail**. Si l'application ne sait pas encore faire quelque chose, elle le
dit; ajoutez-le pour l'instant comme élément à cocher à la main.

**Ajouter une étape** ajoute une section. Choisissez une étape dans la liste
pour la renommer et indiquer si elle est **Cochée par défaut**. Une étape ne
peut être supprimée qu'une fois vide.

## Tester avant de publier

L'onglet **Tester sur un document** exécute le flux tel quel, modifications non
publiées comprises, sur un document que vous téléversez. Rien n'est enregistré
et les utilisateurs ne sont pas touchés. Une fois un document de test
téléversé, **Essayer cet élément sur le document de test**, sous un élément,
exécute cet élément seul.

## Publier

Les modifications sont enregistrées au fur et à mesure, comme *modifications
non publiées*. Les utilisateurs gardent la version publiée jusqu'à ce que vous
publiiez :

1. Remplissez **Qu'est-ce qui a changé?** (conservé dans l'historique).
2. Sélectionnez **Publier**. S'il faut d'abord corriger quelque chose,
   l'application l'énumère.

## Une langue à la fois

Un flux de travail, une étape ou un élément peut être enregistré avec un nom
dans une seule langue, puis traduit plus tard. D'ici là :

- l'étape ou l'élément est marqué en orange dans sa liste, par exemple
  *français manquant*, et l'étiquette de la case vide est en orange;
- **Pas encore traduit**, au-dessus de **Publier**, énumère tout ce qui manque.
  La publication reste possible, et les personnes qui utilisent l'autre langue
  voient le texte qui s'y trouve.

**Abandonner les modifications non publiées** efface tout depuis la dernière
publication. **Historique** énumère chaque version : **Comparer avec la version
actuelle** montre les différences, et **Restaurer** ramène une ancienne
version sous forme de modifications non publiées.

## Qui voit un flux de travail, et dans quel ordre

- **Offert à** : **Personnel** (la page Mise en forme), **Auteurs**
  (l'application pour les auteurs) ou les deux. Le changement prend effet
  immédiatement, sans publication.
- **Ordre dans les listes** (à côté de la liste des flux) fixe l'ordre des flux
  dans la page Mise en forme et dans l'application pour les auteurs. Utilisez
  les flèches. Ce changement prend aussi effet immédiatement.

## Cases et options

Dans l'onglet **Cases et options** :

- **Deuxième document** : non utilisé, facultatif (par exemple, la traduction)
  ou obligatoire.
- Si **Appliquer les corrections automatiques** est coché au départ.
- S'il faut lire les détails de la publication dans **DM Apps** quand un numéro
  de document DM Apps est entré.
- **Suggérer de renvoyer le document** quand il a au moins un certain nombre de
  problèmes.
- S'il faut offrir de réduire la taille des images.
- **Cases que l'utilisateur remplit**, comme un numéro de rapport.

## Supprimer et rétablir

**Supprimer ce flux de travail**, au bas de l'onglet **Nom et description**, le
met de côté; il n'est pas effacé. **Rétablir un flux de travail supprimé** le
ramène, historique compris. Un flux de travail ne peut pas être supprimé tant
qu'un autre flux l'inclut.

## Listes, modèles, dispositions et le reste

Les autres sections en haut des paramètres de mise en forme. **Listes**,
**Modèles** et **Application pour les auteurs** ont aussi leur propre carte
dans la page Paramètres. Les instructions générales derrière les éléments d'IA
se trouvent sous la carte **Invites pour l'IA en mise en forme** (voir
[Termes privilégiés et invites](help?topic=terms_and_prompts)).

- **Listes** : les tables de référence utilisées par les éléments, comme le nom,
  l'ISSN et le préfixe de catalogue de chaque collection du SCAS. Modifiez-les
  comme un tableur, puis **Enregistrer les modifications**. Les listes passent
  par les mêmes étapes de publication et d'historique que les flux.
- **Modèles** : le modèle Word de chaque collection et de chaque langue, avec
  lequel certains éléments comparent les documents. Voir *Mettre à jour un
  modèle* ci-dessous.
- **Combinaisons** : les flux de travail que le personnel a enregistrés dans la
  page Mise en forme pour les exécuter ensemble. Renommez-en une ou
  supprimez-la. Celle dont les flux ne sont plus offerts dans la page Mise en
  forme, ou ne vérifient plus le même type de document, est signalée comme ne
  pouvant pas être exécutée.
- **Application pour les auteurs** : les paramètres de l'application pour les
  auteurs; voir [Paramètres avancés](help?topic=advanced_settings).
- **Disposition de document** *(avancé)* : où se trouvent les parties d'un type
  de document et comment les valeurs y sont lues. *Tout document Word* n'en a
  aucune, ce qui est normal. Chaque flux de ce type de document en dépend;
  testez donc une modification avant de la publier, et demandez à un
  développeur en cas de doute.
- **Exporter et importer** : enregistrer un flux de travail, avec les listes et
  la disposition dont il a besoin, dans un seul fichier, comme copie de
  sauvegarde ou pour le transférer vers une autre copie de l'application. Une
  importation arrive sous forme de modifications non publiées.

## Mettre à jour un modèle

Un nouveau modèle, par exemple quand les Publications scientifiques en mettent
un à jour, passe par deux étapes avant qu'une vérification l'utilise :

1. **Téléverser un nouveau modèle** : choisissez le type de document, ce à quoi
   il est destiné et la langue, puis téléversez le fichier. Il est enregistré
   comme nouveau, et les vérifications continuent d'utiliser le modèle actuel.
2. **Vérifier les nouveaux modèles** : chaque nouveau téléversement montre ce
   qui a changé par rapport au modèle utilisé pour la même collection et la
   même langue. Cela comprend les parties dont le texte a changé (l'ancien et
   le nouveau texte côte à côte), les styles ajoutés ou retirés, et les images.
   Une partie présente dans le modèle actuel mais absente du nouveau est
   signalée, car les éléments qui la comparent n'auraient rien à comparer.
   Sélectionnez ensuite **Commencer à utiliser ce modèle**, ou **Supprimer**.

Les modèles précédents sont conservés sous **Modèles utilisés et
précédents**, où **Utiliser de nouveau** en ramène un. Les modèles utilisés
sont aussi offerts aux auteurs, à télécharger dans l'application pour les
auteurs.
