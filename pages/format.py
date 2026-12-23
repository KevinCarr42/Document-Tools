from io import BytesIO
from pathlib import Path

import streamlit as st

from src.doc_finalizer import finalize_document_bytes
from src.doc_formatter import format_document_bytes
from src.doc_localizer import localize_document_bytes
from src.doc_styler import apply_format_spec_bytes, available_templates
from src.formatting.changes import text_changes
from src.formatting.comments import add_change_comments, add_comments, has_comments
from src.formatting.definitions import top_level_stages
from src.formatting.hand_set import clear_hand_set_bytes
from src.formatting.report import pick, render_text
from src.formatting.snapshot import body_texts
from src.i18n import get_lang, t
from src.page_state import PageState
from src.pipeline import Step, run_pipeline
from src.proofreader import DEFAULT_DB_PATH
from src import dmapps
from src.repositories import AppSettingRepository, CombinationRepository
from src.subprocess_helpers import run_shrink
from src.views import page_header
from src.views.apply_template import render_apply_template
from src.views.document_download import render_document_download
from src.views.document_info import show_document
from src.views.format_check import (
    can_run_together, choice_key, choice_stages, combination_parts, combined_workflow, has_ai_items, missing_help,
    offered_workflows, render_choice, render_fact_choices, render_result, render_saved_runs, render_stage_choices, run_check,
)

DB_PATH = str(DEFAULT_DB_PATH)
# The choice in the workflow box that is not a workflow: the page's own
# clean-up options.
CLEANUP = "cleanup"

_REPORT_LINES = [
    ("smart_tags", "format.report_smart_tags"),
    ("proof_errors", "format.report_proof_errors"),
    ("orphan_fields", "format.report_orphan_fields"),
    ("manual_colours", "format.report_manual_colours"),
    ("highlighting", "format.report_highlighting"),
    ("blank_run_formatting", "format.report_blank_runs"),
    ("merged_runs", "format.report_merged_runs"),
]

_LOCALIZE_REPORT_LINES = [
    ("numbers", "format.report_localize_numbers"),
    ("percent", "format.report_localize_percent"),
    ("punctuation", "format.report_localize_punctuation"),
]


def _render_format(summary, t):
    locations = summary["locations"]
    lines = [
        t("format.report_title"),
        "",
        t("format.report_paragraphs", count=summary["paragraphs_scanned"]),
        t(
            "format.report_locations",
            body=locations["body"],
            tables=locations["tables"],
            hf=locations["headers_footers"],
        ),
        "",
    ]
    fixes = summary["fixes"]
    if any(fixes.values()):
        for key, message in _REPORT_LINES:
            lines.append(t(message, count=fixes[key]))
    else:
        lines.append(t("format.report_no_changes"))
    return lines


def _render_spec(summary, t):
    return [
        t("format.report_spec_title"),
        t("format.report_spec_template", name=summary["template"]),
        t("format.report_spec_created", count=summary["styles_created"]),
        t("format.report_spec_updated", count=summary["styles_updated"]),
        t("format.report_spec_sections", count=summary["sections_adjusted"]),
    ]


def _render_hand_set(summary, t):
    return [t("format.report_hand_set_title"), t("format.report_hand_set", count=len(summary["places"]))]


def _render_localize(summary, t):
    lines = [
        t("format.report_localize_title"),
        t("format.report_localize_nodes", count=summary["text_nodes_scanned"]),
    ]
    fixes = summary["fixes"]
    if any(fixes.values()):
        for key, message in _LOCALIZE_REPORT_LINES:
            lines.append(t(message, count=fixes[key]))
    else:
        lines.append(t("format.report_localize_no_changes"))
    return lines


def _render_finalize(summary, t):
    lines = [
        t("format.report_finalize_title"),
        t("format.report_finalize_language", language=t(f"format.lang_name_{summary['language']}")),
        t("format.report_finalize_langs", count=summary["languages_set"]),
    ]
    if summary["fields_flagged"]:
        lines.append(t("format.report_finalize_fields"))
    return lines


def _render_report(results):
    sections = [step.render(summary, t) for step, summary in results]
    return "\n\n".join("\n".join(section) for section in sections) + "\n"


def _comment_cleanup(formatted_bytes, original_texts, summary_text, language):
    _, changes = text_changes(original_texts, body_texts(BytesIO(formatted_bytes)))
    return add_change_comments(formatted_bytes, changes, language, general=[summary_text.strip()])[0]


