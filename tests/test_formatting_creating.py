import copy
import io
import json

import pytest
from docx import Document

from src.formatting.creating import (
    LAYOUT_CHOICES, LAYOUT_SETTINGS, RULE_STARTS, add_rule, add_stage, apply_layout_settings, blank_workflow,
    checklist_to_body, copy_rule, create_publication_type, create_workflow, delete_rule, delete_stage,
    duplicate_workflow, layout_item_rest, layout_items_using, make_key, new_layout_item, new_rule, only_rule,
    rule_keys, rules_using,
)
from src.formatting.definitions import DefinitionRepository, seed_bundle, validate
from src.formatting.editing import trial_bundle
from src.formatting.rule_types import RULE_TYPES
from src.formatting.templates import compare_derived, derive
from src.i18n import TRANSLATIONS
from src.formatting.methods import FACT_METHODS, REGION_METHODS
from src.repositories import TemplateRepository, WorkflowRepository
from src.subprocess_helpers import run_format
from src.views.format_check import offered_workflows
from tests.test_formatting_layout import LAYOUT, ROOT, SEED, _template
from tests.test_formatting_seed import AUTHOR, _good_document
from tests.test_formatting_settings import _button, _input, _shown, _view

CHECKLISTS = ROOT / "docs" / "TODO" / "formatting_checklists"


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "settings.db")
    seed_bundle(path, SEED)
    monkeypatch.setattr("src.views.settings_formatting.DB_PATH", path)
    return path


def _problems(body):
    return validate("workflow", body, known_rule_types=set(RULE_TYPES), known_lists=set())


def _checklist(lines):
    document = Document()
    for style, text in lines:
        document.add_paragraph(text, style=style)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


class TestKeys:
    def test_make_key(self):
        assert make_key("Résumé & Abstract (Mandatory)", set()) == "resume_abstract_mandatory"
        assert make_key("Same", {"same", "same_2"}) == "same_3"
        assert make_key("???", set(), "stage") == "stage"
        assert len(make_key("word " * 30, set())) <= 40


class TestStagesAndRules:
    def test_add_and_delete_stage(self):
        body = copy.deepcopy(AUTHOR)
        key = add_stage(body, "Cover page", "Page couverture")
        assert key == "cover_page_2"
        assert body["stages"][-1]["rules"] == []
        delete_stage(body, key)
        assert body == AUTHOR

    def test_a_new_rule_of_every_start(self):
        body = copy.deepcopy(AUTHOR)
        stage_key = body["stages"][0]["key"]
        for start, rule_types in RULE_STARTS.items():
            assert f"fmt.start.{start}" in TRANSLATIONS["en"]
            for rule_type in rule_types:
                rule = new_rule(body, rule_type, "New item", "Nouvel élément")
                assert rule["mode"] in RULE_TYPES[rule_type].modes
                assert add_rule(body, stage_key, rule) == rule["key"]
        assert len(rule_keys(body)) == sum(len(stage["rules"]) for stage in body["stages"])

    def test_every_rule_type_can_be_reached(self):
        reachable = {rule_type for rule_types in RULE_STARTS.values() for rule_type in rule_types}
        assert reachable == set(RULE_TYPES)

    def test_a_new_manual_rule_is_ready_to_publish(self):
        body = copy.deepcopy(AUTHOR)
        add_rule(body, body["stages"][0]["key"], new_rule(body, "manual", "Signed", "Signé"))
        assert _problems(body) == _problems(AUTHOR)

    def test_a_new_check_says_what_it_still_needs(self):
        body = blank_workflow("Name", "Nom")
        add_rule(body, "general", new_rule(body, "word_count", "Short enough", "Assez court"))
        assert _problems(body) == ["The rule 'Short enough' is missing its 'region' setting."]

    def test_copy_and_delete_rule(self):
        body = copy.deepcopy(AUTHOR)
        source = body["stages"][0]["rules"][0]
        key = copy_rule(body, body["stages"][1]["key"], source)
        assert key != source["key"]
        copied = body["stages"][1]["rules"][-1]
        assert copied["settings"] == source["settings"]
        copied["settings"]["changed"] = True
        assert "changed" not in source["settings"]
        delete_rule(body, body["stages"][1]["key"], key)
        assert body == AUTHOR

    def test_only_rule(self):
        stage = AUTHOR["stages"][2]
        trimmed = only_rule(AUTHOR, stage["key"], stage["rules"][1]["key"])
        assert [(item["key"], [rule["key"] for rule in item["rules"]]) for item in trimmed["stages"]] == [
            (stage["key"], [stage["rules"][1]["key"]]),
        ]
        assert len(AUTHOR["stages"]) > 1

    def test_trying_one_rule_runs_only_that_rule(self, db_path):
        stage = AUTHOR["stages"][0]
        rule = next(item for item in stage["rules"] if item["mode"] == "check")
        docx_bytes, results = run_format(
            _good_document(), "report.docx", "secondary_author", db_path,
            bundle=trial_bundle(db_path, "secondary_author", only_rule(AUTHOR, stage["key"], rule["key"])),
        )
        assert [record["rule"] for record in results["records"]] == [rule["key"]]


