from pathlib import Path

import streamlit as st

from src.cost_display import show_cost_estimate, show_words_cost_estimate
from src.helpers import MODEL_MODES, REFINE_ESCALATION_MODEL, active_task_assignment, low_data_mode
from src.formatting.snapshot import body_texts
from src.i18n import t
from src.nlp import detect_language
from src.page_state import PageState
from src.proofread_comments import NO_CHANGES, comment_proofread, has_warnings
from src.proofreader import (
    DEFAULT_DB_PATH,
    REFINE_MAX_ITERATIONS,
    format_paragraph_numbers,
    instruction_terms,
    parse_paragraph_numbers,
    prompt_task_for,
    read_docx_paragraphs,
    select_refinement_paragraphs,
)
from src.repositories import TERM_REPOS, WorkflowRepository
from src.subprocess_helpers import run_proofread, run_refine
from src.views import page_header
from src.views.document_download import render_document_download
from src.views.document_info import document_language, show_document
from src.views.proofread_options import notes_language_choice, proofread_passes, proofread_progress

# "max" is the explicit escalation to REFINE_ESCALATION_MODEL; high is the default.
REFINE_MODES = ("high", "fast", "max")

# Table variables hold LaTeX, so a term pair from an instruction never belongs there.
GLOSSARY_CATEGORIES = ("technical", "acronym", "place", "species")


def _dedupe_key(workflow_slug, model_mode, notes_language, target, source):
    parts = [workflow_slug, model_mode, notes_language, target.file_id]
    if source is not None:
        parts.append(source.file_id)
    return "|".join(parts)


def _load_result_paragraphs(result):
    # Read once per document version; a refinement clears "paragraphs".
    if result["paragraphs"] is None:
        result["paragraphs"] = read_docx_paragraphs(result["docx_bytes"])
    if result["source_bytes"] is not None and result["source_paragraphs"] is None:
        result["source_paragraphs"] = read_docx_paragraphs(result["source_bytes"])


def _refine_model(mode, assignment):
    if mode == "max":
        return REFINE_ESCALATION_MODEL
    return assignment[f"{mode}_model"]


def _refine_mode_label(mode):
    if mode == "max":
        return t("proofread.refine.mode_max")
    return t(f"settings.models.mode.{mode}")


def _refine_selection(result, instruction, paragraph_text):
    # Returns (0-based paragraph indices, error message). Paragraph numbers the
    # user typed win over the instruction's quoted terms.
    paragraphs = result["paragraphs"]
    if paragraph_text.strip():
        try:
            indices = parse_paragraph_numbers(paragraph_text, len(paragraphs))
        except ValueError as error:
            return [], t("proofread.refine.bad_paragraphs", error=str(error))
    else:
        terms = instruction_terms(instruction)
        indices = select_refinement_paragraphs(paragraphs, result["source_paragraphs"], terms) if terms else []
    return [index for index in indices if paragraphs[index].strip()], None


def _glossary_pair(terms, result):
    # "Translate X as Y": X is in the source language, Y in the document's.
    if result["source_paragraphs"] is not None:
        source_is_english = detect_language("\n".join(result["source_paragraphs"])) == "en"
    else:
        source_is_english = detect_language("\n".join(result["paragraphs"])) == "fr"
    if source_is_english:
        return terms[0], terms[1]
    return terms[1], terms[0]


def _show_glossary_shortcut(terms, result, running):
    with st.expander(t("proofread.refine.glossary_heading"), icon=":material/book:"):
        st.caption(t("proofread.refine.glossary_caption"))
        en_default, fr_default = _glossary_pair(terms, result)
        pair_key = f"{en_default}|{fr_default}"
        category = st.selectbox(
            t("proofread.refine.glossary_category"),
            options=GLOSSARY_CATEGORIES,
            format_func=lambda c: t(f"settings.glossary.tab.{c}"),
            key="proofread_glossary_category",
            disabled=running,
        )
        en_term = st.text_input(
            t("proofread.refine.glossary_en"), value=en_default,
            key=f"proofread_glossary_en__{pair_key}", disabled=running,
        ).strip()
        fr_term = st.text_input(
            t("proofread.refine.glossary_fr"), value=fr_default,
            key=f"proofread_glossary_fr__{pair_key}", disabled=running,
        ).strip()
        terms_missing = not en_term or not fr_term
        if st.button(
                t("proofread.refine.glossary_add"), disabled=running or terms_missing,
                help=t("proofread.refine.glossary_need_both") if terms_missing else None,
        ):
            repo = TERM_REPOS[category](str(DEFAULT_DB_PATH))
            existing = [entry for entry in repo.search(en_term) if entry.en_term.lower() == en_term.lower()]
            if existing:
                st.warning(t("proofread.refine.glossary_exists", en=existing[0].en_term, fr=existing[0].fr_term))
            else:
                repo.add(en_term=en_term, fr_term=fr_term)
                st.success(t("proofread.refine.glossary_added", en=en_term, fr=fr_term))


