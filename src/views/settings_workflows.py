import streamlit as st

from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import (
    OrderCollisionError, PromptRepository, VALID_STEP_KINDS, WorkflowRepository,
)
from src.views import back_to_settings
from src.styles import _SETTINGS_VIEWS_CSS

DB_PATH = str(DEFAULT_DB_PATH)


# sqlite3 connections are bound to the thread that opened them. Repos are
# constructed per render() call so each Streamlit rerun gets a connection
# on its current thread.
@st.dialog(" ")
def _confirm_delete_workflow(workflow_id, name):
    workflow_repo = WorkflowRepository(DB_PATH)
    st.warning(t("settings.workflows.delete_confirm_body", name=name))
    cols = st.columns(2)
    if cols[0].button(
            t("settings.workflows.confirm_delete"),
            type="primary",
            key=f"confirm_delete_wf__{workflow_id}",
            width='stretch',
    ):
        workflow_repo.soft_delete(workflow_id)
        st.session_state.pop("workflows_pick", None)
        st.rerun()
    if cols[1].button(
            t("common.cancel"),
            key=f"cancel_delete_wf__{workflow_id}",
            width='stretch',
    ):
        st.rerun()


def _render_steps(workflow_repo, workflow, prompt_names):
    steps = workflow_repo.steps(workflow.id)
    used_orders = {s.order_index for s in steps}
    
    st.markdown(f"##### {t('settings.workflows.steps')}")
    if used_orders:
        in_use_display = ", ".join(
            f"{s.order_index}{' (locked)' if s.locked_order else ''}"
            for s in sorted(steps, key=lambda s: s.order_index)
        )
        st.caption(t("settings.workflows.orders_in_use", orders=in_use_display))
    
    for step in steps:
        cols = st.columns([1, 2, 3, 1, 1], vertical_alignment="bottom")
        order_input = cols[0].number_input(
            t("settings.workflows.order"),
            min_value=1, max_value=9999, value=step.order_index, step=1,
            disabled=bool(step.locked_order),
            key=f"step_order__{step.id}",
        )
        kind_input = cols[1].selectbox(
            t("settings.workflows.kind"),
            options=list(VALID_STEP_KINDS),
            format_func=lambda kind: t(f"settings.workflows.kind_{kind}"),
            index=list(VALID_STEP_KINDS).index(step.step_kind),
            key=f"step_kind__{step.id}",
        )
        prompt_options = [""] + prompt_names
        current_prompt_idx = (
            prompt_options.index(step.prompt_name)
            if step.prompt_name in prompt_options else 0
        )
        prompt_input = cols[2].selectbox(
            t("settings.workflows.prompt"),
            options=prompt_options,
            index=current_prompt_idx,
            key=f"step_prompt__{step.id}",
            disabled=(kind_input != "prompt"),
        )
        if cols[3].button(
                t("settings.workflows.save"),
                key=f"step_save__{step.id}",
                width='stretch',
        ):
            try:
                workflow_repo.update_step(
                    step.id,
                    order_index=int(order_input),
                    step_kind=kind_input,
                    prompt_name=prompt_input or None,
                )
                st.rerun()
            except (OrderCollisionError, ValueError) as e:
                st.error(str(e))
        if cols[4].button(
                t("settings.workflows.delete"),
                key=f"step_delete__{step.id}",
                disabled=bool(step.locked_order),
                width='stretch',
        ):
            workflow_repo.delete_step(step.id)
            st.rerun()
    
    st.markdown(f"##### {t('settings.workflows.add_step')}")
    next_order = 1
    while next_order in used_orders:
        next_order += 1
    with st.form(f"add_step_form__{workflow.id}", clear_on_submit=True):
        cols = st.columns([1, 2, 3, 1], vertical_alignment="bottom")
        new_order = cols[0].number_input(
            t("settings.workflows.order"),
            min_value=1, max_value=9999, value=next_order, step=1,
        )
        new_kind = cols[1].selectbox(
            t("settings.workflows.kind"),
            options=list(VALID_STEP_KINDS),
            format_func=lambda kind: t(f"settings.workflows.kind_{kind}"),
        )
        new_prompt = cols[2].selectbox(
            t("settings.workflows.prompt"),
            options=[""] + prompt_names,
        )
        submitted = cols[3].form_submit_button(
            t("settings.workflows.add"), width='stretch',
        )
        if submitted:
            try:
                workflow_repo.add_step(
                    workflow.id,
                    order_index=int(new_order),
                    step_kind=new_kind,
                    prompt_name=new_prompt or None,
                )
                st.rerun()
            except (OrderCollisionError, ValueError) as e:
                st.error(str(e))


