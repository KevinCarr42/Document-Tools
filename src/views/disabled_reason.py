import json

import streamlit as st

# Says why something is greyed out when the mouse is over it. Streamlit's own
# tooltip on a field only opens from its "?" icon, so this one is drawn with
# CSS. A button has a real tooltip: give it help= instead.

_TOOLTIP_CSS = """<style>
%(selector)s { position: relative; }
%(selector)s:hover::after {
    content: %(text)s;
    position: absolute;
    top: calc(100%% + 0.25rem);
    left: 0;
    z-index: 999992;
    width: max-content;
    max-width: 24rem;
    padding: 0.4rem 0.6rem;
    border-radius: 0.4rem;
    background: #0F172A;
    color: #FFFFFF;
    font-size: 0.85rem;
    line-height: 1.35;
    white-space: normal;
    pointer-events: none;
}
.st-key-language_corner %(selector)s:hover::after { left: auto; right: 0; }
</style>"""
_DISABLED_ELEMENT = '[data-testid="stElementContainer"]:has(:disabled)'


def _tooltip(selector, reason):
    st.html(_TOOLTIP_CSS % {"selector": selector, "text": json.dumps(reason, ensure_ascii=False)})


# For everything greyed out on the page at once, while a job runs.
def explain_all_disabled(reason):
    _tooltip(_DISABLED_ELEMENT, reason)


# A container for one field that is greyed out for a reason of its own.
def disabled_because(key, reason):
    container = st.container(key=f"disabled_{key}")
    with container:
        _tooltip(f'.st-key-disabled_{key} [data-testid="stElementContainer"]:has(:disabled)', reason)
    return container
