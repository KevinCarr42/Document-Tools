import io

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt

from src.formatting import elements
from src.formatting.runner import build_context
from src.formatting.snapshot import build_snapshot
from tests.test_formatting_csas import (
    TEMPLATE_DIR, TEMPLATE_FILES, _figure, _messages, _run, _save, _statuses, _table, _with_link, needs_templates,
)
from tests.test_formatting_rules import _rule


def _excerpts(outcome):
    return [finding.excerpt for finding in outcome.findings]


def _check(docx_bytes, check, **settings):
    _, outcome = _run(docx_bytes, _rule("a", "element_property", dict(settings, check=check)))
    return outcome


class TestCaptions:
    def _document(self):
        document = Document()
        document.add_paragraph("Table 1. Catch by year.", style="Caption")
        document.add_paragraph("Table 1 shows the catch.")
        document.add_paragraph("Table 3: Effort by year.")
        document.add_paragraph("Table 3 (continued).", style="Caption")
        document.add_paragraph("Figure 1. Map.", style="Caption")
        document.add_paragraph("Table A1. Appendix table.", style="Caption")
        return _save(document)

    def test_text_that_mentions_a_table_is_not_a_caption(self):
        found = elements.captions(build_snapshot(self._document()))
        assert [(caption.kind, caption.number, caption.expected) for caption in found] == [
            ("table", 1, 1), ("table", 3, 2), ("figure", 1, 1), ("table", 1, 1),
        ]

    def test_style_sequence_and_punctuation(self):
        document = self._document()
        assert _excerpts(_check(document, "caption.uses_style")) == ["Table 3: Effort by year."]
        assert _excerpts(_check(document, "caption.in_sequence")) == ["Table 3: Effort by year."]
        assert _excerpts(_check(document, "caption.punctuation_consistent")) == ["Table 3: Effort by year."]

    def test_lists_of_tables_are_left_out(self):
        document = Document()
        document.styles.add_style("Table of Figures", 1)
        document.add_paragraph("Table 1. Catch by year.", style="Caption")
        document.add_paragraph("Table 1. Catch by year.\t4", style="Table of Figures")
        assert _check(_save(document), "caption.in_sequence").status == "pass"


class TestTableFontSize:
    def test_text_under_7_points(self):
        document = Document()
        table = _table(document, [["Year", "Catch"], ["2020", "12"]])
        table.rows[1].cells[1].paragraphs[0].runs[0].font.size = Pt(6.5)
        table.rows[1].cells[0].paragraphs[0].runs[0].font.size = Pt(8)
        assert _excerpts(_check(_save(document), "table.font_at_least_7")) == ["6.5 pt: 12"]

    def test_size_from_the_paragraph_style(self):
        document = Document()
        style = document.styles.add_style("Tiny", 1)
        style.font.size = Pt(6)
        table = _table(document, [["Year", "Catch"]])
        table.rows[0].cells[0].paragraphs[0].style = style
        assert _messages(_check(_save(document), "table.font_at_least_7")) == ["formatting.el_table_small_text"]


def _field_link(document, text, split_paragraphs=False):
    # A HYPERLINK field: begin, instruction, separate, result, end.
    def run(paragraph, field_type=None, instruction=None, result=None):
        element = OxmlElement("w:r")
        if field_type:
            character = OxmlElement("w:fldChar")
            character.set(qn("w:fldCharType"), field_type)
            element.append(character)
        if instruction:
            node = OxmlElement("w:instrText")
            node.text = instruction
            element.append(node)
        if result:
            properties = OxmlElement("w:rPr")
            underline = OxmlElement("w:u")
            underline.set(qn("w:val"), "single")
            properties.append(underline)
            element.append(properties)
            node = OxmlElement("w:t")
            node.text = result
            element.append(node)
        paragraph._p.append(element)

    first = document.add_paragraph()
    run(first, "begin")
    run(first, instruction=' HYPERLINK "https://www.dfo-mpo.gc.ca/csas-sccs/')
    second = document.add_paragraph() if split_paragraphs else first
    run(second, instruction='"')
    run(second, "separate")
    run(second, result=text)
    run(second, "end")


