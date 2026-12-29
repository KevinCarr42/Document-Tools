from io import BytesIO
from pathlib import Path

import streamlit as st
from azure.core.exceptions import HttpResponseError

from src.helpers import (
    MODEL_MODES,
    SYNC_DOCUMENT_TRANSLATION_MAX_BYTES,
    active_task_assignment,
    low_data_mode,
    translate_document_bytes,
)
from src.formatting.snapshot import body_texts
from src.i18n import t
from src.page_state import PageState
from src.proofread_comments import NO_CHANGES, comment_proofread, has_warnings
from src.proofreader import DEFAULT_DB_PATH
from src.subprocess_helpers import run_proofread, run_shrink
from src.utils import mb
from src.views import page_header
from src.views.disabled_reason import disabled_because
from src.views.document_download import render_document_download
from src.views.document_info import show_document
from src.views.proofread_options import notes_language_choice, proofread_passes, proofread_progress
from src.views.translate_format import render_format_check

MAX_BYTES = SYNC_DOCUMENT_TRANSLATION_MAX_BYTES

_, col, _ = st.columns([1, 8, 1])
with col:
    page_header("translate", "translate")
    
    page_state = PageState("translate")
    page_state.init()
    running = page_state.job_running()
    
    source_language = st.radio(
        t("translate.direction_label"),
        options=["en", "fr"],
        format_func=lambda code: t(f"translate.direction_{code}"),
        horizontal=True,
        disabled=running,
    )

    uploaded = st.file_uploader(
        t("translate.uploader"),
        type=["docx"],
        key="translate_uploader",
        disabled=running,
    )
    if uploaded is None:
        st.caption(t("translate.large_files"))

    page_state.reset_if_new_upload(uploaded, "translated_file_id")
    
    if uploaded is not None:
        original_size = uploaded.size
        show_document(uploaded)
        
        already_translated = st.session_state.translated_bytes is not None
        with disabled_because("max_reduction", t("translate.already_translated")) if already_translated else st.container():
            max_reduction = st.checkbox(
                t("translate.max_reduction"),
                value=False,
                help=t("translate.max_reduction_help"),
                disabled=running or already_translated,
            )
        
        needs_shrink = original_size > MAX_BYTES
        if needs_shrink:
            st.info(t("translate.shrink_info"))
        
        if st.session_state.translated_bytes is None:
            render_format_check(page_state, running, "format_before", uploaded.getvalue, uploaded.name)
            if st.button(t("translate.button"), type="primary", disabled=running):
                page_state.start_job("translate")
        
        if page_state.job_running("translate"):
            ready_bytes = None
            ready = True
            
            if max_reduction or needs_shrink:
                with st.spinner(t("translate.shrink_spinner"), show_time=True):
                    try:
                        if max_reduction:
                            shrunk = run_shrink(uploaded, uploaded.name, target_bytes=MAX_BYTES, extreme_only=True)
                        else:
                            shrunk = run_shrink(uploaded, uploaded.name, target_bytes=MAX_BYTES, maintain_image_quality=False)
                    except Exception as e:
                        page_state.report("error", t("translate.shrinker_failed", error=str(e)))
                        ready = False
                        shrunk = None
                
                if shrunk is not None:
                    new_size = len(shrunk)
                    page_state.report("info", t("translate.shrink_done", before=mb(original_size), after=mb(new_size)))
                    if new_size > MAX_BYTES:
                        page_state.report("error", t("translate.too_big", size=mb(new_size)))
                        ready = False
                    else:
                        ready_bytes = shrunk
            else:
                ready_bytes = uploaded.getvalue()
            
            if ready:
                with st.spinner(t("translate.spinner"), show_time=True):
                    try:
                        translated = translate_document_bytes(
                            ready_bytes,
                            source_language=source_language,
                            filename=uploaded.name,
                        )
                    except NotImplementedError as e:
                        page_state.report("error", str(e))
                        translated = None
                    except ValueError as e:
                        page_state.report("error", str(e))
                        translated = None
                    except HttpResponseError as e:
                        page_state.report("error", t("translate.azure_error", error=e.message))
                        translated = None
                
                if translated is not None:
                    stem = Path(uploaded.name).stem
                    st.session_state.translated_bytes = translated
                    st.session_state.translated_name = f"{stem}_translated.docx"
                    st.session_state.translated_file_id = uploaded.file_id
                    st.session_state.translate_source_bytes = ready_bytes
                    st.session_state.translate_source_language = source_language
                    st.session_state.translate_proofread_result = None
            page_state.finish_job()
    
    if st.session_state.translated_bytes is not None:
        with st.container(border=True):
            st.success(t("translate.complete"))
            page_state.show_job_time("translate")
            st.warning(t("translate.disclaimer"), icon=":material/smart_toy:")
            st.download_button(
                label=t("common.download", filename=st.session_state.translated_name),
                data=st.session_state.translated_bytes,
                file_name=st.session_state.translated_name,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                type="primary",
                icon=":material/download:",
                # A rerun would stop a proofread started below, so downloading must not trigger one.
                on_click="ignore",
            )
        
        proofread_result = st.session_state.translate_proofread_result
        if proofread_result is None:
            st.markdown(f"**{t('translate.proofread_prompt')}**")
            assignment = active_task_assignment("proofread_translation", DEFAULT_DB_PATH)
            low_data = low_data_mode(DEFAULT_DB_PATH)
            
            
            # Low data mode runs every task on one model, so there is nothing to choose.
            proofread_mode = assignment["default_mode"]
            if not low_data:
                models_in_use = t(
                    "settings.models.models_in_use", fast=assignment["fast_model"], high=assignment["high_model"],
                )
                proofread_mode = st.radio(
                    t("proofread.model_mode_label"),
                    options=MODEL_MODES,
                    index=MODEL_MODES.index(assignment["default_mode"]),
                    format_func=lambda mode: t(f"settings.models.mode.{mode}"),
                    horizontal=True,
                    help=f"{t('proofread.model_mode_help')}\n\n{models_in_use}",
                    key="translate_proofread_model_mode",
                    disabled=running,
                )
            proofread_iterations = proofread_passes("translate_proofread_iterations", low_data, running)
            notes_language = notes_language_choice(
                "translate_notes_language", st.session_state.translate_source_language, running,
            )
            if st.button(t("proofread.button"), type="secondary", key="translate_proofread_btn", disabled=running):
                page_state.start_job("proofread")
            
            if page_state.job_running("proofread"):
                progress, _on_chunk = proofread_progress()
                with st.spinner(t("proofread.spinner"), show_time=True):
                    try:
                        proofread_docx, proofread_changes = run_proofread(
                            target_source=st.session_state.translated_bytes,
                            workflow_slug="translation",
                            source_source=st.session_state.translate_source_bytes,
                            target_filename=st.session_state.translated_name,
                            max_iterations=int(proofread_iterations),
                            progress_callback=_on_chunk,
                            model_mode=proofread_mode,
                            notes_language=notes_language,
                        )
                    except ValueError as e:
                        msg = str(e)
                        if "too large" in msg.lower():
                            page_state.report("error", t("proofread.too_large"))
                        else:
                            page_state.report("error", t("proofread.error", error=msg))
                        proofread_docx = None
                        proofread_changes = None
                    except Exception as e:
                        page_state.report("error", t("proofread.error", error=str(e)))
                        proofread_docx = None
                        proofread_changes = None
                progress.empty()
                
                if proofread_docx is not None:
                    stem = Path(st.session_state.translated_name).stem
                    st.session_state.translate_proofread_result = {
                        "docx_bytes": proofread_docx,
                        "changes_text": proofread_changes,
                        "docx_name": f"{stem}_proofread.docx",
                        "changes_name": f"{stem}_changes.txt",
                        "notes_language": notes_language,
                    }
                page_state.finish_job()
        else:
            with st.container(border=True):
                st.success(t("proofread.complete"))
                page_state.show_job_time("proofread")
                if has_warnings(proofread_result["changes_text"]):
                    st.warning(t("proofread.skipped_warnings"))
                elif proofread_result["changes_text"].strip() in NO_CHANGES:
                    st.info(t("proofread.no_changes"))
                translated_bytes = st.session_state.translated_bytes
                render_document_download(
                    "translate_proofread", proofread_result["docx_bytes"],
                    lambda: comment_proofread(
                        proofread_result["docx_bytes"], body_texts(BytesIO(translated_bytes)),
                        proofread_result["changes_text"], proofread_result["notes_language"],
                    ),
                    Path(proofread_result["docx_name"]).stem, disabled=running,
                )
                st.download_button(
                    label=t("proofread.download_changes", filename=proofread_result["changes_name"]),
                    data=proofread_result["changes_text"].encode("utf-8"),
                    file_name=proofread_result["changes_name"],
                    mime="text/plain",
                    type="tertiary",
                    key="translate_proofread_download_changes",
                    on_click="ignore",
                )
    
        # The newest version of the translation, with the original beside it.
        latest = st.session_state.translate_proofread_result
        render_format_check(
            page_state, running, "format_after",
            lambda: latest["docx_bytes"] if latest is not None else st.session_state.translated_bytes,
            latest["docx_name"] if latest is not None else st.session_state.translated_name,
            second=st.session_state.translate_source_bytes,
        )

    # Translation errors land under the translate button and proofreading errors
    # under the proofread button: whichever section is last on the page.
    page_state.show_job_messages()

page_state.finish_job()
