from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.repositories import TERM_REPOS, AppSettingRepository, TableVariableRepository
from src.views import settings_glossary

ROOT = Path(__file__).resolve().parent.parent
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def app_db(seeded_db, monkeypatch):
    monkeypatch.setattr("src.proofreader.DEFAULT_DB_PATH", Path(seeded_db))
    monkeypatch.setattr("src.views.translate_format.DB_PATH", seeded_db)
    return seeded_db


def _page(name, lang="en"):
    page = AppTest.from_file(str(ROOT / "pages" / name), default_timeout=120)
    page.session_state["lang"] = lang
    return page.run()


def _button(page, label):
    return next(button for button in page.button if button.label == label)


class TestTranslate:
    def test_the_button_translates_the_upload(self, app_db, make_docx, monkeypatch):
        sent = []

        def translate(data, source_language, filename):
            sent.append((source_language, filename))
            return data

        monkeypatch.setattr("src.helpers.translate_document_bytes", translate)
        page = _page("translate.py")
        page.file_uploader[0].upload("report.docx", make_docx(["Hello."]), DOCX_MIME).run()
        _button(page, "Translate").click().run()
        assert not page.exception
        assert sent == [("en", "report.docx")]
        assert page.session_state["translated_name"] == "report_translated.docx"
        assert page.success[0].value == "Translation complete."
        assert page.number_input[0].label == "Maximum proofreading passes"
        assert "produced by AI" in page.warning[0].value
        assert any("Completed in" in caption.value for caption in page.caption)

    def test_a_proofread_translation_is_offered_with_comments(self, app_db, make_docx, monkeypatch):
        monkeypatch.setattr("src.helpers.translate_document_bytes", lambda data, source_language, filename: data)
        monkeypatch.setattr(
            "src.subprocess_helpers.run_proofread", lambda **options: (make_docx(["Hello there."]), "=== P ===\n1. [1] a\n"),
        )
        page = _page("translate.py")
        page.file_uploader[0].upload("report.docx", make_docx(["Hello."]), DOCX_MIME).run()
        _button(page, "Translate").click().run()
        page.session_state["translate_proofread_with_comments"] = True
        page.button(key="translate_proofread_btn").click().run()
        assert not page.exception
        assert len([caption for caption in page.caption if "Completed in" in caption.value]) == 2
        labels = [button.proto.label for button in page.get("download_button")]
        assert "Download the corrected document with comments: report_translated_proofread_with_comments.docx" in labels

    @pytest.mark.parametrize("source_language,other", [("en", "fr"), ("fr", "en")])
    def test_the_notes_start_in_the_source_language(self, app_db, make_docx, monkeypatch, source_language, other):
        asked = []

        def run_proofread(**options):
            asked.append(options["notes_language"])
            return make_docx(["Hello there."]), "=== P ===\n1. [1] a\n"

        monkeypatch.setattr("src.helpers.translate_document_bytes", lambda data, source_language, filename: data)
        monkeypatch.setattr("src.subprocess_helpers.run_proofread", run_proofread)
        page = _page("translate.py")
        page.radio[0].set_value(source_language).run()
        page.file_uploader[0].upload("report.docx", make_docx(["Hello."]), DOCX_MIME).run()
        _button(page, "Translate").click().run()
        # Changing the direction afterwards says nothing about this translation.
        page.radio[0].set_value(other).run()
        notes = page.radio(key=f"translate_notes_language__{source_language}")
        assert notes.value == source_language
        notes.set_value(other).run()
        page.button(key="translate_proofread_btn").click().run()
        assert not page.exception
        assert asked == [other]
        assert page.session_state["translate_proofread_result"]["notes_language"] == other

    def test_an_error_is_shown(self, app_db, make_docx, monkeypatch):
        def translate(data, source_language, filename):
            raise ValueError("no translator")

        monkeypatch.setattr("src.helpers.translate_document_bytes", translate)
        page = _page("translate.py")
        page.file_uploader[0].upload("report.docx", make_docx(["Hello."]), DOCX_MIME).run()
        _button(page, "Translate").click().run()
        assert not page.exception
        assert page.error[0].value == "no translator"
        assert not _button(page, "Translate").disabled


