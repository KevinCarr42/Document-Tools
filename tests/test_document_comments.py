import io
import json
import zipfile

import pytest
from docx import Document
from docx.shared import Pt

from src.formatting.changes import Change, only_spacing, replacements, text_changes
from src.formatting.comments import add_comments
from src.formatting.hand_set import clear_hand_set_bytes
from src.formatting.report import outcome_title, outcomes_from_records, to_records
from src.formatting.rule_types import Finding
from src.formatting.runner import Outcome, run_workflow
from src.formatting.snapshot import body_texts, build_snapshot
from src.formatting.wording import CHECK_TITLES, PROBLEM_TITLES, SENTENCE_TITLES
from src.helpers import count_docx_pages
from src.proofread_comments import NO_CHANGES, comment_proofread, has_warnings, parse_change_log
from src.proofreader import _render_changes_text
from src.formatting.report import translator
from tests.test_formatting_layout import ROOT


def _save(document):
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


# [(text of the paragraph, comment)], in document order.
def _placed_comments(docx_bytes):
    document = Document(io.BytesIO(docx_bytes))
    texts = {comment.comment_id: comment.text for comment in document.comments}
    found = []
    for block in build_snapshot(docx_bytes).blocks:
        for start in block.element.xpath(".//w:commentRangeStart/@w:id"):
            found.append((block.text, texts[int(start)]))
    return found


def _workflow(rules):
    return {"name": {"en": "W"}, "stages": [{"key": "s", "name": {"en": "S"}, "rules": rules}]}


def _fix(key, rule_type, settings, title=None):
    return {"key": key, "type": rule_type, "mode": "fix", "title": {"en": title or key, "fr": title or key}, "settings": settings}


LAYOUT = {"regions": [{
    "key": "all", "label": {"en": "document", "fr": "document"},
    "method": "whole_document",
}], "facts": []}


class TestTextChanges:
    def test_same_number_of_paragraphs(self):
        assert text_changes(["a", "b"], ["a", "c"]) == ({0: 0, 1: 1}, [Change(1, "b", "c")])

    def test_an_added_paragraph_moves_the_ones_after_it(self):
        moved, changes = text_changes(["a", "b", "c"], ["a", "new", "b", "c"])
        assert moved == {0: 0, 1: 2, 2: 3}
        assert changes == [Change(1, "", "new")]

    def test_replacements_quote_the_words(self):
        assert replacements("The DFO report has 3 tables.", "The MPO report has 3 tables.") == [("DFO", "MPO")]
        assert replacements("The old, tired text here.", "The new, fresh text here.") == [("old, tired", "new, fresh")]
        assert replacements("One word", "One more word") == [("", "more")]
        assert replacements("Total: 5", "Total\u00a0: 5") == []
        assert replacements("12.5 % of 1,234 t", "12,5\u00a0% of 1\u00a0234 t") == [("12.5", "12,5"), ("1,234", "1 234")]
        assert replacements("Cod, haddock", "Cod; haddock") == [("Cod,", "Cod;")]

    def test_spacing(self):
        assert only_spacing(Change(0, "10 %", "10\u00a0%"))
        assert not only_spacing(Change(0, "10 %", "11 %"))
        assert not only_spacing(Change(0, None, None))


