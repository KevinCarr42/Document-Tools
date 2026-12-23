import io
import json

import pytest
from docx import Document
from streamlit.testing.v1 import AppTest

from src import format_cli
from src.formatting.definitions import expand_includes, load_workflow, seed_bundle, top_level_stages
from src.formatting.methods import compile_pattern
from src.formatting.report import (
    counts, outcomes_from_records, problems_text, render_text, review_outcome, run_record, to_records,
)
from src.formatting.rule_types import RULE_TYPES
from src.formatting.runner import build_context, run_workflow
from src.repositories import FormatRunRepository
from tests.test_formatting_layout import (
    CITATION_EN, FILL_EN, LAYOUT, LISTS, ROOT, SEED, _fill, _save, _template,
)
from tests.test_formatting_seed import AUTHOR, BAD_CITATION, BAD_FILL, GOOD_FILL, SEED_DIR, _good_document

PAGE = str(ROOT / "pages" / "format.py")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DOI = "https://doi.org/10.82785/e9nr-2x91"
OTHER_DOI = "https://doi.org/10.82785/abcd-1234"
PROCESSING_BODY = next(item for item in SEED["workflows"] if item["slug"] == "secondary_processing")["body"]
PROCESSING = expand_includes(PROCESSING_BODY, {"secondary_author": AUTHOR}.get)
INSERT_RULES = ["doi_colophon_line", "doi_colophon_citation", "doi_abstract_citation", "doi_resume_citation"]
NO_DOI_FILL = [entry for entry in GOOD_FILL if entry[0] != "DOI"]
NO_DOI_CITATION = CITATION_EN.replace(DOI, "DOI")


def _text(value):
    return {"en": value, "fr": value}


def _run(docx_bytes, definition=PROCESSING, **options):
    fixed_bytes, outcomes, context = run_workflow(definition, LAYOUT, docx_bytes, lists=LISTS, **options)
    return {outcome.rule["key"]: outcome for outcome in outcomes}, outcomes, fixed_bytes


def _statuses(by_key, keys):
    return [by_key[key].status for key in keys]


def _lines(docx_bytes, region):
    context = build_context(docx_bytes, LAYOUT, LISTS)
    return [block.text for block in context.regions[region].blocks if block.text.strip()]


@pytest.fixture(scope="module")
def good_bytes():
    return _good_document()


@pytest.fixture(scope="module")
def no_doi_bytes():
    return _fill(_template("en"), NO_DOI_FILL, NO_DOI_CITATION)


@pytest.fixture(scope="module")
def filled_bytes():
    return _fill(_template("en"), FILL_EN, CITATION_EN)


