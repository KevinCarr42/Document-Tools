import streamlit as st
from dotenv import load_dotenv

from src.access import track_usage
from src.i18n import t, widget_text_map
from src.styles import inject_global_styles, inject_text_replacements
from src.utils import configure_logging

# The app for authors: one page, no navigation, and none of the staff tools or
# settings. It is a separate process from streamlit_app.py on the same
# database, so the staff pages have no address here.
#   streamlit run author_app.py --server.port 8502 --server.maxUploadSize 200

load_dotenv(override=True)
configure_logging()

if "lang" not in st.session_state:
    st.session_state.lang = "fr" if (st.context.locale or "").lower().startswith("fr") else "en"

st.set_page_config(page_title=t("author.page_title"), page_icon=None, layout="wide")
inject_global_styles()
inject_text_replacements(widget_text_map())
track_usage()

page = st.navigation(
    [st.Page("author_pages/check.py", title=t("author.page_title"), default=True, url_path="check")],
    position="hidden",
)
page.run()
