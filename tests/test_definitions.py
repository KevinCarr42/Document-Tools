import copy

import pytest

from src.formatting.definitions import (
    DefinitionError, DefinitionRepository, ImportChange, describe_import,
    export_workflow, import_bundle, included_workflows, missing_translations, referenced_lists,
    validate, validate_publication_type, validate_reference_list,
    validate_workflow,
)
from src.repositories import WorkflowRepository


def _text(value):
    return {"en": value, "fr": f"{value} (fr)"}


def _rule(key, rule_type="manual", mode="manual", settings=None):
    return {
        "key": key, "type": rule_type, "mode": mode, "title": _text(key),
        "help": _text("help"), "settings": settings or {},
    }


def _workflow(rules=None):
    return {
        "name": _text("Author checklist"),
        "description": _text("desc"),
        "second_document": "none",
        "inputs": [],
        "stages": [
            {"key": "colophon", "name": _text("Colophon"), "rules": rules or [_rule("isbn_unique")]},
        ],
    }


def _series_list():
    return {
        "columns": [
            {"key": "language", "label": _text("Language"), "type": "choice", "choices": ["en", "fr"]},
            {"key": "issn", "label": _text("ISSN"), "type": "text"},
        ],
        "rows": [{"language": "en", "issn": "1488-5379"}],
    }


def _layout():
    return {
        "regions": [{"key": "cover_page", "label": _text("Cover page"), "method": "first_page"}],
        "facts": [
            {"key": "series", "method": "list_scan", "region": "cover_page", "list": "secondary_series"},
        ],
    }


class TestValidateWorkflow:
    def test_valid_workflow_has_no_problems(self):
        assert validate_workflow(_workflow()) == []

    def test_one_language_is_enough_to_publish(self):
        body = _workflow()
        body["name"] = {"en": "Only English", "fr": " "}
        body["stages"][0]["name"] = {"en": "", "fr": "Colophon"}
        body["stages"][0]["rules"][0]["title"] = {"en": "ISBN", "fr": ""}
        assert validate_workflow(body) == []

    def test_a_name_in_no_language_is_a_problem(self):
        body = _workflow()
        body["name"] = {"en": "", "fr": " "}
        body["stages"][0]["rules"][0]["title"] = {}
        problems = validate_workflow(body)
        assert "The workflow needs a name in English or in French." in problems
        assert any("needs a title in English or in French" in problem for problem in problems)

    def test_missing_translations_are_listed(self):
        body = _workflow()
        body["name"] = {"en": "Only English", "fr": ""}
        body["stages"][0]["name"] = {"en": "", "fr": "Colophon"}
        body["stages"][0]["rules"][0]["help"] = {"en": "Help", "fr": ""}
        assert missing_translations(body) == [
            ("workflow_name", "", "fr"),
            ("stage_name", "Colophon", "en"),
            ("rule_help", "isbn_unique", "fr"),
        ]

    def test_text_in_neither_language_is_not_a_missing_translation(self):
        body = _workflow()
        body["description"] = {"en": "", "fr": ""}
        assert missing_translations(body) == []

    def test_no_stages_is_a_problem(self):
        body = _workflow()
        body["stages"] = []
        assert validate_workflow(body) == ["The workflow has no stages."]

    def test_duplicate_stage_and_rule_keys(self):
        body = _workflow([_rule("same"), _rule("same")])
        body["stages"].append(copy.deepcopy(body["stages"][0]))
        problems = validate_workflow(body)
        assert "Two stages share the key 'colophon'." in problems
        assert "Two rules share the key 'same'." in problems

    def test_bad_mode_severity_and_second_document(self):
        rule = _rule("r", mode="sometimes")
        rule["severity"] = "fatal"
        body = _workflow([rule])
        body["second_document"] = "maybe"
        assert len(validate_workflow(body)) == 3

    def test_unknown_rule_type_only_checked_when_types_are_given(self):
        body = _workflow([_rule("r", rule_type="telepathy", mode="check")])
        assert validate_workflow(body) == []
        problems = validate_workflow(body, known_rule_types={"manual"})
        assert len(problems) == 1
        assert "needs a developer" in problems[0]

    def test_missing_list_only_checked_when_lists_are_given(self):
        body = _workflow([_rule("r", "lookup_match", "check", {"list": "secondary_series"})])
        assert validate_workflow(body) == []
        assert len(validate_workflow(body, known_lists=set())) == 1
        assert validate_workflow(body, known_lists={"secondary_series"}) == []

    def test_malformed_stage_is_reported_not_raised(self):
        body = _workflow()
        body["stages"].append("not a stage")
        assert validate_workflow(body) == ["Stage 2 is in the wrong shape."]

    def test_non_dict_body(self):
        assert validate("workflow", []) == ["The definition is in the wrong shape."]