class TestExpandIncludes:
    def test_included_stages_stand_where_the_rule_was(self):
        keys = [stage["key"] for stage in PROCESSING["stages"]]
        assert keys[:2] == ["receiving", "format_review.cover_page"]
        assert keys[-4:] == ["format_review.report_content", "format_review", "doi", "library"]
        cover = PROCESSING["stages"][1]
        assert (cover["parent"], cover["included_from"]) == ("format_review", "secondary_author")
        assert cover["rules"] == AUTHOR["stages"][0]["rules"]

    def test_rules_after_the_include_stay_in_their_stage(self):
        rest = [stage for stage in PROCESSING["stages"] if stage["key"] == "format_review"]
        assert [rule["key"] for rule in rest[0]["rules"]] == ["format_review_template_comparison", "format_review_status"]

    def test_the_user_ticks_the_parent_stage(self):
        assert [key for key, name, on_by_default in top_level_stages(PROCESSING)] == [
            "receiving", "format_review", "doi", "library",
        ]
        assert top_level_stages(PROCESSING)[1][1]["en"] == "Format review"

    def test_parent_stage_selects_what_it_includes(self, filled_bytes):
        _, outcomes, _ = _run(filled_bytes, stage_keys=["format_review"])
        stages = {outcome.stage.get("parent") or outcome.stage["key"] for outcome in outcomes}
        assert stages == {"format_review"}
        assert len({outcome.stage["key"] for outcome in outcomes}) == 9

    def test_unpublished_include_reports_itself(self, filled_bytes):
        definition = expand_includes(PROCESSING_BODY, lambda slug: None)
        by_key, _, _ = _run(filled_bytes, definition, stage_keys=["format_review"])
        include = by_key["format_review_checklist"]
        assert (include.status, include.findings[0].message) == ("skipped", "formatting.include_missing")

    def test_includes_go_one_level_deep(self):
        inner = {"stages": [{"key": "inner", "name": _text("Inner"), "rules": [
            {"key": "again", "type": "include", "mode": "check", "settings": {"workflow": "outer"}},
            {"key": "kept", "type": "manual", "mode": "manual", "settings": {}},
        ]}]}
        outer = {"stages": [{"key": "main", "name": _text("Main"), "rules": [
            {"key": "bring", "type": "include", "mode": "check", "settings": {"workflow": "inner"}},
        ]}]}
        expanded = expand_includes(outer, {"inner": inner, "outer": outer}.get)
        assert [(stage["key"], [rule["key"] for rule in stage["rules"]]) for stage in expanded["stages"]] == [
            ("main.inner", ["kept"]),
        ]

    def test_include_that_is_switched_off_is_left_alone(self):
        body = {"stages": [{"key": "main", "name": _text("Main"), "rules": [
            {"key": "bring", "type": "include", "mode": "check", "off": True, "settings": {"workflow": "secondary_author"}},
        ]}]}
        assert expand_includes(body, {"secondary_author": AUTHOR}.get) == body

    def test_records_round_trip_through_a_split_stage(self, filled_bytes):
        _, outcomes, _ = _run(filled_bytes)
        rebuilt = outcomes_from_records(PROCESSING, to_records(outcomes))
        assert len(rebuilt) == len(outcomes)
        assert render_text(PROCESSING, rebuilt, "en") == render_text(PROCESSING, outcomes, "en")


class TestNewFacts:
    def test_facts_for_the_copy_sheet(self, filled_bytes):
        facts = build_context(filled_bytes, LAYOUT, LISTS).facts
        assert facts["first_author"].value == "Blair Greenan"
        assert facts["first_author_surname"].value == "Greenan"
        assert facts["series_name"].value == "Canadian Technical Report of Fisheries and Aquatic Sciences"
        assert facts["doi_required"].value is True
        assert not facts["doi_input"].found

    def test_lookup_follows_a_corrected_series(self, filled_bytes):
        facts = build_context(filled_bytes, LAYOUT, LISTS, inputs={"series": "data_fish", "doi": DOI}).facts
        assert facts["series_name"].value == "Canadian Data Report of Fisheries and Aquatic Sciences"
        assert (facts["doi_required"].value, facts["doi_required"].found) == (False, True)
        assert facts["doi_input"].value == DOI

    def test_lookup_without_its_facts_finds_nothing(self):
        document = Document()
        document.add_paragraph("Just a memo.")
        facts = build_context(_save(document), LAYOUT, LISTS).facts
        assert not facts["series_name"].found
        assert not facts["doi_required"].found

    @pytest.mark.parametrize("authors, first, surname", [
        ("Blair Greenan and Adam Cogswell", "Blair Greenan", "Greenan"),
        ("Blair Greenan1, Adam Cogswell2", "Blair Greenan", "Greenan"),
        ("Marie-Ève Tremblay et Jean Roy", "Marie-Ève Tremblay", "Tremblay"),
        ("Jane Doe", "Jane Doe", "Doe"),
    ])
    def test_first_author_is_taken_from_the_author_line(self, authors, first, surname):
        extracts = {fact["key"]: compile_pattern(fact["extract"]) for fact in LAYOUT["facts"] if fact.get("extract")}
        assert extracts["first_author"].search(authors).group(1) == first
        assert extracts["first_author_surname"].search(authors).group(1) == surname


