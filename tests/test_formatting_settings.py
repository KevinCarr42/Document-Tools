import copy
import json

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from src.formatting.definitions import DefinitionRepository, export_workflow, seed_bundle
from src.formatting.creating import add_column, create_reference_list
from src.formatting.editing import (
    add_input, apply_only_for, apply_options, apply_settings, columns_in_use, compare, delete_column,
    delete_input, expanded, find_column, find_input, find_rule, find_stage, layout_and_lists, move_column,
    move_input, move_rule, move_rule_to_stage, move_stage, offered_inputs, save_working, set_flag, trial_bundle,
    update_column, workflows_including, workflows_using_list, working_body,
)
from src.formatting.definitions import validate
from src.formatting.report import outcomes_from_records
from src.formatting.rule_types import RULE_TYPES, SETTING_CHOICES
from src.i18n import TRANSLATIONS
from src.repositories import WorkflowRepository
from src.subprocess_helpers import run_format
from src.views.formatting_lists import rows_from_grid
from tests.test_formatting_layout import SEED
from tests.test_formatting_seed import AUTHOR, _good_document

SERIES = next(item for item in SEED["reference_lists"] if item["slug"] == "secondary_series")["body"]
EXPLANATORY = next(item for item in SEED["reference_lists"] if item["slug"] == "secondary_explanatory_pages")["body"]


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "settings.db")
    seed_bundle(path, SEED)
    monkeypatch.setattr("src.views.settings_formatting.DB_PATH", path)
    return path


def _render():
    from src.views import settings_formatting
    settings_formatting.render()


def _view(section="workflows", **state):
    view = AppTest.from_function(_render, default_timeout=120)
    view.session_state["fmt_section"] = section
    for key, value in state.items():
        view.session_state[key] = value
    return view.run()


def _button(view, label):
    return next(button for button in view.button if button.label == label)


# The rule form is drawn last, so where a label is used twice (adding a rule
# asks for titles too) the last box is the form's.
def _input(view, label):
    return [box for box in view.text_input if box.label == label][-1]


def _shown(view):
    elements = list(view.markdown) + list(view.caption) + list(view.warning) + list(view.success) + list(view.info) + list(view.error)
    return "\n".join(element.value for element in elements)


def _changes(kind, old, new):
    return [(change.message, change.params) for change in compare(kind, old, new)]


class TestWorkingCopy:
    def test_working_body_is_the_published_version_until_there_is_a_draft(self, db_path):
        definitions = DefinitionRepository(db_path)
        body, has_draft = working_body(definitions, "workflow", "secondary_author")
        assert body == AUTHOR
        assert has_draft is False
        body["stages"][0]["rules"][0]["off"] = True
        save_working(definitions, "workflow", "secondary_author", body, "user")
        again, has_draft = working_body(definitions, "workflow", "secondary_author")
        assert has_draft is True
        assert again["stages"][0]["rules"][0]["off"] is True
        assert definitions.live("workflow", "secondary_author").body == AUTHOR

    def test_editing_back_to_what_is_published_drops_the_draft(self, db_path):
        definitions = DefinitionRepository(db_path)
        body, _ = working_body(definitions, "workflow", "secondary_author")
        body["stages"][0]["rules"][0]["off"] = True
        save_working(definitions, "workflow", "secondary_author", body)
        save_working(definitions, "workflow", "secondary_author", copy.deepcopy(AUTHOR))
        assert definitions.draft("workflow", "secondary_author") is None

    def test_unknown_item(self, db_path):
        assert working_body(DefinitionRepository(db_path), "workflow", "nothing") == (None, False)

    def test_list_drafts_puts_lists_before_workflows(self, db_path):
        definitions = DefinitionRepository(db_path)
        definitions.save_draft("workflow", "secondary_author", AUTHOR)
        definitions.save_draft("reference_list", "secondary_series", SERIES)
        assert definitions.list_drafts() == [
            ("reference_list", "secondary_series"), ("workflow", "secondary_author"),
        ]


