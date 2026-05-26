import pandas as pd
import streamlit as st

from src.i18n import t, toggle_lang
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import (
    GlossaryRepository, OrderCollisionError, PromptRepository, VALID_STEP_KINDS,
    WorkflowRepository,
)

DB_PATH = str(DEFAULT_DB_PATH)

col1, col2 = st.columns([1, 3], vertical_alignment="bottom")

with col1:
    st.markdown(f"### {t('settings.lang')}")

with col2:
    if st.button(t("lang.toggle_label"), key="lang_toggle"):
        toggle_lang()
        st.rerun()

st.space()
st.markdown(f"### {t('settings.prompts.header')}")

prompt_repo = PromptRepository(DB_PATH)
workflow_repo = WorkflowRepository(DB_PATH)
glossary_repo = GlossaryRepository(DB_PATH)

prompt_tab, workflow_tab, glossary_tab = st.tabs([
    t("settings.proofreader_prompts"),
    t("settings.workflows"),
    t("settings.lexical_constraints"),
])

# ---- Prompts tab ----

with prompt_tab:
    active_names = prompt_repo.list_active_names()
    if not active_names:
        st.info(t("settings.prompts.empty"))
    
    for name, latest_version in active_names:
        with st.expander(f"{name}  (v{latest_version})"):
            active = prompt_repo.active(name)
            body_key = f"prompt_body__{name}"
            body = st.text_area(
                t("settings.prompts.body"),
                value=active.body,
                height=300,
                key=body_key,
            )
            col_save, col_delete = st.columns([1, 1])
            if col_save.button(
                    t("settings.prompts.save_new_version"),
                    key=f"save_prompt__{name}",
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
            ):
                prompt_repo.soft_delete(name)
                st.rerun()
            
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
    with st.form("add_prompt_form", clear_on_submit=True):
        new_name = st.text_input(t("settings.prompts.new_name"))
        new_body = st.text_area(t("settings.prompts.body"), height=200)
        submitted = st.form_submit_button(t("settings.prompts.create"))
        if submitted:
            if not new_name.strip():
                st.warning(t("settings.prompts.name_required"))
            elif not new_body.strip():
                st.warning(t("settings.prompts.body_required"))
            elif prompt_repo.active(new_name) is not None:
                st.warning(t("settings.prompts.name_exists"))
            else:
                prompt_repo.save_version(new_name.strip(), new_body, author="user")
                st.success(t("settings.prompts.created", name=new_name.strip()))
                st.rerun()


# ---- Workflows tab ----

def _render_steps(workflow, prompt_names):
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
        if cols[3].button(t("settings.workflows.save"), key=f"step_save__{step.id}"):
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
        )
        new_prompt = cols[2].selectbox(
            t("settings.workflows.prompt"),
            options=[""] + prompt_names,
        )
        submitted = cols[3].form_submit_button(t("settings.workflows.add"))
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


with workflow_tab:
    workflows = workflow_repo.list_active()
    workflow_slugs = [wf.slug for wf in workflows]
    
    pick_options = ["__new__"] + workflow_slugs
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
            submitted = st.form_submit_button(t("settings.workflows.create"))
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
            saved = cols[0].form_submit_button(t("settings.workflows.save_workflow"))
            deleted = cols[1].form_submit_button(
                t("settings.workflows.delete_workflow"),
                disabled=bool(workflow.locked),
            )
            if saved:
                workflow_repo.update(
                    workflow.id,
                    name=edit_name.strip() or workflow.name,
                    description=edit_desc or None,
                    requires_source=edit_requires,
                )
                st.rerun()
            if deleted:
                workflow_repo.soft_delete(workflow.id)
                st.rerun()
        
        _render_steps(workflow, prompt_names)

# ---- Glossary tab ----

GLOSSARY_VISIBLE_COLS = [
    "id", "category", "en_term", "fr_term",
    "alternate", "french_to_avoid", "scientific_name", "context", "comments",
]