class TestUnderline:
    def test_only_hyperlinks_are_underlined(self):
        document = Document(io.BytesIO(_with_link("the CSAS website", "https://www.dfo-mpo.gc.ca/csas-sccs/")))
        hyperlink_run = next(document.element.body.iter(qn("w:hyperlink"))).find(qn("w:r"))
        properties = OxmlElement("w:rPr")
        underline = OxmlElement("w:u")
        underline.set(qn("w:val"), "single")
        properties.append(underline)
        hyperlink_run.insert(0, properties)
        _field_link(document, "www.dfo-mpo.gc.ca/csas-sccs/")
        _field_link(document, "a field over two paragraphs", split_paragraphs=True)
        assert _check(_save(document), "paragraph.underline_only_links").status == "pass"
        document.add_paragraph().add_run("Important").font.underline = True
        assert _excerpts(_check(_save(document), "paragraph.underline_only_links")) == ["Important"]


class TestReferenceLinks:
    def test_doi_or_institution(self):
        for target in ("https://doi.org/10.1139/f2020-001", "https://www.dfo-mpo.gc.ca/x", "https://www.canada.ca/en.html",
                       "https://www.nasa.gov/", "https://www.ox.ac.uk/", "https://www2.gov.bc.ca/x", "mailto:csas@dfo-mpo.gc.ca"):
            assert _check(_with_link("a source", target), "link.doi_or_institution").status == "pass", target
        outcome = _check(_with_link("a source", "https://example.com/report"), "link.doi_or_institution")
        assert _messages(outcome) == ["formatting.el_link_source"]

    def test_csas_html_page(self):
        def link_in(text, target):
            document = Document(io.BytesIO(_with_link("link", target)))
            document.paragraphs[0].runs[0].text = text
            return _save(document)

        csas_pdf = link_in("DFO. 2020. Can. Sci. Advis. Sec. Res. Doc. 2020/001. ", "https://www.dfo-mpo.gc.ca/csas-sccs/Publications/ResDocs-DocRech/2020/2020_001-eng.pdf")
        library_copy = link_in("DFO. 2020. Can. Sci. Advis. Sec. Sci. Advis. Rep. 2020/001. ", "https://waves-vagues.dfo-mpo.gc.ca/library-bibliotheque/40871234.pdf")
        technical_report = link_in("Doe, J. 2020. Can. Tech. Rep. Fish. Aquat. Sci. 3300. ", "https://waves-vagues.dfo-mpo.gc.ca/library-bibliotheque/40871235.pdf")
        html_page = link_in("DFO. 2020. Can. Sci. Advis. Sec. Res. Doc. 2020/001. ", "https://www.dfo-mpo.gc.ca/csas-sccs/Publications/ResDocs-DocRech/2020/2020_001-eng.html")
        assert _check(csas_pdf, "link.csas_html_page").status == "problem"
        assert _check(library_copy, "link.csas_html_page").status == "problem"
        assert _check(technical_report, "link.csas_html_page").status == "pass"
        assert _check(html_page, "link.csas_html_page").status == "pass"


class TestPictureAltText:
    def _document(self, *alt_texts):
        document = Document()
        for _ in alt_texts:
            _figure(document, width=0.5)
        for properties, alt_text in zip(document.element.body.iter(qn("wp:docPr")), alt_texts):
            properties.set("descr", alt_text)
        return _save(document)

    def test_no_alt_text(self):
        assert _check(self._document(""), "picture.no_alt_text").status == "pass"
        assert _excerpts(_check(self._document("Canada wordmark"), "picture.no_alt_text")) == ["Canada wordmark"]

    def test_one_picture_has_the_expected_alt_text(self):
        expected = {"text": ["Please recycle"]}
        assert _check(self._document("Figure 1.", "please recycle"), "picture.alt_text_is", **expected).status == "pass"
        outcome = _check(self._document("Figure 1.", "Recycle"), "picture.alt_text_is", **expected)
        assert _excerpts(outcome) == ["Figure 1. | Recycle"]
        assert _check(self._document("Recycle"), "picture.alt_text_is").status == "skipped"