class TestMoves:
    def test_move_stage_and_stop_at_the_ends(self):
        body = copy.deepcopy(AUTHOR)
        keys = [stage["key"] for stage in body["stages"]]
        move_stage(body, keys[0], -1)
        assert [stage["key"] for stage in body["stages"]] == keys
        move_stage(body, keys[0], 1)
        assert [stage["key"] for stage in body["stages"]][:2] == [keys[1], keys[0]]
        move_stage(body, keys[-1], 1)
        assert body["stages"][-1]["key"] == keys[-1]

    def test_move_rule(self):
        body = copy.deepcopy(AUTHOR)
        stage = body["stages"][0]
        keys = [rule["key"] for rule in stage["rules"]]
        move_rule(body, stage["key"], keys[1], -1)
        assert [rule["key"] for rule in stage["rules"]][:2] == [keys[1], keys[0]]
        move_rule(body, stage["key"], "no_such_rule", 1)
        move_rule(body, "no_such_stage", keys[0], 1)

    def test_find(self):
        stage = AUTHOR["stages"][0]
        assert find_stage(AUTHOR, stage["key"]) is stage
        assert find_rule(AUTHOR, stage["key"], stage["rules"][0]["key"]) is stage["rules"][0]
        assert find_rule(AUTHOR, "no_such_stage", "x") is None


class TestWorkflowParts:
    def test_move_a_rule_to_another_stage(self):
        body = copy.deepcopy(AUTHOR)
        first, second = body["stages"][0], body["stages"][1]
        rule_key = first["rules"][0]["key"]
        move_rule_to_stage(body, first["key"], rule_key, second["key"])
        assert rule_key not in [rule["key"] for rule in first["rules"]]
        assert second["rules"][-1]["key"] == rule_key
        before = copy.deepcopy(body)
        move_rule_to_stage(body, second["key"], rule_key, second["key"])
        move_rule_to_stage(body, second["key"], rule_key, "no_such_stage")
        assert body == before

    def test_inputs(self):
        layout = next(item for item in SEED["publication_types"] if item["slug"] == "secondary")["body"]
        processing = copy.deepcopy(next(item for item in SEED["workflows"] if item["slug"] == "secondary_processing")["body"])
        assert list(offered_inputs(processing, layout)) == ["document_id"]
        body = copy.deepcopy(AUTHOR)
        offered = offered_inputs(body, layout)
        assert list(offered) == ["doi", "document_id"]
        add_input(body, "doi", offered["doi"])
        add_input(body, "document_id", offered["document_id"])
        assert find_input(body, "document_id")["needs"] == "dmapps"
        assert find_input(body, "doi")["label"] == offered["doi"]
        move_input(body, "document_id", -1)
        assert [item["key"] for item in body["inputs"]] == ["document_id", "doi"]
        delete_input(body, "document_id")
        assert [item["key"] for item in body["inputs"]] == ["doi"]

    def test_options(self):
        body = copy.deepcopy(AUTHOR)
        unchanged = {"apply_fixes_default": True, "metadata_source": None, "return_threshold": None, "offer_reduce_images": False}
        apply_options(body, "none", unchanged)
        assert body == AUTHOR
        apply_options(body, "optional", dict(unchanged, apply_fixes_default=False, return_threshold=5))
        assert body["second_document"] == "optional"
        assert body["options"] == {"apply_fixes_default": False, "return_threshold": 5}
        apply_options(body, "optional", unchanged)
        assert body["options"] == {"apply_fixes_default": True}

    def test_workflows_including(self, db_path):
        definitions = DefinitionRepository(db_path)
        processing = definitions.live("workflow", "secondary_processing").body
        assert workflows_including(db_path, "secondary_author") == [processing["name"]]
        assert workflows_including(db_path, "secondary_processing") == []
        body = copy.deepcopy(AUTHOR)
        body["stages"][0]["rules"].append({
            "key": "bring_in", "type": "include", "mode": "check",
            "title": {"en": "Processing", "fr": "Traitement"}, "settings": {"workflow": "secondary_processing"},
        })
        save_working(definitions, "workflow", "secondary_author", body)
        assert workflows_including(db_path, "secondary_processing") == [AUTHOR["name"]]


