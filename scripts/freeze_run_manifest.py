# Freeze the evaluation inputs for docs/TODO/MODEL_EVALUATION_TEST_PLAN.md
# (Step 1, item 5; re-run after Step 3 once the prompts are final).
#
# Copies data/document_tools.db to eval/document_tools_frozen.db and writes
# eval/run_manifest.json recording everything the plan holds constant: the code
# commit, every active prompt (full text and hash), the workflows and the prompt
# version each step resolves to, per-table glossary hashes, the lexicon source
# files, the pipeline settings, and the model registry. The runner checks the
# frozen database and the current commit against this manifest before it runs.
#
# A previous freeze is moved to eval/archive/<label>_<timestamp>/ rather than
# overwritten. The working tree must be clean so the recorded commit is the code
# that actually runs.
#
# Run from the repo root:
#   python -m scripts.freeze_run_manifest --label step1

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import import_lexical_constraints
from src import proofreader, summarizer
from src.helpers import MODELS

EVAL_DIR = ROOT / "eval"
FROZEN_DB_NAME = "document_tools_frozen.db"
MANIFEST_NAME = "run_manifest.json"

GLOSSARY_TABLES = ["acronyms", "technical_terms", "place_names", "species_names", "table_variables"]

# Columns that change on every rebuild without changing the glossary itself.
_VOLATILE_COLUMNS = {"id", "created_at"}


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def text_sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def git_state():
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.strip()
    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    return {"commit": commit, "branch": branch, "clean": not status.strip()}


def copy_database(source_path, destination_path):
    # The SQLite backup API gives a consistent snapshot even if another
    # connection (the app, an IDE) has the source open.
    source = sqlite3.connect(source_path)
    destination = sqlite3.connect(destination_path)
    source.backup(destination)
    destination.close()
    source.close()


def glossary_summary(db_path):
    # Row count plus a content hash per table. The hash ignores ids and
    # timestamps and sorts the rows, so two rebuilds from the same sources match.
    connection = sqlite3.connect(db_path)
    summary = {}
    for table in GLOSSARY_TABLES:
        columns = [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]
        kept = [column for column in columns if column not in _VOLATILE_COLUMNS]
        rows = connection.execute(f"SELECT {', '.join(kept)} FROM {table}").fetchall()
        serialized = sorted(json.dumps(row, ensure_ascii=False) for row in rows)
        summary[table] = {"rows": len(rows), "sha256": text_sha256("\n".join(serialized))}
    connection.close()
    return summary


# Plain sqlite3 connections (closed when done) rather than the repositories,
# whose connections stay open and would lock the frozen file on Windows.

def prompt_records(db_path):
    connection = sqlite3.connect(db_path)
    rows = connection.execute(
        "SELECT id, name, version, category, author, created_at, body FROM prompts "
        "WHERE deleted_at IS NULL ORDER BY name, version"
    ).fetchall()
    connection.close()
    return [
        {
            "id": prompt_id, "name": name, "version": version, "category": category,
            "author": author, "created_at": created_at, "sha256": text_sha256(body), "body": body,
        }
        for prompt_id, name, version, category, author, created_at, body in rows
    ]


def workflow_records(db_path):
    # Each step records the prompt version the pipeline will run: the highest
    # non-deleted version (PromptRepository.active).
    active = {}
    for prompt in prompt_records(db_path):
        active[prompt["name"]] = prompt
    connection = sqlite3.connect(db_path)
    workflows = connection.execute(
        "SELECT id, slug, name, requires_source FROM workflows WHERE deleted_at IS NULL ORDER BY name"
    ).fetchall()
    records = []
    for workflow_id, slug, name, requires_source in workflows:
        steps = []
        for order_index, step_kind, prompt_name in connection.execute(
                "SELECT order_index, step_kind, prompt_name FROM workflow_steps "
                "WHERE workflow_id = ? ORDER BY order_index", (workflow_id,)):
            prompt = active.get(prompt_name)
            steps.append({
                "order": order_index, "kind": step_kind, "prompt_name": prompt_name,
                "prompt_id": prompt["id"] if prompt else None,
                "prompt_version": prompt["version"] if prompt else None,
                "prompt_sha256": prompt["sha256"] if prompt else None,
            })
        records.append({
            "slug": slug, "name": name, "requires_source": bool(requires_source), "steps": steps,
        })
    connection.close()
    return records


def lexicon_sources():
    paths = [
        import_lexical_constraints.XLSX_PATH,
        import_lexical_constraints.PLACE_NAMES_CSV_PATH,
        import_lexical_constraints.TABLE_TRANSLATIONS_PATH,
    ]
    return [
        {"file": str(path.relative_to(ROOT)).replace("\\", "/"), "sha256": file_sha256(path)}
        for path in paths
    ]