class TestValidateOtherKinds:
    def test_valid_reference_list(self):
        assert validate_reference_list(_series_list()) == []

    def test_reference_list_row_problems(self):
        body = _series_list()
        body["rows"].append({"language": "de", "isbn": "x"})
        problems = validate_reference_list(body)
        assert len(problems) == 2

    def test_reference_list_needs_columns(self):
        assert validate_reference_list({"columns": [], "rows": []}) == ["The list has no columns."]

    def test_valid_publication_type(self):
        assert validate_publication_type(_layout(), known_lists={"secondary_series"}) == []

    def test_fact_pointing_at_unknown_region_and_list(self):
        body = _layout()
        body["facts"][0]["region"] = "nowhere"
        problems = validate_publication_type(body, known_lists=set())
        assert len(problems) == 2


class TestReferences:
    def test_referenced_lists_from_rules_and_facts(self):
        body = _workflow([
            _rule("a", "lookup_match", "check", {"list": "b_list"}),
            _rule("b", "text_present", "check", {"list": "a_list"}),
        ])
        assert referenced_lists(body) == ["a_list", "b_list"]
        assert referenced_lists(_layout()) == ["secondary_series"]

    def test_included_workflows(self):
        body = _workflow([
            _rule("a", "include", "check", {"workflow": "secondary_author"}),
            _rule("b", "manual", "manual", {"workflow": "ignored"}),
        ])
        assert included_workflows(body) == ["secondary_author"]


class TestVersioning:
    def test_draft_is_not_live_until_published(self):
        repo = DefinitionRepository(":memory:")
        repo.save_draft("workflow", "wf", _workflow(), author="alice")
        assert repo.live("workflow", "wf") is None
        assert repo.draft("workflow", "wf").body == _workflow()
        version = repo.publish("workflow", "wf", note="first", author="alice")
        live = repo.live("workflow", "wf")
        assert (live.version, live.status, live.note) == (version, "published", "first")
        assert repo.draft("workflow", "wf") is None

    def test_saving_overwrites_the_single_draft(self):
        repo = DefinitionRepository(":memory:")
        first = repo.save_draft("workflow", "wf", _workflow())
        changed = _workflow([_rule("other")])
        second = repo.save_draft("workflow", "wf", changed)
        assert first == second
        assert len(repo.history("workflow", "wf")) == 1
        assert repo.draft("workflow", "wf").body == changed

    def test_users_keep_the_published_version_while_a_draft_exists(self):
        repo = DefinitionRepository(":memory:")
        repo.save_draft("workflow", "wf", _workflow())
        repo.publish("workflow", "wf", note="v1")
        repo.save_draft("workflow", "wf", _workflow([_rule("other")]))
        assert repo.live("workflow", "wf").body == _workflow()

    def test_publish_refuses_an_invalid_draft(self):
        repo = DefinitionRepository(":memory:")
        body = _workflow()
        body["stages"] = []
        repo.save_draft("workflow", "wf", body)
        with pytest.raises(DefinitionError) as error:
            repo.publish("workflow", "wf", note="bad")
        assert error.value.problems == ["The workflow has no stages."]
        assert repo.live("workflow", "wf") is None

    def test_publish_requires_referenced_lists_to_be_published(self):
        repo = DefinitionRepository(":memory:")
        body = _workflow([_rule("r", "lookup_match", "check", {
            "value": "issn", "list": "secondary_series", "where": {"language": "language"}, "column": "issn",
        })])
        repo.save_draft("workflow", "wf", body)
        with pytest.raises(DefinitionError):
            repo.publish("workflow", "wf", note="too early")
        repo.create_reference_list("secondary_series", "Series", "Collections")
        repo.save_draft("reference_list", "secondary_series", _series_list())
        repo.publish("reference_list", "secondary_series", note="v1")
        repo.publish("workflow", "wf", note="now fine")
        assert repo.live("workflow", "wf") is not None

    def test_publish_without_a_draft_raises(self):
        repo = DefinitionRepository(":memory:")
        with pytest.raises(ValueError):
            repo.publish("workflow", "wf", note="nothing")

    def test_restore_makes_a_draft_and_can_be_undone(self):
        repo = DefinitionRepository(":memory:")
        v1_body = _workflow()
        v2_body = _workflow([_rule("other")])
        repo.save_draft("workflow", "wf", v1_body)
        v1 = repo.publish("workflow", "wf", note="v1")
        repo.save_draft("workflow", "wf", v2_body)
        v2 = repo.publish("workflow", "wf", note="v2")

        repo.restore("workflow", "wf", v1)
        assert repo.live("workflow", "wf").body == v2_body
        v3 = repo.publish("workflow", "wf", note="back to v1")
        assert repo.live("workflow", "wf").body == v1_body

        repo.restore("workflow", "wf", v2)
        repo.publish("workflow", "wf", note="undo the restore")
        assert repo.live("workflow", "wf").body == v2_body
        assert [d.version for d in repo.history("workflow", "wf")] == [v3 + 1, v3, v2, v1]

    def test_restore_unknown_version_raises(self):
        repo = DefinitionRepository(":memory:")
        with pytest.raises(ValueError):
            repo.restore("workflow", "wf", 9)

    def test_discard_draft(self):
        repo = DefinitionRepository(":memory:")
        repo.save_draft("workflow", "wf", _workflow())
        repo.discard_draft("workflow", "wf")
        assert repo.history("workflow", "wf") == []

    def test_kinds_and_slugs_do_not_collide(self):
        repo = DefinitionRepository(":memory:")
        repo.save_draft("workflow", "same", _workflow())
        repo.save_draft("reference_list", "same", _series_list())
        assert repo.draft("workflow", "same").body == _workflow()
        assert repo.draft("reference_list", "same").body == _series_list()

    def test_accents_round_trip(self):
        repo = DefinitionRepository(":memory:")
        body = _workflow()
        body["name"]["fr"] = "Résumé : liste de vérification"
        repo.save_draft("workflow", "wf", body)
        assert repo.draft("workflow", "wf").body["name"]["fr"] == "Résumé : liste de vérification"


