import streamlit as st

from src.i18n import t
from src.styles import CARD_CSS

# Each card is (key, icon). The key names the page file, its tab label, and
# its description. The tools are in the order of the tabs.
TOOLS = [
    ("translate", ":material/translate:"),
    ("proofread", ":material/spellcheck:"),
    ("format", ":material/fact_check:"),
    ("summary", ":material/summarize:"),
    ("shrink", ":material/compress:"),
]
MORE = [
    ("settings", ":material/settings:"),
    ("help", ":material/help:"),
]


def _render_cards(cards):
    for key, icon in cards:
        with st.container(border=True, key=f"card_home_{key}"):
            if st.button(t(f"tab.{key}"), icon=icon, key=f"open_home_{key}", type="tertiary"):
                st.switch_page(f"pages/{key}.py")
            st.caption(t(f"home.card.{key}"))


st.markdown(CARD_CSS, unsafe_allow_html=True)
_, col, _ = st.columns([1, 8, 1])
with col:
    st.title(t("home.title"), anchor=False)
    st.caption(t("home.caption"))
    st.markdown(f"### {t('home.section.tools')}")
    _render_cards(TOOLS)
    st.markdown(f"### {t('home.section.more')}")
    _render_cards(MORE)
