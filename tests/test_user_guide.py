import re
from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.user_guide import GUIDE_DIR, load_chapters, search

PAGE = str(Path(__file__).resolve().parent.parent / "pages" / "help.py")


def _write_guide(guide_dir, language, files):
    folder = guide_dir / language
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")


GUIDE = {
    "01_start.md": "# Start here\n\nWelcome.\n\n## The pages\n\nTranslate and proofread.\n\n## Language\n\nSwitch in Settings.\n",
    "02_proofread.md": "# Proofread\n\nThe proofreader.\n\n## Refine\n\nAdd a term to the glossary.\n",
}


class TestLoadChapters:
    def test_chapters_are_read_in_file_order(self, tmp_path):
        _write_guide(tmp_path, "en", GUIDE)
        chapters, language = load_chapters("en", tmp_path)
        assert language == "en"
        assert [chapter.slug for chapter in chapters] == ["start", "proofread"]
        start = chapters[0]
        assert start.title == "Start here"
        assert start.intro == "Welcome."
        assert [section.title for section in start.sections] == ["The pages", "Language"]
        assert start.sections[1].body == "Switch in Settings."

    def test_a_language_without_a_guide_gets_english(self, tmp_path):
        _write_guide(tmp_path, "en", GUIDE)
        chapters, language = load_chapters("fr", tmp_path)
        assert language == "en"
        assert len(chapters) == 2

    def test_no_guide_at_all(self, tmp_path):
        assert load_chapters("fr", tmp_path) == ([], "fr")


class TestSearch:
    def test_every_word_must_be_found(self, tmp_path):
        _write_guide(tmp_path, "en", GUIDE)
        chapters, _ = load_chapters("en", tmp_path)
        matches = search(chapters, "glossary term")
        assert [(match.chapter.slug, match.section.title) for match in matches] == [("proofread", "Refine")]
        assert search(chapters, "glossary banana") == []

    def test_a_word_in_a_heading_ranks_first(self, tmp_path):
        _write_guide(tmp_path, "en", GUIDE)
        chapters, _ = load_chapters("en", tmp_path)
        matches = search(chapters, "proofread")
        assert matches[0].chapter.slug == "proofread"
        assert ("start", "The pages") in [(match.chapter.slug, match.section.title) for match in matches if match.section]

    def test_an_empty_query_finds_nothing(self, tmp_path):
        _write_guide(tmp_path, "en", GUIDE)
        chapters, _ = load_chapters("en", tmp_path)
        assert search(chapters, "   ") == []


class TestTheRealGuide:
    def test_every_chapter_has_a_title_and_sections(self):
        for language in ("en", "fr"):
            chapters, shown = load_chapters(language)
            assert shown == language
            for chapter in chapters:
                assert chapter.title != chapter.slug
                assert chapter.sections

    def test_both_languages_have_the_same_chapters(self):
        english = sorted(path.name for path in (GUIDE_DIR / "en").glob("*.md"))
        french = sorted(path.name for path in (GUIDE_DIR / "fr").glob("*.md"))
        assert english == french

    def test_links_between_chapters_name_a_real_topic(self):
        chapters, _ = load_chapters("en")
        slugs = {chapter.slug for chapter in chapters}
        for path in GUIDE_DIR.glob("*/*.md"):
            for topic in re.findall(r"help\?topic=([a-z_]+)", path.read_text(encoding="utf-8")):
                assert topic in slugs, f"{path.name} links to unknown topic {topic}"

    def test_the_pages_link_to_real_topics(self):
        chapters, _ = load_chapters("en")
        slugs = {chapter.slug for chapter in chapters}
        root = GUIDE_DIR.parent.parent
        for path in [*(root / "pages").glob("*.py"), *(root / "src" / "views").glob("*.py")]:
            for topic in re.findall(r'help_link\("([a-z_]+)"\)', path.read_text(encoding="utf-8")):
                assert topic in slugs, f"{path.name} links to unknown topic {topic}"

    def test_no_unescaped_dollar_signs(self):
        for path in GUIDE_DIR.glob("*/*.md"):
            assert not re.search(r"(?<!\\)\$", path.read_text(encoding="utf-8")), path.name


def _help_page(topic=None):
    page = AppTest.from_file(PAGE, default_timeout=30)
    page.session_state["lang"] = "en"
    if topic:
        page.query_params["topic"] = topic
    return page.run()


class TestHelpPage:
    def test_opens_on_the_first_topic(self):
        page = _help_page()
        assert not page.exception
        assert page.selectbox(key="help_topic").value == "start_here"
        assert page.header[0].value == "Start here"

    def test_the_address_opens_a_topic(self):
        page = _help_page("format")
        assert page.selectbox(key="help_topic").value == "format"
        assert page.header[0].value == "Check and fix formatting"

    def test_picking_a_topic_moves_off_the_address_topic(self):
        page = _help_page("format")
        page.selectbox(key="help_topic").set_value("shrink").run()
        assert page.header[0].value == "Shrink a document"
        assert page.query_params["topic"] == ["shrink"]

    def test_search_lists_the_matching_sections(self):
        page = _help_page()
        page.text_input(key="help_search").input("publish").run()
        assert not page.exception
        labels = [expander.label for expander in page.expander]
        assert any("Publishing" in label for label in labels)

    def test_search_with_no_match(self):
        page = _help_page()
        page.text_input(key="help_search").input("zzzqqq").run()
        assert "zzzqqq" in page.info[0].value

    def test_french_shows_the_french_guide(self):
        page = AppTest.from_file(PAGE, default_timeout=30)
        page.session_state["lang"] = "fr"
        page.run()
        assert page.title[0].value == "Aide"
        assert page.header[0].value == "Pour commencer"
        assert not page.caption
