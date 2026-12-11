import os

import streamlit as st

from src.access import is_admin, remember_admin
from src.i18n import t
from src.views.low_data import render_settings_toggle
from src.views import open_view, settings_costs, settings_formatting, settings_glossary, settings_models, settings_prompts, settings_workflows


VIEWS = {
    "prompts": settings_prompts.render,
    "workflows": settings_workflows.render,
    "glossary": settings_glossary.render,
    "models": settings_models.render,
    "costs": settings_costs.render,
    "formatting": settings_formatting.render,
}

ADMIN_VIEWS = ("models", "workflows", "costs", "formatting")


# The home page, by tool. Each card is (key, label key, icon, description key,
# what it opens). What it opens is a view, or (view, section) for one section of
# the Formatting settings or the AI prompts page, or "author_app" for the link.
EVERYONE_CARDS = {
    "proofreading": [
        ("glossary", "settings.lexical_constraints", ":material/book:", "settings.card.glossary", "glossary"),
        ("prompts", "settings.proofreader_prompts", ":material/article:", "settings.card.prompts", ("prompts", "proofread")),
    ],
    "summarizing": [
        ("summary_prompts", "settings.summary_prompts", ":material/summarize:", "settings.card.summary_prompts", ("prompts", "summary")),
    ],
    "app": [
        ("author_app", "settings.author_app", ":material/open_in_new:", "settings.card.author_app", "author_app"),
    ],
}
ADVANCED_CARDS = {
    "proofreading": [
        ("workflows", "settings.workflows", ":material/playlist_add_check:", "settings.card.workflows", "workflows"),
    ],
    "formatting": [
        ("fmt_workflows", "settings.card.fmt_workflows_label", ":material/fact_check:", "settings.card.fmt_workflows", ("formatting", "workflows")),
        ("fmt_lists", "fmt.section.lists", ":material/table:", "settings.card.fmt_lists", ("formatting", "lists")),
        ("fmt_templates", "fmt.section.templates", ":material/description:", "settings.card.fmt_templates", ("formatting", "templates")),
        ("fmt_general", "settings.card.fmt_general_label", ":material/tune:", "settings.card.fmt_general", ("formatting", "general")),
        ("fmt_prompts", "settings.card.fmt_prompts_label", ":material/smart_toy:", "settings.card.fmt_prompts", ("prompts", "format")),
    ],
    "app": [
        ("models", "settings.models", ":material/smart_toy:", "settings.card.models", "models"),
        ("costs", "settings.costs", ":material/payments:", "settings.card.costs", "costs"),
    ],
}
SECTION_ORDER = ("proofreading", "formatting", "summarizing", "app")
CARDS_PER_ROW = 2

# The whole card reacts to the mouse and opens on a click anywhere: the card's
# button (or link) gets an invisible layer stretched over the card. The
# wrappers between the two must not be positioned, or the layer stops at them.
CARD_CSS = """
<style>
[class*="st-key-card_"] {
    position: relative;
    transition: border-color 0.15s, background-color 0.15s, box-shadow 0.15s;
}
[class*="st-key-card_"]:hover {
    border-color: #2563EB;
    background-color: rgba(37, 99, 235, 0.06);
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.12);
}
[class*="st-key-card_"] [data-testid="stElementContainer"],
[class*="st-key-card_"] .stButton,
[class*="st-key-card_"] [data-testid="stLinkButton"] {
    position: static;
}
[class*="st-key-card_"] button::after,
[class*="st-key-card_"] a::after {
    content: "";
    position: absolute;
    inset: 0;
    z-index: 1;
}
</style>
"""


# The session key each view with sections reads, before it draws them, to
# open on the section a card asked for.
OPEN_SECTION_KEYS = {"formatting": "fmt_open_section", "prompts": "prompts_open_section"}


def _open(target):
    if isinstance(target, tuple):
        view, section = target
        st.session_state[OPEN_SECTION_KEYS[view]] = section
        open_view(view)
    else:
        open_view(target)


def _render_card(card):
    key, label_key, icon, description_key, target = card
    with st.container(border=True, height="stretch", key=f"card_{key}"):
        if target == "author_app":
            st.link_button(
                t(label_key), os.getenv("AUTHOR_APP_URL") or "http://localhost:8502",
                icon=icon, type="tertiary",
            )
        elif st.button(t(label_key), icon=icon, key=f"open_{key}", type="tertiary"):
            _open(target)
        st.caption(t(description_key))


def _render_section(section):
    cards = list(EVERYONE_CARDS.get(section, []))
    if is_admin():
        cards += ADVANCED_CARDS.get(section, [])
    if not cards:
        return
    st.markdown(f"### {t(f'settings.section.{section}')}")
    for row_start in range(0, len(cards), CARDS_PER_ROW):
        columns = st.columns(CARDS_PER_ROW)
        for column, card in zip(columns, cards[row_start:row_start + CARDS_PER_ROW]):
            with column:
                _render_card(card)
    st.write("")


def _render_hub():
    st.markdown(CARD_CSS, unsafe_allow_html=True)
    # The language button is in the top-right corner of every page.
    if is_admin():
        st.markdown(f"### {t('settings.section.preferences')}")
        st.markdown(f"**{t('low_data.toggle_label')}**")
        st.caption(t("low_data.settings_caption"))
        render_settings_toggle()
        st.write("")

    for section in SECTION_ORDER:
        _render_section(section)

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