class TestHeadingCapitals:
    def test_typed_capitals_match_the_style(self):
        document = Document()
        document.styles["Heading 1"].font.all_caps = True
        document.add_heading("Introduction", level=1)
        document.add_heading("METHODS", level=1)
        document.add_heading("Study area", level=2)
        settings = {"no_skipped_levels": False, "no_empty": False, "caps_match_style": True}
        _, outcome = _run(_save(document), _rule("a", "heading_structure", settings))
        assert _excerpts(outcome) == ["Introduction"]
        assert _messages(outcome) == ["formatting.heading_caps_style"]


class TestAlphabetical:
    def test_paragraphs_in_alphabetical_order(self):
        document = Document()
        document.add_heading("REFERENCES CITED", level=1)
        for text in ("Brown, A. 2019. A title.", "DFO. 2020. A report.", "Doe, J. 2018. A paper.",
                     "Égal, B. 2017. Un titre.", "Clark, C. 2016. Out of place."):
            document.add_paragraph(text)
        _, outcome = _run(_save(document), _rule("a", "order", {"alphabetical": "whole_document"}))
        assert outcome.status == "problem"
        assert _excerpts(outcome) == ["Clark, C. 2016. Out of place."]
        assert outcome.findings[0].params == {"previous": "Égal, B. 2017. Un titre."}


class TestDocumentProperties:
    LAYOUT = {"facts": [{"key": key, "method": "user_input"} for key in ("document_type", "language", "citation_authors")]}
    LISTS = {"types": {"rows": [
        {"key": "res", "language": "en", "pdf_author": "{citation_authors}", "keywords": "DFO; CSAS; Research Document"},
        {"key": "sar", "language": "en", "pdf_author": "DFO. CSAS", "keywords": "DFO; CSAS; Science Advisory Report"},
    ]}}
    INPUTS = {"document_type": "res", "language": "en", "citation_authors": "Doe, J., and Roe, A."}

    def _document(self, **properties):
        document = Document()
        document.add_paragraph("Text.")
        for name, value in properties.items():
            setattr(document.core_properties, name, value)
        return _save(document)

    def _run(self, docx_bytes, rule):
        return _run(docx_bytes, rule, layout=self.LAYOUT, lists=self.LISTS, inputs=self.INPUTS)

    def _settings(self, column):
        return {"list": "types", "where": {"key": "document_type", "language": "language"}, "column": column}

    def test_matches_the_list(self):
        settings = dict(self._settings("keywords"), check="keywords_matches")
        _, outcome = self._run(self._document(keywords="DFO;CSAS;Research Document"), _rule("a", "document_property", settings))
        assert outcome.status == "pass"
        _, outcome = self._run(self._document(keywords="DFO;CSAS;Science Advisory Report"), _rule("a", "document_property", settings))
        assert _messages(outcome) == ["formatting.doc_property_differs"]
        assert _excerpts(outcome) == ["DFO; CSAS; Science Advisory Report"]
        assert outcome.findings[0].params["expected"] == "DFO; CSAS; Research Document"

    def test_fix_fills_in_the_citation_authors(self):
        settings = dict(self._settings("pdf_author"), property="author")
        checked, outcome = self._run(self._document(author="DFO-MPO"), _rule("a", "set_document_property", settings, mode="fix"))
        assert outcome.status == "fixed"
        assert Document(io.BytesIO(checked)).core_properties.author == "Doe, J., and Roe, A."
        _, outcome = self._run(checked, _rule("a", "set_document_property", settings, mode="fix"))
        assert outcome.status == "pass"

    def test_without_an_expected_value(self):
        _, outcome = self._run(self._document(), _rule("a", "document_property", {"check": "title_matches"}))
        assert outcome.status == "skipped"