class TestCompare:
    def test_same_bodies(self):
        assert compare("workflow", AUTHOR, copy.deepcopy(AUTHOR)) == []
        assert compare("reference_list", SERIES, copy.deepcopy(SERIES)) == []

    def test_rule_changes(self):
        new = copy.deepcopy(AUTHOR)
        stage = new["stages"][0]
        first, second, third = stage["rules"][:3]
        first["off"] = True
        second["title"] = {"en": "New words", "fr": "Nouveaux mots"}
        third["severity"] = "check_this"
        messages = [message for message, params in _changes("workflow", AUTHOR, new)]
        assert messages == ["fmt.cmp.rule_off", "fmt.cmp.rule_reworded", "fmt.cmp.rule_settings"]
        assert [message for message, params in _changes("workflow", new, AUTHOR)][0] == "fmt.cmp.rule_on"

    def test_added_removed_and_reordered(self):
        new = copy.deepcopy(AUTHOR)
        removed = new["stages"][0]["rules"].pop(0)
        new["stages"][1]["rules"].reverse()
        new["stages"].append({"key": "extra", "name": {"en": "Extra", "fr": "Extra"}, "rules": []})
        new["name"] = {"en": "Renamed", "fr": "Renommé"}
        changes = _changes("workflow", AUTHOR, new)
        messages = [message for message, params in changes]
        assert "fmt.cmp.name_changed" in messages
        assert "fmt.cmp.stage_added" in messages
        assert "fmt.cmp.rules_reordered" in messages
        assert ("fmt.cmp.rule_removed", {"rule": removed["title"], "stage": AUTHOR["stages"][0]["name"]}) in changes
        assert "fmt.cmp.stages_reordered" not in messages

    def test_stage_order_and_moved_rule(self):
        new = copy.deepcopy(AUTHOR)
        new["stages"][1]["rules"].append(new["stages"][0]["rules"].pop())
        new["stages"].reverse()
        messages = [message for message, params in _changes("workflow", AUTHOR, new)]
        assert messages == ["fmt.cmp.stages_reordered", "fmt.cmp.rule_moved"]

    def test_list_rows(self):
        new = copy.deepcopy(SERIES)
        new["rows"][0]["issn"] = "0000-0000"
        del new["rows"][3]
        new["rows"].append(dict(new["rows"][-1], key="brand_new"))
        messages = [message for message, params in _changes("reference_list", SERIES, new)]
        assert messages == ["fmt.cmp.row_changed", "fmt.cmp.row_removed", "fmt.cmp.row_added"]

    def test_layout(self):
        layout = SEED["publication_types"][0]["body"]
        new = copy.deepcopy(layout)
        new["regions"][0]["method"] = "elsewhere"
        del new["facts"][0]
        messages = [message for message, params in _changes("publication_type", layout, new)]
        assert messages == ["fmt.cmp.region_changed", "fmt.cmp.fact_removed"]

    def test_every_message_has_wording(self):
        new = copy.deepcopy(AUTHOR)
        new["stages"][0]["rules"][0]["off"] = True
        for message, params in _changes("workflow", AUTHOR, new):
            assert message in TRANSLATIONS["en"]


class TestRuleForms:
    def test_saving_a_form_unchanged_changes_nothing(self):
        for stage in AUTHOR["stages"]:
            for rule in stage["rules"]:
                rule_type = RULE_TYPES[rule["type"]]
                edited = copy.deepcopy(rule)
                values = {
                    setting.key: rule["settings"].get(setting.key, setting.default)
                    for setting in rule_type.settings
                }
                apply_settings(edited, rule_type, values)
                set_flag(edited, "severity", rule.get("severity", "problem"), "problem")
                set_flag(edited, "essential", bool(rule.get("essential")), False)
                set_flag(edited, "off", False, False)
                apply_only_for(edited, {})
                assert edited == rule

    def test_apply_settings_sets_and_clears(self):
        rule = {"type": "word_count", "settings": {"region": "abstract", "max": 250}}
        apply_settings(rule, RULE_TYPES["word_count"], {"region": "resume", "min": 100, "max": None, "skip_paragraphs": 0})
        assert rule["settings"] == {"region": "resume", "min": 100}

    def test_apply_only_for(self):
        rule = {"applies_when": {"series": "tech_fish"}}
        apply_only_for(rule, {"series": ["tech_fish"], "language": ["fr"]})
        assert rule["applies_when"] == {"series": "tech_fish", "language": "fr"}
        apply_only_for(rule, {"series": ["tech_fish", "data_fish"], "language": []})
        assert rule["applies_when"] == {"series": ["tech_fish", "data_fish"]}
        apply_only_for(rule, {"series": []})
        assert "applies_when" not in rule

    def test_every_setting_and_choice_has_wording(self):
        english = TRANSLATIONS["en"]
        for rule_type in RULE_TYPES.values():
            assert f"fmt.rule.{rule_type.key}" in english
            for setting in rule_type.settings:
                if setting.widget == "column_matches":
                    continue
                assert f"fmt.set.{rule_type.key}.{setting.key}" in english or f"fmt.set.{setting.key}" in english
        for choices in SETTING_CHOICES.values():
            for choice in choices:
                assert f"fmt.choice.{choice}" in english

    def test_every_choice_setting_has_choices(self):
        for rule_type in RULE_TYPES.values():
            for setting in rule_type.settings:
                if setting.widget == "choice" and (rule_type.key, setting.key) != ("run_pass", "template"):
                    assert (rule_type.key, setting.key) in SETTING_CHOICES