def render():
    st.markdown(_SETTINGS_VIEWS_CSS, unsafe_allow_html=True)
    
    prompt_repo = PromptRepository(DB_PATH)
    workflow_repo = WorkflowRepository(DB_PATH)
    
    col1, col2 = st.columns([1, 9], vertical_alignment="bottom")
    with col1:
        if st.button(
                t("settings.breadcrumb_home"),
                icon=":material/arrow_back:",
                key="back_workflows",
                type="tertiary",
        ):
            back_to_settings()
    with col2:
        st.markdown(f"## {t('settings.workflows')}")
    
    st.divider()
    
    workflows = workflow_repo.list_active()
    workflow_slugs = [wf.slug for wf in workflows]
    
    pick_options = workflow_slugs + ["__new__"]
    selected = st.selectbox(
        t("settings.workflows.select"),
        options=pick_options,
        format_func=lambda s: (
            t("settings.workflows.new") if s == "__new__"
            else next(wf.name for wf in workflows if wf.slug == s)
        ),
        key="workflows_pick",
    )
    
    if selected == "__new__":
        with st.form("new_workflow_form", clear_on_submit=True):
            new_slug = st.text_input(t("settings.workflows.slug"))
            new_name = st.text_input(t("settings.workflows.name"))
            new_desc = st.text_area(t("settings.workflows.description"))
            new_requires = st.checkbox(t("settings.workflows.requires_source"))
            submitted = st.form_submit_button(
                t("settings.workflows.create"), type="primary",
            )
            if submitted:
                if not new_slug.strip() or not new_name.strip():
                    st.warning(t("settings.workflows.slug_name_required"))
                elif workflow_repo.get(new_slug.strip()) is not None:
                    st.warning(t("settings.workflows.slug_exists"))
                else:
                    workflow_repo.create(
                        new_slug.strip(), new_name.strip(),
                        description=new_desc or None,
                        requires_source=new_requires,
                    )
                    st.success(t("settings.workflows.created", name=new_name.strip()))
                    st.rerun()
    else:
        workflow = next(wf for wf in workflows if wf.slug == selected)
        prompt_names = [name for name, _ in prompt_repo.list_active_names()]
        
        st.markdown(f"#### {workflow.name}")
        if workflow.locked:
            st.caption(t("settings.workflows.locked_note"))
        
        with st.form(f"edit_workflow_form__{workflow.id}"):
            edit_name = st.text_input(
                t("settings.workflows.name"),
                value=workflow.name,
            )
            edit_desc = st.text_area(
                t("settings.workflows.description"),
                value=workflow.description or "",
            )
            edit_requires = st.checkbox(
                t("settings.workflows.requires_source"),
                value=bool(workflow.requires_source),
            )
            cols = st.columns([1, 1])
            saved = cols[0].form_submit_button(
                t("settings.workflows.save_workflow"), type="primary",
                width='stretch',
            )
            delete_clicked = cols[1].form_submit_button(
                t("settings.workflows.delete_workflow"),
                disabled=bool(workflow.locked),
                width='stretch',
            )
            if saved:
                workflow_repo.update(
                    workflow.id,
                    name=edit_name.strip() or workflow.name,
                    description=edit_desc or None,
                    requires_source=edit_requires,
                )
                st.rerun()
            if delete_clicked:
                _confirm_delete_workflow(workflow.id, workflow.name)
        
        _render_steps(workflow_repo, workflow, prompt_names)