@needs_templates
class TestDocumentPropertiesOnTheTemplates:
    def test_research_document_and_science_response(self, tmp_path):
        checked, statuses, _ = _statuses("csas_final", (TEMPLATE_DIR / TEMPLATE_FILES[("res", "en")]).read_bytes(),
                                         tmp_path, stage_keys=["accessibility_word"])
        properties = Document(io.BytesIO(checked)).core_properties
        assert properties.author == "[Authors, I]."
        assert properties.title == "[Title - must be exactly as it appears on the cover page]"
        # The template's keywords differ only in the spaces after the semicolons, so they are left alone.
        assert properties.keywords == "Fisheries and Oceans Canada;Canadian Science Advisory Secretariat;Research Document"
        assert [statuses[key] for key in ("ac_title", "ac_author", "ac_keywords")] == ["pass", "pass", "pass"]

        checked, _, _ = _statuses("csas_final", (TEMPLATE_DIR / TEMPLATE_FILES[("srr", "fr")]).read_bytes(),
                                  tmp_path, stage_keys=["accessibility_word"])
        properties = Document(io.BytesIO(checked)).core_properties
        assert properties.author == "Pêches et Océans Canada. Secrétariat canadien des avis scientifiques"
        assert properties.keywords == "Pêches et Océans Canada;Secrétariat canadien des avis scientifiques;Réponse des Sciences"


class TestRunFormatting:
    def test_formatting_from_the_text_and_its_style(self):
        document = Document()
        style = document.styles.add_style("Latin", 1)
        style.font.italic = True
        paragraph = document.add_paragraph("Cod (", style="Latin")
        paragraph.add_run("Gadus")
        paragraph.add_run(" morhua").italic = True
        paragraph.add_run(")").italic = False
        paragraph.add_run("1").font.superscript = True
        snapshot = build_snapshot(_save(document))
        block = snapshot.blocks[0]
        formatting = elements.character_formatting(snapshot.document, block)
        assert len(formatting) == len(block.text) == len("Cod (Gadus morhua)1")
        assert [marks.italic for marks in formatting] == [True] * 17 + [False, True]
        assert elements.marked_text(snapshot.document, block) == "<i>Cod (Gadus morhua</i>)<i><sup>1</sup></i>"


class TestSpeciesNames:
    def test_names_italic_somewhere_are_italic_everywhere(self):
        document = Document()
        paragraph = document.add_paragraph("Atlantic cod (")
        paragraph.add_run("Gadus morhua").italic = True
        paragraph.add_run(") and grey seal (")
        paragraph.add_run("Halichoerus").italic = True
        paragraph.add_run(" grypus").italic = True
        paragraph.add_run(").")
        document.add_paragraph().add_run("Aussi disponible en français").italic = True
        document.add_paragraph("DFO. 2024. Atlantic Cod (Gadus morhua) Stock Assessment.", style="Normal")
        paragraph = document.add_paragraph("Diet of ")
        paragraph.add_run("G. morhua").italic = True
        paragraph.add_run(" and Gadus spp. Aussi disponible en français.")
        outcome = _check(_save(document), "species.italic")
        assert _messages(outcome) == ["formatting.el_species_italic"] * 2
        assert _excerpts(outcome) == [
            "DFO. 2024. Atlantic Cod (Gadus morhua) Stock Assessment.",
            "Diet of G. morhua and Gadus spp. Aussi disponible en fran…",
        ]

    def test_no_italic_names(self):
        document = Document()
        document.add_paragraph("Atlantic cod (Gadus morhua).")
        assert _check(_save(document), "species.italic").status == "pass"


class TestAddressMarkers:
    def _document(self, superscript_second):
        document = Document()
        authors = document.add_paragraph("Jane Smith")
        authors.add_run("1,*").font.superscript = True
        authors.add_run(" and Ann Roe")
        authors.add_run("2").font.superscript = superscript_second
        address = document.add_paragraph()
        address.add_run("1").font.superscript = True
        address.add_run("Fisheries and Oceans Canada\nMoncton, New Brunswick, E1C 9B6")
        return _save(document)

    def test_markers_are_superscript(self):
        assert _check(self._document(True), "paragraph.markers_superscript").status == "pass"
        outcome = _check(self._document(False), "paragraph.markers_superscript")
        assert _excerpts(outcome) == ["Jane Smith1,* and Ann Roe2"]