class TestLists:
    def test_layout_and_lists(self, db_path):
        layout, lists = layout_and_lists(db_path, "secondary")
        assert layout == SEED["publication_types"][0]["body"]
        assert lists["secondary_series"] == SERIES
        assert layout_and_lists(db_path, None)[0] == {}

    def test_workflows_using_a_list(self, db_path):
        names = [name["en"] for name in workflows_using_list(db_path, "secondary_series")]
        assert len(names) == 2
        assert workflows_using_list(db_path, "no_such_list") == []

    def test_create_a_list(self, db_path):
        definitions = DefinitionRepository(db_path)
        slug = create_reference_list(db_path, "Report types", "Types de rapports", "Code", "Code", "What kind of report")
        assert slug == "report_types"
        assert create_reference_list(db_path, "Report types", "Types de rapports", "Code", "Code") == "report_types_2"
        assert definitions.get_reference_list(slug).description == "What kind of report"
        body = definitions.draft("reference_list", slug).body
        assert body == {"columns": [{"key": "code", "label": {"en": "Code", "fr": "Code"}, "type": "text"}], "rows": []}
        assert validate("reference_list", body) == []

    def test_columns(self):
        body = copy.deepcopy(SERIES)
        key = add_column(body, "Series name", "Nom", "choice", ["a", "b"])
        assert key == "series_name_2"
        assert find_column(body, key)["choices"] == ["a", "b"]
        update_column(body, key, "Short name", "Nom court", "text")
        assert find_column(body, key) == {"key": key, "label": {"en": "Short name", "fr": "Nom court"}, "type": "text"}
        move_column(body, key, -1)
        assert body["columns"][-2]["key"] == key
        body["rows"][0][key] = "x"
        delete_column(body, key)
        assert find_column(body, key) is None
        assert all(key not in row for row in body["rows"])
        assert validate("reference_list", body) == []

    def test_columns_in_use(self, db_path):
        assert {"key", "language", "issn"} <= columns_in_use(db_path, "secondary_series")
        assert columns_in_use(db_path, "no_such_list") == set()

    def _frame(self, body, columns):
        frame = pd.DataFrame([{column["key"]: row.get(column["key"]) for column in columns} for row in body["rows"]])
        frame["_position"] = range(len(body["rows"]))
        return frame

    def test_grid_round_trip_changes_nothing(self):
        columns = SERIES["columns"]
        assert rows_from_grid(self._frame(SERIES, columns), SERIES["rows"], columns) == SERIES["rows"]

    def test_grid_edit_add_and_delete(self):
        columns = SERIES["columns"]
        frame = self._frame(SERIES, columns).drop(index=1)
        frame.loc[0, "issn"] = " 1111-2222 "
        new_row = {column["key"]: None for column in columns}
        new_row.update({"key": "new_series", "language": "en", "_position": None})
        blank_row = {column["key"]: None for column in columns}
        frame = pd.concat([frame, pd.DataFrame([new_row, blank_row])], ignore_index=True)
        rows = rows_from_grid(frame, SERIES["rows"], columns)
        assert len(rows) == len(SERIES["rows"])
        assert rows[0]["issn"] == "1111-2222"
        assert rows[1] == SERIES["rows"][2]
        assert rows[-1] == {"key": "new_series", "language": "en"}

    def test_long_text_stays_with_its_row(self):
        columns = [column for column in EXPLANATORY["columns"] if column["key"] != "text"]
        frame = self._frame(EXPLANATORY, columns).drop(index=0)
        rows = rows_from_grid(frame, EXPLANATORY["rows"], columns)
        assert rows == EXPLANATORY["rows"][1:]


