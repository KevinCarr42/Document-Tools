import streamlit as st

from src.helpers import MODEL_MODES, MODEL_TASKS, MODELS, low_data_model, task_assignment
from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import AppSettingRepository, ModelAssignmentRepository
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
            current = task_assignment(task, DB_PATH)
            st.markdown(f"##### {t(f'settings.models.task.{task}')}")
            st.caption(t(f"settings.models.task.{task}.help"))
            selection = {}
            model_columns = st.columns(len(MODEL_MODES))
            for mode, column in zip(MODEL_MODES, model_columns):
                current_model = current[f"{mode}_model"]
                index = model_names.index(current_model) if current_model in model_names else 0
                with column:
                    selection[f"{mode}_model"] = st.selectbox(
                        t(f"settings.models.{mode}_model"),
                        options=model_names,
                        index=index,
                        format_func=_model_label,
                        key=f"model_assignment__{task}__{mode}",
                    )
            selection["default_mode"] = st.radio(
                t("settings.models.default"),
                options=MODEL_MODES,
                index=MODEL_MODES.index(current["default_mode"]),
                format_func=lambda mode: t(f"settings.models.mode.{mode}"),
                horizontal=True,
                key=f"model_assignment__{task}__default",
            )
            selections[task] = selection
            st.space(size="small")
        
        st.markdown(f"##### {t('low_data.toggle_label')}")
        st.caption(t("settings.models.low_data.help"))
        with st.columns(len(MODEL_MODES))[0]:
            low_data_selection = st.selectbox(
                t("settings.models.low_data_model"),
                options=model_names,
                index=model_names.index(low_data_model(DB_PATH)),
                format_func=_model_label,
                key="model_assignment__low_data",
            )
        st.space(size="small")
        
        if st.form_submit_button(t("settings.models.save"), type="primary"):
            for task, selection in selections.items():
                assignment_repo.set(
                    task, selection["fast_model"], selection["high_model"], selection["default_mode"],
                )
            AppSettingRepository(DB_PATH).set("low_data_model", low_data_selection)
            st.success(t("settings.models.saved"))