class TestShowFacts:
    def test_values_are_filled_from_the_document(self, filled_bytes):
        context = build_context(filled_bytes, LAYOUT, LISTS)
        result = RULE_TYPES["show_facts"].run(context, {"items": [
            {"label": _text("Folder"), "text": "{first_author_surname} {current_year} - {report_number_cover}"},
            {"label": _text("DOI"), "text": "{doi_input}"},
        ]})
        assert result.status == "manual"
        folder, doi = result.findings
        assert (folder.message, folder.excerpt) == ("formatting.copy_value", f"Greenan {context.facts['current_year'].value} - 3245")
        assert (doi.message, doi.excerpt) == ("formatting.copy_missing", None)

    def test_copy_sheet_is_in_the_report(self, filled_bytes):
        _, outcomes, _ = _run(filled_bytes, stage_keys=["receiving"])
        report = render_text(PROCESSING, outcomes, "fr")
        assert "      Premier auteur : Blair Greenan" in report
        assert "      Titre : Small Craft Harbours Vulnerability Index" in report


class TestDoiStage:
    def test_doi_is_written_in_four_places(self, no_doi_bytes):
        by_key, _, fixed_bytes = _run(no_doi_bytes, stage_keys=["doi"], inputs={"doi": DOI})
        assert _statuses(by_key, INSERT_RULES) == ["fixed"] * 4
        assert _statuses(by_key, ["doi_well_formed", "doi_required_present"]) == ["pass", "pass"]
        colophon = _lines(fixed_bytes, "colophon_page")
        assert colophon[3] == DOI
        assert colophon[-1] == CITATION_EN
        assert _lines(fixed_bytes, "abstract")[0] == CITATION_EN
        assert _lines(fixed_bytes, "resume")[0] == CITATION_EN

    def test_nothing_is_written_until_a_doi_is_given(self, no_doi_bytes):
        by_key, _, fixed_bytes = _run(no_doi_bytes, stage_keys=["doi"])
        assert not set(INSERT_RULES + ["doi_well_formed"]) & set(by_key)
        assert by_key["doi_required_present"].status == "problem"
        assert fixed_bytes == no_doi_bytes

    def test_doi_already_in_place_is_left_alone(self, filled_bytes):
        by_key, _, fixed_bytes = _run(filled_bytes, stage_keys=["doi"], inputs={"doi": DOI})
        assert _statuses(by_key, INSERT_RULES) == ["pass"] * 4
        assert fixed_bytes == filled_bytes

    def test_a_different_doi_is_never_overwritten(self, filled_bytes):
        by_key, _, fixed_bytes = _run(filled_bytes, stage_keys=["doi"], inputs={"doi": OTHER_DOI})
        assert _statuses(by_key, INSERT_RULES) == ["check_this"] * 4
        assert {by_key[key].findings[0].message for key in INSERT_RULES} == {"formatting.insert_conflict"}
        assert fixed_bytes == filled_bytes

    def test_malformed_doi_is_reported_and_not_written(self, no_doi_bytes):
        by_key, _, fixed_bytes = _run(no_doi_bytes, stage_keys=["doi"], inputs={"doi": "doi.org/10.82785/e9nr-2x91."})
        assert by_key["doi_well_formed"].status == "problem"
        assert {by_key[key].findings[0].message for key in INSERT_RULES} == {"formatting.insert_wrong_form"}
        assert fixed_bytes == no_doi_bytes

    def test_missing_doi_line_is_added_below_the_numbers(self, no_doi_bytes):
        document = Document(io.BytesIO(no_doi_bytes))
        placeholder = next(paragraph for paragraph in document.paragraphs if paragraph.text.strip() == "DOI")
        placeholder._p.getparent().remove(placeholder._p)
        by_key, _, fixed_bytes = _run(_save(document), stage_keys=["doi"], inputs={"doi": DOI})
        assert by_key["doi_colophon_line"].status == "fixed"
        colophon = _lines(fixed_bytes, "colophon_page")
        assert colophon[2].endswith("ISSN 1488-5379")
        assert colophon[3] == DOI
        assert colophon[4] == "Correct citation for this publication:"

    def test_without_fixes_nothing_is_written(self, no_doi_bytes):
        by_key, _, fixed_bytes = _run(no_doi_bytes, stage_keys=["doi"], inputs={"doi": DOI}, apply_fixes=False)
        assert not set(INSERT_RULES) & set(by_key)
        assert fixed_bytes == no_doi_bytes

    def test_series_that_needs_no_doi_is_not_asked_for_one(self, no_doi_bytes):
        by_key, _, _ = _run(no_doi_bytes, stage_keys=["doi"], inputs={"series": "data_fish"})
        assert "doi_required_present" not in by_key
        assert by_key["doi_created"].status == "manual"

    def test_french_template_takes_the_doi(self):
        by_key, _, fixed_bytes = _run(_template("fr"), stage_keys=["doi"], inputs={"doi": DOI})
        assert _statuses(by_key, INSERT_RULES) == ["fixed"] * 4
        colophon = _lines(fixed_bytes, "colophon_page")
        assert colophon[3] == DOI
        assert colophon[-1].endswith(f"XX\xa0p. {DOI}")


