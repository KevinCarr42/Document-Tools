import streamlit as st

from src.i18n import t, toggle_lang
from src.views.disabled_reason import explain_all_disabled


def back_to_settings():
    st.query_params.pop("view", None)
    st.rerun()


def open_view(view):
    st.query_params["view"] = view
    st.rerun()


# The English/Français button, pinned to the top-right corner where GC sites
# put it. The top bar itself can't hold widgets, so CSS moves it there.
LANGUAGE_CORNER_CSS = """
<style>
.st-key-language_corner {
    position: fixed;
    top: 0.6rem;
    right: 3.5rem;
    width: auto;
    z-index: 999991;
}
/* Streamlit's "Running…" indicator sits in the same corner, so it moves to
   the left of the button, still in the top bar. */
header [data-testid="stStatusWidget"] {
    position: fixed;
    top: 0.6rem;
    right: 11rem;
    height: 2.5rem;
    display: flex;
    align-items: center;
}
</style>
"""


# disabled while a job runs, like everything else on the page.
def language_button(disabled=False):
    st.markdown(LANGUAGE_CORNER_CSS, unsafe_allow_html=True)
    if disabled:
        explain_all_disabled(t("common.disabled_while_running"))
    with st.container(key="language_corner"):
        if st.button(t("lang.toggle_label"), key="lang_toggle", icon=":material/language:", disabled=disabled):
            toggle_lang()
            st.rerun()


# The top of a tool page: its title, what it does, and its Help topic.
def page_header(prefix, topic, caption=True):
    st.title(t(f"{prefix}.title"), anchor=False)
    if caption:
        st.caption(t(f"{prefix}.caption"))
    help_link(topic)


# A link to one topic of the Help page (a chapter of docs/user_guide). It
# opens in a new tab, so leaving a page doesn't clear its results. The address
# is relative, so it still works when the app is served under a sub-path.
def help_link(topic):
    st.markdown(f":material/help: [{t('help.link')}](help?topic={topic})")
