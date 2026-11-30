import io
import json
from datetime import date
from pathlib import Path

import pytest
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_BREAK
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn

from src.formatting.definitions import DefinitionRepository, import_bundle, validate
from src.formatting.methods import (
    find_facts, find_regions, heading_key, is_heading_like,
)
from src.formatting.snapshot import (
    build_snapshot, clean, fold, format_page_number, unaccent,
)

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
SEED = json.loads((ROOT / "data" / "format_seeds" / "secondary.json").read_text(encoding="utf-8"))
LAYOUT = SEED["publication_types"][0]["body"]
LISTS = {item["slug"]: item["body"] for item in SEED["reference_lists"]}

CITATION_EN = (
    "Greenan, B., Cogswell, A. 2026. Small Craft Harbours Vulnerability Index. "
    "Can. Tech. Rep. Fish. Aquat. Sci. 3245: xiv + 73 p. https://doi.org/10.82785/e9nr-2x91"
)

# (text to find, replacement, whole paragraph must equal the text)
FILL_EN = [
    ("Author(s). Year. Title.", None, False),
    ("Title", "Small Craft Harbours Vulnerability Index", True),
    ("Author(s)", "Blair Greenan and Adam Cogswell", True),
    ("Year", "2026", True),
    ("202X", "2026", False),
    ("XXX-X-XXX-XXXXX-X", "978-0-660-12345-6", False),
    ("XXXX", "3245", False),
    ("DOI", "https://doi.org/10.82785/e9nr-2x91", True),
]


def _save(document):
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _fill(docx_bytes, replacements, citation):
    # Only w:t nodes are touched, so page breaks and section breaks survive.
    document = Document(io.BytesIO(docx_bytes))
    for paragraph in document.element.body.iter(qn("w:p")):
        nodes = list(paragraph.iter(qn("w:t")))
        text = "".join(node.text or "" for node in nodes)
        new_text = text
        for old, new, whole in replacements:
            if new is None and old in new_text:
                new_text = citation
            elif whole and new_text.strip() == old:
                new_text = new
            elif not whole and new is not None:
                new_text = new_text.replace(old, new)
        if new_text != text:
            nodes[0].text = new_text
            for node in nodes[1:]:
                node.text = ""
    return _save(document)


def _template(language):
    return (FIXTURES / f"secondary_template_{language}.docx").read_bytes()


def _layout_of(docx_bytes):
    snapshot = build_snapshot(docx_bytes)
    regions = find_regions(snapshot, LAYOUT)
    facts = find_facts(snapshot, regions, LAYOUT, lists=LISTS)
    return snapshot, regions, facts


@pytest.fixture(scope="module")
def filled_en():
    return _layout_of(_fill(_template("en"), FILL_EN, CITATION_EN))


class TestTextHelpers:
    def test_clean_collapses_spaces_and_keeps_lines(self):
        assert clean("  a  b\t\tc \n  d  ") == "a b c\nd"

    def test_fold_and_unaccent(self):
        assert fold("Citation correcte :\n  Suite") == "citation correcte : suite"
        assert unaccent("RÉSUMÉ") == "RESUME"

    def test_format_page_number(self):
        assert format_page_number(14, "lowerRoman") == "xiv"
        assert format_page_number(4, "upperRoman") == "IV"
        assert format_page_number(7, None) == "7"

    def test_heading_key_ignores_accents_case_and_trailing_brackets(self):
        assert heading_key("RÉSUMÉ (required)") == heading_key("Resume")