class TestAiFormatting:
    def test_marks_are_sent_when_asked(self):
        document = Document()
        paragraph = document.add_paragraph("Jane Smith")
        paragraph.add_run("1").font.superscript = True
        layout = {"regions": [{"key": "all", "label": {"en": "All", "fr": "Tout"}, "method": "whole_document"}]}
        sent = []

        def model(prompt, message):
            sent.append(message)
            return '{"verdict": "ok", "findings": []}'

        for show_formatting in (False, True):
            settings = {"prompt": "format_addresses", "question": "Q", "regions": ["all"], "show_formatting": show_formatting}
            _run(_save(document), _rule("a", "ai_check", settings, mode="ai"), layout=layout, ai=model)
        assert "Jane Smith1" in sent[0] and "FORMATTING" not in sent[0]
        assert "Jane Smith<sup>1</sup>" in sent[1] and "FORMATTING" in sent[1]


class TestFoundOnRealDocuments:
    def test_appendix_captions_are_numbered_within_their_appendix(self):
        document = Document()
        for text in ("Table 1. Catch.", "Table A1.1. Effort.", "Table A1.2. Effort.", "Figure A2.0. Map.",
                     "Figure A2.1. Map.", "Table A3.1. Catch.", "Table A3.3. Catch."):
            document.add_paragraph(text, style="Caption")
        assert _excerpts(_check(_save(document), "caption.in_sequence")) == ["Table A3.3. Catch."]

    def test_figure_alt_text_with_or_without_the_period(self):
        alt_texts = ("Figure 1", "Figure 2.", "Map of the area")
        document = Document()
        for number in (1, 2, 3):
            _figure(document, width=2)
            document.add_paragraph(f"Figure {number}. Caption.", style="Caption")
        for properties, alt_text in zip(document.element.body.iter(qn("wp:docPr")), alt_texts):
            properties.set("descr", alt_text)
        assert _excerpts(_check(_save(document), "figure.alt_text_is_number")) == ["Figure 3. → Map of the area"]

    def test_references_in_the_csas_order(self):
        document = Document()
        document.add_heading("REFERENCES CITED", level=1)
        for text in ("Decker, A.S. 2010. One author.", "Decker, A.S., and Irvine, J.R. 2013. Two authors.",
                     "Decker, A.S., and Jones, B. 2009. Two authors, by the second surname.",
                     "Decker, A.S., Hawkshaw, M.A., and Patten, B.A. 2012. Three authors, by year.",
                     "Decker, A.S., Abel, C., and Ross, D. 2014. Three authors, by year.",
                     "DFO (Fisheries and Oceans Canada). 2009. An organisation.", "DFO. 2016. Again.",
                     "Table A1. Adapted from Weil et al. (2024). Not a reference, 1990.",
                     "Baumgartner, M.F., Cole, T.V.N., and Mate, B.R. 2003a. Out of place."):
            document.add_paragraph(text)
        _, outcome = _run(_save(document), _rule("a", "order", {"alphabetical": "whole_document"}))
        assert _excerpts(outcome) == ["Baumgartner, M.F., Cole, T.V.N., and Mate, B.R. 2003a. Out of place."]

    def test_second_author_initials_first_sorts_by_surname(self):
        document = Document()
        document.add_heading("REFERENCES CITED", level=1)
        for text in ("Gibson, A.J.F., and R.A. Myers. 2003a. Biological reference points.",
                     "Gibson, A.J.F., and Myers, R.A. 2003b. A Meta-analysis of carrying capacity."):
            document.add_paragraph(text)
        _, outcome = _run(_save(document), _rule("a", "order", {"alphabetical": "whole_document"}))
        assert outcome.status == "pass"

    def test_reference_authors_written_the_usual_way(self):
        document = Document()
        document.add_heading("REFERENCES CITED", level=1)
        for text in ("Decker, A.S. 2010. One author.", "Gibson, A.J.F., and Myers, R.A. 2003b. Surname first.",
                     "Gibson, A.J.F., and R.A. Myers. 2003a. Initials first.",
                     "Hall, B., Irvine, J.R., and Jones, C. 2011. Surname first.",
                     "Hall, B., Irvine, J.R., and C. Jones. 2012. Both ways.",
                     "DFO. 2016. No authors."):
            document.add_paragraph(text)
        _, outcome = _run(_save(document), _rule("a", "reference_authors", {"region": "whole_document"}))
        assert outcome.status == "problem"
        assert _excerpts(outcome) == [
            "Gibson, A.J.F., and R.A. Myers. 2003a. Initials first.",
            "Hall, B., Irvine, J.R., and C. Jones. 2012. Both ways.",
        ]
        assert [finding.message for finding in outcome.findings] == [
            "formatting.authors_initials_first", "formatting.authors_mixed",
        ]

    def test_citation_is_read_after_its_label(self):
        document = Document()
        document.styles.add_style("citation", 1)
        document.add_paragraph("Anderson, S.C. 2019. A reference on the same page.", style="citation")
        document.add_paragraph("Correct Citation for this Publication:")
        document.add_paragraph("DFO. 2025. The report. DFO Can. Sci. Advis. Sec. Sci. Advis. Rep. 2025/026.", style="citation")
        fact = {"key": "citation", "method": "paragraph_with_style", "style": ["citation"],
                "after": ["Correct citation for this publication"]}
        context = build_context(_save(document), {"facts": [fact]})
        assert context.facts["citation"].value.startswith("DFO. 2025.")
        context = build_context(_save(document), {"facts": [dict(fact, after=["Not in the document"])]})
        assert context.facts["citation"].value.startswith("Anderson")


