from io import BytesIO
from pathlib import Path

import streamlit as st
from docx import Document

from src.cost_display import show_cost_estimate
from src.helpers import MODEL_MODES, active_task_assignment, low_data_mode
from src.i18n import t
from src.page_state import PageState
from src.repositories import PromptRepository
from src.summarizer import DEFAULT_DB_PATH
from src.subprocess_helpers import run_summarize
from src.views import page_header
from src.views.document_info import show_document


def _dedupe_key(prompt_name, model_mode, target):
    return f"{prompt_name}|{model_mode}|{target.file_id}"


# A Word copy of the summary, since that is where it usually gets pasted.
def _summary_docx(summary_text):
    document = Document()
    for paragraph in summary_text.split("\n"):
        if paragraph.strip():
            document.add_paragraph(paragraph.strip())
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


_, col, _ = st.columns([1, 8, 1])
with col:
    page_header("summary", "summarize")
    
    page_state = PageState("summary")
    page_state.init()
    running = page_state.job_running()
    
    prompt_repo = PromptRepository(str(DEFAULT_DB_PATH))
    prompt_names = [name for name, _version in prompt_repo.list_active_names("summary")]
    
    if not prompt_names:
        st.warning(t("summary.no_prompts"))
        st.stop()
    
    default_name = st.session_state.get("summary_prompt_name", prompt_names[0])
    if default_name not in prompt_names:
        default_name = prompt_names[0]
    
    selected_name = st.selectbox(
        t("summary.prompt_label"),
        options=prompt_names,
        index=prompt_names.index(default_name),
        key="summary_prompt_name",
        disabled=running,
    )
    
    assignment = active_task_assignment("summary", DEFAULT_DB_PATH)
    
    
    # Low data mode runs every task on one model, so there is nothing to choose.
    model_mode = assignment["default_mode"]
    if not low_data_mode(DEFAULT_DB_PATH):
        models_in_use = t("settings.models.models_in_use", fast=assignment["fast_model"], high=assignment["high_model"])
        model_mode = st.radio(
            t("summary.model_mode_label"),
            options=MODEL_MODES,
            index=MODEL_MODES.index(assignment["default_mode"]),
            format_func=lambda mode: t(f"settings.models.mode.{mode}"),
            horizontal=True,
            help=f"{t('summary.model_mode_help')}\n\n{models_in_use}",
            key="summary_model_mode",
            disabled=running,
        )
    
    target = st.file_uploader(
        t("summary.uploader"),
        type=["docx"],
        key="summary_uploader",
        disabled=running,
    )
    
    if target is not None:
        current_key = _dedupe_key(selected_name, model_mode, target)
        
        result = st.session_state.summary_result
        if result is not None and result.get("dedupe_key") != current_key:
            st.session_state.summary_result = None
            result = None
        
        show_document(target)
        
        if result is None:
            show_cost_estimate("summary", assignment, model_mode, target)
            if st.button(t("summary.button"), type="primary", disabled=running):
                page_state.start_job()
        
        if running:
            progress = st.progress(0.0, text=t("summary.spinner"))
            
            
            def _on_chunk(done, total):
                progress.progress(done / total, text=t("summary.progress", done=done, total=total))
            
            
            with st.spinner(t("summary.spinner"), show_time=True):
                try:
                    summary_text = run_summarize(
                        target_source=target,
                        prompt_name=selected_name,
                        target_filename=target.name,
                        progress_callback=_on_chunk,
                        model_mode=model_mode,
                        usage_id=st.session_state.get("usage_id"),
                    )
                except ValueError as e:
                    msg = str(e)
                    if "too large" in msg.lower():
                        page_state.report("error", t("summary.too_large"))
                    else:
                        page_state.report("error", t("summary.error", error=msg))
                    summary_text = None
                except Exception as e:
                    page_state.report("error", t("summary.error", error=str(e)))
                    summary_text = None
            progress.empty()
            
            if summary_text is not None:
                stem = Path(target.name).stem
                st.session_state.summary_result = {
                    "summary_text": summary_text,
                    "summary_name": f"{stem}_summary.txt",
                    "dedupe_key": current_key,
                }
                st.session_state.pop("summary_uploader", None)
            page_state.finish_job()
    
    page_state.show_job_messages()
    
    if st.session_state.summary_result is not None:
        result = st.session_state.summary_result
        with st.container(border=True):
            st.success(t("summary.complete"))
            page_state.show_job_time()
            st.text_area(
                t("summary.result_label"),
                value=result["summary_text"],
                height=300,
            )
            docx_name = f"{Path(result['summary_name']).stem}.docx"
            st.download_button(
                label=t("summary.download", filename=docx_name),
                data=_summary_docx(result["summary_text"]),
                file_name=docx_name,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                type="primary",
                icon=":material/download:",
            )
            st.download_button(
                label=t("summary.download_text", filename=result["summary_name"]),
                data=result["summary_text"].encode("utf-8"),
                file_name=result["summary_name"],
                mime="text/plain",
                type="tertiary",
            )

page_state.finish_job()
