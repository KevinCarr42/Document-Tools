# An item's title says how the document should be ("The cover page names one
# of the seven report series"). Under "Problem" that reads as if the title were
# the problem, so a result is titled by what was found instead.

# The title of each item the app ships with, in English -> what to say when
# the document doesn't meet it, (English, French). An item with another title
# is introduced with "Not met:".
PROBLEM_TITLES = {
    "Page size and margins match the template": (
        "The page size or margins do not match the template",
        "Le format de page ou les marges ne correspondent pas au modèle"),
    "Styles look the same as in the template": (
        "Some styles do not look the same as in the template",
        "Des styles n'ont pas la même apparence que dans le modèle"),
    "The text uses the template's styles": (
        "Some text does not use the template's styles",
        "Du texte n'utilise pas les styles du modèle"),
    "No fonts, sizes, or colours are set by hand": (
        "Some fonts, sizes, or colours are set by hand",
        "Des polices, des tailles ou des couleurs sont définies à la main"),
    "No alignment, indents, or spacing are set by hand": (
        "Some alignment, indents, or spacing are set by hand",
        "Des alignements, des retraits ou des espacements sont définis à la main"),
    # Leftover formatting
    "There are no blank paragraphs used as spacing": (
        "Blank paragraphs are used as spacing", "Des paragraphes vides servent d'espacement"),
    "There are no extra spaces in the text": (
        "There are extra spaces in the text", "Il y a des espaces superflues dans le texte"),
    "Headings use a heading style, not bold text": (
        "Some headings are body text in bold", "Des titres sont du texte courant en gras"),
    "No paragraph is all in italics": (
        "Some paragraphs are all in italics", "Des paragraphes sont entièrement en italique"),
    "No text is highlighted": ("Some text is highlighted", "Du texte est surligné"),
    "Table cells are not coloured": (
        "Some table cells are coloured", "Des cellules de tableau sont colorées"),
    # General and body
    "There are no comments in the document": (
        "The document still has comments", "Le document contient encore des commentaires"),
    "There are no tracked changes in the document": (
        "The document still has tracked changes", "Le document contient encore des modifications suivies"),
    "There is no security designation watermark": (
        "The document has a watermark", "Le document a un filigrane"),
    "The numbers that tie authors to addresses are superscript": (
        "The numbers that tie authors to addresses are not all superscript",
        "Les chiffres qui lient les auteurs aux adresses ne sont pas tous en exposant"),
    "No colons, semicolons, or periods at the end of headings": (
        "Some headings end with a colon, semicolon, or period",
        "Des titres se terminent par un deux-points, un point-virgule ou un point"),
    "Heading levels are not skipped": ("A heading level is skipped", "Un niveau de titre est sauté"),
    "List levels are not skipped": ("A list level is skipped", "Un niveau de liste est sauté"),
    "Bulleted lists and numbered lists are not mixed": (
        "Bullets and numbers are mixed in the same list", "Des puces et des numéros sont mélangés dans une même liste"),
    "URLs are replaced with meaningful link text": (
        "Some links show their URL instead of meaningful text",
        "Des liens affichent leur adresse URL au lieu d'un texte significatif"),
    "Headings 1 and 2 are uppercase": (
        "Some level 1 or 2 headings are not uppercase", "Des titres de niveau 1 ou 2 ne sont pas en majuscules"),
    "There are no empty headings (empty bookmarks in the Navigation Pane)": (
        "Some headings are empty (empty bookmarks in the Navigation Pane)",
        "Des titres sont vides (signets vides dans le volet de navigation)"),
    "The capitalisation of each heading matches its heading style": (
        "The capitalisation of some headings does not match their heading style",
        "La casse de certains titres ne correspond pas à leur style de titre"),
    "Bulleted and numbered lists use the template styles": (
        "Some lists do not use the template styles", "Des listes n'utilisent pas les styles du modèle"),
    "Long in-line enumerations are avoided": (
        "There are long in-line enumerations", "Il y a de longues énumérations dans le texte"),
    "Underlining is used only for hyperlinks": (
        "Some text that is not a hyperlink is underlined", "Du texte qui n'est pas un hyperlien est souligné"),
    "Scientific species names are in italics everywhere, including the title and the citation": (
        "Some scientific species names are not in italics", "Des noms scientifiques d'espèces ne sont pas en italique"),

    # Tables and figures
    "Tables have no blank cells": ("Some tables have blank cells", "Des tableaux ont des cellules vides"),
    "Tables fit the width of the page (landscape for wide tables)": (
        "Some tables are wider than the page (use landscape for wide tables)",
        "Des tableaux dépassent la largeur de la page (utilisez l'orientation paysage pour les tableaux larges)"),
    "No layout tables are used (every table has a caption)": (
        "Some tables have no caption, so they may be layout tables",
        "Des tableaux n'ont pas de légende; il s'agit peut-être de tableaux de mise en page"),
    "Captions are above tables": (
        "Some table captions are not above their table", "Des légendes de tableau ne sont pas au-dessus de leur tableau"),
    "Table footnotes are below the table, not in an extra row": (
        "Some table footnotes are in an extra row instead of below the table",
        "Des notes de tableau sont dans une ligne supplémentaire au lieu d'être sous le tableau"),
    "Tables have header rows set to repeat, so they are tagged correctly in the PDF": (
        "Some tables have no header row set to repeat, so they won't be tagged correctly in the PDF",
        "Des tableaux n'ont pas de ligne d'en-tête réglée pour se répéter; ils ne seront pas bien balisés dans le PDF"),
    "Every table has a caption": ("Some tables have no caption", "Des tableaux n'ont pas de légende"),
    "Every figure has a caption": ("Some figures have no caption", "Des figures n'ont pas de légende"),
    "Table text is at least 7 points": (
        "Some table text is smaller than 7 points", "Du texte de tableau est plus petit que 7 points"),
    "Tables and figures are numbered in sequence": (
        "Tables or figures are not numbered in sequence", "Des tableaux ou des figures ne sont pas numérotés dans l'ordre"),
    "Caption punctuation is consistent": (
        "Caption punctuation is not consistent", "La ponctuation des légendes n'est pas uniforme"),
    "Captions use the caption styles": (
        "Some captions do not use the caption styles", "Des légendes n'utilisent pas les styles de légende"),
    "Each figure is one image file, with no floating objects": (
        "Some figures are made of several images or have floating objects",
        "Des figures sont composées de plusieurs images ou ont des objets flottants"),
    "Figures are positioned in line with text": (
        "Some figures are not in line with the text", "Des figures ne sont pas alignées sur le texte"),
    "Captions are below figures": (
        "Some figures have no caption below them", "Des figures n'ont pas de légende en dessous"),
    "Figures have no floating text": ("Some figures have floating text", "Des figures ont du texte flottant"),
    "Figures have alt text that gives only the figure number (for example Figure 1.)": (
        "The alt text of some figures is not just the figure number (for example Figure 1.)",
        "Le texte de remplacement de certaines figures n'est pas seulement le numéro de la figure (par exemple Figure 1.)"),

    # CSAS cover page, headers, and page numbers
    "The flag signature in the cover header matches the template, document language first": (
        "The flag signature in the cover header does not match the template (document language first)",
        "La signature avec drapeau dans l'en-tête de la page couverture ne correspond pas au modèle (la langue du document en premier)"),
    "The region in the cover header is the lead region in DM Apps": (
        "The region in the cover header is not the lead region in DM Apps",
        "La région dans l'en-tête de la page couverture n'est pas la région responsable dans DM Apps"),
    "The cover header names the series": (
        "The cover header does not name the series", "L'en-tête de la page couverture ne nomme pas la série"),
    "The cover header has the report number or its placeholder": (
        "The cover header has neither the report number nor its placeholder",
        "L'en-tête de la page couverture ne comporte ni le numéro du rapport ni son espace réservé"),
    "The Canada wordmark in the cover footer matches the template": (
        "The Canada wordmark in the cover footer does not match the template",
        "Le mot-symbole « Canada » dans le pied de page de la page couverture ne correspond pas au modèle"),
    "The cover footer has the month and year of publication or their placeholder": (
        "The cover footer has neither the month and year of publication nor their placeholder",
        "Le pied de page de la page couverture ne comporte ni le mois et l'année de publication ni leur espace réservé"),
    "The cover page is not numbered": ("The cover page is numbered", "La page couverture est numérotée"),
    "The region in the header of the other pages matches the cover page": (
        "The region in the header of the other pages does not match the cover page",
        "La région dans l'en-tête des autres pages ne correspond pas à la page couverture"),
    "The full or shortened title and the year in the header match the cover page": (
        "The title or the year in the header does not match the cover page",
        "Le titre ou l'année dans l'en-tête ne correspond pas à la page couverture"),
    "Pages after the cover page are numbered, continuing from 2": (
        "Pages after the cover page are not numbered, continuing from 2",
        "Les pages qui suivent la page couverture ne sont pas numérotées à partir de 2"),
    "The table of contents page is numbered in lowercase roman numerals": (
        "The table of contents page is not numbered in lowercase roman numerals",
        "La page de la table des matières n'est pas numérotée en chiffres romains minuscules"),
    "The abstract page is numbered in lowercase roman numerals": (
        "The abstract page is not numbered in lowercase roman numerals",
        "La page du résumé n'est pas numérotée en chiffres romains minuscules"),
    "In the header from page 2 on, the Region is left-aligned and the title is right-aligned": (
        "In the header from page 2 on, the Region is not left-aligned or the title is not right-aligned",
        "Dans l'en-tête à partir de la page 2, la région n'est pas alignée à gauche ou le titre n'est pas aligné à droite"),
    "The header from page 2 on is the same throughout": (
        "The header from page 2 on is not the same throughout", "L'en-tête à partir de la page 2 n'est pas le même partout"),

    # CSAS colophon, citation, and references
    "Line breaks are used at the end of mailing address lines": (
        "The mailing address lines do not end with line breaks",
        "Les lignes de l'adresse postale ne se terminent pas par des sauts de ligne"),
    "The foreword text matches the latest version of the correct template": (
        "The foreword text does not match the latest version of the correct template",
        "Le texte de l'avant-propos ne correspond pas à la version la plus récente du bon modèle"),
    'The "Published by" address, website, and email match the latest version of the template': (
        'The "Published by" address, website, or email does not match the latest version of the template',
        "L'adresse, le site Web ou le courriel sous « Publié par » ne correspond pas à la version la plus récente du modèle"),
    "Headings 1 to 3 are present in the table of contents": (
        "Some level 1 to 3 headings are missing from the table of contents",
        "Des titres de niveau 1 à 3 ne figurent pas dans la table des matières"),
    "Links to CSAS publications point to their HTML pages": (
        "Some links to CSAS publications do not point to their HTML pages",
        "Des liens vers les publications du SCAS ne renvoient pas à leurs pages HTML"),
    "CSAS and Government of Canada links point to pages in the document's language": (
        "Some CSAS or Government of Canada links point to pages in the other language",
        "Des liens du SCAS ou du gouvernement du Canada renvoient à des pages dans l'autre langue"),
    "The DFO flag signature in the cover header has no alt text": (
        "The DFO flag signature in the cover header has alt text; it should have none",
        "La signature avec drapeau du MPO dans l'en-tête de la page couverture a un texte de remplacement; elle ne devrait pas en avoir"),
    "The Canada wordmark in the cover footer has no alt text": (
        "The Canada wordmark in the cover footer has alt text; it should have none",
        "Le mot-symbole « Canada » dans le pied de page de la page couverture a un texte de remplacement; il ne devrait pas en avoir"),
    'The recycling logo\'s alt text is "Please recycle"': (
        'The recycling logo\'s alt text is not "Please recycle"',
        "Le texte de remplacement du logo de recyclage n'est pas « Please recycle »"),
    'The recycling logo\'s alt text is "S\'il vous plaît recycler"': (
        'The recycling logo\'s alt text is not "S\'il vous plaît recycler"',
        "Le texte de remplacement du logo de recyclage n'est pas « S'il vous plaît recycler »"),
    "The title in the citation matches the title on the cover page": (
        "The title in the citation does not match the title on the cover page",
        "Le titre dans la citation ne correspond pas au titre de la page couverture"),
    "The ISSN matches the series and language": (
        "The ISSN does not match the series and language", "L'ISSN ne correspond pas à la série et à la langue"),
    "The copyright year is the current year": (
        "The copyright year is not the current year", "L'année du droit d'auteur n'est pas l'année en cours"),
    "The references are in alphabetical order": (
        "The references are not in alphabetical order", "Les références ne sont pas en ordre alphabétique"),
    "The references write their authors the same way": (
        "The references do not all write their authors the same way",
        "Les références n'écrivent pas toutes leurs auteurs de la même façon"),
    "Links in the references use DOI handles or point to a government or academic site": (
        "Some links in the references are not DOIs or links to a government or academic site",
        "Des liens dans les références ne sont ni des identifiants DOI ni des liens vers un site gouvernemental ou universitaire"),
    'In English, the author of DFO publications in the references is "DFO", not "MPO"': (
        'The author of some DFO publications in the English references is "MPO" instead of "DFO"',
        "L'auteur de publications du MPO dans les références en anglais est « MPO » au lieu de « DFO »"),
    'In French, the author of DFO publications in the references is "MPO", not "DFO"': (
        'The author of some DFO publications in the French references is "DFO" instead of "MPO"',
        "L'auteur de publications du MPO dans les références en français est « DFO » au lieu de « MPO »"),

    # CSAS, both language versions and publication details
    "This document's citation matches the other-language citation in the other document": (
        "This document's citation does not match the other-language citation in the other document",
        "La citation de ce document ne correspond pas à la citation dans l'autre langue de l'autre document"),
    "The other-language citation here matches the other document's own citation": (
        "The other-language citation here does not match the other document's own citation",
        "La citation dans l'autre langue ne correspond pas à la citation de l'autre document"),
    "Both documents have the same number of tables": (
        "The two documents do not have the same number of tables", "Les deux documents n'ont pas le même nombre de tableaux"),
    "Both documents have the same number of figures": (
        "The two documents do not have the same number of figures", "Les deux documents n'ont pas le même nombre de figures"),
    "Both documents have the same number of headings": (
        "The two documents do not have the same number of headings", "Les deux documents n'ont pas le même nombre de titres"),
    "The copyright statement matches the template": (
        "The copyright statement does not match the template", "La mention de droit d'auteur ne correspond pas au modèle"),
    "The Open Government Licence statement matches the template": (
        "The Open Government Licence statement does not match the template",
        "La mention de la Licence du gouvernement ouvert ne correspond pas au modèle"),
    "The ISBN is a valid ISBN": ("The ISBN is not a valid ISBN", "L'ISBN n'est pas un ISBN valide"),
    "The two documents have different ISBNs": (
        "The two documents have the same ISBN", "Les deux documents ont le même ISBN"),
    "The two documents have the same report number": (
        "The two documents have different report numbers", "Les deux documents ont des numéros de rapport différents"),
    "The report number matches DM Apps": (
        "The report number does not match DM Apps", "Le numéro du rapport ne correspond pas à DM Apps"),
    "The ISBN matches DM Apps": ("The ISBN does not match DM Apps", "L'ISBN ne correspond pas à DM Apps"),
    "The catalogue number matches DM Apps": (
        "The catalogue number does not match DM Apps", "Le numéro de catalogue ne correspond pas à DM Apps"),
    "The title matches the title in DM Apps": (
        "The title does not match the title in DM Apps", "Le titre ne correspond pas au titre dans DM Apps"),
    "The title in the document properties is the citation's title": (
        "The title in the document properties is not the citation's title",
        "Le titre dans les propriétés du document n'est pas celui de la citation"),
    "The author in the document properties is the one for this document type": (
        "The author in the document properties is not the one for this document type",
        "L'auteur dans les propriétés du document n'est pas celui de ce type de document"),
    "The keywords in the document properties are the ones for this document type": (
        "The keywords in the document properties are not the ones for this document type",
        "Les mots-clés dans les propriétés du document ne sont pas ceux de ce type de document"),

    # Secondary publications: cover, explanatory, and title pages
    "The cover page names one of the seven report series": (
        "The cover page does not name any of the seven report series",
        "La page couverture ne nomme aucune des sept collections de rapports"),
    "Below the report title, the full name of every author is spelled out": (
        "Below the report title, some author names are not spelled out in full",
        "Sous le titre du rapport, des noms d'auteurs ne sont pas écrits au long"),
    "The year on the cover page is the year of publication": (
        "The year on the cover page is not the year of publication",
        "L'année sur la page couverture n'est pas l'année de publication"),
    "The report number is present to the right of the series title": (
        "The report number is missing to the right of the series title",
        "Le numéro du rapport ne figure pas à droite du titre de la collection"),
    "There is no page number on the cover page": (
        "The cover page has a page number; it should have none",
        "La page couverture porte un numéro de page; elle ne devrait pas en porter"),
    "The report has an explanatory material page after the cover page": (
        "The report has no explanatory material page after the cover page",
        "Le rapport ne contient pas de page de notes explicatives après la page couverture"),
    "The correct explanatory material template has been used for the series": (
        "The explanatory material template used is not the one for the series",
        "Le gabarit de notes explicatives utilisé n'est pas celui de la collection"),
    "The explanatory material page matches the template exactly": (
        "The explanatory material page does not match the template exactly",
        "La page de notes explicatives ne correspond pas exactement au gabarit"),
    "There is no page number on the explanatory material page": (
        "The explanatory material page has a page number; it should have none",
        "La page de notes explicatives porte un numéro de page; elle ne devrait pas en porter"),
    "Information on the title page is in the required order": (
        "Information on the title page is missing or not in the required order",
        "Des renseignements de la page de titre manquent ou ne sont pas dans l'ordre exigé"),
    "The report number on the title page matches the report number on the cover page exactly": (
        "The report number on the title page does not match the report number on the cover page",
        "Le numéro du rapport sur la page de titre ne correspond pas à celui de la page couverture"),
    "There are no symbols in the report title": (
        "The report title contains symbols", "Le titre du rapport contient des symboles"),
    "The report title on the title page matches the report title on the cover page exactly": (
        "The report title on the title page does not match the report title on the cover page",
        "Le titre du rapport sur la page de titre ne correspond pas à celui de la page couverture"),
    "The entire name of every author is spelled out on the title page": (
        "Some author names are not spelled out in full on the title page",
        "Des noms d'auteurs ne sont pas écrits au long sur la page de titre"),
    'If the title page shows a page number, it is the roman numeral "i"': (
        'The title page shows a page number other than the roman numeral "i"',
        "La page de titre affiche un numéro de page autre que le chiffre romain « i »"),
    "All pages after the title page have a visible page number": (
        "Some pages after the title page do not show a page number",
        "Des pages après la page de titre n'affichent pas de numéro de page"),

    # Secondary publications: colophon page
    "The colophon page is its own page, separate from the cover, explanatory material, and title pages": (
        "The colophon page is missing or shares a page with another section",
        "La page colophon est absente ou partage une page avec une autre section"),
    "The copyright statement is present exactly as required": (
        "The copyright statement is missing or not worded exactly as required",
        "La mention de droit d'auteur est absente ou n'est pas libellée exactement comme exigé"),
    "The Open Government Licence statement is present exactly as required": (
        "The Open Government Licence statement is missing or not worded exactly as required",
        "La mention de la Licence du gouvernement ouvert est absente ou n'est pas libellée exactement comme exigé"),
    "The catalogue number, ISBN, and ISSN are present, in that order": (
        "The catalogue number, ISBN, and ISSN are not all present in that order",
        "Le numéro de catalogue, l'ISBN et l'ISSN ne sont pas tous présents dans cet ordre"),
    "The year in the copyright statement is the current year": (
        "The year in the copyright statement is not the current year",
        "L'année de la mention de droit d'auteur n'est pas l'année en cours"),
    "The ISSN matches the series of the publication": (
        "The ISSN does not match the series of the publication", "L'ISSN ne correspond pas à la collection de la publication"),
    "The catalogue number matches the series and contains the report number": (
        "The catalogue number does not match the series or does not contain the report number",
        "Le numéro de catalogue ne correspond pas à la collection ou ne contient pas le numéro du rapport"),
    "The ISBN is a complete, valid number": (
        "The ISBN is not a complete, valid number", "L'ISBN n'est pas un numéro complet et valide"),
    "The citation gives each author as last name, comma, first initial": (
        "The citation does not give each author as last name, comma, first initial",
        "La citation ne présente pas chaque auteur ainsi : nom de famille, virgule, initiale du prénom"),
    'The citation separates authors with a period, not "and"': (
        'The citation separates authors with "and" instead of a period',
        "La citation sépare les auteurs par « et » au lieu d'un point"),
    "The year of publication in the citation is the current year": (
        "The year of publication in the citation is not the current year",
        "L'année de publication dans la citation n'est pas l'année en cours"),
    "The title in the citation matches the title on the cover page exactly": (
        "The title in the citation does not match the title on the cover page",
        "Le titre dans la citation ne correspond pas à celui de la page couverture"),
    "The series abbreviation in the citation is correct": (
        "The series abbreviation in the citation is not correct",
        "L'abréviation de la collection dans la citation n'est pas correcte"),
    "The report number in the citation is correct and followed by a colon": (
        "The report number in the citation is not correct or not followed by a colon",
        "Le numéro du rapport dans la citation n'est pas correct ou n'est pas suivi d'un deux-points"),
    'The colophon page has the visible roman numeral page number "ii"': (
        'The colophon page does not show the roman numeral page number "ii"',
        "La page colophon n'affiche pas le numéro de page « ii » en chiffres romains"),

    # Secondary publications: contents, lists, abstract, and résumé
    'The table of contents has visible roman numeral page numbers starting with "iii"': (
        'The table of contents does not show roman numeral page numbers starting with "iii"',
        "La table des matières n'affiche pas de numéros de page en chiffres romains à partir de « iii »"),
    "There are no headings missing from the table of contents": (
        "Some headings are missing from the table of contents", "Des titres manquent dans la table des matières"),
    "Headings in the table of contents link to the headings in the text": (
        "Some headings in the table of contents do not link to the headings in the text",
        "Des titres de la table des matières ne renvoient pas par lien aux titres dans le texte"),
    "The list of tables and list of figures follow the table of contents": (
        "The list of tables and list of figures do not follow the table of contents",
        "La liste des tableaux et la liste des figures ne suivent pas la table des matières"),
    "The list of tables has a visible roman numeral page number that continues from the page before": (
        "The list of tables does not show a roman numeral page number that continues from the page before",
        "La liste des tableaux n'affiche pas de numéro de page en chiffres romains qui suit celui de la page précédente"),
    "The list of figures has a visible roman numeral page number that continues from the page before": (
        "The list of figures does not show a roman numeral page number that continues from the page before",
        "La liste des figures n'affiche pas de numéro de page en chiffres romains qui suit celui de la page précédente"),
    "The report has an abstract": ("The report has no abstract", "Le rapport ne contient pas d'abstract"),
    "The report has a résumé": ("The report has no résumé", "Le rapport ne contient pas de résumé"),
    "The abstract has a visible roman numeral page number that continues from the page before": (
        "The abstract does not show a roman numeral page number that continues from the page before",
        "L'abstract n'affiche pas de numéro de page en chiffres romains qui suit celui de la page précédente"),
    "The résumé has a visible roman numeral page number that continues from the page before": (
        "The résumé does not show a roman numeral page number that continues from the page before",
        "Le résumé n'affiche pas de numéro de page en chiffres romains qui suit celui de la page précédente"),
    '"Résumé" is spelled with the correct accents': (
        '"Résumé" is not spelled with the correct accents', "« Résumé » n'est pas écrit avec les bons accents"),
    "The abstract precedes the résumé in an English report": (
        "The abstract does not come before the résumé, as it should in an English report",
        "L'abstract ne précède pas le résumé, comme il le devrait dans un rapport en anglais"),
    "The résumé precedes the abstract in a French report": (
        "The résumé does not come before the abstract, as it should in a French report",
        "Le résumé ne précède pas l'abstract, comme il le devrait dans un rapport en français"),
    "The citation from the colophon page is repeated exactly between the abstract heading and the abstract text": (
        "The citation from the colophon page is not repeated exactly between the abstract heading and the abstract text",
        "La citation de la page colophon n'est pas reprise exactement entre le titre de l'abstract et son texte"),
    "The citation under the résumé heading is the same one, not translated": (
        "The citation under the résumé heading is not the same one", "La citation sous le titre du résumé n'est pas la même"),
    "The abstract is about 200 words": (
        "The abstract is not about 200 words", "L'abstract ne compte pas environ 200 mots"),
    "The résumé is about 200 words": ("The résumé is not about 200 words", "Le résumé ne compte pas environ 200 mots"),
    "The content of the report follows the abstract and résumé": (
        "The content of the report could not be found after the abstract and résumé",
        "Le contenu du rapport est introuvable après l'abstract et le résumé"),
    'The first page of the content has a visible page number starting at "1"': (
        'The first page of the content does not show page number "1"',
        "La première page du contenu n'affiche pas le numéro de page « 1 »"),

    # Secondary publications: processing
    "The Word version includes its publication numbers (catalogue number, ISBN, and ISSN)": (
        "The Word version is missing some of its publication numbers (catalogue number, ISBN, and ISSN)",
        "Il manque des numéros de publication dans la version Word (numéro de catalogue, ISBN et ISSN)"),
    "The DOI typed in above is complete, with no extra characters at the end": (
        "The DOI typed in above is not complete, or has extra characters at the end",
        "Le DOI saisi ci-dessus n'est pas complet ou comporte des caractères supplémentaires à la fin"),
    "This series requires a DOI, and the colophon page has one": (
        "This series requires a DOI, but the colophon page does not have one",
        "Cette collection exige un DOI, mais la page colophon n'en porte pas"),
}

