from datetime import date

import streamlit as st

from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import AppSettingRepository
from src.styles import _SETTINGS_VIEWS_CSS
from src.views import back_to_settings, help_link
from src.views.formatting_combinations import render_combinations
from src.views.formatting_layout import render_layout
from src.views.formatting_lists import render_lists
from src.views.formatting_templates import render_templates
from src.views.formatting_transfer import render_transfer
from src.views.formatting_versions import show_flash
from src.views.formatting_workflow_editor import render_workflows

DB_PATH = str(DEFAULT_DB_PATH)
# The advanced sections (document layout, export and import) come last.
# The AI prompts are on the shared prompts page (Settings › AI prompts).
SECTIONS = ("workflows", "lists", "templates", "combinations", "general", "layout", "transfer")


def _render_general():
    settings_repo = AppSettingRepository(DB_PATH)
    st.markdown(f"##### {t('settings.formatting.general')}")
    with st.form("formatting_general_form", border=False):
        max_document_mb = st.number_input(
            t("settings.formatting.max_document_mb"),
            min_value=1,
            max_value=500,
            value=min(settings_repo.max_document_mb(), 500),
            step=1,
            help=t("settings.formatting.max_document_mb_help"),
        )
        keep_author_findings = st.checkbox(
            t("settings.formatting.keep_author_findings"),
            value=settings_repo.get("author_runs_keep_findings") == "yes",
            help=t("settings.formatting.keep_author_findings_help"),
        )
        author_ai_checks = st.checkbox(
            t("settings.formatting.author_ai_checks"),
            value=settings_repo.get("author_ai_checks") == "yes",
            help=t("settings.formatting.author_ai_checks_help"),
        )
        current_year = date.today().year
        publication_year = settings_repo.publication_year()
        publication_year = st.number_input(
            t("settings.formatting.publication_year"),
            min_value=current_year,
            max_value=current_year + 5,
            value=publication_year if publication_year > current_year else None,
            step=1,
            placeholder=t("settings.formatting.publication_year_placeholder", year=current_year),
            help=t("settings.formatting.publication_year_help"),
        )
        if st.form_submit_button(t("settings.formatting.save"), type="primary"):
            settings_repo.set("publication_year", int(publication_year) if publication_year else "")
            settings_repo.set("max_document_mb", int(max_document_mb))
            settings_repo.set("author_runs_keep_findings", "yes" if keep_author_findings else "no")
            settings_repo.set("author_ai_checks", "yes" if author_ai_checks else "no")
            st.success(t("settings.formatting.saved"))


def render():
    st.markdown(_SETTINGS_VIEWS_CSS, unsafe_allow_html=True)

    col1, col2 = st.columns([2, 9], vertical_alignment="bottom")
    with col1:
        if st.button(
                t("settings.breadcrumb_home"),
                icon=":material/arrow_back:",
                key="back_formatting",
                type="tertiary",
        ):
            back_to_settings()
    with col2:
        st.markdown(f"## {t('settings.formatting')}")

    st.caption(t("settings.formatting.hub_description"))
    help_link("formatting_workflows")

    labels = {section: t(f"fmt.section.{section}") for section in SECTIONS}
    opened_section = st.session_state.pop("fmt_open_section", None)
    if opened_section in SECTIONS:
        st.session_state["fmt_section"] = opened_section
    if st.session_state.get("fmt_section") not in SECTIONS:
        st.session_state["fmt_section"] = SECTIONS[0]
    section = st.segmented_control(
        t("settings.formatting"),
        options=SECTIONS,
        format_func=lambda value: labels[value],
        required=True,
        label_visibility="collapsed",
        key="fmt_section",
    )
    st.divider()
    show_flash()

    if section == "workflows":
        render_workflows(DB_PATH)
    elif section == "lists":
        render_lists(DB_PATH)
    elif section == "templates":
        render_templates(DB_PATH)
    elif section == "combinations":
        render_combinations(DB_PATH)
    elif section == "layout":
        render_layout(DB_PATH)
    elif section == "transfer":
        render_transfer(DB_PATH)
    else:
        _render_general()
