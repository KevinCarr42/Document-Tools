import copy
import io
import json

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

from src.formatting.definitions import (
    DefinitionError, DefinitionRepository, load_workflow, seed_bundle, validate,
)
from src.formatting.report import counts, render_text
from src.formatting.rule_types import RULE_TYPES
from src.formatting.runner import build_context, run_workflow
from src.formatting.templates import derive
from src.repositories import WorkflowRepository
from tests.test_formatting_layout import (
    CITATION_EN, FILL_EN, LAYOUT, LISTS, ROOT, SEED, _fill, _save, _template,
)

SEED_DIR = ROOT / "data" / "format_seeds"
AUTHOR = next(item for item in SEED["workflows"] if item["slug"] == "secondary_author")["body"]
VALID_ISBN = "978-0-660-12345-5"
GOOD_FILL = [
    (old, VALID_ISBN if old == "XXX-X-XXX-XXXXX-X" else new, whole) for old, new, whole in FILL_EN
]
TOC_FIELD = (
    f'<w:r {nsdecls("w")}><w:instrText xml:space="preserve"> TOC \\o "1-3" \\h \\z \\u </w:instrText></w:r>'
)


def _add_after(document, anchor, text):
    paragraph = document.add_paragraph(text)
    anchor._p.addnext(paragraph._p)
    return paragraph


# The template filled in the way an author would: numbers and names in place,
# a table of contents built by Word, and an abstract and résumé of about 200
# words under the repeated citation.
def _good_document(replacements=GOOD_FILL):
    document = Document(io.BytesIO(_fill(_template("en"), replacements, CITATION_EN)))
    paragraphs = document.paragraphs
    context = build_context(_save(document), LAYOUT, LISTS)
    headings = [context.regions[key].heading.text for key in ("list_of_tables", "list_of_figures", "abstract", "resume")]
    headings += [block.text for block in context.regions["report_content"].blocks if block.text.strip()]

    contents = next(paragraph for paragraph in paragraphs if paragraph.text.startswith("TABLE OF CONTENTS"))
    anchor = contents
    for position, heading in enumerate(headings):
        anchor = _add_after(document, anchor, f"{heading}\t{position + 1}")
        if position == 0:
            anchor._p.insert(0, parse_xml(TOC_FIELD))

    summary = " ".join(["word"] * 200) + "."
    for heading in ("ABSTRACT", "RÉSUMÉ", "RESUME"):
        start = next((index for index, paragraph in enumerate(paragraphs) if paragraph.text.startswith(heading)), None)
        if start is not None:
            citation = next(paragraph for paragraph in paragraphs[start + 1:] if paragraph.text.strip())
            _add_after(document, citation, summary)
    return _save(document)


def _statuses(docx_bytes, **options):
    fixed_bytes, outcomes, context = run_workflow(AUTHOR, LAYOUT, docx_bytes, lists=LISTS, **options)
    return {outcome.rule["key"]: outcome.status for outcome in outcomes}, outcomes, fixed_bytes


class TestSeedFiles:
    @pytest.mark.parametrize("seed_path", sorted(SEED_DIR.glob("*.json")), ids=lambda path: path.name)
    def test_every_definition_is_valid(self, seed_path):
        bundle = json.loads(seed_path.read_text(encoding="utf-8"))
        list_slugs = {item["slug"] for item in bundle.get("reference_lists", [])}
        for section, kind in (("publication_types", "publication_type"), ("reference_lists", "reference_list"), ("workflows", "workflow")):
            for item in bundle.get(section, []):
                problems = validate(kind, item["body"], known_rule_types=set(RULE_TYPES), known_lists=list_slugs)
                assert problems == [], item["slug"]

    def test_rules_only_name_regions_and_facts_the_layout_has(self):
        regions = {region["key"] for region in LAYOUT["regions"]}
        facts = {fact["key"] for fact in LAYOUT["facts"]}
        for stage in AUTHOR["stages"]:
            optional = stage.get("skip_when_missing") or []
            assert set([optional] if isinstance(optional, str) else optional) <= regions
            for rule in stage["rules"]:
                settings = rule["settings"]
                named_regions = [settings.get("region"), rule.get("skip_when_missing")]
                named_regions += settings.get("regions", []) + settings.get("separate_from", []) + settings.get("headings_in", [])
                named_facts = [settings.get("value")] + settings.get("values", []) + settings.get("facts", [])
                named_facts += list((settings.get("where") or {}).values()) + list(rule.get("applies_when", {}))
                assert {key for key in named_regions if key} <= regions, rule["key"]
                assert {key for key in named_facts if key} <= facts, rule["key"]

    def test_lookups_name_columns_the_list_has(self):
        for stage in AUTHOR["stages"]:
            for rule in stage["rules"]:
                settings = rule["settings"]
                if settings.get("list"):
                    columns = {column["key"] for column in LISTS[settings["list"]]["columns"]}
                    assert set(settings["where"]) | {settings["column"]} <= columns, rule["key"]

    def test_stages_follow_the_checklist_headings(self):
        assert [stage["key"] for stage in AUTHOR["stages"]] == [
            "cover_page", "explanatory_page", "title_page", "colophon_page",
            "table_of_contents", "lists", "abstract_resume", "report_content",
        ]

    def test_statements_exist_for_both_languages(self):
        assert {row["language"] for row in LISTS["secondary_statements"]["rows"]} == {"en", "fr"}