class TestSnapshotPages:
    def test_break_after_text_moves_the_next_paragraph(self):
        document = Document()
        document.add_paragraph("one").add_run().add_break(WD_BREAK.PAGE)
        document.add_paragraph("two")
        snapshot = build_snapshot(_save(document))
        assert [block.page for block in snapshot.blocks] == [1, 2]

    def test_break_before_text_moves_the_paragraph_itself(self):
        document = Document()
        document.add_paragraph("one")
        paragraph = document.add_paragraph()
        paragraph.add_run().add_break(WD_BREAK.PAGE)
        paragraph.add_run("two")
        snapshot = build_snapshot(_save(document))
        assert [block.page for block in snapshot.blocks] == [1, 2]

    def test_page_break_before_property(self):
        document = Document()
        document.add_paragraph("one")
        document.add_paragraph("two").paragraph_format.page_break_before = True
        snapshot = build_snapshot(_save(document))
        assert [block.page for block in snapshot.blocks] == [1, 2]

    def test_only_a_new_page_section_starts_a_page(self):
        document = Document()
        document.add_paragraph("one")
        document.add_section(WD_SECTION.CONTINUOUS)
        document.add_paragraph("two")
        document.add_section(WD_SECTION.NEW_PAGE)
        document.add_paragraph("three")
        snapshot = build_snapshot(_save(document))
        assert [(block.text, block.page, block.section) for block in snapshot.blocks if block.text] == [
            ("one", 1, 0), ("two", 1, 1), ("three", 2, 2),
        ]

    def test_line_break_is_a_newline_not_a_page(self):
        document = Document()
        paragraph = document.add_paragraph("first")
        paragraph.add_run().add_break(WD_BREAK.LINE)
        paragraph.add_run("second")
        snapshot = build_snapshot(_save(document))
        assert snapshot.blocks[0].text == "first\nsecond"
        assert len(snapshot.pages) == 1

    def test_heading_level_and_style_name(self):
        document = Document()
        document.add_heading("Methods", level=2)
        document.add_paragraph("body")
        snapshot = build_snapshot(_save(document))
        assert (snapshot.blocks[0].style, snapshot.blocks[0].heading_level) == ("Heading 2", 2)
        assert snapshot.blocks[1].heading_level is None

    def test_table_cells_are_flattened_with_their_row(self):
        document = Document()
        document.add_paragraph("before")
        table = document.add_table(rows=2, cols=2)
        table.cell(1, 1).text = "last cell"
        document.add_paragraph("after")
        snapshot = build_snapshot(_save(document))
        cell = next(block for block in snapshot.blocks if block.text == "last cell")
        assert (cell.table, cell.row) == (1, 2)
        assert [block.table for block in snapshot.blocks if block.text in ("before", "after")] == [None, None]

    def test_paragraphs_inside_a_content_control_are_included(self):
        document = Document()
        document.add_paragraph("before")
        control = parse_xml(
            f"<w:sdt {nsdecls('w')}><w:sdtContent><w:p><w:r><w:t>inside</w:t></w:r></w:p></w:sdtContent></w:sdt>"
        )
        document.element.body.insert(1, control)
        snapshot = build_snapshot(_save(document))
        assert [block.text for block in snapshot.blocks] == ["before", "inside"]


class TestSnapshotOnTemplate:
    def test_page_numbers_follow_the_checklist(self):
        snapshot = build_snapshot(_template("en"))
        assert [page.label for page in snapshot.pages] == ["1", "2", "ii", "ii", "iii", "iv", "v", "vi", "vii", "1"]
        assert [page.shown for page in snapshot.pages] == [False, False, False] + [True] * 7

    def test_footer_linked_to_previous_still_shows_the_number(self):
        snapshot = build_snapshot(_template("en"))
        assert snapshot.sections[-1].shows_number
        assert (snapshot.sections[-1].number_format, snapshot.sections[-1].number_start) == (None, 1)

    def test_cover_is_a_table_on_page_one(self):
        snapshot = build_snapshot(_template("en"))
        cover = [block for block in snapshot.blocks if block.table == 1]
        assert {block.page for block in cover} == {1}
        assert cover[0].text == "Title"
        assert [block.text.strip() for block in cover if block.row == 5] == [
            "Canadian Technical Report of", "Fisheries and Aquatic Sciences XXXX",
        ]