class TestReviewOutcome:
    def _decision(self, docx_bytes, definition=PROCESSING):
        _, outcomes, _ = _run(docx_bytes, definition)
        decision, problems = review_outcome(definition, outcomes)
        return decision, problems, outcomes

    def test_clean_checklist_is_ready(self, good_bytes):
        decision, problems, outcomes = self._decision(good_bytes)
        assert (decision, problems) == ("ready", [])
        assert "Ready for final review" in render_text(PROCESSING, outcomes, "en")

    def test_one_problem_that_is_not_essential_is_still_ready(self):
        docx_bytes = _good_document(GOOD_FILL + [("Open Government Licence", "Open Government License", False)])
        decision, problems, _ = self._decision(docx_bytes)
        assert (decision, [outcome.rule["key"] for outcome in problems]) == ("ready", ["licence_statement"])

    def test_one_essential_problem_is_not_ready(self):
        docx_bytes = _good_document(GOOD_FILL + [("1488-5379", "1488-5387", False)])
        decision, problems, outcomes = self._decision(docx_bytes)
        assert (decision, [outcome.rule["key"] for outcome in problems]) == ("essential", ["issn_matches_series"])
        assert "Pas prêt" in render_text(PROCESSING, outcomes, "fr")

    def test_three_problems_go_back_to_the_author(self):
        decision, problems, outcomes = self._decision(_fill(_template("en"), BAD_FILL, BAD_CITATION))
        assert decision == "return"
        assert len(problems) >= 3
        assert "Return to author" in render_text(PROCESSING, outcomes, "en")
        text = problems_text(problems, "en")
        assert "- Format review: Colophon page: The ISSN does not match the series of the publication" in text
        assert "    The issn should be '1488-5379' but is '1488-5387'." in text

    def test_problems_outside_the_checklist_are_not_counted(self, no_doi_bytes):
        document = Document(io.BytesIO(_good_document(NO_DOI_FILL)))
        for paragraph in document.paragraphs:
            for run in paragraph.runs:
                run.text = run.text.replace(DOI, "DOI")
        by_key, outcomes, _ = _run(_save(document))
        assert by_key["doi_required_present"].status == "problem"
        problems = review_outcome(PROCESSING, outcomes)[1]
        assert "doi_required_present" not in [outcome.rule["key"] for outcome in problems]

    def test_checklist_on_its_own_has_no_outcome(self, good_bytes):
        decision, problems, outcomes = self._decision(good_bytes, AUTHOR)
        assert (decision, problems) == (None, [])
        assert "Ready for final review" not in render_text(AUTHOR, outcomes, "en")

    def test_workflow_without_a_threshold_has_no_outcome(self, good_bytes):
        definition = dict(PROCESSING, options={})
        assert self._decision(good_bytes, definition)[0] is None