class TestNewWorkflows:
    def test_blank_workflow_can_be_published_once_named(self):
        assert _problems(blank_workflow("Name", "Nom")) == []

    def test_create_makes_an_unpublished_staff_workflow(self, db_path):
        slug = create_workflow(db_path, blank_workflow("My new checklist", "Ma nouvelle liste"), "secondary", "user")
        header = WorkflowRepository(db_path).get(slug)
        assert slug == "my_new_checklist"
        assert (header.task, header.audience, header.publication_type) == ("format", "staff", "secondary")
        definitions = DefinitionRepository(db_path)
        assert definitions.live("workflow", slug) is None
        assert definitions.draft("workflow", slug).body["name"]["fr"] == "Ma nouvelle liste"
        assert slug not in offered_workflows(db_path, ("staff", "both"))
        definitions.publish("workflow", slug, "First version")
        assert slug in offered_workflows(db_path, ("staff", "both"))

    def test_workflows_are_offered_in_the_order_set_not_by_publication_type(self, db_path):
        first = create_workflow(db_path, blank_workflow("Any document check", "Vérification"), None, "user")
        definitions = DefinitionRepository(db_path)
        definitions.publish("workflow", first, "First version")
        offered = list(offered_workflows(db_path, ("staff", "both")))
        assert offered[-1] == first
        WorkflowRepository(db_path).reorder([first, *[slug for slug in offered if slug != first]])
        assert list(offered_workflows(db_path, ("staff", "both")))[0] == first

    def test_names_that_collide_get_their_own_slug(self, db_path):
        first = create_workflow(db_path, blank_workflow("Secondary author", "Auteur"))
        second = create_workflow(db_path, blank_workflow("Secondary author", "Auteur"))
        assert (first, second) == ("secondary_author_2", "secondary_author_3")

    def test_duplicate(self, db_path):
        slug = duplicate_workflow(db_path, "secondary_author", "Copy", "Copie", "user")
        body = DefinitionRepository(db_path).draft("workflow", slug).body
        assert body["name"] == {"en": "Copy", "fr": "Copie"}
        assert body["stages"] == AUTHOR["stages"]
        assert WorkflowRepository(db_path).get(slug).publication_type == "secondary"
        assert DefinitionRepository(db_path).live("workflow", "secondary_author").body == AUTHOR