def _build_steps(format_template, clear_hand_set, localize_target):
    # format and finalize always run; spec, hand_set, and localize only when the UI
    # selects them. Order is fixed: format -> spec -> hand_set -> localize -> finalize.
    steps = [Step("format", format_document_bytes, _render_format)]
    if format_template != "off":
        steps.append(Step(
            "spec",
            lambda docx_bytes: apply_format_spec_bytes(docx_bytes, format_template),
            _render_spec,
        ))
    if clear_hand_set:
        steps.append(Step("hand_set", clear_hand_set_bytes, _render_hand_set))
    if localize_target != "off":
        steps.append(Step(
            "localize",
            lambda docx_bytes: localize_document_bytes(docx_bytes, localize_target),
            _render_localize,
        ))
    steps.append(Step("finalize", finalize_document_bytes, _render_finalize))
    return steps


def _render_cleanup(page_state, running):
    st.caption(t("format.caption"))
    
    reduce_images = st.toggle(t("format.reduce_images"), value=False, disabled=running)
    
    # Default matches the number_input's value below — keeps target_mb defined even
    # when the toggle is off, so the run-block read can't NameError if either side
    # of the conditional is touched later.
    target_mb = min(AppSettingRepository(str(DEFAULT_DB_PATH)).max_document_mb(), 100)
    if reduce_images:
        target_mb = st.number_input(
            t("shrink.target_label"),
            min_value=1,
            max_value=100,
            value=target_mb,
            step=1,
            disabled=running,
        )
    
    _templates = available_templates()
    _TEMPLATE_LABEL_KEYS = {
        "advisory_response_report": "format.template_advisory",
        "research_document": "format.template_research",
    }
    
    
    def _template_label(choice):
        if choice == "off":
            return t("format.template_off")
        label_key = _TEMPLATE_LABEL_KEYS.get(choice)
        # Fall back to the spec's own display name for any future templates.
        return t(label_key) if label_key else _templates[choice]
    
    
    format_template = st.radio(
        t("format.template_label"),
        options=["off", *_templates],
        format_func=_template_label,
        disabled=running,
    )
    
    clear_hand_set = st.checkbox(
        t("format.clear_hand_set"), help=t("format.clear_hand_set_help"), key="format_clear_hand_set", disabled=running,
    )
    
    _LOCALIZE_LABELS = {
        "off": "format.localize_off",
        "en": "format.localize_en",
        "fr": "format.localize_fr",
    }
    
    localize_target = st.radio(
        t("format.localize_label"),
        options=["off", "en", "fr"],
        format_func=lambda choice: t(_LOCALIZE_LABELS[choice]),
        horizontal=True,
        disabled=running,
    )
    
    uploaded = st.file_uploader(
        t("format.uploader"),
        type=["docx"],
        key="format_uploader",
        disabled=running,
    )
    
    page_state.reset_if_new_upload(uploaded, "formatted_file_id")
    
    if uploaded is not None:
        show_document(uploaded)
        
        if st.session_state.formatted_bytes is None:
            if st.button(t("format.button"), type="primary", disabled=running):
                page_state.start_job()
        
        if running:
            cleaned = None
            results = None
            target_bytes = int(target_mb) * 1024 * 1024 if reduce_images else None
            original_texts = body_texts(uploaded)
            with st.spinner(t("format.spinner"), show_time=True):
                try:
                    document_bytes = run_shrink(uploaded, uploaded.name, target_bytes=target_bytes) if reduce_images else uploaded.getvalue()
                    steps = _build_steps(format_template, clear_hand_set, localize_target)
                    cleaned, results = run_pipeline(document_bytes, steps)
                except Exception as e:
                    page_state.report("error", t("format.failed", error=str(e)))
            
            if cleaned is not None:
                stem = Path(uploaded.name).stem
                st.session_state.formatted_bytes = cleaned
                st.session_state.formatted_name = f"{stem}_formatted.docx"
                st.session_state.formatted_file_id = uploaded.file_id
                st.session_state.formatted_pipeline_results = results
                st.session_state.formatted_original_texts = original_texts
                st.session_state.pop("format_uploader", None)
            page_state.finish_job()
    
    page_state.show_job_messages()
    
    if st.session_state.formatted_bytes is not None:
        with st.container(border=True):
            st.success(t("format.complete"))
            page_state.show_job_time()
            language = get_lang()
            formatted_bytes = st.session_state.formatted_bytes
            original_texts = st.session_state.formatted_original_texts
            summary_text = _render_report(st.session_state.formatted_pipeline_results or [])
            render_document_download(
                "format_cleanup", formatted_bytes,
                lambda: _comment_cleanup(formatted_bytes, original_texts, summary_text, language),
                Path(st.session_state.formatted_name).stem, disabled=running,
            )
            if st.session_state.formatted_pipeline_results is not None:
                report_name = f"{Path(st.session_state.formatted_name).stem}_report.txt"
                st.download_button(
                    label=t("format.download_summary", filename=report_name),
                    data=_render_report(st.session_state.formatted_pipeline_results).encode("utf-8"),
                    file_name=report_name,
                    mime="text/plain",
                    type="tertiary",
                )