class TestRunRecords:
    def test_record_keeps_or_drops_what_was_found(self, filled_bytes):
        _, outcomes, _ = _run(filled_bytes)
        records = to_records(outcomes)
        kept = run_record(records)
        dropped = run_record(records, keep_findings=False)
        isbn = next(index for index, record in enumerate(records) if record["rule"] == "isbn_valid")
        assert kept[isbn]["findings"][0]["excerpt"] == "978-0-660-12345-6"
        assert dropped[isbn]["findings"] == [{"message": "formatting.value_wrong_form", "params": {}, "excerpt": None}]
        assert "978-0-660-12345-6" not in json.dumps(dropped)
        assert [(record["rule"], record["status"]) for record in dropped] == [
            (record["rule"], record["status"]) for record in records
        ]

    def test_repository_round_trip(self, tmp_path):
        runs = FormatRunRepository(str(tmp_path / "runs.db"))
        records = [{"stage": "doi", "rule": "doi_created", "status": "manual", "essential": False, "findings": []}]
        run_id = runs.record("secondary_processing", 3, "staff", ["doi"], "report.docx", records, usage_id="abc")
        run = runs.get(run_id)
        assert (run.workflow_slug, run.workflow_version, run.app, run.stages) == ("secondary_processing", 3, "staff", ["doi"])
        assert (run.document_name, run.usage_id) == ("report.docx", "abc")
        assert run.results == {"records": records, "ticked": []}
        assert [recent.id for recent in runs.recent()] == [run_id]


class TestProcessingSeed:
    def test_stages_follow_the_how_to_guide(self):
        assert [stage["key"] for stage in PROCESSING_BODY["stages"]] == ["receiving", "format_review", "doi", "library"]
        assert PROCESSING_BODY["options"]["return_threshold"] == 3

    def test_rules_only_name_regions_and_facts_the_layout_has(self):
        regions = {region["key"] for region in LAYOUT["regions"]}
        facts = {fact["key"] for fact in LAYOUT["facts"]}
        placeholder = compile_pattern(r"\{(\w+)\}")
        for stage in PROCESSING_BODY["stages"]:
            for rule in stage["rules"]:
                settings = rule["settings"]
                named_regions = [settings.get("region"), rule.get("skip_when_missing")]
                named_facts = [settings.get("value"), rule.get("skip_without")] + settings.get("facts", [])
                named_facts += list(rule.get("applies_when", {}))
                texts = [settings.get("text") or ""] + [item["text"] for item in settings.get("items", [])]
                named_facts += [key for text in texts for key in placeholder.findall(text)]
                assert {key for key in named_regions if key} <= regions, rule["key"]
                assert {key for key in named_facts if key} <= facts, rule["key"]

    def test_inputs_fill_facts_and_belong_to_stages(self):
        stages = {stage["key"] for stage in PROCESSING_BODY["stages"]}
        read_by_facts = {fact.get("input") for fact in LAYOUT["facts"] if fact["method"] == "user_input"}
        for item in PROCESSING_BODY["inputs"]:
            assert item["key"] in read_by_facts
            assert set(item["stages"]) <= stages
            assert set(item["label"]) == {"en", "fr"}

    def test_sign_in_details_are_never_seeded(self):
        for seed_path in SEED_DIR.glob("*.json"):
            text = seed_path.read_text(encoding="utf-8").casefold()
            for word in ("password", "mot de passe", "username", "nom d'utilisateur"):
                assert word not in text

    def test_known_good_document(self, good_bytes):
        by_key, outcomes, fixed_bytes = _run(good_bytes)
        assert {key: outcome.status for key, outcome in by_key.items() if outcome.status not in ("pass", "manual")} == {}
        totals = counts(outcomes)
        assert (totals["pass"], totals["manual"]) == (52, 26)
        assert fixed_bytes == good_bytes

    def test_loads_from_the_database_with_its_checklist(self, tmp_path):
        db_path = str(tmp_path / "seed.db")
        seed_bundle(db_path, SEED)
        definition, layout, lists = load_workflow(db_path, "secondary_processing")
        assert (definition, layout) == (PROCESSING, LAYOUT)

    def test_runs_from_a_bundle_on_the_command_line(self):
        definition, layout, lists = format_cli._from_bundle(SEED_DIR / "secondary.json", "secondary_processing")
        assert (definition, layout) == (PROCESSING, LAYOUT)


