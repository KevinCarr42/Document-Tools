from pathlib import Path

import streamlit as st

from src.doc_finalizer import finalize_document_bytes
from src.doc_formatter import format_document_bytes
from src.doc_localizer import localize_document_bytes
from src.doc_styler import apply_format_spec_bytes, available_templates
from src.i18n import t
from src.page_state import PageState
from src.pipeline import Step, run_pipeline
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import AppSettingRepository
from src.subprocess_helpers import run_shrink
from src.utils import mb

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


def _build_steps(format_template, localize_target):
    # format and finalize always run; spec and localize only when the UI
    # selects them. Order is fixed: format -> spec -> localize -> finalize.
    steps = [Step("format", format_document_bytes, _render_format)]
    if format_template != "off":
        steps.append(Step(
            "spec",
            lambda docx_bytes: apply_format_spec_bytes(docx_bytes, format_template),
            _render_spec,
        ))
    if localize_target != "off":
        steps.append(Step(
            "localize",
            lambda docx_bytes: localize_document_bytes(docx_bytes, localize_target),
            _render_localize,
        ))
    steps.append(Step("finalize", finalize_document_bytes, _render_finalize))
    return steps


_, col, _ = st.columns([1, 8, 1])
with col:
    st.caption(t("format.caption"))
    
    page_state = PageState("format")
    page_state.init()
    running = page_state.job_running()
    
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
        label_visibility="collapsed",
        key="format_uploader",
        disabled=running,
    )
    
    page_state.reset_if_new_upload(uploaded, "formatted_file_id")
    
    if uploaded is not None:
        st.write(f"**{uploaded.name}** — {mb(uploaded.size)}")
        
        if st.session_state.formatted_bytes is None:
            if st.button(t("format.button"), type="primary", disabled=running):
                page_state.start_job()
        
        if running:
            cleaned = None
            results = None
            target_bytes = int(target_mb) * 1024 * 1024 if reduce_images else None
            with st.spinner(t("format.spinner")):
                try:
                    document_bytes = run_shrink(uploaded, uploaded.name, target_bytes=target_bytes) if reduce_images else uploaded.getvalue()
                    steps = _build_steps(format_template, localize_target)
                    cleaned, results = run_pipeline(document_bytes, steps)
                except Exception as e:
                    page_state.report("error", t("format.failed", error=str(e)))
            
            if cleaned is not None:
                stem = Path(uploaded.name).stem
                st.session_state.formatted_bytes = cleaned
                st.session_state.formatted_name = f"{stem}_formatted.docx"
                st.session_state.formatted_file_id = uploaded.file_id
                st.session_state.formatted_pipeline_results = results
                st.session_state.pop("format_uploader", None)
            page_state.finish_job()
    
    page_state.show_job_messages()
    
    if st.session_state.formatted_bytes is not None:
        st.success(t("format.complete"))
        st.download_button(
            label=t("common.download", filename=st.session_state.formatted_name),
            data=st.session_state.formatted_bytes,
            file_name=st.session_state.formatted_name,
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            type="tertiary",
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

page_state.finish_job()
