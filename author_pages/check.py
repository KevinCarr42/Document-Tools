import logging
from pathlib import Path

import streamlit as st

from src.formatting.comments import add_comments, has_comments
from src.formatting.definitions import ANY_DOCUMENT, DefinitionRepository, top_level_stages
from src.formatting.report import pick, render_text
from src.formatting.templates import template_labels
from src.i18n import get_lang, t
from src.page_state import PageState
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import AppSettingRepository, TemplateRepository
from src.subprocess_helpers import run_shrink
from src.utils import mb
from src.views import language_button
from src.views.document_download import DOCX_MIME, render_document_download
from src.views.document_info import show_document
from src.views.format_check import (
    choice_stages, combined_workflow, missing_help, offered_workflows, render_choice, render_fact_choices, render_result,
    render_stage_choices, run_check,
)

logger = logging.getLogger("doc_tools.author")

DB_PATH = str(DEFAULT_DB_PATH)


# The Word templates in use, for each kind of document that has a checklist.
def _render_templates(workflows, language):
    kinds = {}
    for workflow in workflows.values():
        kinds.setdefault(workflow.publication_type or "", workflow)
    in_use = {
        kind: [template for template in TemplateRepository(DB_PATH).list(kind) if template.active] for kind in kinds
    }
    if not any(in_use.values()):
        st.info(t("author.no_templates"))
        return
    st.write(t("author.templates_caption"))
    kind_names = {kind.slug: {"en": kind.name_en, "fr": kind.name_fr} for kind in DefinitionRepository(DB_PATH).list_publication_types()}
    for kind, templates in in_use.items():
        if not templates:
            continue
        labels = template_labels(kinds[kind].layout or {}, kinds[kind].lists, language)
        st.markdown(f"#### {pick(kind_names.get(kind), language) or kind}")
        by_name = {}
        for template in sorted(templates, key=lambda template: template.language):
            by_name.setdefault(labels.get(template.template_key, template.template_key), []).append(template)
        for name in sorted(by_name):
            with st.container(border=True):
                st.markdown(f"**{name}**")
                for template in by_name[name]:
                    st.download_button(
                        label=t(
                            "author.template_row",
                            language=t(f"author.language_{template.language}"), filename=template.filename,
                        ),
                        data=lambda template_id=template.id: _template_docx(template_id),
                        file_name=template.filename,
                        mime=DOCX_MIME,
                        type="tertiary",
                        icon=":material/download:",
                        key=f"author_template_{template.id}",
                        # A rerun would stop a check running in the other tab.
                        on_click="ignore",
                    )


# Read only when its button is clicked. Streamlit calls this from another
# thread, and a database connection only works in the thread that opened it.
def _template_docx(template_id):
    return TemplateRepository(DB_PATH).get_docx(template_id)


# The workflows for any document, such as the clean-up, can run before a
# checklist. Returns what to run, its stages, and what was chosen for them.
def _render_run_before(workflows, workflow, stage_keys, running, language):
    chosen = []
    for other in workflows.values():
        if other.publication_type == ANY_DOCUMENT and st.checkbox(
                pick(other.definition.get("name"), language),
                help=pick(other.definition.get("description"), language) or None,
                key=f"author_before_{other.slug}",
                disabled=running,
        ):
            chosen.append(other)
    if not chosen:
        return workflow, stage_keys, {}
    combined = combined_workflow([*chosen, workflow])
    folded = choice_stages(combined.definition)
    all_keys = []
    typed = {}
    for key, name, on_by_default in top_level_stages(combined.definition):
        if key.startswith(f"{workflow.slug}/"):
            continue
        if key in folded:
            item = folded[key]
            typed[item["key"]] = render_choice("author", combined, item, running)
            on_by_default = typed[item["key"]] != ""
        elif not on_by_default:
            on_by_default = st.checkbox(
                pick(name, language), key=f"author_before_{combined.slug}_{key}", disabled=running,
            )
        if on_by_default:
            all_keys.append(key)
    all_keys.extend(f"{workflow.slug}/{key}" for key in stage_keys)
    return combined, all_keys, typed


