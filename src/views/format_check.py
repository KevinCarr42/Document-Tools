from collections import namedtuple

import streamlit as st

from src.dmapps import DmAppsError, fetch_publication_metadata
from src.formatting.definitions import DefinitionRepository, load_workflow, top_level_stages
from src.formatting.editing import expanded
from src.formatting.report import confirm_choices, outcomes_from_records, pick, render_text, run_record
from src.i18n import get_lang, t
from src.repositories import AppSettingRepository, FormatRunRepository, WorkflowRepository
from src.subprocess_helpers import run_format
from src.views.format_report import render_report

# What the author page and the staff Format page share: which workflows a
# page offers, running one, and drawing its result.

LANGUAGES = ("en", "fr")

# definition has its includes expanded; version is the live version of the
# workflow itself, which is what a run record names.
OfferedWorkflow = namedtuple("OfferedWorkflow", ["slug", "definition", "layout", "lists", "version"])


# slug -> OfferedWorkflow for every published formatting workflow shown to one
# of the audiences, in the order set under "Order in lists".
def offered_workflows(db_path, audiences):
    definitions = DefinitionRepository(db_path)
    offered = {}
    for workflow in WorkflowRepository(db_path).list_active(task="format"):
        live = definitions.live("workflow", workflow.slug)
        if workflow.audience in audiences and live is not None:
            offered[workflow.slug] = OfferedWorkflow(workflow.slug, *load_workflow(db_path, workflow.slug), live.version)
    return offered


# Whether any of the chosen stages has an item that asks the model.
def has_ai_items(definition, stage_keys):
    return any(
        rule.get("mode") == "ai" and not rule.get("off")
        for stage in definition.get("stages") or []
        if stage.get("key") in stage_keys or stage.get("parent") in stage_keys
        for rule in stage.get("rules") or []
    )


# One tick box per stage, except the stages in leave_out. Returns the keys of
# the ticked stages.
def render_stage_choices(definition, key_prefix, disabled, leave_out=()):
    language = get_lang()
    return [
        key for key, name, on_by_default in top_level_stages(definition)
        if key not in leave_out
        and st.checkbox(pick(name, language), value=on_by_default, key=f"{key_prefix}_{key}", disabled=disabled)
    ]


# The stages that do nothing until a choice is made (which template, which
# language's number format): stage key -> the choice box. Such a stage is
# shown as its choice instead of a tick box, and runs when something is chosen.
def choice_stages(definition):
    top_level = {key for key, _, _ in top_level_stages(definition)}
    found = {}
    for item in definition.get("inputs") or []:
        stages = item.get("stages") or []
        if item.get("widget") == "choice" and len(stages) == 1 and stages[0] in top_level:
            found.setdefault(stages[0], []).append(item)
    return {stage: items[0] for stage, items in found.items() if len(items) == 1}


def _choice_label(labels, value):
    if value in LANGUAGES:
        return t(f"author.language_{value}")
    return labels.get(value, value)


# What the document was checked as (series, language), each in a box the
# user can correct. Returns the current selections, key -> value.
def render_confirmed(layout, lists, confirmed, key_prefix, disabled):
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


# Runs the workflow in a subprocess and writes the run to format_runs. app is
# "staff" or "author". Returns what the page keeps in session state. The
# document itself is never stored, and an author's run keeps what was found
# in it only when the setting allows.
# A "Check again" with the same document ID reuses the answer for a few
# minutes. A failed lookup is not kept, so the run tries again and reports it.
@st.cache_data(ttl=300, show_spinner=False)
def _publication_metadata(document_id):
    return fetch_publication_metadata(document_id)


def _cached_metadata(workflow, inputs):
    document_id = str((inputs or {}).get("document_id") or "").strip()
    if (workflow.definition.get("options") or {}).get("metadata_source") != "dmapps" or not document_id:
        return None
    try:
        return _publication_metadata(document_id)
    except DmAppsError:
        return None


