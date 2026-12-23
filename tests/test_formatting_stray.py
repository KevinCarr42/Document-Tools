import io
from pathlib import Path

import pytest
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from src.formatting import stray
from src.formatting.comments import AUTHOR, add_comments
from src.formatting.document_look import read_template
from src.formatting.rule_types import MAX_FINDINGS, Finding, _failed
from src.formatting.runner import Outcome
from src.formatting.snapshot import build_snapshot
from src.formatting.apply_template import apply_template_bytes

TEMPLATE = Path(__file__).resolve().parent.parent / "data" / "Templates2026" / "SAR-AS2026-eng.docx"


def _bytes(document):
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _document(edit):
    document = Document()
    edit(document)
    return _bytes(document)


def _texts(docx_bytes):
    return [paragraph.text for paragraph in Document(io.BytesIO(docx_bytes)).paragraphs]


class TestBlankParagraphs:
    def test_runs_of_blanks_and_empty_headings_go(self):
        def edit(document):
            for text in ("Cover", "", "", "Title"):
                document.add_paragraph(text)
            document.add_heading("Context", 1)
            for text in ("One", "", "", "", "Two", "", "Three"):
                document.add_paragraph(text)
            document.add_heading("", 2)
            document.add_paragraph("Four")

        fixed, removed = stray.remove_blank_paragraphs_bytes(_document(edit))
        # The cover's layout and a single blank paragraph stay.
        assert _texts(fixed) == ["Cover", "", "", "Title", "Context", "One", "Two", "", "Three", "Four"]
        assert removed == 4

    def test_tables_are_kept_apart(self):
        def edit(document):
            document.add_heading("Context", 1)
            document.add_table(1, 1)
            document.add_paragraph("")
            document.add_paragraph("")
            document.add_table(1, 1)

        fixed, removed = stray.remove_blank_paragraphs_bytes(_document(edit))
        assert removed == 1
        assert _texts(fixed) == ["Context", ""]

    def test_a_page_break_is_not_blank(self):
        def edit(document):
            document.add_heading("Context", 1)
            document.add_page_break()
            document.add_page_break()
            document.add_paragraph("Text")

        assert stray.remove_blank_paragraphs_bytes(_document(edit))[1] == 0


class TestTidyText:
    def _tidy(self, edit):
        return Document(io.BytesIO(stray.tidy_text_bytes(_document(edit))[0])).paragraphs

    def test_typed_bullets_become_list_items(self):
        def edit(document):
            document.add_paragraph("• First")
            document.add_paragraph("-\tSecond")
            document.add_paragraph("* Third")

        paragraphs = self._tidy(edit)
        assert [(paragraph.text, paragraph.style.name) for paragraph in paragraphs] == [
            ("First", "List Bullet"), ("Second", "List Bullet"), ("Third", "List Bullet"),
        ]

    def test_a_note_with_an_asterisk_is_not_a_bullet(self):
        def edit(document):
            document.add_paragraph("Some text")
            document.add_paragraph("* Preliminary data")

        assert self._tidy(edit)[1].text == "* Preliminary data"

    def test_extra_spaces_across_runs_keep_the_formatting(self):
        def edit(document):
            paragraph = document.add_paragraph("In Surette (2025) ")
            paragraph.add_run(", the  crab").italic = True

        paragraph = self._tidy(edit)[0]
        assert paragraph.text == "In Surette (2025), the crab"
        assert [run.italic for run in paragraph.runs] == [None, True]

    @pytest.mark.parametrize("text,expected", [
        ("Status:", "Status"), ("SCIENCE ADVICE;", "SCIENCE ADVICE"), ("Why?", "Why?"),
        ("THIS REPORT IS AVAILABLE FROM THE:.", "THIS REPORT IS AVAILABLE FROM THE:"),
        ("THIS REPORT IS AVAILABLE FROM THE:", "THIS REPORT IS AVAILABLE FROM THE:"),
        ("CE RAPPORT EST DISPONIBLE AUPRÈS DU :", "CE RAPPORT EST DISPONIBLE AUPRÈS DU :"),
    ])
    def test_punctuation_after_a_heading(self, text, expected):
        assert self._tidy(lambda document: document.add_heading(text, 1))[0].text == expected


