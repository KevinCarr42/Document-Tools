import streamlit as st

from src.i18n import t


def back_to_settings():
    st.query_params.pop("view", None)
    st.rerun()


def open_view(view):
    st.query_params["view"] = view
    st.rerun()


# A link to one topic of the Help page (a chapter of docs/user_guide). It
# opens in a new tab, so leaving a page doesn't clear its results. The address
# is relative, so it still works when the app is served under a sub-path.
def help_link(topic):
    st.markdown(f":material/help: [{t('help.link')}](help?topic={topic})")