class TestRunChanges:
    def test_a_text_fix_says_what_it_changed(self):
        document = Document()
        for text in ("INTRODUCTION", "The DFO office and the DFO boat.", "Nothing here."):
            document.add_paragraph(text)
        definition = _workflow([_fix("a", "replace_text", {"region": "all", "find": "DFO", "replace": "MPO"}, "MPO is used")])
        docx_bytes, outcomes, _ = run_workflow(definition, LAYOUT, _save(document))
        assert outcomes[0].status == "fixed", outcomes
        assert outcomes[0].changes == [Change(1, "The DFO office and the DFO boat.", "The MPO office and the MPO boat.")]
        # The same after the trip through the subprocess.
        outcomes = outcomes_from_records(definition, json.loads(json.dumps(to_records(outcomes))))
        commented, placed, unplaced = add_comments(docx_bytes, outcomes, "en")
        assert (placed, unplaced) == (1, 0)
        assert _placed_comments(commented) == [(
            "The MPO office and the MPO boat.",
            "Corrected — MPO is used\n“DFO” was changed to “MPO”.",
        )]
        assert "« DFO » a été remplacé par « MPO »." in _placed_comments(add_comments(docx_bytes, outcomes, "fr")[0])[0][1]

    def test_a_formatting_fix_is_on_each_table(self):
        document = Document()
        document.add_paragraph("Before")
        for name in ("First header", "Second header"):
            document.add_table(rows=2, cols=1).rows[0].cells[0].text = name
            document.add_paragraph("Between")
        definition = _workflow([
            _fix("a", "set_property", {"change": "table.header_row_repeats"}, "Header rows are set to repeat on every page"),
        ])
        docx_bytes, outcomes, _ = run_workflow(definition, LAYOUT, _save(document))
        commented, placed, unplaced = add_comments(docx_bytes, outcomes, "en")
        assert (placed, unplaced) == (2, 0)
        assert _placed_comments(commented) == [
            (name, "Corrected — Header rows are set to repeat on every page") for name in ("First header", "Second header")
        ]

    def test_an_earlier_change_follows_its_paragraph(self):
        document = Document()
        for text in ("Numbers: 1", "The DFO office"):
            document.add_paragraph(text)
        definition = _workflow([
            _fix("a", "replace_text", {"region": "all", "find": "DFO", "replace": "MPO"}),
            _fix("b", "insert_value", {"region": "all", "anchor": "^Numbers", "text": "New line", "placement": "line_after"}),
        ])
        docx_bytes, outcomes, _ = run_workflow(definition, LAYOUT, _save(document))
        assert [outcome.status for outcome in outcomes] == ["fixed", "fixed"]
        commented, _, _ = add_comments(docx_bytes, outcomes, "en")
        assert _placed_comments(commented) == [
            ("New line", "Corrected — b\n“New line” was added."),
            ("The MPO office", "Corrected — a\n“DFO” was changed to “MPO”."),
        ]

    def test_a_whole_document_pass_is_listed_at_the_top(self):
        document = Document()
        document.add_paragraph("Some text")
        definition = _workflow([_fix("a", "run_pass", {"pass": "finalize"}, "Fields are flagged")])
        docx_bytes, outcomes, _ = run_workflow(definition, LAYOUT, _save(document))
        commented, placed, unplaced = add_comments(docx_bytes, outcomes, "en")
        assert (placed, unplaced) == (0, 1)
        assert "Corrected — Fields are flagged" in _placed_comments(commented)[0][1]

    def test_a_header_change_is_listed_at_the_top(self):
        outcome = Outcome({}, {"title": {"en": "T"}}, "fixed", [], [Change(None, "DFO", "MPO")])
        document = Document()
        document.add_paragraph("Some text")
        commented, placed, unplaced = add_comments(_save(document), [outcome], "en")
        assert (placed, unplaced) == (0, 1)
        assert "This is in a header or footer." in _placed_comments(commented)[0][1]

    def test_spacing_changes_are_counted_not_listed(self):
        outcome = Outcome({}, {"title": {"en": "T"}}, "fixed", [], [Change(0, "10 %", "10\u00a0%"), Change(1, "5 %", "5\u00a0%")])
        document = Document()
        document.add_paragraph("10\u00a0%")
        document.add_paragraph("5\u00a0%")
        commented, placed, unplaced = add_comments(_save(document), [outcome], "en")
        assert (placed, unplaced) == (0, 1)
        assert "Only the spacing was adjusted in 2 paragraph(s)" in _placed_comments(commented)[0][1]