def _workflow_name(workflow, language):
    return pick(workflow.definition.get("name"), language)


# Other workflows that fit the same document can run in the same pass. Returns
# what to run: the chosen workflow, or it and the others combined, in the
# order of the list; None when the ones chosen don't fit together.
def _render_also_run(workflows, choice, running, language):
    workflow = workflows[choice]
    others = [
        slug for slug, other in workflows.items()
        if slug != choice and can_run_together([workflow, other])
    ]
    if not others:
        return workflow
    extra = st.multiselect(
        t("format.also_run"),
        options=others,
        format_func=lambda slug: _workflow_name(workflows[slug], language),
        help=t("format.also_run_help"),
        placeholder=t("format.also_run_placeholder"),
        key=f"format_also_{choice}",
        disabled=running,
    )
    if not extra:
        return workflow
    slugs = [slug for slug in workflows if slug == choice or slug in extra]
    if not can_run_together([workflows[slug] for slug in slugs]):
        st.warning(t("format.also_run_mixed"))
        return None
    _render_save_combination(slugs, running)
    return combined_workflow([workflows[slug] for slug in slugs])


# Saved combinations are shared: everyone sees them in the workflow list.
def _render_save_combination(slugs, running):
    with st.popover(t("format.save_combination"), icon=":material/bookmark_add:", disabled=running):
        st.caption(t("format.save_combination_caption"))
        with st.form("format_save_combination", border=False):
            name_en = st.text_input(t("fmt.wf.name_en"), key="format_combination_name_en")
            name_fr = st.text_input(t("fmt.wf.name_fr"), key="format_combination_name_fr")
            submitted = st.form_submit_button(t("format.save_combination_button"), type="primary")
    if not submitted:
        return
    if not (name_en.strip() or name_fr.strip()):
        st.error(t("fmt.new.need_a_name"))
        return
    combination_id = CombinationRepository(DB_PATH).add({"en": name_en.strip(), "fr": name_fr.strip()}, slugs)
    st.session_state["format_workflow_pending"] = f"combination:{combination_id}"
    st.session_state["format_combination_saved"] = True
    st.rerun()


def _render_combination(page_state, running, workflows, combination, language):
    if st.session_state.pop("format_combination_saved", False):
        st.success(t("format.combination_saved"))
    parts = combination_parts(combination, workflows)
    if parts is None:
        st.warning(t("format.combination_unavailable"))
        return
    st.caption(t("format.combination_runs", names=", ".join(_workflow_name(part, language) for part in parts)))
    _render_workflow(page_state, running, workflows, combined_workflow(parts, combination.name))