_, col, _ = st.columns([1, 8, 1])
with col:
    page_header("proofread", "proofread")
    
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
    # Most proofreads compare a translation with its original.
    usual_slug = "translation" if "translation" in workflow_slugs else workflow_slugs[0]
    default_slug = st.session_state.get("proofread_workflow_slug", usual_slug)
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
        t("proofread.uploader_target") if selected_workflow.requires_source else t("proofread.uploader_document"),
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
    assignment = active_task_assignment(prompt_task, DEFAULT_DB_PATH)
    low_data = low_data_mode(DEFAULT_DB_PATH)
    
    
    # Low data mode runs every task on one model, so there is nothing to choose.
    model_mode = assignment["default_mode"]
    if not low_data:
        models_in_use = t("settings.models.models_in_use", fast=assignment["fast_model"], high=assignment["high_model"])
        model_mode = st.radio(
            t("proofread.model_mode_label"),
            options=MODEL_MODES,
            index=MODEL_MODES.index(assignment["default_mode"]),
            format_func=lambda mode: t(f"settings.models.mode.{mode}"),
            horizontal=True,
            help=f"{t('proofread.model_mode_help')}\n\n{models_in_use}",
            key=f"proofread_model_mode__{prompt_task}",
            disabled=running,
        )

    max_iterations = proofread_passes("proofread_iterations", low_data, running)
    
    if target is not None:
        show_document(target)
        if source is not None:
            show_document(source)

        notes_language = notes_language_choice(
            "proofread_notes_language", document_language(source if source is not None else target), running,
        )
        current_key = _dedupe_key(selected_slug, model_mode, notes_language, target, source)
        
        result = st.session_state.proofread_result
        if result is not None and result.get("dedupe_key") != current_key:
            st.session_state.proofread_result = None
            result = None
        
        if result is None:
            show_cost_estimate("proofread", assignment, model_mode, target, int(max_iterations))
        
        source_missing = selected_workflow.requires_source and source is None
        if source_missing:
            st.info(t("proofread.source_required"))
        
        if result is None and not source_missing:
            if st.button(t("proofread.button"), type="primary", disabled=running):
                page_state.start_job()
        
        if page_state.job_running("run") and not source_missing:
            progress, _on_chunk = proofread_progress()
            # Kept with the result so a refinement can show the model the source.
            source_bytes = source.getvalue() if source is not None else None
            # Read now, since the run frees the upload: what changed is told
            # from these when the document is downloaded with comments.
            original_texts = body_texts(target)
            with st.spinner(t("proofread.spinner"), show_time=True):
                try:
                    docx_bytes, changes_text = run_proofread(
                        target_source=target,
                        workflow_slug=selected_slug,
                        source_source=source_bytes,
                        target_filename=target.name,
                        max_iterations=int(max_iterations),
                        progress_callback=_on_chunk,
                        model_mode=model_mode,
                        notes_language=notes_language,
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
                    "notes_language": notes_language,
                    "dedupe_key": current_key,
                    "workflow_slug": selected_slug,
                    "prompt_task": prompt_task,
                    "source_bytes": source_bytes,
                    "original_texts": original_texts,
                    "paragraphs": None,
                    "source_paragraphs": None,
                    "previous": None,
                }
                st.session_state.pop("proofread_target_uploader", None)
                st.session_state.pop("proofread_source_uploader", None)
            page_state.finish_job()
    
    page_state.show_job_messages()
    
    if st.session_state.proofread_result is not None:
        result = st.session_state.proofread_result
        with st.container(border=True):
            st.success(t("proofread.complete"))
            page_state.show_job_time()
            if has_warnings(result["changes_text"]):
                st.warning(t("proofread.skipped_warnings"))
            elif result["changes_text"].strip() in NO_CHANGES:
                st.info(t("proofread.no_changes"))
            notes_language = result["notes_language"]
            docx_bytes = result["docx_bytes"]
            changes_text = result["changes_text"]
            render_document_download(
                "proofread", docx_bytes,
                lambda: comment_proofread(docx_bytes, result["original_texts"], changes_text, notes_language),
                Path(result["docx_name"]).stem, disabled=running,
            )
            st.download_button(
                label=t("proofread.download_changes", filename=result["changes_name"]),
                data=result["changes_text"].encode("utf-8"),
                file_name=result["changes_name"],
                mime="text/plain",
                type="tertiary",
            )

        st.divider()
        st.markdown(f"#### {t('proofread.refine.heading')}")
        st.caption(t("proofread.refine.caption"))
        _load_result_paragraphs(result)
        refine_assignment = active_task_assignment(result["prompt_task"], DEFAULT_DB_PATH)
        # Low data mode drops the escalation and runs a single pass (see refine_cli).
        refine_modes = REFINE_MODES
        refine_passes = REFINE_MAX_ITERATIONS
        if low_data:
            refine_modes = tuple(mode for mode in REFINE_MODES if mode != "max")
            refine_passes = 1
            if st.session_state.get("proofread_refine_mode") == "max":
                st.session_state["proofread_refine_mode"] = refine_modes[0]

        instruction = st.text_area(
            t("proofread.refine.instruction_label"),
            placeholder=t("proofread.refine.instruction_placeholder"),
            key="proofread_refine_instruction",
            disabled=running,
        )
        paragraph_text = st.text_input(
            t("proofread.refine.paragraphs_label"),
            help=t("proofread.refine.paragraphs_help"),
            key="proofread_refine_paragraphs",
            disabled=running,
        )
        refine_mode = refine_modes[0]
        if not low_data:
            refine_models_in_use = t(
                "proofread.refine.models_in_use",
                fast=refine_assignment["fast_model"], high=refine_assignment["high_model"], max=REFINE_ESCALATION_MODEL,
            )
            refine_mode = st.radio(
                t("proofread.model_mode_label"),
                options=refine_modes,
                format_func=_refine_mode_label,
                horizontal=True,
                help=f"{t('proofread.refine.mode_help')}\n\n{refine_models_in_use}",
                key="proofread_refine_mode",
                disabled=running,
            )

        terms = instruction_terms(instruction)
        refine_indices, selection_error = _refine_selection(result, instruction, paragraph_text)
        if selection_error is not None:
            st.error(selection_error)
        elif instruction.strip() and not refine_indices:
            st.info(t("proofread.refine.no_matches" if terms else "proofread.refine.need_terms"))
        elif not instruction.strip() and refine_indices:
            st.info(t("proofread.refine.need_instruction"))
        elif refine_indices:
            st.caption(t(
                "proofread.refine.selected",
                count=len(refine_indices), paragraphs=format_paragraph_numbers(refine_indices),
            ))
            refine_words = sum(len(result["paragraphs"][index].split()) for index in refine_indices)
            models_by_label = {
                _refine_mode_label(mode): _refine_model(mode, refine_assignment)
                for mode in refine_modes
            }
            show_words_cost_estimate(
                "proofread", models_by_label, _refine_mode_label(refine_mode),
                refine_words, refine_passes,
            )
            if st.button(t("proofread.refine.button"), type="primary", disabled=running):
                page_state.start_job("refine")

        if len(terms) == 2:
            _show_glossary_shortcut(terms, result, running)

        if result["previous"] is not None:
            if st.button(t("proofread.refine.undo"), icon=":material/undo:", type="tertiary", disabled=running):
                result.update(result["previous"])
                result["previous"] = None
                result["paragraphs"] = None
                st.rerun()

        if page_state.job_running("refine") and refine_indices and instruction.strip():
            refine_progress = st.progress(0.0, text=t("proofread.refine.spinner"))


            def _on_batch(done, total):
                refine_progress.progress(done / total, text=t("proofread.refine.progress", done=done, total=total))


            if refine_mode == "max":
                refine_model_name, refine_model_mode = REFINE_ESCALATION_MODEL, None
            else:
                refine_model_name, refine_model_mode = None, refine_mode
            refined_bytes = None
            with st.spinner(t("proofread.refine.spinner"), show_time=True):
                try:
                    refined_bytes, refine_text = run_refine(
                        target_bytes=result["docx_bytes"],
                        workflow_slug=result["workflow_slug"],
                        instruction=instruction.strip(),
                        paragraph_numbers=format_paragraph_numbers(refine_indices),
                        source_bytes=result["source_bytes"],
                        progress_callback=_on_batch,
                        model_mode=refine_model_mode,
                        model_name=refine_model_name,
                        notes_language=result["notes_language"],
                        usage_id=st.session_state.get("usage_id"),
                    )
                except Exception as e:
                    page_state.report("error", t("proofread.refine.error", error=str(e)))
            refine_progress.empty()

            if refined_bytes is not None:
                result["previous"] = {"docx_bytes": result["docx_bytes"], "changes_text": result["changes_text"]}
                result["docx_bytes"] = refined_bytes
                result["changes_text"] = result["changes_text"].rstrip("\n") + "\n\n" + refine_text
                result["paragraphs"] = None
                if refine_text.rstrip().endswith(NO_CHANGES):
                    page_state.report("info", t("proofread.refine.no_changes"))
                else:
                    page_state.report("success", t("proofread.refine.complete"))
            page_state.finish_job()

        if result["previous"] is not None:
            page_state.show_job_time("refine")

page_state.finish_job()
