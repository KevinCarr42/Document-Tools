import streamlit as st

from src.helpers import MODEL_TASKS, MODELS, task_model
from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import ModelAssignmentRepository
from src.styles import _SETTINGS_VIEWS_CSS
from src.views import back_to_settings

DB_PATH = str(DEFAULT_DB_PATH)


def _model_label(name):
    return f"{name}  ({MODELS[name]['tier']})"


# sqlite3 connections are bound to the thread that opened them, so the repo is
# created inside render() to stay on the current run's thread.
def render():
    st.markdown(_SETTINGS_VIEWS_CSS, unsafe_allow_html=True)
    
    assignment_repo = ModelAssignmentRepository(DB_PATH)
    
    col1, col2 = st.columns([1, 9], vertical_alignment="bottom")
    with col1:
        if st.button(
                t("settings.breadcrumb_home"),
                icon=":material/arrow_back:",
                key="back_models",
                type="tertiary",
        ):
            back_to_settings()
    with col2:
        st.markdown(f"## {t('settings.models')}")
    
    st.caption(t("settings.models.hub_description"))
    st.divider()
    
    model_names = list(MODELS)
    with st.form("model_assignments_form", border=False):
        selections = {}
        for task in MODEL_TASKS:
            current = task_model(task, DB_PATH)
            st.markdown(f"##### {t(f'settings.models.task.{task}')}")
            st.caption(t(f"settings.models.task.{task}.help"))
            selections[task] = st.selectbox(
                t("settings.models.model"),
                options=model_names,
                index=model_names.index(current),
                format_func=_model_label,
                key=f"model_assignment__{task}",
            )
            st.space(size="small")
        
        if st.form_submit_button(t("settings.models.save"), type="primary"):
            for task, model_name in selections.items():
                assignment_repo.set(task, model_name)
            st.success(t("settings.models.saved"))
