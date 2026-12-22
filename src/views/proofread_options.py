import streamlit as st

from src.i18n import t
from src.proofreader import DEFAULT_MAX_ITERATIONS
from src.views.disabled_reason import disabled_because

# What the Proofread and Translate pages share for a proofreading run.


# Low data mode always makes one pass, so the box is locked at 1 and says why.
def proofread_passes(key, low_data, running):
    if low_data:
        with disabled_because(key, t("low_data.passes_locked")):
            st.number_input(t("proofread.max_iterations_label"), value=1, key=f"{key}_low_data", disabled=True)
        st.caption(t("low_data.one_pass"))
        return 1
    return st.number_input(
        t("proofread.max_iterations_label"),
        min_value=1,
        max_value=10,
        value=DEFAULT_MAX_ITERATIONS,
        step=1,
        help=t("proofread.max_iterations_help"),
        key=key,
        disabled=running,
    )


# Returns the progress bar and the callback that moves it.
def proofread_progress():
    progress = st.progress(0.0, text=t("proofread.starting"))

    def on_progress(done, total):
        progress.progress(done / total, text=t("proofread.progress", percent=round(100 * done / total)))

    return progress, on_progress
