import logging
from pathlib import Path

import streamlit as st

from src.formatting.report import pick, render_text
from src.i18n import get_lang, t, toggle_lang
from src.page_state import PageState
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import AppSettingRepository
from src.subprocess_helpers import run_shrink
from src.utils import mb
from src.views.format_check import offered_workflows, render_result, render_stage_choices, run_check

logger = logging.getLogger("doc_tools.author")

DB_PATH = str(DEFAULT_DB_PATH)
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_, col, _ = st.columns([1, 6, 1])
with col:
    language = get_lang()
    page_state = PageState("author")
    page_state.init()
    running = page_state.job_running()

    title_column, language_column = st.columns([5, 1], vertical_alignment="bottom")
    with title_column:
        st.title(t("author.title"))
    with language_column:
        if st.button(t("lang.toggle_label"), key="author_lang_toggle", disabled=running):
            toggle_lang()
            st.rerun()
    st.write(t("author.intro"))

    workflows = offered_workflows(DB_PATH, ("author", "both"))
    if not workflows:
        st.info(t("author.no_checklists"))
        st.stop()

    slug = st.selectbox(
        t("author.checklist_label"),
        options=list(workflows),
        format_func=lambda option: pick(workflows[option].definition.get("name"), language),
        key="author_workflow",
        disabled=running,
    )
    workflow = workflows[slug]
    definition = workflow.definition
    description = pick(definition.get("description"), language)
    if description:
        st.caption(description)

    uploaded = st.file_uploader(
        t("author.uploader"),
        type=["docx"],
        key="author_uploader",
        disabled=running,
    )
    if uploaded is None:
        st.caption(t("author.large_files"))
    if uploaded is None and st.session_state.author_file_id is not None:
        page_state.reset()
    if uploaded is not None and st.session_state.author_file_id != uploaded.file_id:
        page_state.reset()
        st.session_state.author_file_id = uploaded.file_id
        st.session_state.author_name = uploaded.name
        st.session_state.author_original_size = uploaded.size

    if uploaded is not None:
        name = st.session_state.author_name
        stem = Path(name).stem
        key_prefix = f"author_{uploaded.file_id}"
        original_size = st.session_state.author_original_size
        shrunk_bytes = st.session_state.author_shrunk_bytes
        limit_mb = AppSettingRepository(DB_PATH).max_document_mb()
        limit_bytes = limit_mb * 1024 * 1024

        # The size limit is only mentioned when the document is over it.
        if shrunk_bytes is not None:
            sizes = {"before": mb(original_size), "after": mb(len(shrunk_bytes)), "limit": limit_mb}
            if len(shrunk_bytes) > limit_bytes:
                st.warning(t("author.still_too_large", **sizes))
            else:
                st.success(t("author.shrunk", **sizes))
            st.download_button(
                label=t("common.download", filename=f"{stem}_smaller.docx"),
                data=shrunk_bytes,
                file_name=f"{stem}_smaller.docx",
                mime=DOCX_MIME,
                type="tertiary",
                key="author_download_smaller",
                disabled=running,
            )
        elif original_size > limit_bytes:
            st.warning(t("author.too_large", size=mb(original_size), limit=limit_mb))
            if st.button(t("author.shrink_button"), disabled=running):
                page_state.start_job("shrink")

        with st.expander(t("author.choose_sections")):
            stage_keys = render_stage_choices(definition, f"author_stage_{slug}", running)
        apply_fixes = st.checkbox(
            t("author.apply_fixes"),
            value=(definition.get("options") or {}).get("apply_fixes_default", True),
            help=t("author.apply_fixes_help"),
            disabled=running,
        )

        result = st.session_state.author_result
        if result is not None and result["slug"] != slug:
            result = None

        if st.button(
                t("author.check_button") if result is None else t("author.check_again"),
                type="primary",
                disabled=running or not stage_keys,
        ):
            st.session_state.author_inputs = dict(result["selections"]) if result is not None else {}
            page_state.start_job("check")

        if page_state.job_running("shrink"):
            shrunk = None
            with st.spinner(t("author.shrinking")):
                try:
                    shrunk = run_shrink(uploaded.getvalue(), name, target_bytes=limit_bytes)
                except Exception as error:
                    logger.error("author shrink failed: %s", error)
                    page_state.report("error", t("author.failed"))
            if shrunk is not None:
                st.session_state.author_shrunk_bytes = shrunk
                st.session_state.author_result = None
            page_state.finish_job()

        if page_state.job_running("check"):
            checked = None
            inputs = {key: value for key, value in (st.session_state.author_inputs or {}).items() if value}
            with st.spinner(t("author.checking")):
                try:
                    checked = run_check(
                        DB_PATH, "author", workflow,
                        shrunk_bytes if shrunk_bytes is not None else uploaded.getvalue(),
                        name, stage_keys, apply_fixes, inputs,
                        ai=AppSettingRepository(DB_PATH).get("author_ai_checks") == "yes",
                    )
                except Exception as error:
                    logger.error("author check failed: %s", error)
                    page_state.report("error", t("author.failed"))
            if checked is not None:
                st.session_state.author_result = checked
            page_state.finish_job()

        page_state.show_job_messages()

        if result is not None:
            st.divider()
            outcomes, ticked = render_result(DB_PATH, workflow, result, key_prefix, running)

            st.divider()
            if any(outcome.status == "fixed" for outcome in outcomes) or shrunk_bytes is not None:
                st.download_button(
                    label=t("author.download_document", filename=f"{stem}_checked.docx"),
                    data=result["docx"],
                    file_name=f"{stem}_checked.docx",
                    mime=DOCX_MIME,
                    type="tertiary",
                    key="author_download_document",
                    disabled=running,
                )
            st.download_button(
                label=t("author.download_checklist", filename=f"{stem}_checklist.txt"),
                data=(name + "\n" + render_text(definition, outcomes, language, ticked)).encode("utf-8"),
                file_name=f"{stem}_checklist.txt",
                mime="text/plain",
                type="tertiary",
                key="author_download_checklist",
                disabled=running,
            )

page_state.finish_job()