class TestOriginals:
    def test_first_original_is_published(self):
        repo = DefinitionRepository(":memory:")
        assert repo.add_original("workflow", "wf", _workflow()) == 1
        live = repo.live("workflow", "wf")
        assert (live.is_original, live.author) == (1, "seed")

    def test_same_original_is_not_added_twice(self):
        repo = DefinitionRepository(":memory:")
        repo.add_original("workflow", "wf", _workflow())
        assert repo.add_original("workflow", "wf", _workflow()) is None
        assert len(repo.history("workflow", "wf")) == 1

    def test_changed_original_does_not_replace_a_maintainers_edits(self):
        repo = DefinitionRepository(":memory:")
        repo.add_original("workflow", "wf", _workflow())
        edited = _workflow([_rule("maintainer_rule")])
        repo.save_draft("workflow", "wf", edited)
        repo.publish("workflow", "wf", note="our change")

        shipped = _workflow([_rule("new_shipped_rule")])
        repo.add_original("workflow", "wf", shipped)
        assert repo.live("workflow", "wf").body == edited
        assert repo.original_update_available("workflow", "wf")

        repo.restore_original("workflow", "wf")
        repo.publish("workflow", "wf", note="take the update")
        assert repo.live("workflow", "wf").body == shipped
        assert not repo.original_update_available("workflow", "wf")

    def test_restore_original_after_edits(self):
        repo = DefinitionRepository(":memory:")
        repo.add_original("workflow", "wf", _workflow())
        repo.save_draft("workflow", "wf", _workflow([_rule("broken")]))
        repo.publish("workflow", "wf", note="oops")
        repo.restore_original("workflow", "wf")
        repo.publish("workflow", "wf", note="back to shipped")
        assert repo.live("workflow", "wf").body == _workflow()

    def test_restore_original_without_one_raises(self):
        repo = DefinitionRepository(":memory:")
        repo.save_draft("workflow", "wf", _workflow())
        with pytest.raises(ValueError):
            repo.restore_original("workflow", "wf")


class TestHeaders:
    def test_publication_type_round_trip(self):
        repo = DefinitionRepository(":memory:")
        repo.create_publication_type("secondary", "Secondary publications", "Publications secondaires")
        assert repo.get_publication_type("secondary").name_fr == "Publications secondaires"
        assert [p.slug for p in repo.list_publication_types()] == ["secondary"]
        assert repo.get_publication_type("nope") is None

    def test_reference_list_round_trip(self):
        repo = DefinitionRepository(":memory:")
        repo.create_reference_list("secondary_series", "Series", "Collections", publication_type="secondary")
        assert repo.get_reference_list("secondary_series").publication_type == "secondary"
        assert [l.slug for l in repo.list_reference_lists()] == ["secondary_series"]