class TestHandSet:
    def _document(self):
        document = Document()
        document.styles["Normal"].font.name = "Arial"
        document.styles["Normal"].font.size = Pt(11)
        paragraph = document.add_paragraph()
        run = paragraph.add_run("By hand")
        run.font.name, run.font.size, run.bold, run.italic = "Calibri", Pt(9), True, True
        paragraph.add_run("a").font.name = "Symbol"
        same = document.add_paragraph().add_run("Same as the style")
        same.font.name, same.font.size = "Arial", Pt(11)
        document.add_paragraph().add_run("Bold font").font.name = "Arial Bold"
        cell = document.add_table(rows=1, cols=1).rows[0].cells[0].paragraphs[0].add_run("Cell")
        cell.font.name, cell.font.size = "Calibri", Pt(8)
        header = document.sections[0].header.paragraphs[0].add_run("Header")
        header.font.name = "Calibri"
        return _save(document)

    def test_fonts_and_sizes_go_and_the_rest_stays(self):
        docx_bytes, summary = clear_hand_set_bytes(self._document())
        document = Document(io.BytesIO(docx_bytes))
        run, symbol = document.paragraphs[0].runs
        assert (run.font.name, run.font.size, run.bold, run.italic) == (None, None, True, True)
        assert symbol.font.name == "Symbol"
        bold = document.paragraphs[2].runs[0]
        assert (bold.font.name, bold.bold) == (None, True)
        cell = document.tables[0].rows[0].cells[0].paragraphs[0].runs[0]
        assert (cell.font.name, cell.font.size) == (None, Pt(8))
        assert document.sections[0].header.paragraphs[0].runs[0].font.name == "Calibri"
        # Text already like its style is not counted as changed.
        assert summary["places"] == [0, 3]
        assert clear_hand_set_bytes(docx_bytes)[1]["places"] == []

    def test_each_paragraph_gets_a_comment(self):
        definition = _workflow([_fix("a", "run_pass", {"pass": "hand_set"}, "Fonts and sizes set by hand are removed")])
        docx_bytes, outcomes, _ = run_workflow(definition, LAYOUT, self._document())
        assert outcomes[0].status == "fixed"
        commented, placed, _ = add_comments(docx_bytes, outcomes, "en")
        assert placed == 2
        assert [text for text, _ in _placed_comments(commented)] == ["By handa", "Cell"]


CHANGES = """=== Translation - Iteration 1 ===
1. 1. [2] "stock" -> "stocks" - plural
2. [4] "x" -> "y" - undone later

=== table checklist - Iteration 1 ===
1. 1. [1] "morue" -> "Morue" - item 12

=== Warnings ===
- Paragraph 3 skipped (contains a complex field or image); please correct manually. Suggested: "z"
"""


class TestProofreadComments:
    def test_the_log_is_read(self):
        reasons, warnings = parse_change_log(CHANGES, translator("en"))
        assert reasons == {
            ("body", 2): ['"stock" -> "stocks" - plural'],
            ("body", 4): ['"x" -> "y" - undone later'],
            ("table", 1): ['"morue" -> "Morue" - preferred term'],
        }
        assert warnings == {("body", 3): ['skipped (contains a complex field or image); please correct manually. Suggested: "z"']}

    def test_a_french_log_is_read_the_same_way(self):
        translate = translator("fr")
        heading = translate("proofread.log.pass", step=translate("proofread.log.table_checklist"), number=1)
        warning = translate("proofread.log.skipped_complex", place=translate("proofread.log.paragraph") + " 3", text="z")
        cell_warning = translate(
            "proofread.log.crossed_formatting", place=translate("proofread.log.table_paragraph") + " 2", old="a", new="b",
        )
        log = _render_changes_text([(heading, ['1. [1] "morue" -> "Morue" - item 12'])], [warning, cell_warning], translate)
        reasons, warnings = parse_change_log(log, translate)
        assert reasons == {("table", 1): ['"morue" -> "Morue" - terme privilégié']}
        assert warnings[("body", 3)][0].startswith("ignoré (contient un champ")
        assert warnings[("table", 2)][0].startswith("« a » a été remplacé")
        assert has_warnings(log) and has_warnings(CHANGES)
        assert _render_changes_text([], [], translate).strip() in NO_CHANGES

    def test_each_changed_paragraph_gets_its_reason(self):
        def build(paragraphs, cell):
            document = Document()
            for text in paragraphs[:2]:
                document.add_paragraph(text)
            document.add_table(rows=1, cols=1).rows[0].cells[0].text = cell
            for text in paragraphs[2:]:
                document.add_paragraph(text)
            return _save(document)

        original = build(["Same", "The stock of DFO", "Field", "x", "The DFO office"], "morue")
        final = build(["Same", "The stocks of MPO", "Field", "x", "The MPO office"], "Morue")
        commented = comment_proofread(final, body_texts(io.BytesIO(original)), CHANGES, "en")
        assert _placed_comments(commented) == [
            ("The stocks of MPO", 'Corrected\n"stock" -> "stocks" - plural\n“DFO” was changed to “MPO”.'),
            ("Morue", 'Corrected\n"morue" -> "Morue" - preferred term'),
            ("Field", 'Check this\nskipped (contains a complex field or image); please correct manually. Suggested: "z"'),
            ("The MPO office", "Corrected\n“DFO” was changed to “MPO”."),
        ]

    def test_texts_match_the_snapshot(self, make_docx):
        docx_bytes = make_docx(["One\ttwo", "", "Three"])
        assert body_texts(io.BytesIO(docx_bytes)) == [block.text for block in build_snapshot(docx_bytes).blocks]
        assert body_texts(io.BytesIO(b"not a document")) == []


