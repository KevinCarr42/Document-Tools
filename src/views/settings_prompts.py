import streamlit as st

from src.access import is_admin
from src.formatting.definitions import DefinitionRepository
from src.formatting.editing import working_body
from src.formatting.report import pick
from src.i18n import get_lang, t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import PromptRepository, WorkflowRepository
from src.styles import _SETTINGS_VIEWS_CSS
from src.views import back_to_settings

DB_PATH = str(DEFAULT_DB_PATH)
# The page's sections, one per tool. Formatting prompts are an advanced
# setting, like the rest of the formatting settings.
CATEGORIES = ("proofread", "summary", "format")
ADVANCED_CATEGORIES = ("format",)
CAPTIONS = {
    "proofread": "settings.card.prompts",
    "summary": "settings.card.summary_prompts",
    "format": "settings.format_prompts_help",
}


# sqlite3 connections are bound to the thread that opened them. Streamlit
# reruns a script in whichever thread the runtime gives us, so the repos
# must be created inside render() (not at module load) to stay on the
# current run's thread.
@st.dialog(" ")
def _confirm_delete_prompt(category, name):
    prompt_repo = PromptRepository(DB_PATH)
    st.warning(t("settings.prompts.delete_confirm_body", name=name))
    workflow_names = _workflow_names(category, [name])[name]
    if workflow_names:
        message = "settings.prompts.delete_in_use_format" if category == "format" else "settings.prompts.delete_in_use"
        st.error(t(message, workflows=", ".join(workflow_names)))
    cols = st.columns(2)
    if cols[0].button(
            t("settings.prompts.confirm_delete"),
            type="primary",
            key=f"confirm_delete_prompt__{name}",
            width='stretch',
    ):
        prompt_repo.soft_delete(name)
        st.rerun()
    if cols[1].button(
            t("common.cancel"),
            key=f"cancel_delete_prompt__{name}",
            width='stretch',
    ):
        st.rerun()


# prompt name -> the formatting workflows (working versions) with an AI item
# that uses it. Each workflow is read once for all the prompts.
def _format_workflow_names():
    definitions = DefinitionRepository(DB_PATH)
    users = {}
    for workflow in WorkflowRepository(DB_PATH).list_active(task="format"):
        body, _ = working_body(definitions, "workflow", workflow.slug)
        rules = [rule for stage in (body or {}).get("stages") or [] for rule in stage.get("rules") or []]
        prompt_names = {(rule.get("settings") or {}).get("prompt") for rule in rules} - {None}
        for prompt_name in prompt_names:
            users.setdefault(prompt_name, []).append(pick(body.get("name"), get_lang()) or workflow.name)
    return users


# prompt name -> the names of the workflows that use it.
def _workflow_names(category, prompt_names):
    if category == "format":
        users = _format_workflow_names()
        return {name: users.get(name, []) for name in prompt_names}
    workflow_repo = WorkflowRepository(DB_PATH)
    return {name: workflow_repo.names_using_prompt(name) for name in prompt_names}


# Where a prompt is used, so an edit doesn't surprise the people using it.
def _show_used_by(category, workflow_names):
    if category == "summary":
        st.caption(t("settings.prompts.used_by_summary"))
    elif not workflow_names:
        st.caption(t(f"settings.prompts.unused_{category}"))
    else:
        st.caption(t("settings.prompts.used_by", workflows=", ".join(workflow_names)))
        if len(workflow_names) > 1:
            st.warning(t("settings.prompts.shared_warning"))


# One page for every prompt, with a section per tool. A Settings card can open
# a section by setting "prompts_open_section".
def render():
    st.markdown(_SETTINGS_VIEWS_CSS, unsafe_allow_html=True)
    
    col1, col2 = st.columns([2, 9], vertical_alignment="bottom")
    with col1:
        if st.button(
                t("settings.breadcrumb_home"),
                icon=":material/arrow_back:",
                key="back_prompts",
                type="tertiary",
        ):
            back_to_settings()
    with col2:
        st.markdown(f"## {t('settings.prompts.title')}")
    
    categories = [category for category in CATEGORIES if category not in ADVANCED_CATEGORIES or is_admin()]
    opened = st.session_state.pop("prompts_open_section", None)
    if opened in categories:
        st.session_state["prompts_section"] = opened
    if st.session_state.get("prompts_section") not in categories:
        st.session_state["prompts_section"] = categories[0]
    category = st.segmented_control(
        t("settings.prompts.title"),
        options=categories,
        format_func=lambda value: t(f"settings.prompts.section.{value}"),
        required=True,
        label_visibility="collapsed",
        key="prompts_section",
    )
    st.caption(t(CAPTIONS[category]))
    st.divider()
    _render_category(category)


def _render_category(category):
    prompt_repo = PromptRepository(DB_PATH)
    active_names = prompt_repo.list_active_names(category)
    if not active_names:
        st.info(t("settings.prompts.empty"))
    used_by = _workflow_names(category, [name for name, _ in active_names])
    
    for name, latest_version in active_names:
        with st.expander(f"{name}  (v{latest_version})"):
            active = prompt_repo.active(name)
            _show_used_by(category, used_by[name])
            body = st.text_area(
                t("settings.prompts.body"),
                value=active.body,
                height=300,
                key=f"prompt_body__{name}",
            )
            
            _spacer, col_save, col_delete = st.columns([5, 1, 1])
            if col_save.button(
                    t("settings.prompts.save_new_version"),
                    key=f"save_prompt__{name}",
                    width='stretch',
                    type="primary",
            ):
                if body.strip() and body != active.body:
                    new_v = prompt_repo.save_version(name, body, author="user")
                    st.success(t("settings.prompts.saved_version", version=new_v))
                    st.rerun()
                else:
                    st.warning(t("settings.prompts.no_changes"))
            if col_delete.button(
                    t("settings.prompts.delete"),
                    key=f"delete_prompt__{name}",
                    width='stretch',
            ):
                _confirm_delete_prompt(category, name)
            
            history = prompt_repo.list_versions(name)
            if len(history) > 1:
                st.caption(t("settings.prompts.history"))
                for version in history:
                    deleted_marker = " (deleted)" if version.deleted_at else ""
                    st.text(
                        f"  v{version.version} — {version.created_at} — "
                        f"{version.author or '?'}{deleted_marker}"
                    )
    
    st.markdown(f"#### {t('settings.prompts.add_new')}")
    with st.form(f"add_prompt_form_{category}", clear_on_submit=True):
        new_name = st.text_input(t("settings.prompts.new_name"))
        new_body = st.text_area(t("settings.prompts.body"), height=200)
        submitted = st.form_submit_button(t("settings.prompts.create"), type="primary")
        if submitted:
            if not new_name.strip():
                st.warning(t("settings.prompts.name_required"))
            elif not new_body.strip():
                st.warning(t("settings.prompts.body_required"))
            elif prompt_repo.active(new_name) is not None:
                st.warning(t("settings.prompts.name_exists"))
            else:
                prompt_repo.save_version(new_name.strip(), new_body, author="user", category=category)
                st.success(t("settings.prompts.created", name=new_name.strip()))
                st.rerun()
