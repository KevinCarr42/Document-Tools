import re
import unicodedata

import streamlit as st

from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import (
    OrderCollisionError, PromptRepository, VALID_STEP_KINDS, WorkflowRepository,
)
from src.views import back_to_settings
from src.styles import _SETTINGS_VIEWS_CSS
from src.views.disabled_reason import disabled_because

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


# A new step goes after the last step that can move, so before the locked
# preferred terms step that must stay last.
def _next_order(steps):
    movable = [step.order_index for step in steps if not step.locked_order]
    return (max(movable) if movable else 0) + 10


def _render_steps(workflow_repo, workflow, prompt_names):
    steps = workflow_repo.steps(workflow.id)

    st.markdown(f"##### {t('settings.workflows.steps')}")
    st.caption(t("settings.workflows.steps_caption"))

    for position, step in enumerate(steps):
        above = steps[position - 1] if position > 0 else None
        below = steps[position + 1] if position + 1 < len(steps) else None
        cols = st.columns([0.4, 2, 3, 1, 0.5, 0.5, 1], vertical_alignment="bottom")
        cols[0].markdown(f"**{position + 1}.**")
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
        prompt_box = cols[2]
        if kind_input != "prompt":
            with cols[2]:
                prompt_box = disabled_because(f"step_prompt_{step.id}", t("settings.workflows.prompt_not_used"))
        prompt_input = prompt_box.selectbox(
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
                    step_kind=kind_input,
                    prompt_name=prompt_input or None,
                )
                st.rerun()
            except ValueError as e:
                st.error(str(e))
        can_move_up = above is not None and not step.locked_order and not above.locked_order
        if cols[4].button(
                "", icon=":material/arrow_upward:", key=f"step_up__{step.id}",
                help=t("settings.workflows.step_up" if can_move_up else "settings.workflows.cannot_move"),
                disabled=not can_move_up,
        ):
            workflow_repo.swap_steps(step.id, above.id)
            st.rerun()
        can_move_down = below is not None and not step.locked_order and not below.locked_order
        if cols[5].button(
                "", icon=":material/arrow_downward:", key=f"step_down__{step.id}",
                help=t("settings.workflows.step_down" if can_move_down else "settings.workflows.cannot_move"),
                disabled=not can_move_down,
        ):
            workflow_repo.swap_steps(step.id, below.id)
            st.rerun()
        if cols[6].button(
                t("settings.workflows.delete"),
                key=f"step_delete__{step.id}",
                disabled=bool(step.locked_order),
                help=t("settings.workflows.step_locked") if step.locked_order else None,
                width='stretch',
        ):
            workflow_repo.delete_step(step.id)
            st.rerun()

    st.markdown(f"##### {t('settings.workflows.add_step')}")
    with st.form(f"add_step_form__{workflow.id}", clear_on_submit=True):
        cols = st.columns([2, 3, 1], vertical_alignment="bottom")
        new_kind = cols[0].selectbox(
            t("settings.workflows.kind"),
            options=list(VALID_STEP_KINDS),
            format_func=lambda kind: t(f"settings.workflows.kind_{kind}"),
        )
        new_prompt = cols[1].selectbox(
            t("settings.workflows.prompt"),
            options=[""] + prompt_names,
        )
        submitted = cols[2].form_submit_button(
            t("settings.workflows.add"), width='stretch',
        )
        if submitted:
            try:
                workflow_repo.add_step(
                    workflow.id,
                    order_index=_next_order(steps),
                    step_kind=new_kind,
                    prompt_name=new_prompt or None,
                )
                st.rerun()
            except (OrderCollisionError, ValueError) as e:
                st.error(str(e))


# The workflow's identifier, made from its name: "Plain review (FR)" gives
# "plain_review_fr", with _2, _3… added when it is taken.
def _slug_for(workflow_repo, name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_") or "workflow"
    slug = base
    suffix = 2
    while workflow_repo.get(slug) is not None:
        slug = f"{base}_{suffix}"
        suffix += 1
    return slug


def render():
    st.markdown(_SETTINGS_VIEWS_CSS, unsafe_allow_html=True)
    
    prompt_repo = PromptRepository(DB_PATH)
    workflow_repo = WorkflowRepository(DB_PATH)
    
    col1, col2 = st.columns([2, 9], vertical_alignment="bottom")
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
            new_name = st.text_input(t("settings.workflows.name"))
            new_desc = st.text_area(t("settings.workflows.description"))
            new_requires = st.checkbox(t("settings.workflows.requires_source"))
            submitted = st.form_submit_button(
                t("settings.workflows.create"), type="primary",
            )
            if submitted:
                if not new_name.strip():
                    st.warning(t("settings.workflows.name_required"))
                else:
                    workflow_repo.create(
                        _slug_for(workflow_repo, new_name.strip()), new_name.strip(),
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
                help=t("settings.workflows.workflow_locked") if workflow.locked else None,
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