class TestShrink:
    def test_the_button_shrinks_the_upload(self, app_db, make_docx, monkeypatch):
        monkeypatch.setattr("src.subprocess_helpers.run_shrink", lambda source, filename, **options: b"small")
        page = _page("shrink.py")
        page.file_uploader[0].upload("report.docx", make_docx(["Hello."]), DOCX_MIME).run()
        _button(page, "Shrink").click().run()
        assert not page.exception
        assert page.session_state["shrunk_bytes"] == b"small"


class TestProofread:
    def test_the_result_says_how_long_it_took_and_offers_comments(self, app_db, make_docx, monkeypatch):
        monkeypatch.setattr(
            "src.subprocess_helpers.run_proofread", lambda **options: (make_docx(["Hello there."]), "=== P ===\n1. [1] a\n"),
        )
        page = _page("proofread.py")
        page.selectbox(key="proofread_workflow_slug").select("target_only").run()
        page.file_uploader[0].upload("report.docx", make_docx(["Hello."]), DOCX_MIME).run()
        assert "1 words" in "".join(element.value for element in page.markdown)
        _button(page, "Proofread").click().run()
        assert not page.exception
        assert page.session_state["proofread_result"]["original_texts"] == ["Hello."]
        assert any("Completed in" in caption.value for caption in page.caption)
        page.toggle(key="proofread_with_comments").set_value(True).run()
        assert not page.exception
        assert "with_comments.docx" in page.get("download_button")[0].proto.label


    def test_the_notes_start_in_the_language_of_the_source(self, app_db, make_docx):
        page = _page("proofread.py")
        page.file_uploader[0].upload("translated.docx", make_docx(["Assessment of northern shrimp"]), DOCX_MIME).run()
        page.file_uploader[1].upload("source.docx", make_docx(["Évaluation des stocks de crevette nordique à l'été 2024"]), DOCX_MIME).run()
        assert not page.exception
        assert page.radio(key="proofread_notes_language__fr").value == "fr"


class TestProofreadingPasses:
    def test_the_box_is_on_the_page(self, app_db):
        page = _page("proofread.py")
        assert not page.exception
        passes = page.number_input(key="proofread_iterations")
        assert (passes.value, passes.disabled) == (3, False)
        assert not page.expander

    @pytest.mark.parametrize("low_data", ["yes", "no"])
    def test_low_data_mode_shows_one_cost(self, app_db, make_docx, low_data):
        AppSettingRepository(app_db).set("low_data_mode", low_data)
        page = _page("proofread.py")
        page.selectbox(key="proofread_workflow_slug").select("target_only").run()
        page.file_uploader[0].upload("report.docx", make_docx(["Hello."]), DOCX_MIME).run()
        assert not page.exception
        estimate = next(caption.value for caption in page.caption if "Estimated cost" in caption.value)
        if low_data == "yes":
            assert estimate.startswith("Estimated cost for 1 words: about ")
            assert "Fast" not in estimate and "High quality" not in estimate
        else:
            assert "Fast about" in estimate and "High quality about" in estimate

    def test_low_data_mode_locks_it_at_one(self, app_db):
        AppSettingRepository(app_db).set("low_data_mode", "yes")
        page = _page("proofread.py")
        assert not page.exception
        assert (page.number_input[0].value, page.number_input[0].disabled) == (1, True)
        assert "Low data mode: proofreading makes a single pass." in [caption.value for caption in page.caption]


class TestHome:
    @pytest.mark.parametrize("lang, first", [("en", "Translate"), ("fr", "Traduire")])
    def test_lists_every_page(self, lang, first):
        page = _page("home.py", lang)
        assert not page.exception
        assert len(page.button) == 7
        assert page.button[0].label == first
        assert not [caption for caption in page.caption if caption.value.startswith("home.")]

    def test_a_card_opens_its_page(self, app_db, monkeypatch):
        monkeypatch.setattr("src.access.track_usage", lambda: None)
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=120).run()
        assert not app.exception
        assert app.title[0].value == "Document Tools"
        app.button(key="open_home_proofread").click().run()
        assert not app.exception
        assert app.title[0].value == "Proofread a document"


@pytest.fixture
def variables(fake_session_state):
    import pandas as pd
    table = pd.DataFrame({
        "id": [1, 2, 3], "en_term": ["a", "b", "c"], "fr_term": ["x", "y", "z"], "comments": "",
    })

    def resolve(df=table, **state):
        key = settings_glossary._editor_key("table_variable")
        fake_session_state[key] = {"edited_rows": {}, "added_rows": [], "deleted_rows": [], **state}
        return settings_glossary._resolve_preview_row(df)

    return resolve