@pytest.fixture
def staff_db(tmp_path, monkeypatch):
    db_path = tmp_path / "staff.db"
    seed_bundle(str(db_path), SEED)
    monkeypatch.setattr("src.proofreader.DEFAULT_DB_PATH", db_path)
    return str(db_path)


def _page(language="en"):
    page = AppTest.from_file(PAGE, default_timeout=180)
    page.session_state["lang"] = language
    return page.run()


# The workflow is chosen before the first run: the test harness can't label
# the clean-up options in French once the page has drawn them.
def _processing_page(language="en"):
    page = AppTest.from_file(PAGE, default_timeout=180)
    page.session_state["lang"] = language
    page.session_state["format_workflow"] = "secondary_processing"
    return page.run()


def _button(page, label):
    return next(button for button in page.button if button.label == label)


def _shown(page):
    elements = list(page.markdown) + list(page.caption) + list(page.warning) + list(page.success) + list(page.info) + list(page.error)
    return "\n".join(element.value for element in elements)


def _stage_boxes(page):
    return {box.label: box for box in page.checkbox if box.key and box.key.startswith("format_stage_")}


class TestStaffFormatPage:
    def test_without_workflows_the_page_is_its_clean_up_options(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.proofreader.DEFAULT_DB_PATH", tmp_path / "empty.db")
        page = _page()
        assert not page.exception
        assert len(page.selectbox) == 0
        assert page.toggle[0].label == "Reduce size of images?"
        assert len(page.radio) == 2

    def test_clean_up_is_the_default_choice(self, staff_db):
        page = _page()
        assert not page.exception
        assert page.selectbox[0].options == [
            "Clean up and apply a template",
            "Secondary publications: author formatting checklist",
            "Secondary publications: processing",
        ]
        assert page.selectbox[0].value == "cleanup"
        assert page.toggle[0].label == "Reduce size of images?"

    def test_author_only_workflows_are_not_offered(self, staff_db):
        import sqlite3
        connection = sqlite3.connect(staff_db)
        connection.execute("UPDATE workflows SET audience = 'author' WHERE slug = 'secondary_author'")
        connection.commit()
        connection.close()
        page = _page()
        assert page.selectbox[0].options == ["Clean up and apply a template", "Secondary publications: processing"]

    def test_workflow_shows_its_stages_and_inputs(self, staff_db):
        page = _processing_page()
        assert not page.exception
        assert len(page.toggle) == 0
        boxes = _stage_boxes(page)
        assert list(boxes) == ["Receiving the submission", "Format review", "DOI", "Submitting to the DFO Library"]
        assert all(box.value for box in boxes.values())
        assert [field.label for field in page.text_input] == ["DOI (leave empty if none has been created yet)"]
        assert "helps with the DOI" in _shown(page)

    def test_input_is_hidden_when_its_stage_is_not_ticked(self, staff_db):
        page = _processing_page()
        _stage_boxes(page)["DOI"].uncheck().run()
        assert len(page.text_input) == 0

    def test_page_follows_the_language(self, staff_db):
        page = _processing_page("fr")
        assert list(_stage_boxes(page))[0] == "Réception de la soumission"
        assert page.selectbox[0].options[0] == "Nettoyer et appliquer un modèle"

    def test_run_shows_the_outcome_and_is_recorded(self, staff_db, filled_bytes):
        page = _processing_page()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        assert not page.exception
        assert "Not ready: 1 problem(s)" in page.error[0].value
        text = _shown(page)
        assert "Format review: Colophon page" in text
        assert "Receiving the submission" in text
        copied = [code.value for code in page.code]
        assert "Blair Greenan" in copied
        assert any(value.startswith("- Format review: Colophon page: The ISBN is not a complete, valid number") for value in copied)
        assert _button(page, "Check again")

        run = FormatRunRepository(staff_db).recent()[0]
        assert (run.workflow_slug, run.workflow_version, run.app) == ("secondary_processing", 1, "staff")
        assert run.stages == ["receiving", "format_review", "doi", "library"]
        assert run.document_name == "report.docx"
        isbn = next(record for record in run.results["records"] if record["rule"] == "isbn_valid")
        assert isbn["findings"][0]["excerpt"] == "978-0-660-12345-6"

    def test_items_to_confirm_by_hand_are_left_to_the_report(self, staff_db, filled_bytes):
        page = _processing_page()
        page.file_uploader[0].upload("report.docx", filled_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        assert not page.exception
        records = page.session_state["format_result"]["records"]
        manual = [record for record in records if record["status"] == "manual"]
        assert any(f"{len(manual)} item(s) to confirm by hand" in note.value for note in page.info)
        assert not [box for box in page.checkbox if "_tick_" in (box.key or "")]
        shown = _shown(page)
        for record in manual:
            # Only an item with values to copy is on the page.
            assert (record["title"]["en"] in shown) == bool(record["findings"]), record["rule"]

    def test_typed_doi_reaches_the_document(self, staff_db, no_doi_bytes):
        page = _processing_page()
        for label, box in _stage_boxes(page).items():
            if label != "DOI":
                box.uncheck()
        page.text_input[0].set_value(f" {DOI} ")
        page.file_uploader[0].upload("report.docx", no_doi_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        assert not page.exception
        result = page.session_state["format_result"]
        assert _lines(result["docx"], "colophon_page")[3] == DOI
        assert {record["stage"] for record in result["records"]} == {"doi"}
        assert "Corrected" in _shown(page)
        assert "No automatic fixes were needed" not in _shown(page)

    def test_ready_document_gets_the_green_banner(self, staff_db, good_bytes):
        page = _processing_page()
        page.file_uploader[0].upload("report.docx", good_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        assert not page.error
        assert "Ready for final review" in page.success[0].value
        assert "Problems must be corrected." in _shown(page)
        assert "No automatic fixes were needed" in _shown(page)

    def test_checklist_alone_has_no_banner(self, staff_db, good_bytes):
        page = _page()
        page.selectbox(key="format_workflow").select("secondary_author").run()
        page.file_uploader[0].upload("report.docx", good_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        assert not page.exception
        assert not page.success
        assert "50 passed" in _shown(page)

    def test_correcting_the_series_and_checking_again(self, staff_db, good_bytes):
        page = _processing_page()
        page.file_uploader[0].upload("report.docx", good_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        next(box for box in page.selectbox if box.label == "Series").select("data_fish").run()
        _button(page, "Check again").click().run()
        assert page.session_state["format_inputs"]["series"] == "data_fish"
        assert len(FormatRunRepository(staff_db).recent()) == 2

    def test_the_check_waits_for_the_series_and_language(self, staff_db, good_bytes):
        page = _processing_page()
        page.file_uploader[0].upload("report.docx", good_bytes, DOCX_MIME).run()
        assert _button(page, "Check document").disabled
        boxes = {box.label: box for box in page.selectbox}
        boxes["Series"].select("tech_fish")
        boxes["Report language"].select("en")
        page.run()
        assert not _button(page, "Check document").disabled

    def test_changing_the_workflow_clears_the_result(self, staff_db, good_bytes):
        page = _processing_page()
        page.file_uploader[0].upload("report.docx", good_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        page.selectbox(key="format_workflow").select("secondary_author").run()
        assert page.session_state["format_result"] is None
        assert _button(page, "Check document")


CLEANUP_SEED = json.loads((SEED_DIR / "cleanup.json").read_text(encoding="utf-8"))
CLEANUP_BODY = CLEANUP_SEED["workflows"][0]["body"]
CLEANUP_LAYOUT = CLEANUP_SEED["publication_types"][0]["body"]


def _plain_document(text="Value is 1,234.5 and 12%"):
    document = Document()
    document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _cleanup_run(inputs=None, **options):
    fixed_bytes, outcomes, context = run_workflow(
        CLEANUP_BODY, CLEANUP_LAYOUT, _plain_document(), inputs=inputs, **options,
    )
    return [outcome.rule["key"] for outcome in outcomes], fixed_bytes


class TestCleanupWorkflow:
    def test_each_stage_runs_its_pass(self):
        assert [stage["key"] for stage in CLEANUP_BODY["stages"]] == [
            "cleanup", "tidy", "template_styles", "hand_set", "localize", "finalize",
        ]
        tidy = next(stage for stage in CLEANUP_BODY["stages"] if stage["key"] == "tidy")
        assert [rule["settings"]["pass"] for rule in tidy["rules"]] == ["blank_paragraphs", "tidy_text"]
        for stage in CLEANUP_BODY["stages"]:
            if stage is tidy:
                continue
            assert [rule["type"] for rule in stage["rules"]] == ["run_pass"]
            assert stage["rules"][0]["settings"]["pass"] == stage["key"]

    def test_template_choices_are_real_templates(self):
        from src.doc_styler import available_templates
        template = next(item for item in CLEANUP_BODY["inputs"] if item["key"] == "template")
        assert [choice["value"] for choice in template["choices"]] == list(available_templates())

    def test_without_choices_only_clean_up_and_finalise_run(self):
        ticked = [key for key, _, on_by_default in top_level_stages(CLEANUP_BODY) if on_by_default]
        assert "hand_set" not in ticked and "tidy" not in ticked
        ran, fixed_bytes = _cleanup_run(stage_keys=ticked)
        assert ran == ["cleanup_pass", "finalize_pass"]
        assert Document(io.BytesIO(fixed_bytes)).paragraphs[0].text == "Value is 1,234.5 and 12%"

    def test_template_and_language_come_from_what_the_user_chose(self):
        ran, fixed_bytes = _cleanup_run({"template": "research_document", "locale": "fr"})
        assert ran == [
            "cleanup_pass", "blank_paragraphs_pass", "tidy_text_pass", "template_styles_pass", "hand_set_pass",
            "localize_pass", "finalize_pass",
        ]
        assert Document(io.BytesIO(fixed_bytes)).paragraphs[0].text == "Value is 1\u00a0234,5 and 12\u00a0%"

    def test_an_unticked_stage_is_left_out(self):
        ran, fixed_bytes = _cleanup_run({"locale": "fr"}, stage_keys=["cleanup", "finalize"])
        assert ran == ["cleanup_pass", "finalize_pass"]


@pytest.fixture
def cleanup_db(staff_db):
    seed_bundle(staff_db, CLEANUP_SEED)
    return staff_db


class TestCleanupOnTheFormatPage:
    def test_the_workflow_takes_the_place_of_the_built_in_options(self, cleanup_db):
        page = _page()
        assert not page.exception
        assert page.selectbox[0].options == [
            "Clean up and apply a template",
            "Secondary publications: author formatting checklist",
            "Secondary publications: processing",
        ]
        assert page.selectbox[0].value == "cleanup"
        # A stage that does nothing until a choice is made is shown as the choice.
        assert [box.label for box in _stage_boxes(page).values()] == [
            "Clean up", "Blank paragraphs, extra spaces, and typed bullets", "Remove fonts and sizes set by hand",
            "Finalize",
        ]
        assert [box.value for box in _stage_boxes(page).values()] == [True, False, False, True]
        assert [radio.label for radio in page.radio] == [
            "Apply a CSAS formatting template", "Localize numbers and punctuation",
        ]
        assert page.radio[0].value == ""
        assert page.toggle[0].label == "Reduce size of images?"

    def test_making_a_choice_turns_its_stage_on(self, cleanup_db):
        page = _page()
        assert page.expander[0].label == "What to check: 2 of 6 sections"
        page.radio[0].set_value("research_document").run()
        assert not page.exception
        assert page.expander[0].label == "What to check: 3 of 6 sections"

    def test_french(self, cleanup_db):
        page = _page("fr")
        assert not page.exception
        assert page.radio[1].options == ["Ne pas modifier", "Adapter pour l'anglais", "Adapter pour le français"]

    def test_other_workflows_do_not_offer_to_reduce_images(self, cleanup_db):
        page = _processing_page()
        assert [toggle.label for toggle in page.toggle] == ["Apply the template's formatting"]

