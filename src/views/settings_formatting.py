import streamlit as st

from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import AppSettingRepository
from src.styles import _SETTINGS_VIEWS_CSS
from src.views import back_to_settings

DB_PATH = str(DEFAULT_DB_PATH)


def render():
    st.markdown(_SETTINGS_VIEWS_CSS, unsafe_allow_html=True)

    settings_repo = AppSettingRepository(DB_PATH)

    col1, col2 = st.columns([1, 9], vertical_alignment="bottom")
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
    st.divider()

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
        if st.form_submit_button(t("settings.formatting.save"), type="primary"):
            settings_repo.set("max_document_mb", int(max_document_mb))
            settings_repo.set("author_runs_keep_findings", "yes" if keep_author_findings else "no")
            st.success(t("settings.formatting.saved"))
