import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

from src.formatting.definitions import DefinitionRepository, combine_workflows, load_workflow, seed_bundle, top_level_stages
from src.formatting.report import render_text
from src.formatting.runner import run_workflow
from src.formatting.templates import derive
from src.repositories import CombinationRepository, FormatRunRepository, TemplateRepository, _connect
from src.views.format_check import can_run_together, combined_workflow, offered_workflows
from tests.test_formatting_csas import SEED as CSAS_SEED
from tests.test_formatting_layout import ROOT
from tests.test_formatting_processing import DOCX_MIME, PAGE, cleanup_db, good_bytes, staff_db  # noqa: F401

AUTHOR_NAME = "Secondary publications: author formatting checklist"
PROCESSING_NAME = "Secondary publications: processing"
BOTH = "secondary_author+secondary_processing"


def _body(name, stages, inputs=(), options=None, second="none"):
    return {
        "name": {"en": name, "fr": name + " (fr)"},
        "stages": stages,
        "inputs": list(inputs),
        "options": options or {},
        "second_document": second,
    }


def _stage(key, rules, **extra):
    return dict({"key": key, "name": {"en": key.title(), "fr": key}, "rules": rules}, **extra)


class TestCombineWorkflows:
    def test_keys_are_kept_apart_and_named_after_their_workflow(self):
        first = _body("First", [_stage("cover", [{"key": "title"}])])
        second = _body("Second", [
            _stage("cover", [{"key": "title"}]),
            _stage("cover.inner", [{"key": "title"}], parent="cover", parent_name={"en": "Cover", "fr": "Cover"}),
        ])
        combined = combine_workflows([("first", first), ("second", second)])
        assert [(stage["key"], stage.get("parent")) for stage in combined["stages"]] == [
            ("first/cover", None), ("second/cover", None), ("second/cover.inner", "second/cover"),
        ]
        assert [stage["rules"][0]["key"] for stage in combined["stages"]] == [
            "first/title", "second/title", "second/title",
        ]
        assert [stage["workflow_name"]["en"] for stage in combined["stages"]] == ["First", "Second", "Second"]
        assert [key for key, _, _ in top_level_stages(combined)] == ["first/cover", "second/cover"]
        assert combined["name"] == {"en": "First + Second", "fr": "First (fr) + Second (fr)"}

    def test_a_box_two_workflows_ask_for_is_asked_once(self):
        first = _body("First", [_stage("a", [])], inputs=[
            {"key": "document_id", "stages": ["a"]}, {"key": "doi", "stages": ["a"]},
        ])
        second = _body("Second", [_stage("b", [])], inputs=[
            {"key": "document_id", "stages": ["b"]}, {"key": "doi"},
        ])
        inputs = {item["key"]: item for item in combine_workflows([("first", first), ("second", second)])["inputs"]}
        assert list(inputs) == ["document_id", "doi"]
        assert inputs["document_id"]["stages"] == ["first/a", "second/b"]
        # Asked for by every stage of the second workflow, so always asked.
        assert "stages" not in inputs["doi"]

    def test_the_most_demanding_options_win(self):
        first = _body("First", [], options={"apply_fixes_default": False}, second="optional")
        second = _body(
            "Second", [], options={"apply_fixes_default": False, "metadata_source": "dmapps", "return_threshold": 3},
            second="none",
        )
        combined = combine_workflows([("first", first), ("second", second)])
        assert combined["second_document"] == "optional"
        assert combined["options"] == {
            "apply_fixes_default": False, "offer_reduce_images": False,
            "metadata_source": "dmapps", "return_threshold": 3,
        }
        assert combine_workflows([("first", first), ("third", _body("Third", [], second="required"))])[
            "second_document"] == "required"

    def test_the_combined_run_reports_each_workflow_under_its_name(self, staff_db, good_bytes):
        parts = [(slug, load_workflow(staff_db, slug)) for slug in ("secondary_author", "secondary_processing")]
        definition = combine_workflows([(slug, loaded[0]) for slug, loaded in parts])
        _, layout, lists = parts[0][1]
        _, outcomes, _ = run_workflow(definition, layout, good_bytes, lists=lists)
        text = render_text(definition, outcomes, "en")
        assert text.index(AUTHOR_NAME + "\n=") < text.index(PROCESSING_NAME + "\n=")
        assert {outcome.stage["key"].split("/")[0] for outcome in outcomes} == {
            "secondary_author", "secondary_processing",
        }


