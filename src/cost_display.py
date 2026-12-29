import streamlit as st

from src.helpers import COST_WARNING_THRESHOLD, MODEL_MODES, estimate_cost
from src.i18n import get_lang, t
from src.views.document_info import document_counts


def money(amount):
    formatted = f"{amount:,.2f}"
    if get_lang() == "fr":
        formatted = formatted.replace(",", " ").replace(".", ",")
    return t("cost.money", amount=formatted)


# Captions and alerts render Markdown, where two dollar signs make LaTeX math.
def _escape_dollars(text):
    return text.replace("$", "\\$")


def show_cost_estimate(run_task, assignment, model_mode, upload, passes=None):
    words, _ = document_counts(upload)
    if words is None:
        return
    models_by_label = {t(f"settings.models.mode.{mode}"): assignment[f"{mode}_model"] for mode in MODEL_MODES}
    show_words_cost_estimate(run_task, models_by_label, t(f"settings.models.mode.{model_mode}"), words, passes)


def show_words_cost_estimate(run_task, models_by_label, chosen_label, words, passes=None):
    estimates = {
        label: estimate_cost(run_task, model_key, words, passes)
        for label, model_key in models_by_label.items()
    }
    parts = [
        t("cost.estimate_part", mode=label, cost=money(estimate))
        for label, estimate in estimates.items()
    ]
    # One model for every mode, as in low data mode: there is nothing to compare.
    if len(set(models_by_label.values())) == 1:
        parts = [t("cost.estimate_one", cost=money(estimates[chosen_label]))]
    st.caption(_escape_dollars(t("cost.estimate", words=f"{words:,}", estimates=" · ".join(parts))))
    if estimates[chosen_label] > COST_WARNING_THRESHOLD:
        st.warning(_escape_dollars(t("cost.warning", cost=money(estimates[chosen_label]))))