SEEDED_RULES = [
    rule
    for path in sorted((ROOT / "data" / "format_seeds").glob("*.json"))
    for workflow in json.loads(path.read_text(encoding="utf-8"))["workflows"]
    for stage in workflow["body"]["stages"]
    for rule in stage["rules"]
    if rule["mode"] != "manual" and rule["type"] != "include"
]


class TestWording:
    def _title(self, title, status, language="en"):
        return outcome_title(Outcome({}, {"title": title}, status, []), language)

    def test_a_problem_says_what_is_wrong(self):
        title = {"en": "The cover page names one of the seven report series", "fr": "La page couverture nomme l'une des sept collections de rapports"}
        assert self._title(title, "problem") == "The cover page does not name any of the seven report series"
        assert self._title(title, "problem", "fr") == "La page couverture ne nomme aucune des sept collections de rapports"
        assert self._title(title, "check_this") == "Check that the cover page names one of the seven report series"
        assert self._title(title, "check_this", "fr").startswith("Vérifiez que la page couverture nomme")
        assert self._title(title, "pass") == title["en"]

    def test_french_elision_and_acronyms(self):
        title = {"en": "The ISSN matches the series and language", "fr": "Un ISSN correspond"}
        assert self._title(title, "check_this", "fr") == "Vérifiez qu'un ISSN correspond"

    def test_an_items_own_title(self):
        title = {"en": "Page margins", "fr": "Marges"}
        assert self._title(title, "problem") == "Not met: Page margins"
        assert self._title(title, "check_this", "fr") == "Marges"

    def test_every_item_the_app_ships_with_has_its_wording(self):
        missing = {
            rule["title"]["en"] for rule in SEEDED_RULES if rule["mode"] == "check"
        } - set(PROBLEM_TITLES)
        assert not missing
        missing = {rule["title"]["en"] for rule in SEEDED_RULES} - set(PROBLEM_TITLES) - set(CHECK_TITLES) - SENTENCE_TITLES
        assert not missing

    def test_no_wording_is_left_over(self):
        titles = {rule["title"]["en"] for rule in SEEDED_RULES}
        assert set(PROBLEM_TITLES) | set(CHECK_TITLES) | SENTENCE_TITLES == titles

    def test_the_wording_differs_from_the_title(self):
        for rule in SEEDED_RULES:
            english, french = PROBLEM_TITLES.get(rule["title"]["en"], (None, None))
            assert english != rule["title"]["en"] and french != rule["title"]["fr"]


class TestPageCount:
    def _document(self, words, pages, stored_words):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("docProps/app.xml", f"<Properties><Pages>{pages}</Pages><Words>{stored_words}</Words></Properties>")
        return count_docx_pages(buffer, words)

    @pytest.mark.parametrize("stored_words, expected", [(1000, 12), (900, 12), (0, None), (300, None)])
    def test_a_stale_count_is_not_used(self, stored_words, expected):
        assert self._document(1000, 12, stored_words) == expected

    def test_too_many_words_for_the_pages(self):
        assert self._document(2477, 1, 2535) is None
        assert self._document(2477, 11, 2535) == 11

    def test_no_count(self, make_docx):
        assert count_docx_pages(io.BytesIO(b"x"), 10) is None
        assert self._document(0, 1, 0) is None