class TestListStyles:
    STYLES = {"no_skipped_levels": False, "no_mixed": False, "styles": ["List Bullet", "List Number"]}

    def _list(self, settings, *paragraphs):
        document = Document()
        for text, style in paragraphs:
            document.add_paragraph(text, style=style)
        _, outcome = _run(_save(document), _rule("a", "list_structure", settings))
        return outcome

    def test_template_list_styles_pass(self):
        outcome = self._list(self.STYLES, ("First point.", "List Bullet"), ("Second step.", "List Number"))
        assert outcome.status == "pass"

    def test_other_list_style_and_typed_bullet(self):
        outcome = self._list(
            dict(self.STYLES, styles=["List Number"]),
            ("First point.", "List Bullet"), ("• A typed bullet.", None), ("- Another one.", None),
            ("-5 degrees is cold.", None),
        )
        assert _messages(outcome) == [
            "formatting.list_style", "formatting.list_typed_bullet", "formatting.list_typed_bullet",
        ]

    def test_no_styles_checks_nothing(self):
        settings = {"no_skipped_levels": False, "no_mixed": False}
        assert self._list(settings, ("• A typed bullet.", None)).status == "pass"

    def test_inline_enumerations(self):
        settings = {"no_skipped_levels": False, "no_mixed": False, "no_inline_enumerations": True}
        outcome = self._list(
            settings,
            ("The advice shall include (i) the status, (ii) the trend, and (iii) the outlook.", None),
            ("Two options: (a) close the fishery or (b) keep it open.", None),
            ("Figure 1. Landings (a), effort (b), and catch rate (c).", "Caption"),
            ("Sites (1), (2), and (3) were sampled.", None),
        )
        assert _excerpts(outcome) == [
            "The advice shall include (i) the status, (ii) the trend, and (iii) the outlook.",
            "Sites (1), (2), and (3) were sampled.",
        ]