class TestKnownGoodDocument:
    @pytest.fixture(scope="class")
    def good_bytes(self):
        return _good_document()

    @pytest.fixture(scope="class")
    def result(self, good_bytes):
        return _statuses(good_bytes)

    def test_nothing_to_fix_or_check(self, result):
        statuses, outcomes, _ = result
        assert {key: status for key, status in statuses.items() if status not in ("pass", "manual")} == {}
        totals = counts(outcomes)
        assert (totals["pass"], totals["manual"]) == (50, 12)

    def test_document_is_returned_untouched(self, result, good_bytes):
        assert result[2] == good_bytes

    def test_french_rule_is_left_out_of_an_english_report(self, result):
        statuses, _, _ = result
        assert "abstract_first_in_english" in statuses
        assert "resume_first_in_french" not in statuses

    def test_report_reads_in_french(self, result):
        report = render_text(AUTHOR, result[1], "fr")
        assert "Page colophon" in report
        assert "[ok] L'ISSN correspond à la collection de la publication" in report


BAD_FILL = [
    ("Author(s). Year. Title.", None, False),
    ("Title", "Small Craft Harbours Vulnerability Index", True),
    ("Author(s)", "B. Greenan and Adam Cogswell", True),
    ("Year", "2026", True),
    ("202X", "2020", False),
    ("XXX-X-XXX-XXXXX-X", "978-0-660-12345-6", False),
    ("Fs 97-6/XXXXE-PDF", "Fs 97-4/XXXXE", False),
    ("1488-5379", "1488-5387", False),
    ("XXXX", "3246", False),
    ("Open Government Licence", "Open Government License", False),
    ("RÉSUMÉ (required)", "RESUME", True),
]
BAD_CITATION = (
    "Greenan, Blair and Cogswell, A. 2025. Small Craft Harbours & Vulnerability Index. "
    "Can. Tech. Rep. Fish. Sci. 3245. xiv + 73 p."
)


class TestKnownBadDocument:
    @pytest.fixture(scope="class")
    def bad_bytes(self):
        document = Document(io.BytesIO(_fill(_template("en"), BAD_FILL, BAD_CITATION)))
        citations = [paragraph for paragraph in document.paragraphs if paragraph.text == BAD_CITATION]
        citations[1].runs[0].text = "A different citation."
        title = next(paragraph for paragraph in document.paragraphs if paragraph.text == "Small Craft Harbours Vulnerability Index")
        title.runs[0].text = "Small Craft Harbours & Vulnerability Index"
        # document.paragraphs leaves out the cover table, so this is the title page.
        number = next(paragraph for paragraph in document.paragraphs if paragraph.text.endswith("Sciences 3246"))
        for run in number.runs:
            run.text = run.text.replace("3246", "3245")
        return _save(document)

    @pytest.fixture(scope="class")
    def result(self, bad_bytes):
        return _statuses(bad_bytes)

    @pytest.mark.parametrize("rule_key, status", [
        ("cover_author_names", "check_this"),
        ("title_page_author_names", "check_this"),
        ("cover_report_number", "pass"),
        ("title_page_report_number", "problem"),
        ("title_no_symbols", "problem"),
        ("title_page_title", "problem"),
        ("copyright_statement", "pass"),
        ("licence_statement", "problem"),
        ("copyright_year_current", "problem"),
        ("issn_matches_series", "problem"),
        ("catalogue_number_matches_series", "problem"),
        ("isbn_valid", "problem"),
        ("citation_author_format", "check_this"),
        ("citation_no_and", "problem"),
        ("citation_year_current", "problem"),
        ("citation_title_matches", "problem"),
        ("citation_series_abbreviation", "check_this"),
        ("citation_report_number", "problem"),
        ("abstract_citation", "problem"),
        ("resume_citation", "pass"),
        ("resume_accents_fix", "fixed"),
        ("resume_accents", "pass"),
        ("abstract_word_count", "check_this"),
        ("colophon_page_number", "pass"),
    ])
    def test_each_mistake_is_reported(self, result, rule_key, status):
        assert result[0][rule_key] == status

    def test_essential_problems_are_counted(self, result):
        report = render_text(AUTHOR, result[1], "en")
        assert "of the problems are in information the DFO Library needs to be exact." in report

    def test_only_the_heading_was_changed(self, result, bad_bytes):
        before = [paragraph.text for paragraph in Document(io.BytesIO(bad_bytes)).paragraphs]
        after = [paragraph.text for paragraph in Document(io.BytesIO(result[2])).paragraphs]
        changed = [(old, new) for old, new in zip(before, after) if old != new]
        assert changed == [("RESUME", "RÉSUMÉ")]

    def test_without_fixes_the_heading_is_reported(self, bad_bytes):
        statuses, _, fixed_bytes = _statuses(bad_bytes, apply_fixes=False)
        assert statuses["resume_accents"] == "problem"
        assert "resume_accents_fix" not in statuses
        assert fixed_bytes == bad_bytes


