import streamlit as st

from src.cost_display import money
from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import RunRepository
from src.styles import _SETTINGS_VIEWS_CSS
from src.views import back_to_settings

DB_PATH = str(DEFAULT_DB_PATH)


def _spend_table(rows, label_column, label_format):
    return [
        {
            label_column: label_format(row.label),
            t("settings.costs.runs"): row.runs,
            t("settings.costs.users"): row.users,
            t("settings.costs.col.cost"): money(row.cost_cad),
        }
        for row in rows
    ]


# sqlite3 connections are bound to the thread that opened them, so the repo is
# created inside render() to stay on the current run's thread.
def render():
    st.markdown(_SETTINGS_VIEWS_CSS, unsafe_allow_html=True)

    run_repo = RunRepository(DB_PATH)

    col1, col2 = st.columns([2, 9], vertical_alignment="bottom")
    with col1:
        if st.button(
                t("settings.breadcrumb_home"),
                icon=":material/arrow_back:",
                key="back_costs",
                type="tertiary",
        ):
            back_to_settings()
    with col2:
        st.markdown(f"## {t('settings.costs')}")

    st.caption(t("settings.costs.hub_description"))
    st.divider()

    total = run_repo.total()
    if total.runs == 0:
        st.info(t("settings.costs.empty"))
        return

    metric_columns = st.columns(3)
    metric_columns[0].metric(t("settings.costs.total"), money(total.cost_cad))
    metric_columns[1].metric(t("settings.costs.runs"), total.runs)
    metric_columns[2].metric(t("settings.costs.users"), total.users, help=t("settings.costs.users_help"))

    st.markdown(f"##### {t('settings.costs.by_month')}")
    st.dataframe(
        _spend_table(run_repo.spend_by_month(), t("settings.costs.col.month"), str),
        hide_index=True,
    )

    st.markdown(f"##### {t('settings.costs.by_task')}")
    st.dataframe(
        _spend_table(run_repo.spend_by_task(), t("settings.costs.col.task"), lambda task: t(f"cost.task.{task}")),
        hide_index=True,
    )

    refinements = run_repo.refinements()
    if refinements:
        st.markdown(f"##### {t('settings.costs.refinements')}")
        st.caption(t("settings.costs.refinements_help"))
        st.dataframe(
            [
                {
                    t("settings.costs.col.date"): refinement.created_at,
                    t("settings.costs.col.instruction"): refinement.instruction,
                    t("settings.costs.col.models"): refinement.models,
                    t("settings.costs.col.cost"): money(refinement.cost_cad),
                }
                for refinement in refinements
            ],
            hide_index=True,
        )