class TestRegions:
    @pytest.mark.parametrize("language", ["en", "fr"])
    def test_every_region_is_found_in_the_template(self, language):
        _, regions, _ = _layout_of(_template(language))
        assert [key for key, region in regions.items() if not region.found] == []

    def test_front_matter_pages(self, filled_en):
        _, regions, _ = filled_en
        pages = {key: region.blocks[0].page for key, region in regions.items() if region.blocks}
        assert (pages["cover_page"], pages["explanatory_page"], pages["title_page"], pages["colophon_page"]) == (1, 2, 3, 4)
        assert regions["abstract"].heading.page == 8
        assert regions["report_content"].blocks[0].page == 10

    def test_heading_regions_exclude_the_heading_and_blank_edges(self, filled_en):
        _, regions, _ = filled_en
        abstract = regions["abstract"]
        assert abstract.heading.text.startswith("ABSTRACT")
        assert [block.text for block in abstract.blocks] == [CITATION_EN]

    def test_contents_entries_do_not_end_or_start_a_region(self):
        document = Document()
        for text in ("TABLE OF CONTENTS", "ABSTRACT\tvi", "INTRODUCTION\t1", "ABSTRACT", "Some abstract text.", "INTRODUCTION"):
            document.add_paragraph(text)
        snapshot = build_snapshot(_save(document))
        regions = find_regions(snapshot, LAYOUT)
        assert [block.text for block in regions["table_of_contents"].blocks] == ["ABSTRACT\tvi", "INTRODUCTION\t1"]
        assert [block.text for block in regions["abstract"].blocks] == ["Some abstract text."]

    def test_heading_styles_end_a_region(self):
        document = Document()
        document.add_paragraph("ABSTRACT")
        document.add_paragraph("Abstract text.")
        document.add_heading("Introduction", level=1)
        document.add_paragraph("Body.")
        regions = find_regions(build_snapshot(_save(document)), LAYOUT)
        assert [block.text for block in regions["abstract"].blocks] == ["Abstract text."]

    def test_missing_regions_are_reported_not_raised(self):
        document = Document()
        document.add_paragraph("Just a memo.")
        snapshot = build_snapshot(_save(document))
        regions = find_regions(snapshot, LAYOUT)
        assert regions["cover_page"].found
        assert not regions["explanatory_page"].found
        assert not regions["title_page"].found
        assert not regions["colophon_page"].found
        facts = find_facts(snapshot, regions, LAYOUT, lists=LISTS)
        assert not facts["issn"].found
        assert facts["issn"].note == "Could not find the region 'colophon_page'."
        assert not facts["series"].found

    def test_unknown_methods_are_reported(self):
        layout = {
            "regions": [{"key": "x", "method": "telepathy"}],
            "facts": [{"key": "y", "method": "telepathy"}],
        }
        snapshot = build_snapshot(_template("en"))
        regions = find_regions(snapshot, layout)
        facts = find_facts(snapshot, regions, layout)
        assert not regions["x"].found and "telepathy" in regions["x"].note
        assert not facts["y"].found and "telepathy" in facts["y"].note

    def test_is_heading_like(self):
        document = Document()
        for text in ("INTRODUCTION", "Introduction", "FIG. 1.", "INTRODUCTION\t1"):
            document.add_paragraph(text)
        blocks = build_snapshot(_save(document)).blocks
        assert [is_heading_like(block) for block in blocks] == [True, False, False, False]