class TestRepositories:
    def test_combinations_are_saved_renamed_and_deleted(self, tmp_path):
        repository = CombinationRepository(str(tmp_path / "c.db"))
        first = repository.add({"en": "Both", "fr": ""}, ["a", "b"])
        repository.add({"en": "", "fr": "Les deux"}, ["b", "c"])
        assert [(item.name, item.workflows) for item in repository.list()] == [
            ({"en": "Both", "fr": ""}, ["a", "b"]), ({"en": "", "fr": "Les deux"}, ["b", "c"]),
        ]
        repository.rename(first, {"en": "Both of them", "fr": "Les deux"})
        assert repository.list()[0].name == {"en": "Both of them", "fr": "Les deux"}
        repository.delete(first)
        assert [item.name for item in repository.list()] == [{"en": "", "fr": "Les deux"}]

    def test_a_run_names_the_workflows_run_together(self, tmp_path):
        repository = FormatRunRepository(str(tmp_path / "r.db"))
        alone = repository.record("a", 3, "staff", ["x"], "d.docx", [])
        together = repository.record("a+b", 0, "staff", ["a/x"], "d.docx", [], parts=[("a", 3), ("b", 1)])
        assert repository.get(alone).parts is None
        assert repository.get(together).parts == [["a", 3], ["b", 1]]

    def test_an_older_run_table_gets_the_new_column(self, tmp_path):
        path = str(tmp_path / "old.db")
        connection = sqlite3.connect(path)
        connection.execute(
            "CREATE TABLE format_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, workflow_slug TEXT NOT NULL, "
            "workflow_version INTEGER NOT NULL, app TEXT NOT NULL, stages TEXT NOT NULL, document_name TEXT, "
            "results TEXT NOT NULL, usage_id TEXT, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO format_runs (workflow_slug, workflow_version, app, stages, results) "
            "VALUES ('a', 1, 'staff', '[]', '{\"records\": [], \"ticked\": []}')"
        )
        connection.commit()
        connection.close()
        _connect(path)
        run = FormatRunRepository(path).recent()[0]
        assert (run.workflow_slug, run.parts) == ("a", None)


def _page(**state):
    page = AppTest.from_file(PAGE, default_timeout=180)
    page.session_state["lang"] = "en"
    page.session_state["usage_id"] = "browser-1"
    for key, value in state.items():
        page.session_state[key] = value
    return page.run()


def _button(page, label):
    return next(button for button in page.button if button.label == label)


def _shown(page):
    elements = list(page.markdown) + list(page.caption) + list(page.warning) + list(page.success) + list(page.info)
    return "\n".join(element.value for element in elements)


def _choose_facts(page):
    boxes = {box.label: box for box in page.selectbox}
    boxes["Series"].select("tech_fish")
    boxes["Report language"].select("en")
    return page.run()


