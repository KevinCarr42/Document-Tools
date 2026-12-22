from collections import namedtuple

import streamlit as st

from src.dmapps import DmAppsError, fetch_publication_metadata
from src.formatting.definitions import (
    ANY_DOCUMENT, DefinitionRepository, combine_workflows, load_workflow, top_level_stages, with_own_choices,
)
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
# workflow itself, which is what a run record names. parts is set for
# workflows run together: [(slug, version)] in the order they run, and
# filed_under is the one whose kind of document they all check.
OfferedWorkflow = namedtuple(
    "OfferedWorkflow", ["slug", "definition", "layout", "lists", "version", "publication_type", "parts", "filed_under"],
    defaults=(None, None, None),
)


# slug -> OfferedWorkflow for every published formatting workflow shown to one
# of the audiences, in the order set under "Order in lists".
def offered_workflows(db_path, audiences):
    definitions = DefinitionRepository(db_path)
    offered = {}
    for workflow in WorkflowRepository(db_path).list_active(task="format"):
        live = definitions.live("workflow", workflow.slug)
        if workflow.audience in audiences and live is not None:
            offered[workflow.slug] = OfferedWorkflow(
                workflow.slug, *load_workflow(db_path, workflow.slug), live.version, workflow.publication_type,
            )
    return offered


# Several offered workflows run as one, in the order given. name, when given,
# is a saved combination's name. The kind of document comes from the first
# workflow that has a particular one; a workflow for any document adds only
# the choices its own items use.
def combined_workflow(parts, name=None):
    main = next((part for part in parts if part.publication_type != ANY_DOCUMENT), parts[0])
    layout = main.layout
    bodies = []
    for part in parts:
        body = part.definition
        if part.publication_type == ANY_DOCUMENT and part is not main:
            body, facts = with_own_choices(part.slug, body, part.layout)
            layout = dict(layout, facts=(layout.get("facts") or []) + facts)
        bodies.append((part.slug, body))
    definition = combine_workflows(bodies)
    if name:
        definition["name"] = name
    return OfferedWorkflow(
        "+".join(part.slug for part in parts), definition, layout, main.lists, 0,
        main.publication_type, [(part.slug, part.version) for part in parts], main.slug,
    )


# Workflows can run together when they check the same kind of document. One for
# any document, such as the clean-up, goes with all of them.
def can_run_together(parts):
    return len({part.publication_type for part in parts} - {ANY_DOCUMENT}) <= 1


# The workflows of a saved combination, from those on offer, or None. A
# combination can only run when every one of its workflows is offered and they
# can run together.
def combination_parts(combination, offered):
    if any(slug not in offered for slug in combination.workflows):
        return None
    parts = [offered[slug] for slug in combination.workflows]
    if not can_run_together(parts):
        return None
    return parts


# The bundle a combined run takes in place of a stored workflow. It is filed
# under a workflow of the kind of document they all check, so the run reads
# the templates of that kind.
def _combined_bundle(workflow):
    return {
        "workflows": [{
            "slug": workflow.filed_under, "body": workflow.definition, "publication_type": workflow.publication_type,
        }],
        "publication_types": [{"slug": workflow.publication_type, "body": workflow.layout}],
        "reference_lists": [{"slug": slug, "body": body} for slug, body in workflow.lists.items()],
    }


# Whether any of the chosen stages has an item that asks the model.
def has_ai_items(definition, stage_keys):
    return any(
        rule.get("mode") == "ai" and not rule.get("off")
        for stage in definition.get("stages") or []
        if stage.get("key") in stage_keys or stage.get("parent") in stage_keys
        for rule in stage.get("rules") or []
    )


# One tick box per stage. The stages in choices (see choice_stages) are drawn
# by render_choice(stage key) instead, after the tick boxes of their workflow.
# Returns the keys of the ticked stages. For workflows run together, each
# workflow's stages come under its name.
def render_stage_choices(definition, key_prefix, disabled, choices=(), render_choice=None):
    language = get_lang()
    workflow_names = {
        stage.get("parent") or stage.get("key"): stage.get("workflow_name") for stage in definition.get("stages") or []
    }
    shown_name = None
    chosen = []
    waiting = []
    for key, name, on_by_default in top_level_stages(definition):
        if workflow_names.get(key) and workflow_names[key] != shown_name:
            for waiting_key in waiting:
                render_choice(waiting_key)
            waiting = []
            shown_name = workflow_names[key]
            st.markdown(f"**{pick(shown_name, language)}**")
        if key in choices:
            waiting.append(key)
            continue
        if st.checkbox(pick(name, language), value=on_by_default, key=f"{key_prefix}_{key}", disabled=disabled):
            chosen.append(key)
    for waiting_key in waiting:
        render_choice(waiting_key)
    return chosen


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


def choice_key(key_prefix, workflow, item):
    return f"{key_prefix}_input_{workflow.slug}_{item['key']}"


# Returns the chosen value, or "" for the choice that changes nothing.
def render_choice(key_prefix, workflow, item, disabled):
    language = get_lang()
    choice_labels = {"": pick(item.get("empty_label"), language)}
    for choice in item.get("choices") or []:
        choice_labels[choice["value"]] = pick(choice.get("label"), language)
    return st.radio(
        pick(item.get("label"), language),
        options=list(choice_labels),
        format_func=lambda value: choice_labels[value],
        help=pick(item.get("help"), language) or None,
        key=choice_key(key_prefix, workflow, item),
        disabled=disabled,
    )