class TestStrayChecks:
    def _found(self, find, edit):
        return [block.text for block in find(build_snapshot(_document(edit)))]

    def test_highlighting_and_italics(self):
        def edit(document):
            document.add_paragraph().add_run("Marked").font.highlight_color = WD_COLOR_INDEX.YELLOW
            document.add_paragraph().add_run("A caption written wholly in italics, " * 3).italic = True
            document.add_paragraph("A species, ").add_run("Morone saxatilis").italic = True

        assert self._found(stray.highlighted, edit) == ["Marked"]
        assert len(self._found(stray.italic_paragraphs, edit)) == 1

    def test_bold_text_used_as_a_heading(self):
        def edit(document):
            document.add_paragraph().add_run("Ecosystem Considerations").bold = True
            document.add_paragraph("Not all ").add_run("bold").bold = True

        assert self._found(stray.bold_headings, edit) == ["Ecosystem Considerations"]

    def test_grey_cells_are_fine(self):
        def edit(document):
            for fill in ("D9D9D9", "FFC000"):
                cell = document.add_table(1, 1).cell(0, 0)
                cell.text = fill
                shading = OxmlElement("w:shd")
                shading.set(qn("w:fill"), fill)
                cell._tc.get_or_add_tcPr().append(shading)

        assert self._found(stray.coloured_cells, edit) == ["FFC000"]


class TestApplyTemplate:
    @pytest.fixture(scope="class")
    def template(self):
        return read_template(Document(str(TEMPLATE)))

    def _apply(self, template, edit):
        document = Document(str(TEMPLATE))
        edit(document)
        fixed, summary = apply_template_bytes(_bytes(document), template, "advisory_response_report")
        return Document(io.BytesIO(fixed)).paragraphs, summary

    def test_formatting_by_hand_is_removed(self, template):
        def edit(document):
            paragraph = document.add_paragraph("", style="Body Text")
            run = paragraph.add_run("Bold and odd")
            run.bold, run.underline = True, True
            run.font.name, run.font.size, run.font.color.rgb = "Comic Sans MS", Pt(14), RGBColor(0xFF, 0, 0)
            paragraph.alignment = 2
            paragraph.paragraph_format.line_spacing = 1.5
            paragraph.paragraph_format.first_line_indent = Pt(18)

        paragraphs, summary = self._apply(template, edit)
        paragraph = paragraphs[-1]
        run = paragraph.runs[0]
        assert (run.font.name, run.font.size, run.font.color.rgb, run.underline) == (None, None, None, None)
        assert run.bold is True
        assert (paragraph.alignment, paragraph.paragraph_format.line_spacing) == (None, None)
        assert paragraph.paragraph_format.first_line_indent is None
        assert len(summary["places"]) >= 1

    def test_links_and_symbols_stay(self, template):
        def edit(document):
            paragraph = document.add_paragraph("", style="Body Text")
            link = paragraph.add_run("a link")
            link.underline, link.font.color.rgb = True, RGBColor(0, 0, 0xFF)
            paragraph.add_run("a").font.name = "Symbol"

        link, symbol = self._apply(template, edit)[0][-1].runs
        assert link.underline is True and str(link.font.color.rgb) == "0000FF"
        assert symbol.font.name == "Symbol"

    def test_tiny_table_text_goes_back_to_full_size(self, template):
        def edit(document):
            cell = document.add_table(1, 2)
            for index, size in enumerate((5, 9)):
                paragraph = cell.cell(0, index).paragraphs[0]
                paragraph.style = "Body Text"
                paragraph.add_run("Text").font.size = Pt(size)

        document = Document(str(TEMPLATE))
        edit(document)
        fixed, _ = apply_template_bytes(_bytes(document), template)
        cells = Document(io.BytesIO(fixed)).tables[-1].rows[0].cells
        assert [cell.paragraphs[0].runs[0].font.size for cell in cells] == [None, Pt(9)]


class TestPlaces:
    def test_every_paragraph_gets_its_comment(self):
        docx_bytes = _document(lambda document: [document.add_paragraph(text) for text in ("A", "B", "C")])
        finding = Finding("formatting.stray_extra_spaces", {}, "A", (0, 2))
        rule = {"key": "a", "title": {"en": "Spaces", "fr": "Espaces"}}
        commented, placed, unplaced = add_comments(docx_bytes, [Outcome({}, rule, "problem", [finding])], "en")
        assert (placed, unplaced) == (2, 0)
        assert [comment.author for comment in Document(io.BytesIO(commented)).comments] == [AUTHOR, AUTHOR]

    def test_what_is_left_out_is_counted(self):
        findings = _failed([Finding("formatting.stray_extra_spaces", {}, None)] * (MAX_FINDINGS + 5)).findings
        assert findings[-1].message == "formatting.more_findings"
        assert findings[-1].params == {"count": 5}