class TestChecklistImport:
    def test_headings_become_stages_and_list_lines_become_manual_rules(self):
        body, left_out = checklist_to_body(_checklist([
            ("Title", "My checklist"),
            ("Normal", "Some words of introduction."),
            ("Heading 1", "Cover page"),
            ("List Bullet", "The title is in title case."),
            ("List Number", "☐ The year is this year."),
            ("Heading 1", "Nothing here"),
            ("Heading 1", "Body"),
            ("List Bullet", "Tables are numbered."),
        ]), "Imported", "Importé")
        assert [(stage["name"]["en"], [rule["title"]["fr"] for rule in stage["rules"]]) for stage in body["stages"]] == [
            ("Cover page", ["The title is in title case.", "The year is this year."]),
            ("Body", ["Tables are numbered."]),
        ]
        assert left_out == 0
        assert {rule["mode"] for stage in body["stages"] for rule in stage["rules"]} == {"manual"}
        assert _problems(body) == []

    def test_items_before_any_heading_and_long_items(self):
        long_text = "This is the first sentence. " + "More detail follows here. " * 12
        body, _ = checklist_to_body(_checklist([("List Bullet", long_text)]), "Imported", "Importé")
        rule = body["stages"][0]["rules"][0]
        assert body["stages"][0]["key"] == "checklist"
        assert rule["title"]["en"] == "This is the first sentence."
        assert rule["help"]["en"] == long_text.strip()

    def test_lines_that_look_like_sign_in_details_are_left_out(self):
        body, left_out = checklist_to_body(_checklist([
            ("Heading 1", "Creating DOIs"),
            ("List Bullet", "Sign in to the registry."),
            ("List Bullet", "Username: someone"),
            ("List Bullet", "Password: something"),
        ]), "Imported", "Importé")
        assert left_out == 2
        assert [rule["title"]["en"] for rule in body["stages"][0]["rules"]] == ["Sign in to the registry."]

    def test_nothing_to_import(self):
        body, _ = checklist_to_body(_checklist([("Normal", "Only prose.")]), "Imported", "Importé")
        assert body["stages"] == []

    @pytest.mark.parametrize("path", sorted(CHECKLISTS.glob("*.docx")), ids=lambda path: path.name[:30])
    def test_the_source_checklists_import_cleanly(self, path):
        body, left_out = checklist_to_body(path.read_bytes(), "Imported", "Importé")
        assert len(body["stages"]) >= 6
        assert _problems(body) == []
        text = str(body).casefold()
        assert "password" not in text
        assert "username" not in text


class TestTemplates:
    def test_derive(self):
        derived = derive(_template("en"), LAYOUT)
        assert "Canadian Technical Report" in derived["regions"]["explanatory_page"]
        assert "table_of_contents" in derived["regions"]
        assert len(derived["images"]) >= 2
        assert all(len(image["sha256"]) == 64 for image in derived["images"])

    def test_an_upload_waits_until_it_is_put_into_use(self, tmp_path):
        templates = TemplateRepository(str(tmp_path / "templates.db"))
        first = templates.add("secondary", "tech_fish", "en", "old.docx", b"old", {"regions": {}}, "user")
        templates.set_active(first, True)
        second = templates.add("secondary", "tech_fish", "en", "new.docx", b"new", {"regions": {"cover_page": "x"}})
        assert templates.get(first).active and not templates.get(second).active
        assert templates.get(second).used_at is None
        templates.set_active(second, True)
        other = templates.add("secondary", "tech_fish", "fr", "fr.docx", b"fr", {})
        templates.set_active(other, True)
        listed = {template.id: template for template in templates.list("secondary")}
        assert [listed[first].active, listed[second].active, listed[other].active] == [False, True, True]
        assert listed[second].used_at is not None
        assert listed[second].derived == {"regions": {"cover_page": "x"}}
        assert templates.get_docx(first) == b"old"
        templates.set_active(first, True)
        assert [templates.get(first).active, templates.get(second).active, templates.get(other).active] == [True, False, True]
        templates.set_active(first, False)
        assert not any(template.active for template in templates.list("secondary") if template.language == "en")
        assert templates.list("csas") == []

    def test_only_a_never_used_upload_can_be_deleted(self, tmp_path):
        templates = TemplateRepository(str(tmp_path / "templates.db"))
        used = templates.add("secondary", "tech_fish", "en", "used.docx", b"used", {})
        templates.set_active(used, True)
        templates.set_active(used, False)
        new = templates.add("secondary", "tech_fish", "en", "new.docx", b"new", {})
        templates.delete_new(used)
        templates.delete_new(new)
        assert [template.id for template in templates.list("secondary")] == [used]

    def test_comparing_a_new_template_with_the_one_in_use(self):
        old = {
            "regions": {"cover_page": "Old title", "colophon": "Same", "foreword": "Gone"},
            "styles": ["Title", "Old style"],
            "images": [{"name": "a.png", "sha256": "a"}, {"name": "b.png", "sha256": "b"}],
        }
        new = {
            "regions": {"cover_page": "New title", "colophon": "Same", "abstract": "Added"},
            "styles": ["Title", "New style"],
            "images": [{"name": "a.png", "sha256": "a"}, {"name": "c.png", "sha256": "c"}],
        }
        assert compare_derived(old, new) == {
            "changed": [("cover_page", "Old title", "New title")],
            "only_new": ["abstract"],
            "only_old": ["foreword"],
            "styles_added": ["New style"],
            "styles_removed": ["Old style"],
            "images_added": 1,
            "images_removed": 1,
        }
        assert not any(compare_derived(old, old).values())