# The other titles the app ships with that read well after "Check that". Any
# other title is shown as it is, since it may not be a sentence.
SENTENCE_TITLES = frozenset((
    "Title case is used for English titles; sentence case is used for French titles",
    "Co-authors are separated by commas",
    'The last co-author is preceded by "and" in English and "et" in French',
    "Numbers are used after co-author names with a shared address",
    "In the citation, title case is used for English titles; sentence case is used for French titles",
    'Author names are written as "Surname, initial of first name." (for example Doe, J.)',
    "The order of authors matches the cover page",
    "Only one address is on the cover page: the address of the issuing establishment",
    "The address of each author is on the title page",
    "The address of the issuing establishment appears first",
    "Leftover formatting is cleaned up",
    "The chosen template's styles are applied",
    "Fonts and sizes set by hand are removed",
    "Blank paragraphs used as spacing and empty headings are removed",
    "Typed bullets, extra spaces, and punctuation after headings are corrected",
    "Numbers and punctuation follow the chosen language",
    "Proofing language is set and fields are flagged to update",
    "Header rows are set to repeat on every page",
    'Table text wrapping is "None"',
    "Fields are flagged to update when the document is opened",
    "Figures stay on the same page as their captions",
    "Tables stay on the same page as their captions",
    "The report number is added to the cover header",
    "The month and year of publication are added to the cover footer",
    "The ISBN is inserted on the colophon",
    "The catalogue number is inserted on the colophon",
    "The report number is added to the citations",
    "Figure alt text is set to the figure number",
))