def _render_workflow(page_state, running, workflows, workflow):
    language = get_lang()
    definition = workflow.definition
    description = pick(definition.get("description"), language)
    if description:
        st.caption(description)
    facts, facts_chosen = render_fact_choices(workflow, "format", running)

    stage_prefix = f"format_stage_{workflow.slug}"
    folded = choice_stages(definition)
    stages = top_level_stages(definition)
    # The count in the heading is read from the boxes as they were last left.
    chosen_count = sum(
        1 for key, _, on_by_default in stages
        if (st.session_state.get(choice_key("format", workflow, folded[key]), "") != "" if key in folded
            else st.session_state.get(f"{stage_prefix}_{key}", on_by_default))
    )
    stages_heading = t("format.stages_count", label=t("format.stages_label"), chosen=chosen_count, total=len(stages))
    typed = {}
    # Collapsed unless a stage needs a choice, which the user should see.
    with st.expander(stages_heading, expanded=bool(folded)):
        def render_folded(stage_key):
            item = folded[stage_key]
            typed[item["key"]] = render_choice("format", workflow, item, running)

        stage_keys = render_stage_choices(definition, stage_prefix, running, folded, render_folded)
    stage_keys.extend(stage_key for stage_key, item in folded.items() if typed[item["key"]])
    st.markdown(f"**{t('format.options_label')}**")
    apply_fixes = st.checkbox(
        t("format.apply_fixes"),
        value=(definition.get("options") or {}).get("apply_fixes_default", True),
        help=t("format.apply_fixes_help"),
        disabled=running,
    )
    # What runs is the workflow, with the clean-up before it when a template is
    # applied. The boxes on the page stay those of the workflow.
    to_run, run_stage_keys, template_chosen, needs_template = workflow, stage_keys, {}, False
    if apply_fixes:
        parts = [workflow] if workflow.parts is None else [workflows[slug] for slug, _ in workflow.parts]
        to_run, run_stage_keys, template_chosen, needs_template = render_apply_template(
            DB_PATH, "format", workflows, workflow, parts, stage_keys, facts, running,
        )
    use_ai = False
    if has_ai_items(definition, stage_keys):
        use_ai = st.checkbox(
            t("format.use_ai"),
            value=True,
            help=t("format.use_ai_help"),
            key=f"format_use_ai_{workflow.slug}",
            disabled=running,
        )
    # Only what the ticked stages ask for is shown.
    folded_keys = {item["key"] for item in folded.values()}
    for item in definition.get("inputs") or []:
        if item["key"] in folded_keys:
            continue
        if item.get("stages") and not set(item["stages"]) & set(stage_keys):
            continue
        # The DM Apps document ID box appears once the DM Apps address is set up.
        if item.get("needs") == "dmapps" and not dmapps.is_configured():
            continue
        if item.get("widget") == "choice":
            typed[item["key"]] = render_choice("format", workflow, item, running)
        else:
            typed[item["key"]] = st.text_input(
                pick(item.get("label"), language),
                help=pick(item.get("help"), language) or None,
                key=f"format_input_{workflow.slug}_{item['key']}",
                disabled=running,
            ).strip()

    reduce_images = False
    target_mb = min(AppSettingRepository(DB_PATH).max_document_mb(), 100)
    if (definition.get("options") or {}).get("offer_reduce_images"):
        reduce_images = st.toggle(
            t("format.reduce_images"), value=False, key=f"format_reduce_{workflow.slug}", disabled=running,
        )
    if reduce_images:
        target_mb = st.number_input(
            t("shrink.target_label"),
            min_value=1,
            max_value=100,
            value=target_mb,
            step=1,
            key=f"format_reduce_target_{workflow.slug}",
            disabled=running,
        )

    uploaded = st.file_uploader(
        t("format.uploader"),
        type=["docx"],
        key="format_uploader",
        disabled=running,
    )
    second = None
    second_wanted = definition.get("second_document", "none")
    if second_wanted != "none":
        second = st.file_uploader(
            t("format.second_file"),
            type=["docx"],
            help=t("format.second_file_help"),
            key="format_second_uploader",
            disabled=running,
        )
    second_id = second.file_id if second is not None else None
    result = st.session_state.format_result
    if result is not None and (
            uploaded is None or result["file_id"] != uploaded.file_id or result["slug"] != to_run.slug
            or result.get("second_id") != second_id
    ):
        st.session_state.format_result = None
        result = None
    if uploaded is None:
        return

    show_document(uploaded)
    stem = Path(uploaded.name).stem

    also_missing = []
    if not stage_keys:
        also_missing.append(t("format.missing_stages"))
    if second_wanted == "required" and second is None:
        also_missing.append(t("format.missing_second"))
    if needs_template:
        also_missing.append(t("author.template_to_apply"))
    if st.button(
            t("format.check_button") if result is None else t("format.check_again"),
            type="primary",
            help=missing_help(workflow, facts, also_missing),
            disabled=(
                running or not stage_keys or not facts_chosen or needs_template
                or (second_wanted == "required" and second is None)
            ),
    ):
        inputs = dict(facts)
        inputs.update(typed)
        inputs.update(template_chosen)
        st.session_state.format_inputs = inputs
        page_state.start_job("check")

    if page_state.job_running("check"):
        checked = None
        inputs = {key: value for key, value in (st.session_state.format_inputs or {}).items() if value}
        with st.spinner(t("format.checking"), show_time=True):
            try:
                document_bytes = uploaded.getvalue()
                if reduce_images:
                    document_bytes = run_shrink(document_bytes, uploaded.name, target_bytes=int(target_mb) * 1024 * 1024)
                checked = run_check(
                    DB_PATH, "staff", to_run, document_bytes, uploaded.name,
                    run_stage_keys, apply_fixes, inputs,
                    second=second.getvalue() if second is not None else None,
                    ai=use_ai,
                )
            except Exception as e:
                page_state.report("error", t("format.failed", error=str(e)))
        if checked is not None:
            checked["file_id"] = uploaded.file_id
            checked["second_id"] = second_id
            checked["reduced"] = reduce_images
            st.session_state.format_result = checked
        page_state.finish_job()

    page_state.show_job_messages()

    if result is not None:
        st.divider()
        looked_up = result.get("metadata")
        if looked_up is not None and looked_up["status"] == "ok":
            st.caption(t("format.metadata_ok", document_id=looked_up["document_id"]))
        elif looked_up is not None:
            st.warning(t(f"format.metadata_{looked_up['status']}", document_id=looked_up["document_id"]))
        page_state.show_job_time("check")
        outcomes = render_result(to_run, result)

        st.divider()
        with st.container(border=True):
            corrected = result.get("reduced") or any(outcome.status == "fixed" for outcome in outcomes)
            unchanged = None
            if not corrected:
                unchanged = t("format.no_fixes" if result["apply_fixes"] else "format.fixes_off")
            render_document_download(
                "format", result["docx"],
                lambda: add_comments(result["docx"], outcomes, language)[0],
                f"{stem}_checked", has_comments(outcomes), unchanged, disabled=running,
            )
            st.download_button(
                label=t("format.download_report", filename=f"{stem}_report.txt"),
                data=(uploaded.name + "\n" + render_text(to_run.definition, outcomes, language)).encode("utf-8"),
                file_name=f"{stem}_report.txt",
                mime="text/plain",
                type="tertiary",
                key="format_download_report",
                disabled=running,
            )