class TestOtherDocuments:
    def test_french_template(self):
        statuses, _, _ = _statuses(_template("fr"))
        assert statuses["resume_first_in_french"] == "pass"
        assert "abstract_first_in_english" not in statuses
        for rule_key in ("cover_series_named", "explanatory_matches_template", "copyright_statement",
                         "licence_statement", "issn_matches_series", "catalogue_number_matches_series",
                         "citation_series_abbreviation", "colophon_page_number", "content_starts_at_one"):
            assert statuses[rule_key] == "pass", rule_key

    def test_changed_explanatory_page_is_reported(self):
        docx_bytes = _fill(_template("en"), [("numbered nationally", "numbered regionally", False)], "")
        statuses, outcomes, _ = _statuses(docx_bytes, stage_keys=["explanatory_page"])
        assert statuses["explanatory_matches_template"] == "problem"
        finding = next(outcome for outcome in outcomes if outcome.rule["key"] == "explanatory_matches_template").findings[0]
        assert "numbered nationally" in finding.params["expected"]
        assert "numbered regionally" in finding.excerpt

    def test_series_without_template_text_asks_for_a_look(self):
        docx_bytes = _fill(_template("en"), [("Technical Report", "Manuscript Report", False)], "")
        statuses, _, _ = _statuses(docx_bytes, stage_keys=["explanatory_page", "colophon_page"])
        assert statuses["explanatory_right_series"] == "pass"
        assert statuses["explanatory_matches_template"] == "check_this"
        assert statuses["issn_matches_series"] == "problem"

    def test_an_uploaded_template_is_used_before_the_list(self):
        derived = derive(_template("en"), LAYOUT)
        manuscript = _fill(_template("en"), [("Technical Report", "Manuscript Report", False)], "")
        templates = {"manuscript_fish": {"en": derived}}
        statuses, _, _ = _statuses(manuscript, stage_keys=["explanatory_page"], templates=templates)
        assert statuses["explanatory_matches_template"] == "problem"
        changed = dict(derived, regions=dict(derived["regions"], explanatory_page="Some other page."))
        statuses, _, _ = _statuses(_template("en"), stage_keys=["explanatory_page"], templates={"tech_fish": {"en": changed}})
        assert statuses["explanatory_matches_template"] == "problem"

    def test_optional_stages_are_skipped_when_absent(self):
        document = Document(io.BytesIO(_good_document()))
        for paragraph in document.paragraphs:
            if paragraph.text.startswith(("TABLE OF CONTENTS", "LIST OF ")) or "\t" in paragraph.text:
                paragraph._p.getparent().remove(paragraph._p)
        _, outcomes, _ = run_workflow(AUTHOR, LAYOUT, _save(document), lists=LISTS)
        by_stage = {}
        for outcome in outcomes:
            by_stage.setdefault(outcome.stage["key"], set()).add(outcome.status)
        assert by_stage["table_of_contents"] == {"skipped"}
        assert by_stage["lists"] == {"skipped"}
        assert "skipped" not in by_stage["abstract_resume"]

    def test_document_that_is_not_a_report_does_not_crash(self):
        document = Document()
        document.add_paragraph("Just a memo.")
        statuses, outcomes, _ = _statuses(_save(document))
        assert statuses["explanatory_present"] == "problem"
        assert statuses["abstract_present"] == "problem"
        assert "abstract_word_count" not in statuses
        assert not [outcome for outcome in outcomes if outcome.findings and outcome.findings[0].message == "formatting.rule_failed"]