def run_check(db_path, app, workflow, docx_bytes, name, stage_keys, apply_fixes, inputs, second=None, ai=False):
    checked_bytes, results = run_format(
        docx_bytes, name, workflow.slug, db_path,
        stage_keys=stage_keys, apply_fixes=apply_fixes, inputs=inputs, second=second,
        ai=ai, usage_id=st.session_state.get("usage_id"), metadata=_cached_metadata(workflow, inputs),
    )
    keep_findings = app != "author" or AppSettingRepository(db_path).get("author_runs_keep_findings") == "yes"
    run_id = FormatRunRepository(db_path).record(
        workflow.slug, workflow.version, app, stage_keys, name,
        run_record(results["records"], keep_findings),
        usage_id=st.session_state.get("usage_id"),
    )
    return {
        "slug": workflow.slug,
        "docx": checked_bytes,
        "records": results["records"],
        "confirmed": results["confirmed"],
        "selections": results["confirmed"],
        "metadata": results.get("metadata"),
        "run_id": run_id,
        "ticked": set(),
    }


# Draws what the document was checked as and the report, and keeps the run
# record's ticked items up to date. Returns (outcomes, ticked).
def render_result(db_path, workflow, result, key_prefix, disabled):
    outcomes = outcomes_from_records(workflow.definition, result["records"])
    # Kept on the result so the "Check again" button, drawn above on the next
    # run, sends what is selected here.
    result["selections"] = render_confirmed(workflow.layout, workflow.lists, result["confirmed"], key_prefix, disabled)
    if result["selections"] != result["confirmed"]:
        st.info(t("author.confirm_changed"))

    ticked = render_report(outcomes, key_prefix, workflow.definition)
    if ticked != result["ticked"]:
        FormatRunRepository(db_path).set_ticked(result["run_id"], ticked)
        result["ticked"] = ticked
    return outcomes, ticked


# The earlier runs made from this browser, newest first. The document of a
# run is never kept, so a reopened run is its report and its tick boxes.
def render_saved_runs(db_path, app, disabled):
    usage_id = st.session_state.get("usage_id")
    if not usage_id:
        return
    runs = {run.id: run for run in FormatRunRepository(db_path).recent_for(app, usage_id)}
    if not runs:
        return
    language = get_lang()
    definitions = DefinitionRepository(db_path)
    versions = {
        run.id: definitions.get_version("workflow", run.workflow_slug, run.workflow_version) for run in runs.values()
    }
    labels = {}
    for run in runs.values():
        version = versions[run.id]
        name = pick(version.body.get("name"), language) if version is not None else run.workflow_slug
        labels[run.id] = f"{run.created_at} UTC — {run.document_name or '?'} — {name}"
    with st.expander(t("format.saved_runs", count=len(runs))):
        st.caption(t("format.saved_runs_help"))
        run_id = st.selectbox(
            t("format.saved_runs_pick"),
            options=list(labels),
            index=None,
            format_func=lambda option: labels[option],
            key="format_saved_run",
            disabled=disabled,
        )
        if run_id is None:
            return
        run = runs[run_id]
        if versions[run_id] is None:
            st.info(t("format.saved_run_gone"))
            return
        definition = expanded(db_path, versions[run_id].body)
        outcomes = outcomes_from_records(definition, run.results["records"])
        saved_ticks = set(run.results.get("ticked") or [])
        key_prefix = f"format_saved_{run_id}"
        for rule_key in saved_ticks:
            st.session_state.setdefault(f"{key_prefix}_tick_{rule_key}", True)
        ticked = render_report(outcomes, key_prefix, definition)
        if ticked != saved_ticks:
            FormatRunRepository(db_path).set_ticked(run_id, ticked)
        report_name = f"{(run.document_name or 'document').rsplit('.', 1)[0]}_report.txt"
        st.download_button(
            label=t("format.download_report", filename=report_name),
            data=((run.document_name or "") + "\n" + render_text(definition, outcomes, language, ticked)).encode("utf-8"),
            file_name=report_name,
            mime="text/plain",
            type="tertiary",
            key=f"{key_prefix}_download",
            disabled=disabled,
        )