def _choice_label(labels, value):
    if value in LANGUAGES:
        return t(f"author.language_{value}")
    return labels.get(value, value)


# What kind of document this is (series, language), chosen by the user before
# the check rather than guessed from the file. Returns (selections, whether
# everything is chosen); selections are key -> value, and the check takes them
# as inputs, which win over what it reads from the document. The boxes belong
# to the kind of document, so a choice stays when the user switches between
# workflows for it or adds one to run alongside.
def render_fact_choices(workflow, key_prefix, disabled):
    facts = [fact for fact in (workflow.layout or {}).get("facts") or [] if fact.get("confirm")]
    if not facts:
        return {}, True
    language = get_lang()
    st.caption(t("format.facts_caption"))
    selections = {}
    for fact, column in zip(facts, st.columns(len(facts))):
        labels = dict(confirm_choices(fact, workflow.lists, language))
        with column:
            selections[fact["key"]] = st.selectbox(
                pick(fact.get("name"), language) or fact["key"],
                options=list(labels),
                index=None,
                format_func=lambda value, labels=labels: _choice_label(labels, value),
                placeholder=t("author.confirm_placeholder"),
                key=f"{key_prefix}_fact_{workflow.publication_type or workflow.slug}_{fact['key']}",
                disabled=disabled,
            )
    return selections, all(value is not None for value in selections.values())


# The tooltip of a check button that can't be used yet: the boxes from
# render_fact_choices left empty, then whatever else the page still needs.
# None when nothing is missing.
def missing_help(workflow, selections, also_missing=()):
    language = get_lang()
    names = [
        pick(fact.get("name"), language) or fact["key"]
        for fact in (workflow.layout or {}).get("facts") or []
        if fact.get("confirm") and selections.get(fact["key"]) is None
    ]
    names.extend(also_missing)
    if not names:
        return None
    return t("format.missing_fields", fields=", ".join(names))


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
    combined = workflow.parts is not None
    checked_bytes, results = run_format(
        docx_bytes, name, workflow.filed_under if combined else workflow.slug, db_path,
        stage_keys=stage_keys, apply_fixes=apply_fixes, inputs=inputs, second=second,
        bundle=_combined_bundle(workflow) if combined else None,
        ai=ai, usage_id=st.session_state.get("usage_id"), metadata=_cached_metadata(workflow, inputs),
    )
    keep_findings = app != "author" or AppSettingRepository(db_path).get("author_runs_keep_findings") == "yes"
    run_id = FormatRunRepository(db_path).record(
        workflow.slug, workflow.version, app, stage_keys, name,
        run_record(results["records"], keep_findings),
        usage_id=st.session_state.get("usage_id"), parts=workflow.parts,
    )
    return {
        "slug": workflow.slug,
        "docx": checked_bytes,
        "records": results["records"],
        "metadata": results.get("metadata"),
        "run_id": run_id,
        "apply_fixes": apply_fixes,
    }


# Draws the report and returns its outcomes.
def render_result(workflow, result):
    outcomes = outcomes_from_records(workflow.definition, result["records"])
    render_report(outcomes, workflow.definition)
    return outcomes


# The earlier runs made from this browser, newest first. The document of a
# run is never kept, so a reopened run is its report.
def render_saved_runs(db_path, app, disabled):
    usage_id = st.session_state.get("usage_id")
    if not usage_id:
        return
    runs = {run.id: run for run in FormatRunRepository(db_path).recent_for(app, usage_id)}
    if not runs:
        return
    language = get_lang()
    definitions = DefinitionRepository(db_path)
    run_definitions = {run.id: _run_definition(db_path, definitions, run) for run in runs.values()}
    labels = {}
    for run in runs.values():
        definition = run_definitions[run.id]
        name = pick(definition.get("name"), language) if definition is not None else run.workflow_slug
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
        definition = run_definitions[run_id]
        if definition is None:
            st.info(t("format.saved_run_gone"))
            return
        outcomes = outcomes_from_records(definition, run.results["records"])
        render_report(outcomes, definition)
        # Runs from when items were ticked on the page keep their ticks.
        ticked = run.results.get("ticked")
        report_name = f"{(run.document_name or 'document').rsplit('.', 1)[0]}_report.txt"
        st.download_button(
            label=t("format.download_report", filename=report_name),
            data=((run.document_name or "") + "\n" + render_text(definition, outcomes, language, ticked)).encode("utf-8"),
            file_name=report_name,
            mime="text/plain",
            type="tertiary",
            key=f"format_saved_{run_id}_download",
            disabled=disabled,
        )


# The workflow a run used, as it was then, with its includes expanded; None
# when a version it used is gone. Workflows run together are joined again.
def _run_definition(db_path, definitions, run):
    parts = run.parts or [[run.workflow_slug, run.workflow_version]]
    bodies = []
    for slug, version_number in parts:
        version = definitions.get_version("workflow", slug, version_number)
        if version is None:
            return None
        bodies.append((slug, expanded(db_path, version.body)))
    if run.parts is None:
        return bodies[0][1]
    return combine_workflows(bodies)