class TestFacts:
    def test_facts_of_a_filled_in_report(self, filled_en):
        _, _, facts = filled_en
        values = {key: fact.value for key, fact in facts.items()}
        assert values["series"] == "tech_fish"
        assert values["language"] == "en"
        assert values["current_year"] == str(date.today().year)
        assert values["title_cover"] == "Small Craft Harbours Vulnerability Index"
        assert values["title_title_page"] == "Small Craft Harbours Vulnerability Index"
        assert values["authors_cover"] == "Blair Greenan and Adam Cogswell"
        assert values["authors_title_page"] == "Blair Greenan and Adam Cogswell"
        assert (values["year_cover"], values["year_title_page"], values["copyright_year"]) == ("2026", "2026", "2026")
        assert (values["report_number_cover"], values["report_number_title_page"]) == ("3245", "3245")
        assert values["catalogue_number"] == "Fs 97-6/3245E-PDF"
        assert values["isbn"] == "978-0-660-12345-6"
        assert values["issn"] == "1488-5379"
        assert values["doi"] == "https://doi.org/10.82785/e9nr-2x91"
        assert values["citation_colophon"] == CITATION_EN
        assert values["citation_abstract"] == CITATION_EN
        assert values["citation_resume"] == CITATION_EN

    def test_parts_of_the_citation(self, filled_en):
        _, _, facts = filled_en
        assert facts["citation_year"].value == "2026"
        assert facts["citation_title"].value == "Small Craft Harbours Vulnerability Index"
        assert facts["citation_series"].value == "Can. Tech. Rep. Fish. Aquat. Sci."
        assert facts["citation_report_number"].value == "3245"

    def test_parts_of_a_french_citation(self):
        _, _, facts = _layout_of(_template("fr"))
        assert facts["citation_series"].value == "Rapp. tech. can. sci. halieut. aquat."
        assert facts["citation_report_number"].value == "XXXX"
        assert not facts["citation_year"].found

    def test_fact_remembers_where_it_was_found(self, filled_en):
        _, regions, facts = filled_en
        assert facts["issn"].block in regions["colophon_page"].blocks
        assert facts["issn"].block.page == 4

    def test_french_template(self):
        _, _, facts = _layout_of(_template("fr"))
        assert (facts["series"].value, facts["language"].value) == ("tech_fish", "fr")
        assert facts["issn"].value == "1488-545X"
        assert facts["catalogue_number"].value == "Fs 97-6/XXXXF-PDF"
        assert facts["citation_colophon"].value.startswith("Auteur(s). Année. Titre. Rapp. tech. can.")
        assert facts["title_title_page"].value == "Titre"

    def test_placeholders_left_in_the_template_are_not_years(self):
        _, _, facts = _layout_of(_template("en"))
        assert not facts["year_cover"].found
        assert not facts["copyright_year"].found
        assert not facts["isbn"].found
        assert facts["report_number_cover"].value == "XXXX"

    def test_misspelt_resume_is_still_found_and_reported_as_typed(self):
        docx_bytes = _fill(_template("en"), [("RÉSUMÉ (required)", "RESUME", True)], "")
        _, regions, facts = _layout_of(docx_bytes)
        assert regions["resume"].found
        assert facts["resume_heading"].value == "RESUME"

    def test_series_is_recognised_from_the_plural_name(self):
        docx_bytes = _fill(
            _template("en"),
            [("Technical Report of", "Technical Reports of", False)], "",
        )
        _, _, facts = _layout_of(docx_bytes)
        assert facts["series"].value == "tech_fish"

    def test_list_scan_takes_the_first_series_named(self):
        # The explanatory page names the series in both languages, English first.
        layout = {
            "regions": LAYOUT["regions"],
            "facts": [{"key": "first", "method": "list_scan", "region": "explanatory_page",
                       "list": "secondary_series", "column": "series_name", "returns": "language"}],
        }
        snapshot = build_snapshot(_template("en"))
        facts = find_facts(snapshot, find_regions(snapshot, layout), layout, lists=LISTS)
        assert facts["first"].value == "en"

    def test_line_after_and_line_before_gather_adjacent_lines(self):
        document = Document()
        for text in ("2026", "", "A long title", "continued on a second line", "", "by", "", "Jane Doe1", "John Roe2", "", "1 Address"):
            document.add_paragraph(text)
        layout = {"facts": [
            {"key": "title", "method": "line_before", "label": ["by", "par"]},
            {"key": "authors", "method": "line_after", "label": ["by", "par"]},
        ]}
        snapshot = build_snapshot(_save(document))
        facts = find_facts(snapshot, {}, layout)
        assert facts["title"].value == "A long title\ncontinued on a second line"
        assert facts["authors"].value == "Jane Doe1\nJohn Roe2"
        assert facts["title"].block.text == "A long title"

    def test_inputs_and_metadata(self):
        layout = {"facts": [
            {"key": "doi", "method": "user_input"},
            {"key": "lead_region", "method": "metadata", "field": "lead_region_en"},
            {"key": "missing", "method": "user_input"},
        ]}
        snapshot = build_snapshot(_template("en"))
        facts = find_facts(snapshot, {}, layout, inputs={"doi": "https://doi.org/x"}, metadata={"lead_region_en": "Gulf"})
        assert (facts["doi"].value, facts["lead_region"].value) == ("https://doi.org/x", "Gulf")
        assert not facts["missing"].found

    def test_invalid_pattern_is_not_found(self):
        layout = {"facts": [{"key": "bad", "method": "pattern", "pattern": "(unclosed"}]}
        snapshot = build_snapshot(_template("en"))
        assert not find_facts(snapshot, {}, layout)["bad"].found


