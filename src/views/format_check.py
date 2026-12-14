from collections import namedtuple

import streamlit as st

from src.dmapps import DmAppsError, fetch_publication_metadata
from src.formatting.definitions import DefinitionRepository, combine_workflows, load_workflow, top_level_stages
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
# workflows run together: [(slug, version)] in the order they run.
OfferedWorkflow = namedtuple(
    "OfferedWorkflow", ["slug", "definition", "layout", "lists", "version", "publication_type", "parts"],
    defaults=(None, None),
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
# is a saved combination's name.
def combined_workflow(parts, name=None):
    definition = combine_workflows([(part.slug, part.definition) for part in parts])
    if name:
        definition["name"] = name
    return OfferedWorkflow(
        "+".join(part.slug for part in parts), definition, parts[0].layout, parts[0].lists, 0,
        parts[0].publication_type, [(part.slug, part.version) for part in parts],
    )


# The workflows of a saved combination, from those on offer, or None. A
# combination can only run when every one of its workflows is offered and they
# all check the same kind of document.
def combination_parts(combination, offered):
    if any(slug not in offered for slug in combination.workflows):
        return None
    parts = [offered[slug] for slug in combination.workflows]
    if len({part.publication_type for part in parts}) > 1:
        return None
    return parts


# The bundle a combined run takes in place of a stored workflow. It is filed
# under the first workflow's slug, so the run reads the templates of the kind
# of document they all check.
def _combined_bundle(workflow):
    return {
        "workflows": [{
            "slug": workflow.parts[0][0], "body": workflow.definition, "publication_type": workflow.publication_type,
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


# One tick box per stage, except the stages in leave_out. Returns the keys of
# the ticked stages. For workflows run together, each workflow's stages come
# under its name.
def render_stage_choices(definition, key_prefix, disabled, leave_out=()):
    language = get_lang()
    workflow_names = {
        stage.get("parent") or stage.get("key"): stage.get("workflow_name") for stage in definition.get("stages") or []
    }
    shown_name = None
    chosen = []
    for key, name, on_by_default in top_level_stages(definition):
        if key in leave_out:
            continue
        if workflow_names.get(key) and workflow_names[key] != shown_name:
            shown_name = workflow_names[key]
            st.markdown(f"**{pick(shown_name, language)}**")
        if st.checkbox(pick(name, language), value=on_by_default, key=f"{key_prefix}_{key}", disabled=disabled):
            chosen.append(key)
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
        docx_bytes, name, workflow.parts[0][0] if combined else workflow.slug, db_path,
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
        "ticked": set(),
    }


# Draws the report, and keeps the run record's ticked items up to date.
# Returns (outcomes, ticked).
def render_result(db_path, workflow, result, key_prefix, disabled):
    outcomes = outcomes_from_records(workflow.definition, result["records"])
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