def _render_check(page_state, workflows, language, running):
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
    facts, facts_chosen = render_fact_choices(workflow, "author", running)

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
        show_document(uploaded)
        name = st.session_state.author_name
        stem = Path(name).stem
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
            page_state.show_job_time("shrink")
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

        folded = choice_stages(definition)
        typed = {}

        def render_folded(stage_key):
            item = folded[stage_key]
            typed[item["key"]] = render_choice("author", workflow, item, running)

        with st.expander(t("author.choose_sections"), expanded=bool(folded)):
            stage_keys = render_stage_choices(definition, f"author_stage_{slug}", running, folded, render_folded)
        stage_keys.extend(stage_key for stage_key, item in folded.items() if typed[item["key"]])
        # A workflow that only makes corrections, such as the clean-up, would do nothing without them.
        apply_fixes = True
        if any(rule.get("mode") != "fix" for stage in definition["stages"] for rule in stage.get("rules") or []):
            apply_fixes = st.checkbox(
                t("author.apply_fixes"),
                value=(definition.get("options") or {}).get("apply_fixes_default", True),
                help=t("author.apply_fixes_help"),
                disabled=running,
            )
        sections_chosen = bool(stage_keys)
        if apply_fixes and workflow.publication_type != ANY_DOCUMENT:
            workflow, stage_keys, typed_before = _render_run_before(workflows, workflow, stage_keys, running, language)
            definition = workflow.definition
            typed.update(typed_before)

        result = st.session_state.author_result
        if result is not None and result["slug"] != workflow.slug:
            result = None

        if st.button(
                t("author.check_button") if result is None else t("author.check_again"),
                type="primary",
                help=missing_help(workflow, facts, [] if sections_chosen else [t("author.missing_sections")]),
                disabled=running or not sections_chosen or not facts_chosen,
        ):
            st.session_state.author_inputs = {**facts, **typed}
            page_state.start_job("check")

        if page_state.job_running("shrink"):
            shrunk = None
            with st.spinner(t("author.shrinking"), show_time=True):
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
            with st.spinner(t("author.checking"), show_time=True):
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
            page_state.show_job_time("check")
            outcomes = render_result(workflow, result)

            st.divider()
            corrected = any(outcome.status == "fixed" for outcome in outcomes) or shrunk_bytes is not None
            unchanged = None
            if not corrected:
                unchanged = t("author.no_fixes" if result["apply_fixes"] else "author.fixes_off")
            render_document_download(
                "author", result["docx"],
                lambda: add_comments(result["docx"], outcomes, language)[0],
                f"{stem}_checked", has_comments(outcomes), unchanged, comments_default=True, disabled=running,
            )
            st.download_button(
                label=t("author.download_checklist", filename=f"{stem}_checklist.txt"),
                data=(name + "\n" + render_text(definition, outcomes, language)).encode("utf-8"),
                file_name=f"{stem}_checklist.txt",
                mime="text/plain",
                type="tertiary",
                key="author_download_checklist",
                disabled=running,
            )


_, col, _ = st.columns([1, 6, 1])
with col:
    language = get_lang()
    page_state = PageState("author")
    page_state.init()
    running = page_state.job_running()

    language_button(disabled=running)
    st.title(t("author.title"))

    # The checklists come before the workflows for any document.
    workflows = dict(sorted(
        offered_workflows(DB_PATH, ("author", "both")).items(),
        key=lambda offered: offered[1].publication_type == ANY_DOCUMENT,
    ))
    if not workflows:
        st.info(t("author.no_checklists"))
        st.stop()

    check_tab, templates_tab = st.tabs([
        f":material/fact_check: {t('author.tab_check')}", f":material/description: {t('author.tab_templates')}",
    ])
    # The templates come first in the script: a check running in the other tab
    # would otherwise keep them from being drawn.
    with templates_tab:
        _render_templates(workflows, language)
    with check_tab:
        st.write(t("author.intro"))
        _render_check(page_state, workflows, language, running)

page_state.finish_job()