class TestFactValueAndDefault:
    LAYOUT = {
        "regions": [],
        "facts": [
            {"key": "series", "method": "pattern", "pattern": "(Science Advisory Report)"},
            {"key": "fisheries", "method": "pattern", "pattern": "^BASIS FOR ASSESSMENT$", "value": "yes", "default": "no"},
            {"key": "template", "method": "lookup", "list": "templates", "where": {"fisheries": "fisheries"}, "column": "template",
             "default": "{series} template"},
            {"key": "nothing", "method": "pattern", "pattern": "^Nowhere$", "default": "{missing}"},
        ],
    }
    LISTS = {"templates": {"rows": [{"fisheries": "yes", "template": "fisheries template"}]}}

    def _facts(self, *paragraphs):
        document = Document()
        for text in paragraphs:
            document.add_paragraph(text)
        buffer = io.BytesIO()
        document.save(buffer)
        snapshot = build_snapshot(buffer.getvalue())
        return find_facts(snapshot, find_regions(snapshot, self.LAYOUT), self.LAYOUT, lists=self.LISTS)

    def test_value_when_found_and_default_otherwise(self):
        facts = self._facts("Science Advisory Report", "BASIS FOR ASSESSMENT")
        assert (facts["fisheries"].value, facts["template"].value) == ("yes", "fisheries template")
        facts = self._facts("Science Advisory Report", "The basis for assessment is new.")
        assert (facts["fisheries"].value, facts["template"].value) == ("no", "Science Advisory Report template")

    def test_a_default_naming_a_missing_fact_is_not_found(self):
        assert not self._facts("Science Advisory Report")["nothing"].found


class TestSeedFile:
    def test_seed_definitions_are_valid(self):
        list_slugs = set(LISTS)
        for item in SEED["publication_types"]:
            assert validate("publication_type", item["body"], known_lists=list_slugs) == []
        for item in SEED["reference_lists"]:
            assert validate("reference_list", item["body"]) == []

    def test_series_list_has_seven_series_in_each_language(self):
        rows = LISTS["secondary_series"]["rows"]
        assert len(rows) == 14
        assert len({(row["key"], row["language"]) for row in rows}) == 14
        assert len({row["issn"] for row in rows}) == 14

    def test_seed_imports_and_publishes(self, tmp_path):
        db_path = str(tmp_path / "seed.db")
        import_bundle(db_path, SEED, author="seed")
        definitions = DefinitionRepository(db_path)
        definitions.publish("reference_list", "secondary_series", note="seed")
        definitions.publish("publication_type", "secondary", note="seed")
        assert definitions.live("publication_type", "secondary").body == LAYOUT

    def test_validation_catches_layout_mistakes(self):
        body = {
            "regions": [
                {"key": "b", "label": {"en": "B", "fr": "B"}, "method": "page_after", "region": "a"},
                {"key": "a", "label": {"en": "A", "fr": "A"}, "method": "teleport"},
            ],
            "facts": [{"key": "f", "method": "pattern", "pattern": "(unclosed"}],
        }
        problems = validate("publication_type", body)
        assert len(problems) == 3
