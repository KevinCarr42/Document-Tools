import streamlit as st
from dotenv import load_dotenv

from src.access import is_admin, track_usage
from src.i18n import t, widget_text_map
from src.styles import inject_global_styles, inject_text_replacements
from src.tab_guard import any_job_running, clear_stale_results, has_finished_downloads, inject_nav_guard
from src.utils import configure_logging
from src.views import language_button
from src.views.low_data import render_banner as render_low_data_banner
from src.views.settings_glossary import any_unsaved_changes as any_unsaved_glossary_changes

load_dotenv(override=True)
configure_logging()

st.set_page_config(page_title="Document Tools", page_icon=None, layout="wide")
inject_global_styles()
inject_text_replacements(widget_text_map())

if "lang" not in st.session_state:
    st.session_state.lang = "en"
is_admin()
track_usage()

# The default page's address is "/", so "/translate" would be "Page not found".
# A hidden page holds that address and sends it on. The default page's
# url_path only names it internally; it must differ from "translate".
translate_page = st.Page("pages/translate.py", title=t("tab.translate"), default=True, url_path="start")


def _old_translate_address():
    st.switch_page(translate_page)


pages = [
    translate_page,
    st.Page(_old_translate_address, title=t("tab.translate"), url_path="translate", visibility="hidden"),
    # In the order a document usually goes through them; Shrink is last
    # because Translate and Format already shrink when they need to.
    st.Page("pages/proofread.py", title=t("tab.proofread"), url_path="proofread"),
    st.Page("pages/format.py", title=t("tab.format"), url_path="format"),
    st.Page("pages/summary.py", title=t("tab.summary"), url_path="summary"),
    st.Page("pages/shrink.py", title=t("tab.shrink"), url_path="shrink"),
    st.Page("pages/settings.py", title=t("tab.settings"), url_path="settings"),
    st.Page("pages/help.py", title=t("tab.help"), url_path="help"),
]
active = st.navigation(pages, position="top")
current_path = active.url_path or "translate"
previous_path = st.session_state.get("_active_page")
clear_stale_results(current_path, previous_path)
if any_job_running():
    inject_nav_guard(True, t("nav.confirm_cancel_job"))
else:
    inject_nav_guard(
        has_finished_downloads() or any_unsaved_glossary_changes(),
        t("nav.confirm_lose_progress"),
    )
# Changing language reruns the page, which would stop a job.
language_button(disabled=any_job_running())
render_low_data_banner()
active.run()