def _seed_export_source(db_path):
    workflows = WorkflowRepository(db_path)
    definitions = DefinitionRepository(db_path)
    definitions.create_publication_type("secondary", "Secondary publications", "Publications secondaires")
    definitions.add_original("publication_type", "secondary", _layout())
    definitions.create_reference_list("secondary_series", "Series", "Collections", publication_type="secondary")
    definitions.add_original("reference_list", "secondary_series", _series_list())
    workflows.create(
        "secondary_author", "Author checklist", task="format", audience="both",
        publication_type="secondary", sort_order=10,
    )
    definitions.add_original("workflow", "secondary_author", _workflow())
    workflows.create("secondary_processing", "Processing", task="format", publication_type="secondary")
    definitions.add_original("workflow", "secondary_processing", _workflow([
        _rule("format_review", "include", "check", {"workflow": "secondary_author"}),
    ]))


class TestExportImport:
    def test_export_bundles_included_workflows_layout_and_lists(self, tmp_path):
        db_path = str(tmp_path / "source.db")
        _seed_export_source(db_path)
        bundle = export_workflow(db_path, "secondary_processing")
        assert [w["slug"] for w in bundle["workflows"]] == ["secondary_processing", "secondary_author"]
        assert [p["slug"] for p in bundle["publication_types"]] == ["secondary"]
        assert [l["slug"] for l in bundle["reference_lists"]] == ["secondary_series"]
        assert bundle["workflows"][1]["audience"] == "both"

    def test_export_unknown_workflow_raises(self, tmp_path):
        with pytest.raises(ValueError):
            export_workflow(str(tmp_path / "empty.db"), "nope")

    def test_import_into_empty_database_lands_as_drafts(self, tmp_path):
        source = str(tmp_path / "source.db")
        target = str(tmp_path / "target.db")
        _seed_export_source(source)
        bundle = export_workflow(source, "secondary_processing")

        assert {change.action for change in describe_import(target, bundle)} == {"add"}
        changes = import_bundle(target, bundle, author="alice")
        assert ImportChange("workflow", "secondary_author", "add") in changes

        definitions = DefinitionRepository(target)
        assert definitions.live("workflow", "secondary_author") is None
        assert definitions.draft("workflow", "secondary_author").body == _workflow()
        assert definitions.get_reference_list("secondary_series").publication_type == "secondary"
        header = WorkflowRepository(target).get("secondary_author")
        assert (header.task, header.audience, header.publication_type, header.sort_order) == (
            "format", "both", "secondary", 10,
        )
        assert header.name == "Author checklist"

    def test_imported_drafts_can_be_published_in_dependency_order(self, tmp_path):
        source = str(tmp_path / "source.db")
        target = str(tmp_path / "target.db")
        _seed_export_source(source)
        import_bundle(target, export_workflow(source, "secondary_processing"))
        definitions = DefinitionRepository(target)
        definitions.publish("reference_list", "secondary_series", note="import")
        definitions.publish("publication_type", "secondary", note="import")
        definitions.publish("workflow", "secondary_author", note="import")
        assert definitions.live("workflow", "secondary_author").body == _workflow()

    def test_reimport_is_unchanged_and_edits_are_replaced(self, tmp_path):
        db_path = str(tmp_path / "source.db")
        _seed_export_source(db_path)
        bundle = export_workflow(db_path, "secondary_author")
        assert {change.action for change in describe_import(db_path, bundle)} == {"unchanged"}

        bundle["workflows"][0]["body"]["stages"][0]["rules"].append(_rule("added"))
        changes = import_bundle(db_path, bundle)
        assert ImportChange("workflow", "secondary_author", "replace") in changes
        definitions = DefinitionRepository(db_path)
        assert definitions.live("workflow", "secondary_author").body == _workflow()
        assert len(definitions.draft("workflow", "secondary_author").body["stages"][0]["rules"]) == 2

    def test_import_rejects_other_files(self, tmp_path):
        db_path = str(tmp_path / "t.db")
        with pytest.raises(ValueError):
            import_bundle(db_path, {"format": 99})
        with pytest.raises(ValueError):
            import_bundle(db_path, {"format": 1, "workflows": [{"slug": "x"}]})

    def test_import_refuses_to_take_over_a_proofreading_workflow(self, tmp_path):
        db_path = str(tmp_path / "t.db")
        WorkflowRepository(db_path).create("translation", "Translation review")
        bundle = {"format": 1, "workflows": [{"slug": "translation", "body": _workflow()}]}
        with pytest.raises(ValueError):
            import_bundle(db_path, bundle)
        assert DefinitionRepository(db_path).draft("workflow", "translation") is None
