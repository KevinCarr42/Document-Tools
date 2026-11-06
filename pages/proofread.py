from pathlib import Path

import streamlit as st

from src.cost_display import show_cost_estimate
from src.helpers import MODEL_MODES, task_assignment
from src.i18n import t
from src.page_state import PageState
from src.proofreader import DEFAULT_DB_PATH, DEFAULT_MAX_ITERATIONS, prompt_task_for
from src.repositories import WorkflowRepository
from src.subprocess_helpers import run_proofread
from src.utils import mb


def _dedupe_key(workflow_slug, model_mode, target, source):
    parts = [workflow_slug, model_mode, target.file_id]
    if source is not None:
        parts.append(source.file_id)
    return "|".join(parts)


_, col, _ = st.columns([1, 8, 1])
with col:
    st.caption(t("proofread.caption"))
    
    page_state = PageState("proofread")
    page_state.init()
    running = page_state.job_running()
    
    workflow_repo = WorkflowRepository(str(DEFAULT_DB_PATH))
    workflows = workflow_repo.list_active()
    
    if not workflows:
        st.warning(t("proofread.no_workflows"))
        st.stop()
    
    workflow_slugs = [wf.slug for wf in workflows]
    workflow_labels = {wf.slug: wf.name for wf in workflows}
    default_slug = st.session_state.get("proofread_workflow_slug", workflow_slugs[0])
    if default_slug not in workflow_slugs:
        default_slug = workflow_slugs[0]
    
    selected_slug = st.selectbox(
        t("proofread.workflow_label"),
        options=workflow_slugs,
        index=workflow_slugs.index(default_slug),
        format_func=lambda s: workflow_labels[s],
        key="proofread_workflow_slug",
        disabled=running,
    )
    selected_workflow = next(wf for wf in workflows if wf.slug == selected_slug)
    if selected_workflow.description:
        st.caption(selected_workflow.description)
    
    target = st.file_uploader(
        t("proofread.uploader_target"),
        type=["docx"],
        key="proofread_target_uploader",
        disabled=running,
    )
    source = None
    if selected_workflow.requires_source:
        source = st.file_uploader(
            t("proofread.uploader_source"),
            type=["docx"],
            key="proofread_source_uploader",
            disabled=running,
        )
    
    prompt_task = prompt_task_for(selected_workflow)
    assignment = task_assignment(prompt_task, DEFAULT_DB_PATH)
    
    
    def _mode_label(mode):
        return f"{t(f'settings.models.mode.{mode}')} ({assignment[f'{mode}_model']})"
    
    
    model_mode = st.radio(
        t("proofread.model_mode_label"),
        options=MODEL_MODES,
        index=MODEL_MODES.index(assignment["default_mode"]),
        format_func=_mode_label,
        horizontal=True,
        help=t("proofread.model_mode_help"),
        key=f"proofread_model_mode__{prompt_task}",
        disabled=running,
    )
    
    max_iterations = st.number_input(
        t("proofread.max_iterations_label"),
        min_value=1,
        max_value=10,
        value=DEFAULT_MAX_ITERATIONS,
        step=1,
        disabled=running,
    )
    
    if target is not None:
        current_key = _dedupe_key(selected_slug, model_mode, target, source)
        
        result = st.session_state.proofread_result
        if result is not None and result.get("dedupe_key") != current_key:
            st.session_state.proofread_result = None
            result = None
        
        st.write(f"**{target.name}** — {mb(target.size)}")
        if source is not None:
            st.write(f"**{source.name}** — {mb(source.size)}")
        
        if result is None:
            show_cost_estimate("proofread", assignment, model_mode, target, int(max_iterations))
        
        source_missing = selected_workflow.requires_source and source is None
        if source_missing:
            st.info(t("proofread.source_required"))
        
        if result is None and not source_missing:
            if st.button(t("proofread.button"), type="primary", disabled=running):
                page_state.start_job()
        
        if running and not source_missing:
            progress = st.progress(0.0, text=t("proofread.spinner"))
            
            
            def _on_chunk(done, total):
                progress.progress(done / total, text=t("proofread.progress", done=done, total=total))
            
            
            with st.spinner(t("proofread.spinner")):
                try:
                    docx_bytes, changes_text = run_proofread(
                        target_source=target,
                        workflow_slug=selected_slug,
                        source_source=source,
                        target_filename=target.name,
                        max_iterations=int(max_iterations),
                        progress_callback=_on_chunk,
                        model_mode=model_mode,
                        usage_id=st.session_state.get("usage_id"),
                    )
                except ValueError as e:
                    msg = str(e)
                    if "too large" in msg.lower():
                        page_state.report("error", t("proofread.too_large"))
                    else:
                        page_state.report("error", t("proofread.error", error=msg))
                    docx_bytes = None
                    changes_text = None
                except Exception as e:
                    page_state.report("error", t("proofread.error", error=str(e)))
                    docx_bytes = None
                    changes_text = None
            progress.empty()
            
            if docx_bytes is not None:
                stem = Path(target.name).stem
                st.session_state.proofread_result = {
                    "docx_bytes": docx_bytes,
                    "changes_text": changes_text,
                    "docx_name": f"{stem}_proofread.docx",
                    "changes_name": f"{stem}_changes.txt",
                    "dedupe_key": current_key,
                }
                st.session_state.pop("proofread_target_uploader", None)
                st.session_state.pop("proofread_source_uploader", None)
            page_state.finish_job()
    
    page_state.show_job_messages()
    
    if st.session_state.proofread_result is not None:
        result = st.session_state.proofread_result
        st.success(t("proofread.complete"))
        if "Warnings" in result["changes_text"]:
            st.warning(t("proofread.skipped_warnings"))
        elif result["changes_text"].strip() == "No changes.":
            st.info(t("proofread.no_changes"))
        
        st.download_button(
            label=t("proofread.download_docx", filename=result["docx_name"]),
            data=result["docx_bytes"],
            file_name=result["docx_name"],
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            type="tertiary",
        )
        st.download_button(
            label=t("proofread.download_changes", filename=result["changes_name"]),
            data=result["changes_text"].encode("utf-8"),
            file_name=result["changes_name"],
            mime="text/plain",
            type="tertiary",
        )

page_state.finish_job()