class TestRuleLevelSkip:
    def _definition(self, **stage_extra):
        rules = [
            {"key": "tables", "type": "word_count", "mode": "check", "title": {"en": "t", "fr": "t"},
             "skip_when_missing": "list_of_tables", "settings": {"region": "list_of_tables", "max": 5}},
            {"key": "always", "type": "manual", "mode": "manual", "title": {"en": "a", "fr": "a"}, "settings": {}},
        ]
        stage = dict({"key": "main", "name": {"en": "Main", "fr": "Main"}, "rules": rules}, **stage_extra)
        return {"name": {"en": "w", "fr": "w"}, "stages": [stage]}

    def _run(self, lines, **stage_extra):
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        _, outcomes, _ = run_workflow(self._definition(**stage_extra), LAYOUT, _save(document))
        return [(outcome.rule["key"], outcome.status) for outcome in outcomes]

    def test_rule_is_left_out_when_its_region_is_missing(self):
        assert self._run(["A memo."]) == [("always", "manual")]
        assert self._run(["LIST OF TABLES", "Table 1"]) == [("tables", "pass"), ("always", "manual")]

    def test_stage_with_several_optional_regions_runs_when_any_is_found(self):
        optional = ["list_of_tables", "list_of_figures"]
        assert self._run(["A memo."], skip_when_missing=optional) == [("tables", "skipped"), ("always", "skipped")]
        assert self._run(["LIST OF FIGURES", "Figure 1"], skip_when_missing=optional) == [("always", "manual")]


class TestSeeding:
    def test_new_items_are_published_originals(self, tmp_path):
        db_path = str(tmp_path / "seed.db")
        added = seed_bundle(db_path, SEED)
        assert sorted(added) == [
            ("publication_type", "secondary", 1),
            ("reference_list", "secondary_explanatory_pages", 1),
            ("reference_list", "secondary_series", 1),
            ("reference_list", "secondary_statements", 1),
            ("workflow", "secondary_author", 1),
            ("workflow", "secondary_processing", 1),
        ]
        definitions = DefinitionRepository(db_path)
        live = definitions.live("workflow", "secondary_author")
        assert (live.body, live.is_original) == (AUTHOR, 1)
        header = WorkflowRepository(db_path).get("secondary_author")
        assert (header.task, header.audience, header.publication_type) == ("format", "both", "secondary")
        assert [workflow.slug for workflow in WorkflowRepository(db_path).list_active(task="format")] == [
            "secondary_author", "secondary_processing",
        ]
        processing = WorkflowRepository(db_path).get("secondary_processing")
        assert (processing.task, processing.audience, processing.publication_type) == ("format", "staff", "secondary")

    def test_seeding_again_changes_nothing(self, tmp_path):
        db_path = str(tmp_path / "seed.db")
        seed_bundle(db_path, SEED)
        assert seed_bundle(db_path, SEED) == []
        assert len(DefinitionRepository(db_path).history("workflow", "secondary_author")) == 1

    def test_changed_original_does_not_replace_what_is_live(self, tmp_path):
        db_path = str(tmp_path / "seed.db")
        seed_bundle(db_path, SEED)
        changed = copy.deepcopy(SEED)
        changed["workflows"][0]["body"]["stages"][0]["rules"][0]["title"]["en"] = "Reworded"
        assert seed_bundle(db_path, changed) == [("workflow", "secondary_author", 2)]
        definitions = DefinitionRepository(db_path)
        assert definitions.live("workflow", "secondary_author").body == AUTHOR
        assert definitions.original_update_available("workflow", "secondary_author")

    def test_invalid_seed_adds_nothing(self, tmp_path):
        db_path = str(tmp_path / "seed.db")
        broken = copy.deepcopy(SEED)
        broken["workflows"][0]["body"]["stages"][0]["rules"][0]["type"] = "telepathy"
        with pytest.raises(DefinitionError) as raised:
            seed_bundle(db_path, broken)
        assert raised.value.problems[0].startswith("secondary_author: ")
        assert DefinitionRepository(db_path).live("reference_list", "secondary_series") is None

    def test_seeded_workflow_loads_from_the_database(self, tmp_path):
        db_path = str(tmp_path / "seed.db")
        seed_bundle(db_path, SEED)
        definition, layout, lists = load_workflow(db_path, "secondary_author")
        assert (definition, layout) == (AUTHOR, LAYOUT)
        assert set(lists) == set(LISTS)
