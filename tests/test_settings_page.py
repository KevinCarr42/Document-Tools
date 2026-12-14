from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.formatting.definitions import seed_bundle
from src.repositories import PromptRepository, WorkflowRepository
from tests.test_formatting_layout import SEED

PAGE = str(Path(__file__).resolve().parent.parent / "pages" / "settings.py")


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "settings.db")
    seed_bundle(path, SEED)
    monkeypatch.setattr("src.views.settings_formatting.DB_PATH", path)
    monkeypatch.setattr("src.views.settings_workflows.DB_PATH", path)
    monkeypatch.setattr("src.views.settings_prompts.DB_PATH", path)
    return path


# The cookie writer is a browser component, which AppTest has no browser for.
@pytest.fixture(autouse=True)
def no_cookie_writer(monkeypatch):
    monkeypatch.setattr("src.access._admin_cookie_writer", lambda **kwargs: None)


def _settings(admin):
    page = AppTest.from_file(PAGE, default_timeout=120)
    page.session_state["lang"] = "en"
    page.session_state["is_admin"] = admin
    return page.run()


def _labels(page):
    return [button.label for button in page.button]


class TestHome:
    def test_everyone_sees_the_cards_for_their_tools(self):
        page = _settings(admin=False)
        assert not page.exception
        assert [heading.value for heading in page.markdown if heading.value.startswith("### ")] == [
            "### Proofreading", "### Summarizing", "### The app", "### Advanced",
        ]
        labels = _labels(page)
        assert {"Preferred terms", "Proofreader prompts", "Summary prompts"} <= set(labels)
        assert not {"Models", "Spending", "Proofreading workflows", "Lists"} & set(labels)

    def test_advanced_settings_add_their_cards(self, db_path):
        page = _settings(admin=True)
        assert not page.exception
        assert {"Models", "Spending", "Proofreading workflows", "Formatting workflows", "Lists", "Templates",
                "Author app settings"} <= set(_labels(page))

    def test_a_formatting_card_opens_its_section(self, db_path):
        page = _settings(admin=True)
        next(button for button in page.button if button.label == "Lists").click().run()
        assert not page.exception
        assert page.query_params["view"] == ["formatting"]
        assert page.session_state["fmt_section"] == "lists"


def _render_workflows():
    from src.views import settings_workflows
    settings_workflows.render()


@pytest.fixture
def workflows_db(tmp_path, monkeypatch):
    path = str(tmp_path / "workflows.db")
    PromptRepository(path).save_version("first_pass", "body", author="test")
    PromptRepository(path).save_version("second_pass", "body", author="test")
    repo = WorkflowRepository(path)
    workflow = repo.create("review", "Review")
    repo.add_step(workflow.id, 100, "prompt", prompt_name="first_pass")
    repo.add_step(workflow.id, 200, "prompt", prompt_name="second_pass")
    repo.add_step(workflow.id, 9999, "lexical", prompt_name="lexical_default", locked_order=True)
    monkeypatch.setattr("src.views.settings_workflows.DB_PATH", path)
    return path


def _workflows_view():
    view = AppTest.from_function(_render_workflows, default_timeout=60)
    view.session_state["lang"] = "en"
    return view.run()


def _steps(path):
    repo = WorkflowRepository(path)
    return [(step.step_kind, step.prompt_name) for step in repo.steps(repo.get("review").id)]