class TestLayoutHelpers:
    def test_every_method_has_wording(self):
        for method in list(REGION_METHODS) + list(FACT_METHODS):
            assert f"fmt.method.{method}" in TRANSLATIONS["en"]

    def test_rest_and_new_item(self):
        layout = copy.deepcopy(LAYOUT)
        fact = next(item for item in layout["facts"] if item["key"] == "series")
        assert set(layout_item_rest("facts", fact)) == {"region", "list", "columns", "returns"}
        key = new_layout_item(layout, "regions", "Cover page", "Page couverture", "first_page")
        assert key == "cover_page_2"
        assert layout["regions"][-1] == {
            "key": key, "label": {"en": "Cover page", "fr": "Page couverture"}, "method": "first_page",
        }

    def test_what_uses_a_region_or_fact(self, db_path):
        assert rules_using(db_path, "secondary", "cover_page")
        assert rules_using(db_path, "secondary", "doi_input")
        assert rules_using(db_path, "secondary", "no_such_thing") == []
        assert rules_using(db_path, "another_type", "cover_page") == []
        assert "explanatory_page" in layout_items_using(LAYOUT, "cover_page")
        assert layout_items_using(LAYOUT, "no_such_thing") == []

    def test_create_publication_type(self, db_path):
        slug = create_publication_type(db_path, "CSAS publications", "Publications du SCCS", "user")
        definitions = DefinitionRepository(db_path)
        assert slug == "csas_publications"
        assert definitions.get_publication_type(slug).name_fr == "Publications du SCCS"
        assert definitions.draft("publication_type", slug).body == {"regions": [], "facts": []}
        assert create_publication_type(db_path, "CSAS publications", "x") == "csas_publications_2"