class TestSavingPreferredTerms:
    # Every column a tab shows must be one its repository can save.
    @pytest.mark.parametrize("category", settings_glossary.CATEGORIES)
    def test_every_tab_saves_edited_and_added_rows(self, category, tmp_path):
        repo = TERM_REPOS[category](str(tmp_path / "terms.db"))
        repo.add(en_term="a", fr_term="b")
        columns = settings_glossary._columns_for(category)
        before = settings_glossary._entries_to_df(repo.search(query=None), columns)
        after = settings_glossary._with_pending_changes(before, {
            "edited_rows": {0: {column: "changed" for column in columns}},
            "added_rows": [{column: "new" for column in columns}],
        })
        assert settings_glossary._apply_edits(repo, before, after, columns) == (1, 1, 0)
        saved = settings_glossary._entries_to_df(repo.search(query=None), columns)
        assert sorted(saved[columns].values.tolist()) == [["changed"] * len(columns), ["new"] * len(columns)]


class TestSavingTableVariables:
    def test_edited_added_and_deleted_rows_are_saved(self, tmp_path):
        repo = TableVariableRepository(str(tmp_path / "terms.db"))
        for term in ("a", "b"):
            repo.add(en_term=term, fr_term=term, count=7)
        columns = settings_glossary._columns_for("table_variable")
        before = settings_glossary._entries_to_df(repo.search(query=None), columns)
        after = settings_glossary._with_pending_changes(before, {
            "edited_rows": {0: {"en_term": "a2"}}, "deleted_rows": [1], "added_rows": [{"en_term": "c", "fr_term": "c"}],
        })
        assert settings_glossary._apply_edits(repo, before, after, columns) == (1, 1, 1)
        saved = {entry.en_term: entry.count for entry in repo.search(query=None)}
        # The count set at import is kept.
        assert saved == {"a2": 7, "c": None}


class TestTableVariablePreview:
    def test_starts_on_the_first_row(self, variables):
        assert variables()[1] == 0

    def test_follows_the_row_edited_last(self, variables):
        variables()
        assert variables(edited_rows={2: {"en_term": "c2"}})[1] == 2
        assert variables(edited_rows={2: {"en_term": "c2"}, 1: {"fr_term": "y2"}})[1] == 1
        # Back to a row that already has a change.
        assert variables(edited_rows={2: {"en_term": "c3"}, 1: {"fr_term": "y2"}})[1] == 2
        # A rerun with nothing new keeps it there, in the same editor.
        assert variables(edited_rows={2: {"en_term": "c3"}, 1: {"fr_term": "y2"}})[1] == 2
        assert settings_glossary._editor_key("table_variable").endswith("_0")

    def test_follows_a_new_row(self, variables):
        assert variables(added_rows=[{"en_term": "d"}])[1] == 3
        assert variables(deleted_rows=[2], added_rows=[{"en_term": "e"}])[1] == 2

    def test_picking_a_row_keeps_the_unsaved_changes(self, variables):
        df, selected = variables(
            edited_rows={1: {"en_term": "b2"}, 2: {"preview": True}}, deleted_rows=[0], added_rows=[{"en_term": "d", "fr_term": "w"}],
        )
        assert list(df["en_term"]) == ["b2", "c", "d"]
        assert selected == 1
        assert df["id"].isna().tolist() == [False, False, True]
        # The new editor has no changes of its own yet, but there is something to save.
        assert variables(df)[1] == 1
        assert settings_glossary._has_unsaved_changes("table_variable")

    def test_picking_a_row_alone_is_not_a_change(self, variables):
        df, selected = variables(edited_rows={2: {"preview": True}})
        assert selected == 2
        assert variables(df)[1] == 2
        assert not settings_glossary._has_unsaved_changes("table_variable")

    def test_carried_changes_go_when_the_page_is_left(self, variables, fake_session_state):
        variables(edited_rows={1: {"en_term": "b2"}, 2: {"preview": True}})
        assert settings_glossary._CARRIED_KEY in fake_session_state
        assert not settings_glossary._has_unsaved_changes("table_variable")