class TestRunningHeader:
    LAYOUT = {
        "regions": [{"key": "running_header", "label": {"en": "Header", "fr": "En-tête"}, "method": "header", "page": "running"}],
        "facts": [
            {"key": "title", "method": "user_input", "input": "title"},
            {"key": "title_running", "method": "table_row", "region": "running_header", "row": 1, "extract": r"([^\n]+)\Z"},
        ],
    }

    def _document(self, title_alignment=WD_ALIGN_PARAGRAPH.RIGHT, region_alignment=None, sections=1, other_title=None):
        document = Document()
        document.add_paragraph("Body.")
        table = document.sections[0].header.add_table(rows=1, cols=2, width=Inches(6))
        table.rows[0].cells[0].text = "Pacific Region"
        table.rows[0].cells[1].text = "Coho Stock Assessment for 2022"
        table.rows[0].cells[0].paragraphs[0].alignment = region_alignment
        table.rows[0].cells[1].paragraphs[0].alignment = title_alignment
        for _ in range(sections - 1):
            section = document.add_section()
            if other_title:
                section.header.is_linked_to_previous = False
                other = section.header.add_table(rows=1, cols=2, width=Inches(6))
                other.rows[0].cells[0].text = "Pacific Region"
                other.rows[0].cells[1].text = other_title
        return _save(document)

    def _outcome(self, docx_bytes, rule_type, settings, title="INTERIOR FRASER COHO (ONCORHYNCHUS KISUTCH) STOCK ASSESSMENT FOR 2022"):
        _, outcome = _run(docx_bytes, _rule("a", rule_type, settings), layout=self.LAYOUT, inputs={"title": title})
        return outcome

    def test_region_left_and_title_right(self):
        settings = {"check": "row.left_then_right", "region": "running_header"}
        assert self._outcome(self._document(), "element_property", settings).status == "pass"
        centred = self._document(title_alignment=WD_ALIGN_PARAGRAPH.CENTER)
        assert _excerpts(self._outcome(centred, "element_property", settings)) == ["Coho Stock Assessment for 2022"]
        right = self._document(region_alignment=WD_ALIGN_PARAGRAPH.RIGHT)
        assert _excerpts(self._outcome(right, "element_property", settings)) == ["Pacific Region"]

    def test_the_header_title_is_a_shortened_cover_title(self):
        settings = {"values": ["title", "title_running"], "ignore_case": True, "shortened": True}
        assert self._outcome(self._document(), "values_equal", settings).status == "pass"
        assert self._outcome(self._document(), "values_equal", settings, title="COHO STOCK STATUS FOR 2022").status == "problem"
        assert self._outcome(self._document(), "values_equal", dict(settings, shortened=False)).status == "problem"

    def test_the_header_is_the_same_in_every_section(self):
        settings = {"check": "running_headers_same"}
        assert self._outcome(self._document(sections=2), "document_property", settings).status == "pass"
        changed = self._document(sections=2, other_title="Coho Stock Assessment for 2023")
        assert _messages(self._outcome(changed, "document_property", settings)) == ["formatting.doc_running_headers"]

    def test_reading_the_headers_adds_none(self):
        document = Document(io.BytesIO(self._document(sections=2)))
        elements.running_header_texts(document)
        assert document.sections[1].header.is_linked_to_previous


class TestAddressBreaks:
    SETTINGS = {"check": "paragraph.address_breaks"}

    def _outcome(self, *paragraphs):
        document = Document()
        document.add_paragraph("A.D. Taylor1 and D. Raab2")
        for lines in paragraphs:
            paragraph = document.add_paragraph(lines[0])
            for line in lines[1:]:
                run = paragraph.add_run()
                run.add_break()
                run.add_text(line)
        _, outcome = _run(_save(document), _rule("a", "element_property", self.SETTINGS))
        return outcome

    def test_an_address_with_line_breaks_passes(self):
        address = ("1Fisheries and Oceans Canada", "1 Challenger Drive", "Dartmouth, Nova Scotia, B2Y 4A2")
        assert self._outcome(address, ("2Gulf Fisheries Centre", "Moncton, NB E1C 9B6")).status == "pass"

    def test_address_lines_as_paragraphs_are_found(self):
        outcome = self._outcome(("Fisheries and Oceans Canada",), ("1 Challenger Drive",), ("Dartmouth, Nova Scotia, B2Y 4A2",))
        assert _excerpts(outcome) == ["Dartmouth, Nova Scotia, B2Y 4A2"]

    def test_an_address_on_one_line_is_found(self):
        outcome = self._outcome(("Fisheries and Oceans Canada, 1 Challenger Drive, Dartmouth, NS B2Y 4A2",))
        assert _messages(outcome) == ["formatting.el_paragraph_address_breaks"]