class TestCreatingOnTheWorkflowScreen:
    def test_blank_workflow(self, db_path):
        view = _view()
        view.radio(key="fmt_new_start").set_value("blank").run()
        view.text_input(key="fmt_new_name_en_0").set_value("Quick check")
        view.text_input(key="fmt_new_name_fr_0").set_value("Vérification rapide")
        _button(view, "Create workflow").click().run()
        assert not view.exception
        assert "Created." in _shown(view)
        assert view.selectbox(key="fmt_workflow").value == "quick_check"
        assert DefinitionRepository(db_path).draft("workflow", "quick_check") is not None
        assert "Never published." in _shown(view)

    def test_a_name_is_needed(self, db_path):
        view = _view()
        _button(view, "Create workflow").click().run()
        assert "Give a name in English, in French, or in both." in _shown(view)

    def test_a_french_name_alone_is_enough(self, db_path):
        view = _view()
        view.radio(key="fmt_new_start").set_value("blank").run()
        view.text_input(key="fmt_new_name_fr_0").set_value("Vérification rapide")
        _button(view, "Create workflow").click().run()
        assert not view.exception
        assert DefinitionRepository(db_path).draft("workflow", "verification_rapide") is not None
        assert "French missing" not in view.selectbox(key="fmt_workflow").value
        assert "(English missing)" in view.selectbox(key="fmt_workflow").format_func("verification_rapide")

    def test_duplicate_is_the_default_start(self, db_path):
        view = _view()
        view.text_input(key="fmt_new_name_en_0").set_value("Copy of author")
        view.text_input(key="fmt_new_name_fr_0").set_value("Copie")
        _button(view, "Create workflow").click().run()
        assert not view.exception
        body = DefinitionRepository(db_path).draft("workflow", "copy_of_author").body
        assert body["stages"] == AUTHOR["stages"]

    def test_add_a_stage_then_a_manual_rule_then_delete_them(self, db_path):
        slug = create_workflow(db_path, blank_workflow("Quick check", "Vérification rapide"), "secondary")
        definitions = DefinitionRepository(db_path)
        view = _view(fmt_workflow=slug)
        view.text_input(key=f"fmt_add_stage_{slug}_1_en").set_value("Cover")
        view.text_input(key=f"fmt_add_stage_{slug}_1_fr").set_value("Couverture")
        _button(view, "Add stage").click().run()
        assert not view.exception
        assert [stage["key"] for stage in definitions.draft("workflow", slug).body["stages"]] == ["general", "cover"]

        assert view.session_state[f"fmt_tree_{slug}"] == "stage:cover"
        view.text_input(key=f"fmt_add_rule_{slug}_cover_0_title_en").set_value("Signed by the author")
        view.text_input(key=f"fmt_add_rule_{slug}_cover_0_title_fr").set_value("Signé par l'auteur")
        _button(view, "Add item").click().run()
        assert not view.exception
        rules = definitions.draft("workflow", slug).body["stages"][1]["rules"]
        assert [(rule["key"], rule["type"]) for rule in rules] == [("signed_by_the_author", "manual")]

        assert view.session_state[f"fmt_tree_{slug}"] == f"item:cover:signed_by_the_author"
        assert _input(view, "Title (English)").value == "Signed by the author"
        view.button(key=f"fmt_tree_move_{slug}_delete").click().run()
        assert definitions.draft("workflow", slug).body["stages"][1]["rules"] == []
        assert view.session_state[f"fmt_tree_{slug}"] == "stage:cover"
        view.button(key=f"fmt_tree_move_{slug}_delete").click().run()
        assert [stage["key"] for stage in definitions.draft("workflow", slug).body["stages"]] == ["general"]

    def test_a_stage_with_rules_cannot_be_deleted(self, db_path):
        stage_key = DefinitionRepository(db_path).live("workflow", "secondary_author").body["stages"][0]["key"]
        view = _view(fmt_workflow="secondary_author", fmt_tree_secondary_author=f"stage:{stage_key}")
        assert view.button(key="fmt_tree_move_secondary_author_delete").disabled

    def test_every_starting_point_has_something_to_offer(self, db_path):
        assert all(RULE_STARTS.values())
        view = _view(fmt_workflow="secondary_author")
        stage_key = AUTHOR["stages"][0]["key"]
        count = len(rule_keys(AUTHOR))
        view.selectbox(key=f"fmt_add_rule_secondary_author_{stage_key}_{count}_start").set_value("ai").run()
        assert not view.exception
        assert "it needs a developer" not in _shown(view)

    def test_copy_a_rule_from_another_workflow(self, db_path):
        slug = create_workflow(db_path, blank_workflow("Quick check", "Vérification rapide"), "secondary")
        view = _view(fmt_workflow=slug)
        view.selectbox(key=f"fmt_add_rule_{slug}_general_0_start").set_value("copy").run()
        assert not view.exception
        _button(view, "Copy into this stage").click().run()
        assert not view.exception
        rules = DefinitionRepository(db_path).draft("workflow", slug).body["stages"][0]["rules"]
        assert len(rules) == 1
        assert rules[0]["type"] in RULE_TYPES


