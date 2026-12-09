import os

import streamlit as st

from src.access import is_admin, remember_admin
from src.i18n import t, toggle_lang
from src.views.low_data import render_settings_toggle
from src.views import open_view, settings_costs, settings_formatting, settings_glossary, settings_models, settings_prompts, settings_workflows


def _render_summary_prompts():
    settings_prompts.render(category="summary", title_key="settings.summary_prompts")


VIEWS = {
    "prompts": settings_prompts.render,
    "summary_prompts": _render_summary_prompts,
    "workflows": settings_workflows.render,
    "glossary": settings_glossary.render,
    "models": settings_models.render,
    "costs": settings_costs.render,
    "formatting": settings_formatting.render,
}

ADMIN_VIEWS = ("models", "workflows", "costs", "formatting")


def _render_hub():
    # One row that wraps as a whole, so the heading itself never breaks mid-word.
    with st.container(horizontal=True, vertical_alignment="center", gap="large"):
        st.markdown(f"### {t('settings.lang')}", width="content")
        if st.button(t("lang.toggle_label"), key="lang_toggle"):
            toggle_lang()
            st.rerun()
    
    if is_admin():
        st.write("")
        st.markdown(f"### {t('low_data.toggle_label')}")
        st.caption(t("low_data.settings_caption"))
        render_settings_toggle()
    
    st.write("")
    st.markdown(f"### {t('settings.database_section')}")
    if is_admin():
        st.caption(t("settings.database_caption"))
    else:
        st.caption(t("settings.database_caption_user"))
    
    col_width = [1, 1]
    
    if is_admin():
        col3, col4 = st.columns(col_width, vertical_alignment="center")
        with col3:
            if st.button(
                    t("settings.models"),
                    icon=":material/smart_toy:",
                    key="open_models",
                    width="stretch",
            ):
                open_view("models")
        with col4:
            st.space(size="small")
            st.markdown(t("settings.models.hub_description"))
    
        st.space(size="small")
    
    col3, col4 = st.columns(col_width, vertical_alignment="center")
    with col3:
        if st.button(
                t("settings.lexical_constraints"),
                icon=":material/book:",
                key="open_glossary",
                width="stretch",
        ):
            open_view("glossary")
    with col4:
        st.space(size="small")
        st.markdown(t("settings.glossary.hub_description"))
    
    st.space(size="small")
    
    col3, col4 = st.columns(col_width, vertical_alignment="center")
    with col3:
        if st.button(
                t("settings.proofreader_prompts"),
                icon=":material/article:",
                key="open_prompts",
                width="stretch",
        ):
            open_view("prompts")
    with col4:
        st.space(size="small")
        st.markdown(t("settings.prompts.hub_description"))
    
    st.space(size="small")
    
    col3, col4 = st.columns(col_width, vertical_alignment="center")
    with col3:
        if st.button(
                t("settings.summary_prompts"),
                icon=":material/summarize:",
                key="open_summary_prompts",
                width="stretch",
        ):
            open_view("summary_prompts")
    with col4:
        st.space(size="small")
        st.markdown(t("settings.summary_prompts.hub_description"))
    
    if is_admin():
        st.space(size="small")
        
        col3, col4 = st.columns(col_width, vertical_alignment="center")
        with col3:
            if st.button(
                    t("settings.workflows"),
                    icon=":material/playlist_add_check:",
                    key="open_workflows",
                    width="stretch",
            ):
                open_view("workflows")
        with col4:
            st.space(size="small")
            st.markdown(t("settings.workflows.hub_description"))

        st.space(size="small")

        col3, col4 = st.columns(col_width, vertical_alignment="center")
        with col3:
            if st.button(
                    t("settings.formatting"),
                    icon=":material/fact_check:",
                    key="open_formatting",
                    width="stretch",
            ):
                open_view("formatting")
        with col4:
            st.space(size="small")
            st.markdown(t("settings.formatting.hub_description"))

        st.space(size="small")

        col3, col4 = st.columns(col_width, vertical_alignment="center")
        with col3:
            if st.button(
                    t("settings.costs"),
                    icon=":material/payments:",
                    key="open_costs",
                    width="stretch",
            ):
                open_view("costs")
        with col4:
            st.space(size="small")
            st.markdown(t("settings.costs.hub_description"))

    st.write("")
    st.markdown(f"### {t('settings.references_section')}")

    col3, col4 = st.columns(col_width, vertical_alignment="center")
    with col3:
        st.link_button(
            t("settings.author_app"),
            os.getenv("AUTHOR_APP_URL") or "http://localhost:8502",
            icon=":material/open_in_new:",
            width="stretch",
        )
    with col4:
        st.space(size="small")
        st.markdown(t("settings.author_app.hub_description"))

    st.write("")
    st.markdown(f"### {t('settings.advanced_section')}")
    st.caption(t("settings.advanced_caption"))
    shown = st.toggle(t("settings.advanced_toggle"), value=is_admin(), key="advanced_settings_toggle")
    remember_admin(shown)
    if shown != is_admin():
        st.session_state.is_admin = shown
        st.rerun()


_, col, _ = st.columns([1, 8, 1])
view = st.query_params.get("view", "home")
render_view = VIEWS.get(view)
if view in ADMIN_VIEWS and not is_admin():
    render_view = None
if render_view is None:
    with col:
        _render_hub()
else:
    render_view()
