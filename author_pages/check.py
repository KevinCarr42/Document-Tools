import logging
from pathlib import Path

import streamlit as st

from src.formatting.definitions import DefinitionRepository, load_workflow
from src.formatting.report import confirm_choices, outcomes_from_records, pick, render_text
from src.i18n import get_lang, t, toggle_lang
from src.page_state import PageState
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import AppSettingRepository, WorkflowRepository
from src.subprocess_helpers import run_format, run_shrink
from src.utils import mb
from src.views.format_report import render_report

logger = logging.getLogger("doc_tools.author")

DB_PATH = str(DEFAULT_DB_PATH)
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LANGUAGES = ("en", "fr")


# slug -> (definition, layout, lists) for every published workflow offered to authors.
def _author_workflows():
    definitions = DefinitionRepository(DB_PATH)
    workflows = {}
    for workflow in WorkflowRepository(DB_PATH).list_active(task="format"):
        if workflow.audience in ("author", "both") and definitions.live("workflow", workflow.slug) is not None:
            workflows[workflow.slug] = load_workflow(DB_PATH, workflow.slug)
    return workflows


def _choice_label(labels, value):
    if value in LANGUAGES:
        return t(f"author.language_{value}")
    return labels.get(value, value)


# What the document was checked as (series, language), each in a box the
# author can correct. Returns the current selections, key -> value.
def _render_confirmed(layout, lists, confirmed, key_prefix, disabled):
    facts = [fact for fact in layout.get("facts") or [] if fact.get("confirm") and fact.get("key") in confirmed]
    if not facts:
        return {}
    language = get_lang()
    if any(confirmed[fact["key"]] is None for fact in facts):
        st.warning(t("author.confirm_missing"))
    else:
        st.caption(t("author.confirm_caption"))
    selections = {}
    for fact, column in zip(facts, st.columns(len(facts))):
        labels = dict(confirm_choices(fact, lists, language))
        options = list(labels)
        detected = confirmed[fact["key"]]
        with column:
            selections[fact["key"]] = st.selectbox(
                pick(fact.get("name"), language) or fact["key"],
                options=options,
                index=options.index(detected) if detected in options else None,
                format_func=lambda value, labels=labels: _choice_label(labels, value),
                placeholder=t("author.confirm_placeholder"),
                key=f"{key_prefix}_confirm_{fact['key']}",
                disabled=disabled,
            )
    return selections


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

    workflows = _author_workflows()
    if not workflows:
        st.info(t("author.no_checklists"))
        st.stop()

    slug = st.selectbox(
        t("author.checklist_label"),
        options=list(workflows),
        format_func=lambda option: pick(workflows[option][0].get("name"), language),
        key="author_workflow",
        disabled=running,
    )
    definition, layout, lists = workflows[slug]
    description = pick(definition.get("description"), language)
    if description:
        st.caption(description)

    uploaded = st.file_uploader(
        t("author.uploader"),
        type=["docx"],
        key="author_uploader",
        disabled=running,
    )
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
            stage_keys = [
                stage["key"] for stage in definition.get("stages") or []
                if st.checkbox(
                    pick(stage.get("name"), language),
                    value=stage.get("on_by_default", True),
                    key=f"author_stage_{slug}_{stage['key']}",
                    disabled=running,
                )
            ]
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
            results = None
            inputs = {key: value for key, value in (st.session_state.author_inputs or {}).items() if value}
            with st.spinner(t("author.checking")):
                try:
                    checked_bytes, results = run_format(
                        shrunk_bytes if shrunk_bytes is not None else uploaded.getvalue(),
                        name, slug, DB_PATH,
                        stage_keys=stage_keys, apply_fixes=apply_fixes, inputs=inputs,
                    )
                except Exception as error:
                    logger.error("author check failed: %s", error)
                    page_state.report("error", t("author.failed"))
            if results is not None:
                st.session_state.author_result = {
                    "slug": slug,
                    "docx": checked_bytes,
                    "records": results["records"],
                    "confirmed": results["confirmed"],
                    "selections": results["confirmed"],
                }
            page_state.finish_job()

        page_state.show_job_messages()

        if result is not None:
            st.divider()
            outcomes = outcomes_from_records(definition, result["records"])
            # Kept on the result so the "Check again" button, drawn above on
            # the next run, sends what is selected here.
            result["selections"] = _render_confirmed(layout, lists, result["confirmed"], key_prefix, running)
            if result["selections"] != result["confirmed"]:
                st.info(t("author.confirm_changed"))

            ticked = render_report(outcomes, key_prefix)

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