def _to_df(entries):
    rows = []
    for e in entries:
        rows.append({
            "id": e.id,
            "category": e.category,
            "en_term": e.en_term,
            "fr_term": e.fr_term,
            "alternate": e.alternate or "",
            "french_to_avoid": e.french_to_avoid or "",
            "scientific_name": e.scientific_name or "",
            "context": e.context or "",
            "comments": e.comments or "",
        })
    return pd.DataFrame(rows, columns=GLOSSARY_VISIBLE_COLS)


def _apply_glossary_edits(before_df, after_df):
    before = {row["id"]: row for _, row in before_df.iterrows() if row["id"]}
    after_ids = set()
    added = 0
    updated = 0
    deleted = 0
    for _, row in after_df.iterrows():
        rid = row.get("id")
        if not rid or pd.isna(rid):
            if not row.get("category") or not row.get("en_term") or not row.get("fr_term"):
                continue
            glossary_repo.add(
                category=row["category"],
                en_term=row["en_term"],
                fr_term=row["fr_term"],
                alternate=row.get("alternate") or None,
                french_to_avoid=row.get("french_to_avoid") or None,
                scientific_name=row.get("scientific_name") or None,
                context=row.get("context") or None,
                comments=row.get("comments") or None,
            )
            added += 1
            continue
        rid = int(rid)
        after_ids.add(rid)
        prev = before.get(rid)
        if prev is None:
            continue
        if any(str(row[c] or "") != str(prev[c] or "") for c in GLOSSARY_VISIBLE_COLS if c != "id"):
            glossary_repo.update(
                rid,
                category=row["category"],
                en_term=row["en_term"],
                fr_term=row["fr_term"],
                alternate=row.get("alternate") or None,
                french_to_avoid=row.get("french_to_avoid") or None,
                scientific_name=row.get("scientific_name") or None,
                context=row.get("context") or None,
                comments=row.get("comments") or None,
            )
            updated += 1
    for rid in before:
        if rid not in after_ids:
            glossary_repo.delete(rid)
            deleted += 1
    return added, updated, deleted


with glossary_tab:
    cats = glossary_repo.categories()
    col_query, col_cat, col_limit = st.columns([3, 2, 1])
    query = col_query.text_input(t("settings.glossary.search"))
    chosen_cats = col_cat.multiselect(
        t("settings.glossary.categories"), options=cats,
    )
    limit = col_limit.number_input(
        t("settings.glossary.limit"),
        min_value=10, max_value=2000, value=100, step=10,
    )
    
    entries = glossary_repo.search(
        query=query or None,
        categories=chosen_cats or None,
        limit=int(limit),
    )
    total = glossary_repo.count()
    st.caption(
        t("settings.glossary.showing", shown=len(entries), total=total)
    )
    
    df = _to_df(entries)
    if "glossary_snapshot" not in st.session_state or st.session_state.get("glossary_snapshot_key") != (query, tuple(chosen_cats), limit):
        st.session_state.glossary_snapshot = df.copy()
        st.session_state.glossary_snapshot_key = (query, tuple(chosen_cats), limit)
    
    edited_df = st.data_editor(
        df,
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "id": st.column_config.NumberColumn(disabled=True),
            "category": st.column_config.TextColumn(required=True),
            "en_term": st.column_config.TextColumn(required=True),
            "fr_term": st.column_config.TextColumn(required=True),
        },
        key="glossary_editor",
    )
    
    if st.button(t("settings.glossary.save_changes"), type="primary"):
        added, updated, deleted = _apply_glossary_edits(
            st.session_state.glossary_snapshot, edited_df,
        )
        st.success(t(
            "settings.glossary.save_summary",
            added=added, updated=updated, deleted=deleted,
        ))
        st.session_state.pop("glossary_snapshot", None)
        st.session_state.pop("glossary_snapshot_key", None)
        st.rerun()