class TestTrial:
    def test_trial_bundle_carries_the_unpublished_body(self, db_path):
        body = copy.deepcopy(AUTHOR)
        body["stages"][0]["rules"][0]["off"] = True
        bundle = trial_bundle(db_path, "secondary_author", body)
        assert bundle["workflows"][0]["body"] == body
        assert export_workflow(db_path, "secondary_author")["workflows"][0]["body"] == AUTHOR
        assert bundle["publication_types"][0]["slug"] == "secondary"

    def test_expanded_brings_in_the_published_include(self, db_path):
        processing = DefinitionRepository(db_path).live("workflow", "secondary_processing").body
        stages = [stage["key"] for stage in expanded(db_path, processing)["stages"]]
        assert "format_review.cover_page" in stages

    def test_a_switched_off_rule_is_left_out_of_a_trial_run(self, db_path):
        body = copy.deepcopy(AUTHOR)
        switched_off = body["stages"][0]["rules"][0]
        switched_off["off"] = True
        docx_bytes, results = run_format(
            _good_document(), "report.docx", "secondary_author", db_path,
            bundle=trial_bundle(db_path, "secondary_author", body),
        )
        ran = {record["rule"] for record in results["records"]}
        assert switched_off["key"] not in ran
        assert outcomes_from_records(body, results["records"])
        published = run_format(_good_document(), "report.docx", "secondary_author", db_path)[1]
        assert switched_off["key"] in {record["rule"] for record in published["records"]}


class TestAudience:
    def test_set_audience(self, db_path):
        workflows = WorkflowRepository(db_path)
        workflows.set_audience("secondary_processing", "both")
        assert workflows.get("secondary_processing").audience == "both"