_, col, _ = st.columns([1, 8, 1])
with col:
    page_header("format", "format", caption=False)
    page_state = PageState("format")
    page_state.init()
    running = page_state.job_running()

    # With no formatting workflow published, the page is its clean-up options
    # alone, as it was before workflows existed. Once the "cleanup" workflow
    # is published it takes the place of those options.
    workflows = offered_workflows(DB_PATH, ("staff", "both"))
    language = get_lang()
    choice = CLEANUP
    combinations = {}
    if workflows:
        combinations = {
            f"combination:{combination.id}": combination for combination in CombinationRepository(DB_PATH).list()
        }
        # The built-in clean-up options come first; a published "cleanup"
        # workflow takes its place in the order set in Settings. Saved
        # combinations come last.
        options = list(workflows) if CLEANUP in workflows else [CLEANUP, *workflows]
        options.extend(combinations)
        # A combination just saved is chosen once the list has its name.
        pending = st.session_state.pop("format_workflow_pending", None)
        if pending is not None:
            st.session_state["format_workflow"] = pending
        if st.session_state.get("format_workflow") not in options:
            st.session_state.pop("format_workflow", None)
        choice = st.selectbox(
            t("format.workflow_label"),
            options=options,
            format_func=lambda option: (
                _workflow_name(workflows[option], language) if option in workflows
                else f"{pick(combinations[option].name, language)} {t('format.combination_mark')}"
                if option in combinations
                else t("format.workflow_cleanup")
            ),
            key="format_workflow",
            disabled=running,
        )
    if choice in combinations:
        _render_combination(page_state, running, workflows, combinations[choice], language)
    elif choice not in workflows:
        _render_cleanup(page_state, running)
    else:
        workflow = _render_also_run(workflows, choice, running, language)
        if workflow is not None:
            _render_workflow(page_state, running, workflows, workflow)
    if workflows:
        render_saved_runs(DB_PATH, "staff", running)

page_state.finish_job()