class TestProofreadingWorkflows:
    def test_arrows_move_a_step_but_never_past_the_preferred_terms_step(self, workflows_db):
        view = _workflows_view()
        assert not view.exception
        steps = WorkflowRepository(workflows_db).steps(WorkflowRepository(workflows_db).get("review").id)
        locked = steps[2]
        assert view.button(key=f"step_up__{steps[0].id}").disabled
        assert view.button(key=f"step_down__{steps[1].id}").disabled
        assert view.button(key=f"step_up__{locked.id}").disabled
        view.button(key=f"step_down__{steps[0].id}").click().run()
        assert _steps(workflows_db) == [
            ("prompt", "second_pass"), ("prompt", "first_pass"), ("lexical", "lexical_default"),
        ]

    def test_a_new_step_goes_before_the_preferred_terms_step(self, workflows_db):
        view = _workflows_view()
        form_kind = [box for box in view.selectbox if box.label == "Kind"][-1]
        form_prompt = [box for box in view.selectbox if box.label == "Prompt"][-1]
        form_kind.set_value("prompt")
        form_prompt.set_value("first_pass")
        next(button for button in view.button if button.label == "Add").click().run()
        assert not view.exception
        assert _steps(workflows_db)[-2:] == [("prompt", "first_pass"), ("lexical", "lexical_default")]

    def test_a_new_workflow_gets_its_identifier_from_its_name(self, workflows_db):
        WorkflowRepository(workflows_db).create("plain_review_fr", "Taken")
        view = _workflows_view()
        view.selectbox(key="workflows_pick").set_value("__new__").run()
        view.text_input[0].input("Plain review (FR)")
        next(button for button in view.button if button.label == "Create workflow").click().run()
        assert not view.exception
        assert WorkflowRepository(workflows_db).get("plain_review_fr_2").name == "Plain review (FR)"


def _render_proofreader_prompts():
    from src.views import settings_prompts
    settings_prompts.render()


class TestPromptUsage:
    def test_each_prompt_says_which_workflows_use_it(self, workflows_db, monkeypatch):
        repo = WorkflowRepository(workflows_db)
        other = repo.create("other", "Other review")
        repo.add_step(other.id, 100, "prompt", prompt_name="first_pass")
        PromptRepository(workflows_db).save_version("spare", "body", author="test")
        monkeypatch.setattr("src.views.settings_prompts.DB_PATH", workflows_db)
        view = AppTest.from_function(_render_proofreader_prompts, default_timeout=60)
        view.session_state["lang"] = "en"
        view.run()
        assert not view.exception
        captions = [caption.value for caption in view.caption]
        assert "Used by: Other review, Review" in captions
        assert "Used by: Review" in captions
        assert "Not used by any proofreading workflow." in captions
        assert len(view.warning) == 1

    def test_formatting_prompts_say_which_formatting_workflows_use_them(self, db_path, monkeypatch):
        PromptRepository(db_path).save_version("format_addresses", "body", author="test", category="format")
        PromptRepository(db_path).save_version("format_spare", "body", author="test", category="format")
        monkeypatch.setattr("src.views.settings_prompts.DB_PATH", db_path)
        view = AppTest.from_function(_render_proofreader_prompts, default_timeout=60)
        view.session_state["lang"] = "en"
        view.session_state["is_admin"] = True
        view.session_state["prompts_open_section"] = "format"
        view.run()
        assert not view.exception
        captions = [caption.value for caption in view.caption]
        assert any(caption.startswith("Used by: Secondary publications") for caption in captions)
        assert "Not used by any formatting workflow." in captions

    def test_deleting_a_formatting_prompt_in_use_warns(self, db_path, monkeypatch):
        PromptRepository(db_path).save_version("format_addresses", "body", author="test", category="format")
        monkeypatch.setattr("src.views.settings_prompts.DB_PATH", db_path)
        view = AppTest.from_function(_render_proofreader_prompts, default_timeout=60)
        view.session_state["lang"] = "en"
        view.session_state["is_admin"] = True
        view.session_state["prompts_open_section"] = "format"
        view.run()
        view.button(key="delete_prompt__format_addresses").click().run()
        assert not view.exception
        errors = [error.value for error in view.error]
        assert len(errors) == 1
        assert errors[0].startswith("In use by: Secondary publications")
        assert "Settings › Formatting workflows" in errors[0]


class TestPromptsPage:
    def test_the_summary_card_opens_the_summaries_section(self, db_path):
        page = _settings(admin=False)
        next(button for button in page.button if button.label == "Summary prompts").click().run()
        assert not page.exception
        assert page.query_params["view"] == ["prompts"]
        assert page.session_state["prompts_section"] == "summary"

    def test_formatting_prompts_are_an_advanced_setting(self, db_path):
        page = _settings(admin=False)
        next(button for button in page.button if button.label == "Proofreader prompts").click().run()
        assert page.segmented_control(key="prompts_section").options == ["Proofreading", "Summaries"]
        page = _settings(admin=True)
        next(button for button in page.button if button.label == "AI prompts for formatting").click().run()
        assert not page.exception
        assert page.session_state["prompts_section"] == "format"