class TestWorkflowScreen:
    def test_draws_without_error_in_both_languages(self, db_path):
        for language in ("en", "fr"):
            view = _view(lang=language)
            assert not view.exception
        view = _view()
        assert "Published version 1." in _shown(view)
        assert view.selectbox(key="fmt_workflow").label == "Workflow"

    def test_every_rule_form_draws(self, db_path):
        for slug in ("secondary_author", "secondary_processing"):
            body = DefinitionRepository(db_path).live("workflow", slug).body
            for stage in body["stages"]:
                for rule in stage["rules"]:
                    state = {
                        "fmt_workflow": slug,
                        f"fmt_stage_{slug}": stage["key"],
                        f"fmt_rule_pick_{slug}_{stage['key']}": rule["key"],
                    }
                    view = _view(**state)
                    assert not view.exception, rule["key"]
                    assert _input(view, "Title (English)").value == rule["title"]["en"]

    def test_saving_a_rule_unchanged_makes_no_draft(self, db_path):
        view = _view(fmt_workflow="secondary_author")
        _button(view, "Save item").click().run()
        assert not view.exception
        assert DefinitionRepository(db_path).draft("workflow", "secondary_author") is None

    def test_reword_publish_and_restore(self, db_path):
        definitions = DefinitionRepository(db_path)
        first = AUTHOR["stages"][0]["rules"][0]
        view = _view(fmt_workflow="secondary_author")
        _input(view, "Title (English)").set_value("A clearer title")
        _button(view, "Save item").click().run()
        assert not view.exception
        draft = definitions.draft("workflow", "secondary_author")
        assert draft.body["stages"][0]["rules"][0]["title"]["en"] == "A clearer title"
        assert definitions.live("workflow", "secondary_author").body == AUTHOR
        # A saved rule's form is drawn afresh, which the test harness only
        # follows on a new draw of the page.
        view = _view(fmt_workflow="secondary_author")
        assert "There are unpublished changes" in _shown(view)

        _button(view, "Publish").click().run()
        assert "Say briefly what changed" in _shown(view)
        _input(view, "What changed? (kept in the history)").set_value("Clearer title")
        _button(view, "Publish").click().run()
        assert not view.exception
        live = definitions.live("workflow", "secondary_author")
        assert live.version == 2
        assert live.note == "Clearer title"
        assert "Published as version 2." in _shown(view)

        view = _view(fmt_workflow="secondary_author")
        _button(view, "Restore the original version").click().run()
        restored = definitions.draft("workflow", "secondary_author")
        assert restored.body["stages"][0]["rules"][0]["title"] == first["title"]
        view = _view(fmt_workflow="secondary_author")
        _button(view, "Discard unpublished changes").click().run()
        assert definitions.draft("workflow", "secondary_author") is None

    def test_compare_with_current(self, db_path):
        definitions = DefinitionRepository(db_path)
        body = copy.deepcopy(AUTHOR)
        body["stages"][0]["rules"][0]["off"] = True
        save_working(definitions, "workflow", "secondary_author", body)
        view = _view(fmt_workflow="secondary_author")
        next(button for button in view.button if button.key == "fmt_versions_workflow_secondary_author_compare_1").click().run()
        assert "Item switched off:" in _shown(view)

    def test_switch_off_and_move(self, db_path):
        definitions = DefinitionRepository(db_path)
        keys = [rule["key"] for rule in AUTHOR["stages"][0]["rules"]]
        view = _view(fmt_workflow="secondary_author")
        next(box for box in view.checkbox if box.label.startswith("Switched off")).check()
        _button(view, "Save item").click().run()
        assert definitions.draft("workflow", "secondary_author").body["stages"][0]["rules"][0]["off"] is True
        stage_key = AUTHOR["stages"][0]["key"]
        view = _view(fmt_workflow="secondary_author")
        next(button for button in view.button if button.key == f"fmt_rule_move_secondary_author_{stage_key}_down").click().run()
        assert not view.exception
        moved = [rule["key"] for rule in definitions.draft("workflow", "secondary_author").body["stages"][0]["rules"]]
        assert moved[:2] == [keys[1], keys[0]]
        view = _view(fmt_workflow="secondary_author")
        next(button for button in view.button if button.key == "fmt_stage_move_secondary_author_down").click().run()
        stages = [stage["key"] for stage in definitions.draft("workflow", "secondary_author").body["stages"]]
        assert stages[1] == stage_key

    def test_a_missing_french_title_is_marked_but_publishing_goes_ahead(self, db_path):
        view = _view(fmt_workflow="secondary_author")
        _input(view, "Title (French)").set_value("")
        _button(view, "Save item").click().run()
        view = _view(fmt_workflow="secondary_author")
        assert not view.exception
        assert "Publishing still works." in _shown(view)
        assert "- The title of 'The cover page names one of the seven report series' (French)" in _shown(view)
        assert not _button(view, "Publish").disabled
        assert any("French missing" in label for label in view.radio(key=next(
            radio.key for radio in view.radio if radio.key and radio.key.startswith("fmt_rule_pick_secondary_author_")
        )).options)
        assert any(field.label == ":orange[Title (French) · missing]" for field in view.text_input)

    def test_an_item_needs_a_title_in_one_language(self, db_path):
        view = _view(fmt_workflow="secondary_author")
        _input(view, "Title (English)").set_value("")
        _input(view, "Title (French)").set_value("")
        _button(view, "Save item").click().run()
        assert "Give a name in English, in French, or in both." in _shown(view)

    def test_shown_to(self, db_path):
        view = _view(fmt_workflow="secondary_processing")
        next(box for box in view.checkbox if box.label == "Authors").check().run()
        assert WorkflowRepository(db_path).get("secondary_processing").audience == "both"
        next(box for box in view.checkbox if box.label == "Staff").uncheck().run()
        assert WorkflowRepository(db_path).get("secondary_processing").audience == "author"
        next(box for box in view.checkbox if box.label == "Authors").uncheck().run()
        assert "must be shown to someone" in _shown(view)
        assert WorkflowRepository(db_path).get("secondary_processing").audience == "author"

    def test_options(self, db_path):
        definitions = DefinitionRepository(db_path)
        view = _view(fmt_workflow="secondary_author")
        _button(view, "Save options").click().run()
        assert definitions.draft("workflow", "secondary_author") is None
        view = _view(fmt_workflow="secondary_author")
        next(box for box in view.selectbox if box.label == "Second document").set_value("optional")
        next(box for box in view.number_input if box.label.startswith("Suggest returning")).set_value(4)
        _button(view, "Save options").click().run()
        assert not view.exception
        draft = definitions.draft("workflow", "secondary_author").body
        assert draft["second_document"] == "optional"
        assert draft["options"] == {"apply_fixes_default": True, "return_threshold": 4}

    def test_add_edit_and_delete_a_box(self, db_path):
        definitions = DefinitionRepository(db_path)
        view = _view(fmt_workflow="secondary_author")
        next(box for box in view.selectbox if box.label == "Add a box for").set_value("doi")
        _button(view, "Add box").click().run()
        assert not view.exception
        assert [item["key"] for item in definitions.draft("workflow", "secondary_author").body["inputs"]] == ["doi"]
        view = _view(fmt_workflow="secondary_author")
        _input(view, "Label (English)").set_value("DOI, if there is one")
        _button(view, "Save box").click().run()
        assert find_input(definitions.draft("workflow", "secondary_author").body, "doi")["label"]["en"] == "DOI, if there is one"
        view = _view(fmt_workflow="secondary_author")
        next(button for button in view.button if button.key == "fmt_input_move_secondary_author_delete").click().run()
        # Back to what is published, so nothing is left to publish.
        assert definitions.draft("workflow", "secondary_author") is None

    def test_a_choice_box_keeps_its_choices(self, db_path):
        definitions = DefinitionRepository(db_path)
        body = copy.deepcopy(AUTHOR)
        body["inputs"] = [{
            "key": "template", "widget": "choice", "label": {"en": "Template", "fr": "Modèle"},
            "empty_label": {"en": "None", "fr": "Aucun"},
            "choices": [{"value": "report", "label": {"en": "Report", "fr": "Rapport"}}],
        }]
        save_working(definitions, "workflow", "secondary_author", body)
        view = _view(fmt_workflow="secondary_author")
        _button(view, "Save box").click().run()
        assert not view.exception
        assert definitions.draft("workflow", "secondary_author").body == body

    def test_move_a_rule_to_another_stage(self, db_path):
        definitions = DefinitionRepository(db_path)
        first, second = AUTHOR["stages"][0], AUTHOR["stages"][1]
        view = _view(fmt_workflow="secondary_author")
        next(box for box in view.selectbox if box.key == f"fmt_move_to_secondary_author_{first['key']}").set_value(second["key"])
        _button(view, "Move").click().run()
        assert not view.exception
        stages = definitions.draft("workflow", "secondary_author").body["stages"]
        assert stages[1]["rules"][-1]["key"] == first["rules"][0]["key"]
        assert view.session_state["fmt_stage_secondary_author"] == second["key"]

    def test_delete_and_restore_a_workflow(self, db_path):
        workflows = WorkflowRepository(db_path)
        view = _view(fmt_workflow="secondary_processing")
        assert _button(view, "Delete workflow").disabled
        next(box for box in view.checkbox if box.label == "Yes, delete this workflow").check().run()
        _button(view, "Delete workflow").click().run()
        assert not view.exception
        assert workflows.get("secondary_processing").deleted_at is not None
        view = _view()
        assert "secondary_processing" not in view.selectbox(key="fmt_workflow").options
        _button(view, "Restore").click().run()
        assert not view.exception
        assert workflows.get("secondary_processing").deleted_at is None

    # The processing workflow includes the author checklist.
    def test_an_included_workflow_cannot_be_deleted(self, db_path):
        view = _view(fmt_workflow="secondary_author")
        assert "can't be deleted while these workflows include it" in _shown(view)
        assert not any(button.label == "Delete workflow" for button in view.button)

    def test_empty_database(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.views.settings_formatting.DB_PATH", str(tmp_path / "empty.db"))
        for section in ("workflows", "lists", "templates", "layout", "transfer", "general"):
            view = _view(section)
            assert not view.exception


class TestListScreen:
    def test_draws_each_list(self, db_path):
        for item in SEED["reference_lists"]:
            view = _view("lists", fmt_list=item["slug"])
            assert not view.exception
        assert "Used by:" in _shown(view)

    def test_saving_unchanged_makes_no_draft(self, db_path):
        view = _view("lists", fmt_list="secondary_series")
        _button(view, "Save changes").click().run()
        assert not view.exception
        assert DefinitionRepository(db_path).draft("reference_list", "secondary_series") is None

    def test_long_text_is_edited_in_its_own_box(self, db_path):
        view = _view("lists", fmt_list="secondary_explanatory_pages")
        # The long-text box comes after the column forms.
        area = view.text_area[-1]
        assert area.value == EXPLANATORY["rows"][0]["text"]
        area.set_value("New page text\nSecond paragraph")
        _button(view, "Save text").click().run()
        assert not view.exception
        draft = DefinitionRepository(db_path).draft("reference_list", "secondary_explanatory_pages")
        assert draft.body["rows"][0]["text"] == "New page text\nSecond paragraph"
        assert draft.body["rows"][1] == EXPLANATORY["rows"][1]


    def test_create_a_list(self, db_path):
        view = _view("lists")
        _input(view, "Name (English)").set_value("Report types")
        _input(view, "Name (French)").set_value("Types de rapports")
        _input(view, "Column name (English)").set_value("Code")
        _button(view, "Create list").click().run()
        assert "Give the list and its first column a name" in _shown(view)
        view = _view("lists")
        for label, value in (("Name (English)", "Report types"), ("Name (French)", "Types de rapports"),
                             ("Column name (English)", "Code"), ("Column name (French)", "Code")):
            [box for box in view.text_input if box.label == label][0].set_value(value)
        _button(view, "Create list").click().run()
        assert not view.exception
        assert DefinitionRepository(db_path).draft("reference_list", "report_types") is not None
        assert view.session_state["fmt_list"] == "report_types"

    def test_add_rename_and_delete_a_column(self, db_path):
        definitions = DefinitionRepository(db_path)
        view = _view("lists", fmt_list="secondary_statements")
        assert next(button for button in view.button if button.key == "fmt_list_column_move_secondary_statements_delete").disabled
        _input(view, "Column name (English)").set_value("Note")
        _input(view, "Column name (French)").set_value("Note")
        _button(view, "Add column").click().run()
        assert not view.exception
        assert find_column(definitions.draft("reference_list", "secondary_statements").body, "note")["type"] == "text"

        view = _view("lists", fmt_list="secondary_statements", fmt_list_column_pick_secondary_statements="note")
        next(box for box in view.text_input if (box.key or "").startswith("fmt_list_column_secondary_statements_note_") and box.key.endswith("_en")).set_value("Remark")
        _button(view, "Save column").click().run()
        assert find_column(definitions.draft("reference_list", "secondary_statements").body, "note")["label"]["en"] == "Remark"

        view = _view("lists", fmt_list="secondary_statements", fmt_list_column_pick_secondary_statements="note")
        next(button for button in view.button if button.key == "fmt_list_column_move_secondary_statements_delete").click().run()
        assert not view.exception
        assert definitions.draft("reference_list", "secondary_statements") is None

    def test_a_choice_column_needs_choices(self, db_path):
        view = _view("lists", fmt_list="secondary_statements")
        _input(view, "Column name (English)").set_value("Kind")
        _input(view, "Column name (French)").set_value("Type")
        [box for box in view.selectbox if box.label == "Kind of column"][-1].set_value("choice")
        _button(view, "Add column").click().run()
        assert "List the choices, one per line." in _shown(view)
        assert DefinitionRepository(db_path).draft("reference_list", "secondary_statements") is None


class TestTransferScreen:
    def test_export_offers_the_workflow(self, db_path):
        view = _view("transfer")
        assert not view.exception
        assert "Nothing is waiting." in _shown(view)

    def test_waiting_items_are_published_in_order(self, db_path):
        definitions = DefinitionRepository(db_path)
        series = copy.deepcopy(SERIES)
        series["rows"][0]["issn"] = "0000-0000"
        definitions.save_draft("reference_list", "secondary_series", series)
        view = _view("transfer")
        assert "Secondary publication series" in _shown(view)
        _button(view, "Publish").click().run()
        assert not view.exception
        assert definitions.live("reference_list", "secondary_series").body == series
        assert definitions.live("reference_list", "secondary_series").note == "Published from Export and import"

    def test_exported_bundle_is_json_without_sign_in_details(self, db_path):
        text = json.dumps(export_workflow(db_path, "secondary_processing"), ensure_ascii=False).casefold()
        assert "password" not in text
        assert "mot de passe" not in text