class TestLayoutSettings:
    def test_every_method_has_its_settings_and_wording(self):
        assert set(LAYOUT_SETTINGS["regions"]) == set(REGION_METHODS)
        assert set(LAYOUT_SETTINGS["facts"]) == set(FACT_METHODS)
        for methods in LAYOUT_SETTINGS.values():
            for method, settings in methods.items():
                for setting in settings:
                    labels = [f"fmt.layset.{method}.{setting.key}", f"fmt.layset.{setting.key}"]
                    if setting.widget != "column_matches":
                        assert any(label in TRANSLATIONS["fr"] for label in labels), (method, setting.key)
                    for choice in LAYOUT_CHOICES.get(setting.key, ()) if setting.widget == "choice" else ():
                        assert f"fmt.laychoice.{setting.key}.{choice}" in TRANSLATIONS["fr"]

    def test_every_seeded_setting_has_a_box(self):
        for path in sorted((ROOT / "data" / "format_seeds").glob("*.json")):
            bundle = json.loads(path.read_text(encoding="utf-8"))
            for publication_type in bundle["publication_types"]:
                for kind in ("regions", "facts"):
                    for item in publication_type["body"].get(kind) or []:
                        known = {setting.key for setting in LAYOUT_SETTINGS[kind][item["method"]]}
                        assert set(layout_item_rest(kind, item)) <= known, (path.name, item["key"])

    def test_apply_layout_settings(self):
        item = {"key": "abstract", "label": {"en": "Abstract", "fr": "Résumé"}, "method": "between_headings",
                "heading": ["ABSTRACT"], "until": ["NEXT"], "note": "kept"}
        unchanged = {"heading": ["ABSTRACT"], "until": ["NEXT"]}
        assert apply_layout_settings("regions", item, "between_headings", unchanged) == item
        assert "until" not in apply_layout_settings("regions", item, "between_headings", {"heading": ["ABSTRACT"], "until": []})
        moved = apply_layout_settings("regions", item, "paragraphs_with_style", unchanged)
        assert moved == {"key": "abstract", "label": item["label"], "method": "paragraphs_with_style", "note": "kept"}
        header = {"key": "cover_header", "method": "header"}
        assert apply_layout_settings("regions", header, "header", {"page": "first", "section": None}) == header
        assert apply_layout_settings("regions", header, "header", {"page": "running", "section": None})["page"] == "running"