class TestFormatPage:
    def test_only_workflows_for_the_same_kind_of_document_are_offered(self, staff_db):
        page = _page(format_workflow="secondary_processing")
        assert not page.exception
        also = page.multiselect(key="format_also_secondary_processing")
        assert also.label == "Also run"
        assert also.options == [AUTHOR_NAME]
        assert not [button for button in page.button if button.label == "Save for everyone"]

    def test_workflows_run_together_in_the_order_of_the_list(self, staff_db, good_bytes):
        page = _page(format_workflow="secondary_processing")
        page.multiselect(key="format_also_secondary_processing").select("secondary_author").run()
        assert not page.exception
        shown = _shown(page)
        # The stage list has each workflow's name over its stages.
        assert shown.index(f"**{AUTHOR_NAME}**") < shown.index(f"**{PROCESSING_NAME}**")
        page = _choose_facts(page)
        page.file_uploader[0].upload("report.docx", good_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        assert not page.exception
        shown = _shown(page)
        assert shown.index(f"### {AUTHOR_NAME}") < shown.index(f"### {PROCESSING_NAME}")
        assert "Ready for final review" in page.success[0].value

        run = FormatRunRepository(staff_db).recent()[0]
        assert (run.workflow_slug, run.workflow_version) == (BOTH, 0)
        assert run.parts == [["secondary_author", 1], ["secondary_processing", 1]]
        assert all(record["stage"].split("/")[0] in ("secondary_author", "secondary_processing")
                   for record in run.results["records"])

        # Reopened from Earlier checks, under both names.
        page = _page()
        picker = page.selectbox(key="format_saved_run")
        assert f"{AUTHOR_NAME} + {PROCESSING_NAME}" in picker.options[0]
        picker.set_value(run.id).run()
        assert not page.exception
        assert f"### {PROCESSING_NAME}" in _shown(page)

    def test_the_kind_of_document_stays_chosen_when_a_workflow_is_added(self, staff_db):
        page = _choose_facts(_page(format_workflow="secondary_processing"))
        page.multiselect(key="format_also_secondary_processing").select("secondary_author").run()
        assert not page.exception
        boxes = {box.label: box.value for box in page.selectbox}
        assert (boxes["Series"], boxes["Report language"]) == ("tech_fish", "en")

    def test_a_saved_combination_is_offered_to_everyone(self, staff_db):
        page = _page(format_workflow="secondary_processing")
        page.multiselect(key="format_also_secondary_processing").select("secondary_author").run()
        _button(page, "Save for everyone").click().run()
        assert "Give a name in English, in French, or in both." in "\n".join(error.value for error in page.error)
        assert CombinationRepository(staff_db).list() == []

        page.text_input(key="format_combination_name_en").set_value("Full secondary check")
        _button(page, "Save for everyone").click().run()
        assert not page.exception
        combination = CombinationRepository(staff_db).list()[0]
        assert combination.workflows == ["secondary_author", "secondary_processing"]
        assert page.selectbox(key="format_workflow").value == f"combination:{combination.id}"
        assert "It is now in the workflow list" in page.success[0].value

        page = _page()
        assert page.selectbox(key="format_workflow").options[-1] == "Full secondary check (combination)"
        page.selectbox(key="format_workflow").select(f"combination:{combination.id}").run()
        assert not page.exception
        assert f"Runs {AUTHOR_NAME}, {PROCESSING_NAME}, one after the other." in _shown(page)
        assert f"**{PROCESSING_NAME}**" in _shown(page)
        assert page.file_uploader

    def test_a_combination_missing_a_workflow_does_not_run(self, staff_db):
        combination_id = CombinationRepository(staff_db).add({"en": "Old", "fr": ""}, ["secondary_author", "gone"])
        page = _page(format_workflow=f"combination:{combination_id}")
        assert not page.exception
        assert "This combination can't run" in page.warning[0].value
        assert not page.file_uploader


@pytest.fixture
def csas_db(cleanup_db):
    seed_bundle(cleanup_db, CSAS_SEED)
    return cleanup_db


class TestWithTheCleanUp:
    def test_the_clean_up_goes_with_one_kind_of_document(self, csas_db):
        offered = offered_workflows(csas_db, ("staff", "both"))
        cleanup, csas, secondary = (offered[slug] for slug in ("cleanup", "csas_pre_translation", "secondary_author"))
        assert can_run_together([cleanup, csas])
        assert can_run_together([cleanup, secondary])
        assert not can_run_together([cleanup, csas, secondary])
        assert not can_run_together([csas, secondary])

    def test_its_choices_are_kept_apart_from_the_other_layout(self, csas_db):
        offered = offered_workflows(csas_db, ("staff", "both"))
        workflow = combined_workflow([offered["cleanup"], offered["csas_pre_translation"]])
        assert (workflow.publication_type, workflow.filed_under) == ("csas", "csas_pre_translation")
        assert [item["key"] for item in workflow.definition["inputs"]] == [
            "cleanup_template", "cleanup_locale", "document_id",
        ]
        facts = {fact["key"]: fact for fact in workflow.layout["facts"]}
        # CSAS reads its own template from the document; the clean-up's is chosen.
        assert facts["template"]["method"] == "lookup"
        assert facts["cleanup_template"]["method"] == "user_input"
        rules = {rule["key"]: rule for stage in workflow.definition["stages"] for rule in stage["rules"]}
        styles = rules["cleanup/template_styles_pass"]
        assert styles["settings"]["template"] == "{cleanup_template}"
        assert styles["skip_without"] == "cleanup_template"
        # What is on offer is not changed by combining it.
        assert offered["cleanup"].definition["inputs"][0]["key"] == "template"

    def test_the_clean_up_runs_first_and_applies_the_chosen_template(self, cleanup_db, good_bytes):
        page = _page(format_workflow="secondary_author")
        also = page.multiselect(key="format_also_secondary_author")
        assert "Clean up and apply a template" in also.options
        also.select("cleanup").run()
        assert not page.exception
        template = next(radio for radio in page.radio if radio.label == "Apply a CSAS formatting template")
        template.set_value("research_document").run()
        page = _choose_facts(page)
        page.file_uploader[0].upload("report.docx", good_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        assert not page.exception
        records = page.session_state["format_result"]["records"]
        ran = {record["rule"]: record["status"] for record in records if record["stage"].startswith("cleanup/")}
        assert ran["cleanup/template_styles_pass"] == "fixed"
        assert "cleanup/localize_pass" not in ran
        assert any(record["stage"].startswith("secondary_author/") for record in records)
        assert records[0]["rule"] == "cleanup/cleanup_pass"
        assert FormatRunRepository(cleanup_db).recent()[0].parts == [["cleanup", 1], ["secondary_author", 1]]

    def test_two_kinds_of_document_do_not_run_together(self, csas_db):
        page = _page(format_workflow="cleanup")
        page.multiselect(key="format_also_cleanup").set_value(["csas_pre_translation", "secondary_author"]).run()
        assert not page.exception
        assert "can't run together" in page.warning[0].value
        assert not page.file_uploader

    def test_a_saved_combination_can_have_the_clean_up(self, csas_db):
        combination_id = CombinationRepository(csas_db).add({"en": "Prepare", "fr": ""}, ["cleanup", "csas_pre_translation"])
        page = _page(format_workflow=f"combination:{combination_id}")
        assert not page.exception
        assert not page.warning
        assert page.file_uploader


class TestApplyTemplate:
    LABEL = "Apply the template's formatting"

    def _toggles(self, page):
        return [toggle for toggle in page.toggle if toggle.label == self.LABEL]

    def _add_template(self, db_path, publication_type, key):
        layout = DefinitionRepository(db_path).live("publication_type", publication_type).body
        docx_bytes = (ROOT / "tests" / "fixtures" / "secondary_template_en.docx").read_bytes()
        templates = TemplateRepository(db_path)
        templates.set_active(templates.add(
            publication_type, key, "en", f"{key}.docx", docx_bytes, derive(docx_bytes, layout), "user",
        ), True)

    def test_csas_starts_on_also_for_workflows_run_together(self, csas_db, good_bytes):
        self._add_template(csas_db, "csas", "sar")
        page = _page(format_workflow="csas_regional_copyedit")
        page.multiselect(key="format_also_csas_regional_copyedit").select("csas_pre_translation").run()
        boxes = {box.label: box for box in page.selectbox}
        boxes["Document type"].select("sar")
        boxes["Document language"].select("en")
        page.run()
        assert self._toggles(page)[0].value is True
        page.file_uploader[0].upload("report.docx", good_bytes, DOCX_MIME).run()
        _button(page, "Check document").click().run()
        assert not page.exception
        records = page.session_state["format_result"]["records"]
        assert {record["stage"].split("/")[0] for record in records} == {
            "cleanup", "csas_regional_copyedit", "csas_pre_translation",
        }
        statuses = {record["rule"]: record["status"] for record in records}
        assert statuses["cleanup/template_styles_pass"] == "fixed"
        assert [slug for slug, _ in FormatRunRepository(csas_db).recent()[0].parts] == [
            "cleanup", "csas_regional_copyedit", "csas_pre_translation",
        ]

    def test_secondary_starts_off_and_waits_for_a_template(self, cleanup_db, good_bytes):
        self._add_template(cleanup_db, "secondary", "tech_fish")
        page = _choose_facts(_page(format_workflow="secondary_author"))
        page.file_uploader[0].upload("report.docx", good_bytes, DOCX_MIME).run()
        assert self._toggles(page)[0].value is False
        assert not _button(page, "Check document").disabled
        self._toggles(page)[0].set_value(True).run()
        assert _button(page, "Check document").disabled
        next(box for box in page.selectbox if box.label == "Template to apply").select("secondary/tech_fish").run()
        _button(page, "Check document").click().run()
        assert not page.exception
        rules = [record["rule"] for record in page.session_state["format_result"]["records"]]
        assert "cleanup/template_styles_pass" in rules and "cleanup/localize_pass" not in rules

    def test_it_needs_corrections_and_no_clean_up_of_its_own(self, cleanup_db):
        page = _page(format_workflow="secondary_author")
        next(box for box in page.checkbox if box.label == "Apply automatic fixes").uncheck().run()
        assert not self._toggles(page)
        assert not self._toggles(_page(format_workflow="cleanup"))
        page = _page(format_workflow="secondary_author")
        page.multiselect(key="format_also_secondary_author").select("cleanup").run()
        assert not page.exception
        assert not self._toggles(page)


def _settings():
    from src.views import settings_formatting
    settings_formatting.render()


@pytest.fixture
def settings_db(staff_db, monkeypatch):
    monkeypatch.setattr("src.views.settings_formatting.DB_PATH", staff_db)
    return staff_db


class TestSettings:
    def _view(self):
        view = AppTest.from_function(_settings, default_timeout=120)
        view.session_state["lang"] = "en"
        view.session_state["fmt_section"] = "combinations"
        return view.run()

    def test_nothing_saved_yet(self, settings_db):
        view = self._view()
        assert not view.exception
        assert "No combinations have been saved yet" in view.info[0].value

    def test_rename_and_delete(self, settings_db):
        repository = CombinationRepository(settings_db)
        combination_id = repository.add({"en": "Both", "fr": ""}, ["secondary_author", "secondary_processing"])
        broken = repository.add({"en": "Broken", "fr": ""}, ["gone"])
        view = self._view()
        assert not view.exception
        assert [warning.value.startswith("Can't run") for warning in view.warning] == [True]
        view.text_input(key=f"fmt_comb_{combination_id}_fr").set_value("Les deux")
        next(button for button in view.button if button.key and button.key.startswith(f"FormSubmitter:fmt_comb_{combination_id}_form")).click().run()
        assert repository.list()[0].name == {"en": "Both", "fr": "Les deux"}
        assert "Name saved." in view.success[0].value
        view.button(key=f"fmt_comb_{broken}_delete").click().run()
        assert [item.id for item in repository.list()] == [combination_id]