# Titles that don't read well after "Check that", and what to say instead.
CHECK_TITLES = {
    "No colons, semicolons, or periods at the end of headings": (
        "Check that headings don't end with a colon, semicolon, or period",
        "Vérifiez qu'aucun titre ne se termine par un deux-points, un point-virgule ou un point"),
    'If the title page shows a page number, it is the roman numeral "i"': (
        'Check that any page number on the title page is the roman numeral "i"',
        "Vérifiez que tout numéro sur la page de titre est le chiffre romain « i »"),
    "Set the title in the document properties to the citation's title": (
        "Check that the title in the document properties is the citation's title",
        "Vérifiez que le titre dans les propriétés du document est celui de la citation"),
    "Set the author in the document properties for this document type": (
        "Check that the author in the document properties is the one for this document type",
        "Vérifiez que l'auteur dans les propriétés du document est celui de ce type de document"),
    "Set the keywords in the document properties for this document type": (
        "Check that the keywords in the document properties are the ones for this document type",
        "Vérifiez que les mots-clés dans les propriétés du document sont ceux de ce type de document"),
    'Add the accents to the heading "RÉSUMÉ"': (
        'Check that the heading "RÉSUMÉ" has its accents', "Vérifiez que le titre « RÉSUMÉ » a ses accents"),
    "Add the DOI to the colophon page, on the line below the publication numbers": (
        "Check that the DOI is on the colophon page, on the line below the publication numbers",
        "Vérifiez que le DOI figure à la page colophon, sur la ligne sous les numéros de publication"),
    "Add the DOI to the end of the citation on the colophon page": (
        "Check that the DOI is at the end of the citation on the colophon page",
        "Vérifiez que le DOI figure à la fin de la citation de la page colophon"),
    "Add the DOI to the end of the citation under the abstract heading": (
        "Check that the DOI is at the end of the citation under the abstract heading",
        "Vérifiez que le DOI figure à la fin de la citation sous le titre de l'abstract"),
    "Add the DOI to the end of the citation under the résumé heading": (
        "Check that the DOI is at the end of the citation under the résumé heading",
        "Vérifiez que le DOI figure à la fin de la citation sous le titre du résumé"),
}