class TestTemplateAndLayoutScreens:
    def test_templates_screen_lists_what_was_uploaded(self, db_path):
        repository = TemplateRepository(db_path)
        repository.set_active(repository.add(
            "secondary", "tech_fish", "en", "tech_en.docx", _template("en"), derive(_template("en"), LAYOUT), "user",
        ), True)
        view = _view("templates")
        assert not view.exception
        shown = _shown(view)
        assert "tech_en.docx" in shown
        assert "Images:" in shown
        _button(view, "Stop using").click().run()
        assert not TemplateRepository(db_path).list("secondary")[0].active
        assert "(not in use)" in _shown(view)

    # Streamlit reads the file when the button is clicked, in a thread other
    # than the page's.
    def test_a_template_is_read_when_clicked(self, db_path, monkeypatch):
        from streamlit.runtime.media_file_manager import MediaFileManager
        reads = []
        add_deferred = MediaFileManager.add_deferred

        def keep(manager, data, *args, **kwargs):
            reads.append(data)
            return add_deferred(manager, data, *args, **kwargs)

        monkeypatch.setattr(MediaFileManager, "add_deferred", keep)
        repository = TemplateRepository(db_path)
        repository.set_active(repository.add("secondary", "tech_fish", "en", "tech_en.docx", b"en", {}, "user"), True)
        view = _view("templates")
        assert not view.exception
        assert [read() for read in reads] == [b"en"]

    def test_a_new_template_is_checked_before_it_is_used(self, db_path):
        repository = TemplateRepository(db_path)
        current = repository.add("secondary", "tech_fish", "en", "old.docx", b"old", {"regions": {"cover_page": "Old"}}, "user")
        repository.set_active(current, True)
        new = repository.add("secondary", "tech_fish", "en", "new.docx", b"new", {"regions": {"cover_page": "New"}}, "user")
        view = _view("templates")
        assert not view.exception
        shown = _shown(view)
        assert "What changed from the template in use (old.docx)" in shown
        assert not view.warning
        assert any(expander.label == "Text changed: Cover page" for expander in view.expander)
        assert repository.get(current).active
        _button(view, "Start using this template").click().run()
        assert repository.get(new).active and not repository.get(current).active
        assert "No new template is waiting to be checked." in _shown(view)

    def test_a_new_template_can_be_deleted(self, db_path):
        repository = TemplateRepository(db_path)
        repository.add("secondary", "tech_fish", "en", "new.docx", b"new", {"regions": {}}, "user")
        view = _view("templates")
        assert "No template is in use for this series and language yet" in _shown(view)
        assert "Not found in this template:" in _shown(view)
        _button(view, "Delete").click().run()
        assert repository.list("secondary") == []

    def test_layout_screen_draws_every_region_and_fact(self, db_path):
        for kind in ("regions", "facts"):
            for item in LAYOUT[kind]:
                view = _view("layout", **{
                    "fmt_lay_kind_secondary": kind, f"fmt_lay_pick_secondary_{kind}": item["key"],
                })
                assert not view.exception, item["key"]
        assert "Advanced." in _shown(view)

    def test_saving_a_layout_item_unchanged_makes_no_draft(self, db_path):
        view = _view("layout")
        _button(view, "Save").click().run()
        assert not view.exception
        assert DefinitionRepository(db_path).draft("publication_type", "secondary") is None

    def test_saving_each_layout_item_unchanged_makes_no_draft(self, db_path):
        for kind in ("regions", "facts"):
            for item in LAYOUT[kind]:
                view = _view("layout", **{
                    "fmt_lay_kind_secondary": kind, f"fmt_lay_pick_secondary_{kind}": item["key"],
                })
                _button(view, "Save").click().run()
                assert not view.exception, item["key"]
                assert DefinitionRepository(db_path).draft("publication_type", "secondary") is None, item["key"]

    def test_edit_a_heading_and_a_pattern(self, db_path):
        definitions = DefinitionRepository(db_path)
        state = {"fmt_lay_pick_secondary_regions": "abstract"}
        view = _view("layout", **state)
        next(area for area in view.text_area if area.label.startswith("Heading that starts it")).set_value("ABSTRACT\nSUMMARY")
        _button(view, "Save").click().run()
        assert not view.exception
        region = next(item for item in definitions.draft("publication_type", "secondary").body["regions"] if item["key"] == "abstract")
        assert region["heading"] == ["ABSTRACT", "SUMMARY"]

        state = {"fmt_lay_kind_secondary": "facts", "fmt_lay_pick_secondary_facts": "year_cover"}
        view = _view("layout", **state)
        next(box for box in view.text_input if box.label == "Pattern to look for").set_value("(unclosed")
        _button(view, "Save").click().run()
        assert "Pattern to look for" in _shown(view)
        fact = next(item for item in definitions.draft("publication_type", "secondary").body["facts"] if item["key"] == "year_cover")
        assert fact == next(item for item in LAYOUT["facts"] if item["key"] == "year_cover")

    def test_bad_details_are_refused(self, db_path):
        view = _view("layout")
        view.text_area[0].set_value("{not right")
        _button(view, "Save").click().run()
        assert "nothing was saved" in _shown(view)
        assert DefinitionRepository(db_path).draft("publication_type", "secondary") is None

    def test_a_region_in_use_cannot_be_deleted(self, db_path):
        view = _view("layout")
        assert view.button(key="fmt_lay_pick_secondary_regions_delete").disabled
        assert "Used by" in _shown(view)

    def test_add_a_region_and_a_new_kind_of_document(self, db_path):
        definitions = DefinitionRepository(db_path)
        view = _view("layout")
        count = len(LAYOUT["regions"])
        view.text_input(key=f"fmt_lay_add_secondary_regions_{count}_en").set_value("Appendix")
        view.text_input(key=f"fmt_lay_add_secondary_regions_{count}_fr").set_value("Annexe")
        _button(view, "Add").click().run()
        assert not view.exception
        added = definitions.draft("publication_type", "secondary").body["regions"][-1]
        assert added == {"key": "appendix", "label": {"en": "Appendix", "fr": "Annexe"}, "method": "whole_document"}

        view = _view("layout")
        view.text_input(key="fmt_lay_new_en_0").set_value("CSAS")
        view.text_input(key="fmt_lay_new_fr_0").set_value("SCCS")
        _button(view, "Create").click().run()
        assert not view.exception
        assert definitions.draft("publication_type", "csas").body == {"regions": [], "facts": []}
        assert view.selectbox(key="fmt_layout").value == "csas"