def pipeline_settings():
    return {
        "CHUNK_CHAR_BUDGET": proofreader.CHUNK_CHAR_BUDGET,
        "SOURCE_CHAR_BUDGET": proofreader.SOURCE_CHAR_BUDGET,
        "SOURCE_PAD_PARAGRAPHS": proofreader.SOURCE_PAD_PARAGRAPHS,
        "DEFAULT_MAX_ITERATIONS": proofreader.DEFAULT_MAX_ITERATIONS,
        "MAX_OUTPUT_TOKENS_PROOFREAD": proofreader.MAX_OUTPUT_TOKENS,
        "MAX_OUTPUT_TOKENS_SUMMARY": summarizer.MAX_OUTPUT_TOKENS,
    }


def model_records():
    # Deployment names come from .env; the endpoint is recorded so a run on a
    # different Azure resource is visible. No keys are written.
    return {
        "endpoint": os.getenv("AZURE_OPENAI_ENDPOINT"),
        "registry": {
            key: {
                "deployment": config["model"],
                "tier": config["tier"],
                "api": "responses" if config["codex"] else "chat.completions",
                "reasoning_effort": config.get("reasoning_effort"),
            }
            for key, config in MODELS.items()
        },
    }


def check_manifest(db_path):
    # Problems that make a run unrepeatable from the manifest next to db_path:
    # a missing manifest, a database that changed after freezing, or code that
    # differs from the frozen commit. An empty list means the run is on record.
    manifest_path = Path(db_path).parent / MANIFEST_NAME
    if not manifest_path.exists():
        return [f"no {MANIFEST_NAME} beside {db_path}; run scripts/freeze_run_manifest.py first"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems = []
    if file_sha256(db_path) != manifest["database"]["sha256"]:
        problems.append(f"{db_path} no longer matches the database frozen in {manifest_path}")
    git = git_state()
    if git["commit"] != manifest["code"]["commit"]:
        problems.append(f"code is at commit {git['commit'][:10]}, but the manifest froze "
                        f"{manifest['code']['commit'][:10]}")
    if not git["clean"]:
        problems.append("working tree has uncommitted changes")
    return problems


def archive_previous(eval_dir):
    manifest_path = eval_dir / MANIFEST_NAME
    db_path = eval_dir / FROZEN_DB_NAME
    if not manifest_path.exists() and not db_path.exists():
        return None
    label = "unlabelled"
    if manifest_path.exists():
        label = json.loads(manifest_path.read_text(encoding="utf-8")).get("label", label)
    archive_dir = eval_dir / "archive" / f"{label}_{datetime.now():%Y%m%d_%H%M%S}"
    archive_dir.mkdir(parents=True)
    for path in (manifest_path, db_path):
        if path.exists():
            shutil.move(str(path), str(archive_dir / path.name))
    return archive_dir


def build_manifest(label, frozen_db_path, source_db_path, git):
    return {
        "label": label,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "code": git,
        "database": {
            "file": frozen_db_path.name,
            "sha256": file_sha256(frozen_db_path),
            "copied_from": str(source_db_path),
        },
        "workflows": workflow_records(frozen_db_path),
        "prompts": prompt_records(frozen_db_path),
        "glossary": glossary_summary(frozen_db_path),
        "lexicon_sources": lexicon_sources(),
        "settings": pipeline_settings(),
        "models": model_records(),
    }


def main():
    parser = argparse.ArgumentParser(description="Freeze the database and write the evaluation run manifest.")
    parser.add_argument("--label", required=True, help='Name for this freeze, e.g. "step1" or "step3_final".')
    parser.add_argument("--db-path", default=str(proofreader.DEFAULT_DB_PATH), help="Database to freeze.")
    parser.add_argument("--eval-dir", default=str(EVAL_DIR))
    args = parser.parse_args()

    git = git_state()
    if not git["clean"]:
        sys.exit("Working tree has uncommitted changes; commit them first so the manifest's commit "
                 "is the code that runs.")

    eval_dir = Path(args.eval_dir)
    eval_dir.mkdir(parents=True, exist_ok=True)
    archived = archive_previous(eval_dir)
    if archived is not None:
        print(f"archived previous freeze to {archived}")

    frozen_db_path = eval_dir / FROZEN_DB_NAME
    copy_database(args.db_path, frozen_db_path)
    manifest = build_manifest(args.label, frozen_db_path, Path(args.db_path), git)
    manifest_path = eval_dir / MANIFEST_NAME
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"froze {args.db_path} -> {frozen_db_path}")
    print(f"wrote {manifest_path} (label {args.label!r}, commit {git['commit'][:10]})")
    for workflow in manifest["workflows"]:
        steps = ", ".join(f"{step['kind']}={step['prompt_name']} v{step['prompt_version']}"
                          for step in workflow["steps"])
        print(f"  {workflow['slug']}: {steps}")


if __name__ == "__main__":
    main()
