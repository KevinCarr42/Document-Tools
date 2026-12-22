from pathlib import Path

import streamlit as st

from src.formatting.definitions import top_level_stages
from src.formatting.report import pick, render_text
from src.i18n import get_lang, t
from src.proofreader import DEFAULT_DB_PATH
from src.views.format_check import missing_help, offered_workflows, render_fact_choices, render_result, run_check

# The formatting checks offered on the Translate page: one on the upload
# before it is translated, and one on the translation with the original
# beside it. Both only report; fixes are made on the Format page.

DB_PATH = str(DEFAULT_DB_PATH)
# The built-in clean-up changes the document, which a report-only check can't.
_NOT_OFFERED = ("cleanup",)


# "before" offers the workflows that need one document, "after" those that
# compare two.
def _workflows(job):
    offered = offered_workflows(DB_PATH, ("staff", "both"))
    wanted = {}
    for slug, workflow in offered.items():
        compares = workflow.definition.get("second_document", "none") != "none"
        if slug not in _NOT_OFFERED and compares == (job == "format_after"):
            wanted[slug] = workflow
    return wanted


# job is "format_before" or "format_after"; its result is kept in
# st.session_state["translate_<job>"]. read_document returns the document's
# bytes and is only called when a check runs; second is the other-language
# document.
def render_format_check(page_state, running, job, read_document, name, second=None):
    workflows = _workflows(job)
    if not workflows:
        return
    language = get_lang()
    state_key = f"translate_{job}"
    result = st.session_state.get(state_key)
    with st.expander(t(f"translate.{job}"), expanded=result is not None or page_state.job_running(job)):
        st.caption(t(f"translate.{job}_help"))
        labels = {slug: pick(workflow.definition.get("name"), language) for slug, workflow in workflows.items()}
        slug = st.selectbox(
            t("format.workflow_label"),
            options=list(labels),
            format_func=lambda option: labels[option],
            key=f"translate_{job}_workflow",
            disabled=running,
        )
        workflow = workflows[slug]
        facts, facts_chosen = render_fact_choices(workflow, f"translate_{job}", running)
        if result is not None and result["slug"] != slug:
            result = None
        if st.button(
                t("format.check_button") if result is None else t("format.check_again"),
                key=f"translate_{job}_button",
                help=missing_help(workflow, facts),
                disabled=running or not facts_chosen,
        ):
            st.session_state[f"translate_{job}_inputs"] = dict(facts)
            page_state.start_job(job)

        if page_state.job_running(job):
            checked = None
            stage_keys = [key for key, _, on_by_default in top_level_stages(workflow.definition) if on_by_default]
            inputs = {key: value for key, value in (st.session_state.get(f"translate_{job}_inputs") or {}).items() if value}
            with st.spinner(t("format.checking"), show_time=True):
                try:
                    checked = run_check(
                        DB_PATH, "staff", workflow, read_document(), name, stage_keys, False, inputs, second=second,
                    )
                except Exception as error:
                    page_state.report("error", t("format.failed", error=str(error)))
            if checked is not None:
                st.session_state[state_key] = checked
            page_state.finish_job()

        if result is not None:
            page_state.show_job_time(job)
            outcomes = render_result(workflow, result)
            report_name = f"{Path(name).stem}_report.txt"
            st.download_button(
                label=t("format.download_report", filename=report_name),
                data=(name + "\n" + render_text(workflow.definition, outcomes, language)).encode("utf-8"),
                file_name=report_name,
                mime="text/plain",
                type="tertiary",
                key=f"translate_{job}_download",
                # A rerun would stop a job started elsewhere on the page.
                on_click="ignore",
                disabled=running,
            )
