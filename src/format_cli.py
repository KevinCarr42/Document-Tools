import argparse
import json
import sys
from pathlib import Path

from src.dmapps import DmAppsError, as_values, fetch_publication_metadata
from src.formatting.ai import MODEL_TASK, make_asker
from src.formatting.definitions import expand_includes, load_workflow
from src.formatting.report import render_text, to_records
from src.formatting.runner import run_workflow
from src.formatting.templates import load_chosen_templates, load_templates
from src.helpers import MODEL_MODES, track_run
from src.repositories import AppSettingRepository, WorkflowRepository
from src.proofreader import DEFAULT_DB_PATH
from src.utils import configure_logging


# A bundle is an export file (data/format_seeds/*.json); it lets a workflow be
# run without it being in the database.
def _from_bundle(bundle_path, slug):
    bundle = json.loads(Path(bundle_path).read_text(encoding="utf-8"))
    workflow = next((item for item in bundle.get("workflows", []) if item["slug"] == slug), None)
    if workflow is None:
        raise ValueError(f"'{slug}' is not in {bundle_path}")
    layouts = {item["slug"]: item["body"] for item in bundle.get("publication_types", [])}
    lists = {item["slug"]: item["body"] for item in bundle.get("reference_lists", [])}
    bodies = {item["slug"]: item["body"] for item in bundle.get("workflows", [])}
    return expand_includes(workflow["body"], bodies.get), layouts.get(workflow.get("publication_type"), {}), lists


# Publication details for the DM Apps document ID the user typed, when the workflow
# takes them from DM Apps. Returns (values, what happened); a lookup that
# fails never stops the run, and the items that need the values fall back to
# what was typed. payload is an answer the page already has for this
# document ID; without one, DM Apps is asked.
def _metadata(definition, inputs, payload=None):
    document_id = str(inputs.get("document_id") or "").strip()
    if (definition.get("options") or {}).get("metadata_source") != "dmapps" or not document_id:
        return {}, None
    if payload is not None:
        return as_values(payload), {"status": "ok", "document_id": document_id}
    try:
        payload = fetch_publication_metadata(document_id)
    except DmAppsError as error:
        return {}, {"status": error.reason, "document_id": document_id}
    return as_values(payload), {"status": "ok", "document_id": document_id}


def main():
    configure_logging()
    parser = argparse.ArgumentParser()
    parser.add_argument("input")
    parser.add_argument("--workflow", required=True)
    parser.add_argument("--bundle", default=None)
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--stages", default=None, help="comma-separated stage keys; default is every stage")
    parser.add_argument("--no-fixes", action="store_true")
    parser.add_argument("--inputs", default=None, help="JSON object of values the workflow asks the user for")
    parser.add_argument("--second", default=None, help="the same publication in the other language")
    parser.add_argument("--metadata", default=None, help="a JSON file with the DM Apps answer for the document ID")
    parser.add_argument("--ai", action="store_true", help="let the AI items put their questions to the model")
    parser.add_argument("--model-mode", default=None, choices=MODEL_MODES,
                        help="which of the formatting entries in Settings > Models to use; omit for its default")
    parser.add_argument("--usage-id", default=None, help="anonymous usage ID recorded with the run's model calls")
    parser.add_argument("--lang", default="en", choices=["en", "fr"])
    parser.add_argument("--output", default=None)
    parser.add_argument("--results-out", default=None)
    parser.add_argument("--report-out", default=None)
    args = parser.parse_args()

    if args.bundle:
        definition, layout, lists = _from_bundle(args.bundle, args.workflow)
    else:
        definition, layout, lists = load_workflow(args.db, args.workflow)

    # Templates are always read from the database, also for a bundle run.
    header = WorkflowRepository(args.db).get(args.workflow) if Path(args.db).exists() else None
    templates = load_templates(args.db, header.publication_type) if header is not None else {}

    inputs = json.loads(args.inputs) if args.inputs else {}
    if Path(args.db).exists():
        templates.update(load_chosen_templates(args.db, inputs.values()))
    payload = json.loads(Path(args.metadata).read_text(encoding="utf-8")) if args.metadata else None
    metadata, metadata_status = _metadata(definition, inputs, payload)
    if Path(args.db).exists():
        metadata["today_year"] = str(AppSettingRepository(args.db).publication_year())
    ai = make_asker(args.db, args.model_mode) if args.ai else None
    # A run that makes no model calls writes nothing to the runs table.
    with track_run(MODEL_TASK, args.db, args.model_mode, args.usage_id):
        docx_bytes, outcomes, _ = run_workflow(
            definition, layout, Path(args.input).read_bytes(),
            lists=lists,
            second_bytes=Path(args.second).read_bytes() if args.second else None,
            templates=templates,
            inputs=inputs,
            metadata=metadata,
            stage_keys=args.stages.split(",") if args.stages else None,
            apply_fixes=not args.no_fixes,
            ai=ai,
        )

    if args.output:
        Path(args.output).write_bytes(docx_bytes)
    if args.results_out:
        results = {"records": to_records(outcomes), "metadata": metadata_status}
        Path(args.results_out).write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    report = render_text(definition, outcomes, args.lang)
    if args.report_out:
        Path(args.report_out).write_text(report, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(report)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
