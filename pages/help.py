import streamlit as st

from src.i18n import get_lang, t
from src.user_guide import load_chapters, search


def _render_chapter(chapter):
    st.header(chapter.title, anchor=False)
    if chapter.intro:
        st.markdown(chapter.intro)
    for section in chapter.sections:
        st.subheader(section.title, anchor=False)
        st.markdown(section.body)


def _render_results(query, matches):
    if not matches:
        st.info(t("help.no_results", query=query))
        return
    st.caption(t("help.result_count", count=len(matches)))
    for position, match in enumerate(matches):
        if match.section is None:
            label = match.chapter.title
            body = match.chapter.intro
        else:
            label = f"{match.chapter.title} › {match.section.title}"
            body = match.section.body
        with st.expander(label, expanded=position == 0):
            st.markdown(body)


_, col, _ = st.columns([1, 8, 1])
with col:
    st.title(t("help.title"), anchor=False)
    language = get_lang()
    chapters, shown_language = load_chapters(language)
    if shown_language != language:
        st.caption(t("help.not_translated"))
    if not chapters:
        st.info(t("help.empty"))
        st.stop()

    query = st.text_input(
        t("help.search"), placeholder=t("help.search_placeholder"), key="help_search", icon=":material/search:",
    ).strip()
    if query:
        _render_results(query, search(chapters, query))
        st.stop()

    titles = {chapter.slug: chapter.title for chapter in chapters}
    # "?topic=" in the address opens that topic, for the links on each page.
    # The topic shown last is remembered so the address doesn't undo a pick.
    url_topic = st.query_params.get("topic")
    if url_topic in titles and url_topic != st.session_state.get("help_topic_shown"):
        st.session_state["help_topic"] = url_topic

    slug = st.selectbox(
        t("help.topics"), options=list(titles), format_func=lambda value: titles[value], key="help_topic",
    )
    st.session_state["help_topic_shown"] = slug
    st.query_params["topic"] = slug
    st.divider()
    _render_chapter(next(chapter for chapter in chapters if chapter.slug == slug))
