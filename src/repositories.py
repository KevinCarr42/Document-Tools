import json
import sqlite3
import threading
from collections import namedtuple
from datetime import date
from functools import cache
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema.sql"

# File-backed DBs only need schema + migration applied once per process — the
# state lives in the file, not the connection — so we memoize which paths have
# been initialised. ":memory:" (and the anonymous "" temp DB) are a fresh,
# independent database per connection, so they must re-run every time and are
# never memoized.
_PER_CONNECTION_PATHS = ("", ":memory:")
_initialized_paths = set()
_init_lock = threading.Lock()

# Cascade pivot: collisions at order < PIVOT push displaced rows up (+1),
# collisions at order >= PIVOT push them down (-1). Keeps the "1 = first,
# 9999 = last" intuition stable when inserting near either end.
ORDER_CASCADE_PIVOT = 5000
ORDER_MIN = 1
ORDER_MAX = 9999

VALID_STEP_KINDS = ("prompt", "lexical")

# Used when app_settings has no row for the key. Values are stored as text.
APP_SETTING_DEFAULTS = {"max_document_mb": "10", "author_runs_keep_findings": "no", "author_ai_checks": "no",
                        "low_data_mode": "no", "low_data_model": "gpt-6-luna-low"}


class OrderCollisionError(ValueError):
    pass


Prompt = namedtuple("Prompt", [
    "id", "name", "version", "body", "author", "deleted_at", "created_at",
    "category",
])

Workflow = namedtuple("Workflow", [
    "id", "slug", "name", "description", "requires_source", "locked",
    "deleted_at", "created_at", "task", "audience", "publication_type",
    "sort_order",
])

WorkflowStep = namedtuple("WorkflowStep", [
    "id", "workflow_id", "order_index", "step_kind", "prompt_name",
    "locked_order",
])

Acronym = namedtuple("Acronym", [
    "id", "en_term", "fr_term", "detail_en", "detail_fr", "comments",
    "created_at",
])

TechnicalTerm = namedtuple("TechnicalTerm", [
    "id", "en_term", "fr_term", "alternate", "french_to_avoid",
    "context", "comments", "created_at",
])

PlaceName = namedtuple("PlaceName", [
    "id", "en_term", "fr_term", "french_to_avoid", "context",
    "guidance_type", "link", "comments", "created_at",
])

SpeciesName = namedtuple("SpeciesName", [
    "id", "en_term", "fr_term", "scientific_name", "french_to_avoid",
    "comments", "created_at",
])

TableVariable = namedtuple("TableVariable", [
    "id", "en_term", "fr_term", "count", "comments", "created_at",
])

Spend = namedtuple("Spend", ["label", "runs", "users", "cost_cad"])

Refinement = namedtuple("Refinement", ["created_at", "instruction", "models", "cost_cad"])


def _connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    # The staff app and the author app are separate processes on one file.
    conn.execute("PRAGMA busy_timeout = 5000")
    key = str(db_path)
    if key in _PER_CONNECTION_PATHS:
        _migrate(conn)
        apply_schema(conn)
        return conn
    with _init_lock:
        if key not in _initialized_paths:
            # Persists in the file, so once per process is enough.
            conn.execute("PRAGMA journal_mode = WAL")
            _migrate(conn)
            apply_schema(conn)
            _initialized_paths.add(key)
    return conn


@cache
def _schema_sql():
    return SCHEMA_PATH.read_text(encoding="utf-8")


def apply_schema(conn):
    conn.executescript(_schema_sql())
    conn.commit()


def _table_columns(conn, table):
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def _migrate(conn):
    # Self-healing: detect old schema shapes and reshape in place. Runs on
    # every open; each branch is a no-op once it has been applied.
    cursor = conn.cursor()
    
    prompts_cols = _table_columns(conn, "prompts")
    # v1 -> v2: prompts had (step, name, version); merge step+name into name.
    if prompts_cols and "step" in prompts_cols:
        cursor.executescript("""
             CREATE TABLE prompts_new (
                 id INTEGER PRIMARY KEY AUTOINCREMENT,
                 name TEXT NOT NULL,
                 version INTEGER NOT NULL,
                 body TEXT NOT NULL,
                 author TEXT,
                 deleted_at TIMESTAMP,
                 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                 UNIQUE (name, version)
             );
             INSERT INTO
                 prompts_new (id, name, version, body, author, created_at)
             SELECT id, step || '_' || name, version, body, author, created_at
             FROM prompts;
             DROP TABLE prompts;
             ALTER TABLE prompts_new RENAME TO prompts;
        """)
        conn.commit()
    
    prompts_cols = _table_columns(conn, "prompts")
    if prompts_cols and "deleted_at" not in prompts_cols:
        cursor.execute("ALTER TABLE prompts ADD COLUMN deleted_at TIMESTAMP")
        conn.commit()

    prompts_cols = _table_columns(conn, "prompts")
    if prompts_cols and "category" not in prompts_cols:
        cursor.execute(
            "ALTER TABLE prompts ADD COLUMN category TEXT NOT NULL DEFAULT 'proofread'"
        )
        conn.commit()
    
    # v2 -> v3: replace the single `glossary` table with per-category source
    # tables + a derived lemma table. Data is fully reproducible from the
    # source files in data/lexical_constraints/, so we drop the old table
    # rather than migrating rows; user re-runs the import script after.
    glossary_cols = _table_columns(conn, "glossary")
    if glossary_cols and "category" in glossary_cols:
        cursor.execute("DROP TABLE glossary")
        conn.commit()
    
    # v3 -> v4: drop the derived glossary_lemmas index. Lemmatisation
    # moved to inline computation inside the future lexical step; the
    # persisted table is no longer maintained.
    if _table_columns(conn, "glossary_lemmas"):
        cursor.execute("DROP TABLE glossary_lemmas")
        conn.commit()

    # v4 -> v5: model_assignments held one model per task; it now holds a fast
    # and a high-quality model plus which is the default. The old model fills
    # both slots so existing assignments keep running the same model.
    if "model_name" in _table_columns(conn, "model_assignments"):
        cursor.executescript("""
             CREATE TABLE model_assignments_new (
                 task TEXT PRIMARY KEY,
                 fast_model TEXT NOT NULL,
                 high_model TEXT NOT NULL,
                 default_mode TEXT NOT NULL DEFAULT 'fast' CHECK (default_mode IN ('fast', 'high')),
                 updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
             );
             INSERT INTO
                 model_assignments_new (task, fast_model, high_model, default_mode, updated_at)
             SELECT task, model_name, model_name, 'fast', updated_at
             FROM model_assignments;
             DROP TABLE model_assignments;
             ALTER TABLE model_assignments_new RENAME TO model_assignments;
        """)
        conn.commit()

    # v5 -> v6: runs records a refinement's instruction.
    runs_cols = _table_columns(conn, "runs")
    if runs_cols and "instruction" not in runs_cols:
        cursor.execute("ALTER TABLE runs ADD COLUMN instruction TEXT")
        conn.commit()

    # v6 -> v7: workflows serve formatting as well as proofreading. The new
    # formatting tables are plain CREATE IF NOT EXISTS in schema.sql.
    workflows_cols = _table_columns(conn, "workflows")
    if workflows_cols and "task" not in workflows_cols:
        cursor.executescript("""
             ALTER TABLE workflows ADD COLUMN task TEXT NOT NULL DEFAULT 'proofread';
             ALTER TABLE workflows ADD COLUMN audience TEXT NOT NULL DEFAULT 'staff'
                 CHECK (audience IN ('staff', 'author', 'both'));
             ALTER TABLE workflows ADD COLUMN publication_type TEXT;
             ALTER TABLE workflows ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 100;
        """)
        conn.commit()

    # v7 -> v8: a template is uploaded first and put into use after a check.
    # Every earlier upload went straight into use.
    templates_cols = _table_columns(conn, "templates")
    if templates_cols and "used_at" not in templates_cols:
        cursor.executescript("""
             ALTER TABLE templates ADD COLUMN used_at TIMESTAMP;
             UPDATE templates SET used_at = created_at;
        """)
        conn.commit()

    # v8 -> v9: several formatting workflows can run together, and the run
    # record names each one.
    format_runs_cols = _table_columns(conn, "format_runs")
    if format_runs_cols and "parts" not in format_runs_cols:
        cursor.execute("ALTER TABLE format_runs ADD COLUMN parts TEXT")
        conn.commit()


# ---- Prompts / Workflows (unchanged below) ----

class PromptRepository:
    _COLS = "id, name, version, body, author, deleted_at, created_at, category"
    
    def __init__(self, db_path):
        self._conn = _connect(db_path)
    
    def active(self, name):
        row = self._conn.execute(
            f"SELECT {self._COLS} FROM prompts "
            "WHERE name = ? AND deleted_at IS NULL "
            "ORDER BY version DESC LIMIT 1",
            (name,),
        ).fetchone()
        return Prompt(*row) if row else None
    
    def save_version(self, name, body, author, category=None):
        row = self._conn.execute(
            "SELECT MAX(version), "
            "(SELECT category FROM prompts WHERE name = ? ORDER BY version DESC LIMIT 1) "
            "FROM prompts WHERE name = ?",
            (name, name),
        ).fetchone()
        next_version = (row[0] or 0) + 1
        # New versions inherit the prompt's existing category so edits never
        # reclassify it; an explicit category only applies when creating a name.
        if category is None:
            category = row[1] or "proofread"
        self._conn.execute(
            "INSERT INTO prompts (name, version, body, author, category) "
            "VALUES (?, ?, ?, ?, ?)",
            (name, next_version, body, author, category),
        )
        self._conn.commit()
        return next_version
    
    def list_versions(self, name):
        rows = self._conn.execute(
            f"SELECT {self._COLS} FROM prompts "
            "WHERE name = ? ORDER BY version DESC",
            (name,),
        ).fetchall()
        return [Prompt(*r) for r in rows]
    
    def list_active_names(self, category=None):
        sql = (
            "SELECT name, MAX(version) FROM prompts "
            "WHERE deleted_at IS NULL "
        )
        params = []
        if category is not None:
            sql += "AND category = ? "
            params.append(category)
        sql += "GROUP BY name ORDER BY name"
        rows = self._conn.execute(sql, params).fetchall()
        return [(name, version) for name, version in rows]
    
    def soft_delete(self, name):
        self._conn.execute(
            "UPDATE prompts SET deleted_at = CURRENT_TIMESTAMP "
            "WHERE name = ? AND deleted_at IS NULL",
            (name,),
        )
        self._conn.commit()
    
    def restore(self, name):
        self._conn.execute(
            "UPDATE prompts SET deleted_at = NULL WHERE name = ?", (name,),
        )
        self._conn.commit()


class WorkflowRepository:
    _WF_COLS = (
        "id, slug, name, description, requires_source, locked, "
        "deleted_at, created_at, task, audience, publication_type, sort_order"
    )
    _STEP_COLS = (
        "id, workflow_id, order_index, step_kind, prompt_name, locked_order"
    )
    
    def __init__(self, db_path):
        self._conn = _connect(db_path)
    
    def list_active(self, task="proofread"):
        rows = self._conn.execute(
            f"SELECT {self._WF_COLS} FROM workflows "
            "WHERE deleted_at IS NULL AND task = ? ORDER BY sort_order, name",
            (task,),
        ).fetchall()
        return [Workflow(*r) for r in rows]
    
    def get(self, slug):
        row = self._conn.execute(
            f"SELECT {self._WF_COLS} FROM workflows WHERE slug = ?", (slug,),
        ).fetchone()
        return Workflow(*row) if row else None
    
    def get_by_id(self, workflow_id):
        row = self._conn.execute(
            f"SELECT {self._WF_COLS} FROM workflows WHERE id = ?", (workflow_id,),
        ).fetchone()
        return Workflow(*row) if row else None
    
    def create(self, slug, name, description=None, requires_source=False, locked=False,
               task="proofread", audience="staff", publication_type=None, sort_order=100):
        self._conn.execute(
            "INSERT INTO workflows (slug, name, description, requires_source, locked, "
            "task, audience, publication_type, sort_order) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (slug, name, description, int(bool(requires_source)), int(bool(locked)),
             task, audience, publication_type, sort_order),
        )
        self._conn.commit()
        return self.get(slug)
    
    def update(self, workflow_id, name=None, description=None, requires_source=None):
        existing = self.get_by_id(workflow_id)
        if existing is None:
            raise ValueError(f"workflow {workflow_id} not found")
        fields = {
            "name": existing.name if name is None else name,
            "description": existing.description if description is None else description,
            "requires_source": (
                existing.requires_source if requires_source is None
                else int(bool(requires_source))
            ),
        }
        self._conn.execute(
            "UPDATE workflows SET name = ?, description = ?, requires_source = ? "
            "WHERE id = ?",
            (fields["name"], fields["description"], fields["requires_source"],
             workflow_id),
        )
        self._conn.commit()
    
    # Who a formatting workflow is offered to: "staff", "author", or "both".
    def set_audience(self, slug, audience):
        self._conn.execute("UPDATE workflows SET audience = ? WHERE slug = ?", (audience, slug))
        self._conn.commit()

    # Numbers the workflows 10, 20, 30… in the order given, leaving gaps so a
    # new workflow can go in between.
    def reorder(self, slugs):
        for position, slug in enumerate(slugs, start=1):
            self._conn.execute("UPDATE workflows SET sort_order = ? WHERE slug = ?", (position * 10, slug))
        self._conn.commit()

    def soft_delete(self, workflow_id):
        wf = self.get_by_id(workflow_id)
        if wf is None:
            raise ValueError(f"workflow {workflow_id} not found")
        if wf.locked:
            raise ValueError(f"workflow '{wf.slug}' is locked and cannot be deleted")
        self._conn.execute(
            "UPDATE workflows SET deleted_at = CURRENT_TIMESTAMP WHERE id = ?",
            (workflow_id,),
        )
        self._conn.commit()
    
    def list_deleted(self, task="proofread"):
        rows = self._conn.execute(
            f"SELECT {self._WF_COLS} FROM workflows "
            "WHERE deleted_at IS NOT NULL AND task = ? ORDER BY sort_order, name",
            (task,),
        ).fetchall()
        return [Workflow(*r) for r in rows]

    def restore(self, workflow_id):
        self._conn.execute(
            "UPDATE workflows SET deleted_at = NULL WHERE id = ?",
            (workflow_id,),
        )
        self._conn.commit()
    
    def steps(self, workflow_id):
        rows = self._conn.execute(
            f"SELECT {self._STEP_COLS} FROM workflow_steps "
            "WHERE workflow_id = ? ORDER BY order_index",
            (workflow_id,),
        ).fetchall()
        return [WorkflowStep(*r) for r in rows]
    
    def get_step(self, step_id):
        row = self._conn.execute(
            f"SELECT {self._STEP_COLS} FROM workflow_steps WHERE id = ?",
            (step_id,),
        ).fetchone()
        return WorkflowStep(*row) if row else None
    
    def used_orders(self, workflow_id):
        rows = self._conn.execute(
            "SELECT order_index, locked_order FROM workflow_steps "
            "WHERE workflow_id = ? ORDER BY order_index",
            (workflow_id,),
        ).fetchall()
        return [(order, bool(locked)) for order, locked in rows]
    
    def add_step(self, workflow_id, order_index, step_kind,
                 prompt_name=None, locked_order=False):
        _validate_step(step_kind, prompt_name, order_index)
        self._make_room(workflow_id, order_index, exclude_step_id=None)
        self._conn.execute(
            "INSERT INTO workflow_steps "
            "(workflow_id, order_index, step_kind, prompt_name, locked_order) "
            "VALUES (?, ?, ?, ?, ?)",
            (workflow_id, order_index, step_kind, prompt_name,
             int(bool(locked_order))),
        )
        self._conn.commit()
    
    def update_step(self, step_id, order_index=None, step_kind=None,
                    prompt_name=None):
        existing = self.get_step(step_id)
        if existing is None:
            raise ValueError(f"step {step_id} not found")
        new_order = existing.order_index if order_index is None else order_index
        new_kind = existing.step_kind if step_kind is None else step_kind
        new_prompt = existing.prompt_name if prompt_name is None else prompt_name
        _validate_step(new_kind, new_prompt, new_order)
        
        if existing.locked_order and new_order != existing.order_index:
            raise ValueError(
                f"step {step_id} order is locked at {existing.order_index}"
            )
        if new_order != existing.order_index:
            self._make_room(
                existing.workflow_id, new_order, exclude_step_id=step_id,
            )
        self._conn.execute(
            "UPDATE workflow_steps SET order_index = ?, step_kind = ?, "
            "prompt_name = ? WHERE id = ?",
            (new_order, new_kind, new_prompt, step_id),
        )
        self._conn.commit()
    
    # The names of the workflows (not deleted) with a step that uses this prompt.
    def names_using_prompt(self, prompt_name):
        rows = self._conn.execute(
            "SELECT DISTINCT w.name, w.sort_order FROM workflows w "
            "JOIN workflow_steps s ON s.workflow_id = w.id "
            "WHERE s.prompt_name = ? AND w.deleted_at IS NULL "
            "ORDER BY w.sort_order, w.name",
            (prompt_name,),
        ).fetchall()
        return [row[0] for row in rows]
    
    # Swaps the places of two steps of one workflow, for the ↑/↓ buttons. A
    # step's place is unique, so one of them waits at a free place meanwhile.
    def swap_steps(self, first_id, second_id):
        first = self.get_step(first_id)
        second = self.get_step(second_id)
        if first is None or second is None or first.workflow_id != second.workflow_id:
            raise ValueError("both steps must exist and belong to the same workflow")
        if first.locked_order or second.locked_order:
            raise ValueError("a step with a locked order can't be moved")
        used = {order for order, _ in self.used_orders(first.workflow_id)}
        spare = next(order for order in range(ORDER_MIN, ORDER_MAX + 1) if order not in used)
        update = "UPDATE workflow_steps SET order_index = ? WHERE id = ?"
        self._conn.execute(update, (spare, first.id))
        self._conn.execute(update, (first.order_index, second.id))
        self._conn.execute(update, (second.order_index, first.id))
        self._conn.commit()

    def delete_step(self, step_id):
        self._conn.execute("DELETE FROM workflow_steps WHERE id = ?", (step_id,))
        self._conn.commit()
    
    def _make_room(self, workflow_id, target_order, exclude_step_id):
        if not ORDER_MIN <= target_order <= ORDER_MAX:
            raise OrderCollisionError(
                f"order_index {target_order} outside {ORDER_MIN}..{ORDER_MAX}"
            )
        direction = -1 if target_order >= ORDER_CASCADE_PIVOT else 1
        
        exclude = exclude_step_id if exclude_step_id is not None else -1
        chain_orders = []
        pos = target_order
        while True:
            row = self._conn.execute(
                "SELECT id, locked_order FROM workflow_steps "
                "WHERE workflow_id = ? AND order_index = ? AND id != ?",
                (workflow_id, pos, exclude),
            ).fetchone()
            if row is None:
                break
            _step_id, locked = row
            if locked:
                raise OrderCollisionError(
                    f"order {pos} is locked and cannot be displaced"
                )
            chain_orders.append(pos)
            pos += direction
            if pos < ORDER_MIN or pos > ORDER_MAX:
                raise OrderCollisionError(
                    f"no room to cascade past order {pos}"
                )
        
        if not chain_orders:
            return
        for old_order in reversed(chain_orders):
            self._conn.execute(
                "UPDATE workflow_steps SET order_index = ? "
                "WHERE workflow_id = ? AND order_index = ? AND id != ?",
                (old_order + direction, workflow_id, old_order, exclude),
            )


class ModelAssignmentRepository:
    def __init__(self, db_path):
        self._conn = _connect(db_path)
    
    def get(self, task):
        row = self._conn.execute(
            "SELECT fast_model, high_model, default_mode FROM model_assignments WHERE task = ?",
            (task,),
        ).fetchone()
        if row is None:
            return None
        return {"fast_model": row[0], "high_model": row[1], "default_mode": row[2]}

    def set(self, task, fast_model, high_model, default_mode="fast"):
        self._conn.execute(
            "INSERT INTO model_assignments (task, fast_model, high_model, default_mode) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT (task) DO UPDATE SET "
            "fast_model = excluded.fast_model, high_model = excluded.high_model, "
            "default_mode = excluded.default_mode, updated_at = CURRENT_TIMESTAMP",
            (task, fast_model, high_model, default_mode),
        )
        self._conn.commit()


class AppSettingRepository:
    def __init__(self, db_path):
        self._conn = _connect(db_path)

    def get(self, key):
        row = self._conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (key,),
        ).fetchone()
        if row is None:
            return APP_SETTING_DEFAULTS.get(key)
        return row[0]

    def set(self, key, value):
        self._conn.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET "
            "value = excluded.value, updated_at = CURRENT_TIMESTAMP",
            (key, str(value)),
        )
        self._conn.commit()

    def max_document_mb(self):
        value = self.get("max_document_mb")
        if not str(value).isdigit() or int(value) < 1:
            return int(APP_SETTING_DEFAULTS["max_document_mb"])
        return int(value)

    # The year the format checks expect as the publication year. Settings can
    # put it ahead of the current year for documents that come out next year;
    # once the calendar catches up, the current year is used again.
    def publication_year(self):
        value = str(self.get("publication_year") or "")
        current_year = date.today().year
        if not value.isdigit():
            return current_year
        return max(int(value), current_year)


# One row per formatting run. results is JSON: {"records": [...], "ticked":
# [...]} — what each rule reported and which manual items were ticked. The
# document itself is never stored. parts is [[slug, version], ...] for
# workflows run together, else None.
FormatRun = namedtuple("FormatRun", [
    "id", "workflow_slug", "workflow_version", "app", "stages",
    "document_name", "results", "usage_id", "created_at", "parts",
])

# name is {"en", "fr"}; workflows is a list of slugs in the order they run.
Combination = namedtuple("Combination", ["id", "name", "workflows", "created_at"])


# derived is the parsed JSON. docx is only loaded by get_docx.
Template = namedtuple("Template", [
    "id", "publication_type", "template_key", "language", "filename",
    "derived", "active", "uploaded_by", "created_at", "used_at",
])


class TemplateRepository:
    _COLS = "id, publication_type, template_key, language, filename, derived, active, uploaded_by, created_at, used_at"

    def __init__(self, db_path):
        self._conn = _connect(db_path)

    def _template(self, row):
        return Template(*row[:5], json.loads(row[5]) if row[5] else {}, bool(row[6]), *row[7:])

    # A new upload is not used until set_active puts it into use, so it can be
    # checked first.
    def add(self, publication_type, template_key, language, filename, docx, derived, uploaded_by=None):
        cursor = self._conn.execute(
            "INSERT INTO templates (publication_type, template_key, language, filename, docx, derived, uploaded_by, active) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
            (publication_type, template_key, language, filename, docx,
             json.dumps(derived, ensure_ascii=False), uploaded_by),
        )
        self._conn.commit()
        return cursor.lastrowid

    def get(self, template_id):
        row = self._conn.execute(f"SELECT {self._COLS} FROM templates WHERE id = ?", (template_id,)).fetchone()
        return self._template(row) if row else None

    def get_docx(self, template_id):
        row = self._conn.execute("SELECT docx FROM templates WHERE id = ?", (template_id,)).fetchone()
        return bytes(row[0]) if row else None

    def list(self, publication_type):
        rows = self._conn.execute(
            f"SELECT {self._COLS} FROM templates WHERE publication_type = ? "
            "ORDER BY template_key, language, id DESC",
            (publication_type,),
        ).fetchall()
        return [self._template(row) for row in rows]

    def set_derived(self, template_id, derived):
        self._conn.execute(
            "UPDATE templates SET derived = ? WHERE id = ?", (json.dumps(derived, ensure_ascii=False), template_id),
        )
        self._conn.commit()

    # Bringing an earlier upload back into use retires the one that replaced it.
    def set_active(self, template_id, active):
        template = self.get(template_id)
        if template is None:
            return
        if active:
            self._conn.execute(
                "UPDATE templates SET active = 0 WHERE publication_type = ? AND template_key = ? AND language = ?",
                (template.publication_type, template.template_key, template.language),
            )
        self._conn.execute(
            "UPDATE templates SET active = ?, used_at = CASE WHEN ? THEN COALESCE(used_at, CURRENT_TIMESTAMP) "
            "ELSE used_at END WHERE id = ?",
            (int(bool(active)), int(bool(active)), template_id),
        )
        self._conn.commit()

    # Only an upload that was never used can be deleted; the others are the
    # record of what checks compared documents with.
    def delete_new(self, template_id):
        self._conn.execute("DELETE FROM templates WHERE id = ? AND used_at IS NULL", (template_id,))
        self._conn.commit()


class FormatRunRepository:
    _COLS = "id, workflow_slug, workflow_version, app, stages, document_name, results, usage_id, created_at, parts"

    def __init__(self, db_path):
        self._conn = _connect(db_path)

    def record(self, workflow_slug, workflow_version, app, stages, document_name, records, usage_id=None, parts=None):
        cursor = self._conn.execute(
            "INSERT INTO format_runs "
            "(workflow_slug, workflow_version, app, stages, document_name, results, usage_id, parts) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                workflow_slug, workflow_version, app, json.dumps(stages), document_name,
                json.dumps({"records": records, "ticked": []}, ensure_ascii=False), usage_id,
                json.dumps(parts) if parts else None,
            ),
        )
        self._conn.commit()
        return cursor.lastrowid

    def set_ticked(self, run_id, ticked):
        run = self.get(run_id)
        if run is None:
            return
        results = dict(run.results, ticked=sorted(ticked))
        self._conn.execute(
            "UPDATE format_runs SET results = ? WHERE id = ?",
            (json.dumps(results, ensure_ascii=False), run_id),
        )
        self._conn.commit()

    def get(self, run_id):
        row = self._conn.execute(
            f"SELECT {self._COLS} FROM format_runs WHERE id = ?", (run_id,),
        ).fetchone()
        return self._run(row) if row else None

    def recent(self, limit=50):
        rows = self._conn.execute(
            f"SELECT {self._COLS} FROM format_runs ORDER BY created_at DESC, id DESC LIMIT ?", (limit,),
        ).fetchall()
        return [self._run(row) for row in rows]

    # usage_id is the anonymous ID of a browser (src/access.py), so these are
    # the runs made from it.
    def recent_for(self, app, usage_id, limit=20):
        rows = self._conn.execute(
            f"SELECT {self._COLS} FROM format_runs WHERE app = ? AND usage_id = ? "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            (app, usage_id, limit),
        ).fetchall()
        return [self._run(row) for row in rows]

    def _run(self, row):
        return FormatRun(*row[:4], json.loads(row[4]), row[5], json.loads(row[6]), *row[7:9], json.loads(row[9] or "null"))


class CombinationRepository:
    def __init__(self, db_path):
        self._conn = _connect(db_path)

    def list(self):
        rows = self._conn.execute(
            "SELECT id, name, workflows, created_at FROM format_combinations ORDER BY id"
        ).fetchall()
        return [self._combination(row) for row in rows]

    def add(self, name, workflows):
        cursor = self._conn.execute(
            "INSERT INTO format_combinations (name, workflows) VALUES (?, ?)",
            (json.dumps(name, ensure_ascii=False), json.dumps(workflows)),
        )
        self._conn.commit()
        return cursor.lastrowid

    def rename(self, combination_id, name):
        self._conn.execute(
            "UPDATE format_combinations SET name = ? WHERE id = ?",
            (json.dumps(name, ensure_ascii=False), combination_id),
        )
        self._conn.commit()

    def delete(self, combination_id):
        self._conn.execute("DELETE FROM format_combinations WHERE id = ?", (combination_id,))
        self._conn.commit()

    def _combination(self, row):
        return Combination(row[0], json.loads(row[1]), json.loads(row[2]), row[3])


class UsageRepository:
    def __init__(self, db_path):
        self._conn = _connect(db_path)

    def record_session(self, usage_id):
        self._conn.execute(
            "INSERT INTO usage_ids (usage_id) VALUES (?) "
            "ON CONFLICT (usage_id) DO UPDATE SET "
            "sessions = sessions + 1, last_seen = CURRENT_TIMESTAMP",
            (usage_id,),
        )
        self._conn.commit()

    def count(self):
        return self._conn.execute("SELECT COUNT(*) FROM usage_ids").fetchone()[0]


class RunRepository:
    def __init__(self, db_path):
        self._conn = _connect(db_path)

    def record(self, task, model_mode, usage_id, status, totals, instruction=None):
        self._conn.execute(
            "INSERT INTO runs (task, model_mode, models, status, calls, input_tokens, "
            "cached_input_tokens, output_tokens, cost_cad, usage_id, instruction) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                task, model_mode, ",".join(totals["models"]), status, totals["calls"],
                totals["input_tokens"], totals["cached_input_tokens"], totals["output_tokens"],
                totals["cost_cad"], usage_id, instruction,
            ),
        )
        self._conn.commit()

    def refinements(self, limit=100):
        rows = self._conn.execute(
            "SELECT created_at, instruction, models, cost_cad FROM runs "
            "WHERE instruction IS NOT NULL ORDER BY created_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [Refinement(*row) for row in rows]

    def spend_by_month(self):
        return self._spend_by("strftime('%Y-%m', created_at)", "label DESC")

    def spend_by_task(self):
        return self._spend_by("task", "cost_cad DESC")

    def total(self):
        row = self._conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT usage_id), COALESCE(SUM(cost_cad), 0) FROM runs"
        ).fetchone()
        return Spend("all", *row)

    def _spend_by(self, label_sql, order_sql):
        rows = self._conn.execute(
            f"SELECT {label_sql} AS label, COUNT(*), COUNT(DISTINCT usage_id), SUM(cost_cad) AS cost_cad "
            f"FROM runs GROUP BY label ORDER BY {order_sql}"
        ).fetchall()
        return [Spend(*row) for row in rows]


def _validate_step(step_kind, prompt_name, order_index):
    if step_kind not in VALID_STEP_KINDS:
        raise ValueError(
            f"step_kind {step_kind!r} not in {VALID_STEP_KINDS}"
        )
    if step_kind == "prompt" and not prompt_name:
        raise ValueError("prompt steps require a prompt_name")
    if not ORDER_MIN <= order_index <= ORDER_MAX:
        raise ValueError(
            f"order_index {order_index} outside {ORDER_MIN}..{ORDER_MAX}"
        )


# ---- Glossary source tables ----

class _TermRepoBase:
    # Subclasses set: _TABLE, _ROW_TYPE, _SELECT_COLS.
    _TABLE = None
    _ROW_TYPE = None
    _SELECT_COLS = None
    
    def __init__(self, db_path):
        self._conn = _connect(db_path)
    
    def delete(self, entry_id):
        self._conn.execute(f"DELETE FROM {self._TABLE} WHERE id = ?", (entry_id,))
        self._conn.commit()
    
    def count(self):
        row = self._conn.execute(f"SELECT COUNT(*) FROM {self._TABLE}").fetchone()
        return row[0]
    
    def wipe(self):
        self._conn.execute(f"DELETE FROM {self._TABLE}")
        self._conn.commit()
    
    def entries(self, limit=None):
        sql = f"SELECT {self._SELECT_COLS} FROM {self._TABLE} ORDER BY en_term"
        if limit is not None:
            sql += f" LIMIT {int(limit)}"
        rows = self._conn.execute(sql).fetchall()
        return [self._ROW_TYPE(*r) for r in rows]
    
    def search(self, query=None, limit=None):
        sql = f"SELECT {self._SELECT_COLS} FROM {self._TABLE}"
        params = []
        if query:
            cols = [c.strip() for c in self._SELECT_COLS.split(",")]
            search_cols = [c for c in cols if c not in ("id", "created_at")]
            sql += " WHERE " + " OR ".join(f"{c} LIKE ?" for c in search_cols)
            params.extend([f"%{query}%"] * len(search_cols))
        sql += " ORDER BY en_term"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [self._ROW_TYPE(*r) for r in rows]
    
    def get(self, entry_id):
        row = self._conn.execute(
            f"SELECT {self._SELECT_COLS} FROM {self._TABLE} WHERE id = ?",
            (entry_id,),
        ).fetchone()
        return self._ROW_TYPE(*row) if row else None


class AcronymRepository(_TermRepoBase):
    _TABLE = "acronyms"
    _ROW_TYPE = Acronym
    _SELECT_COLS = "id, en_term, fr_term, detail_en, detail_fr, comments, created_at"
    
    def add(self, en_term, fr_term, detail_en=None, detail_fr=None, comments=None):
        cur = self._conn.cursor()
        cur.execute(
            "INSERT INTO acronyms (en_term, fr_term, detail_en, detail_fr, comments) "
            "VALUES (?, ?, ?, ?, ?)",
            (en_term, fr_term, detail_en, detail_fr, comments),
        )
        source_id = cur.lastrowid
        self._conn.commit()
        return source_id
    
    def update(self, entry_id, en_term, fr_term,
               detail_en=None, detail_fr=None, comments=None):
        self._conn.execute(
            "UPDATE acronyms SET en_term = ?, fr_term = ?, detail_en = ?, "
            "detail_fr = ?, comments = ? WHERE id = ?",
            (en_term, fr_term, detail_en, detail_fr, comments, entry_id),
        )
        self._conn.commit()
    
    def import_rows(self, rows):
        # rows: iterable of dicts. Bulk insert.
        count = 0
        for r in rows:
            self.add(
                en_term=r["en_term"], fr_term=r["fr_term"],
                detail_en=r.get("detail_en"), detail_fr=r.get("detail_fr"),
                comments=r.get("comments"),
            )
            count += 1
        return count


class TechnicalTermRepository(_TermRepoBase):
    _TABLE = "technical_terms"
    _ROW_TYPE = TechnicalTerm
    _SELECT_COLS = ("id, en_term, fr_term, alternate, french_to_avoid, "
                    "context, comments, created_at")
    
    def add(self, en_term, fr_term, alternate=None, french_to_avoid=None,
            context=None, comments=None):
        cur = self._conn.cursor()
        cur.execute(
            "INSERT INTO technical_terms "
            "(en_term, fr_term, alternate, french_to_avoid, context, comments) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (en_term, fr_term, alternate, french_to_avoid, context, comments),
        )
        source_id = cur.lastrowid
        self._conn.commit()
        return source_id
    
    def update(self, entry_id, en_term, fr_term,
               alternate=None, french_to_avoid=None,
               context=None, comments=None):
        self._conn.execute(
            "UPDATE technical_terms SET en_term = ?, fr_term = ?, alternate = ?, "
            "french_to_avoid = ?, context = ?, comments = ? WHERE id = ?",
            (en_term, fr_term, alternate, french_to_avoid, context, comments,
             entry_id),
        )
        self._conn.commit()
    
    def import_rows(self, rows):
        count = 0
        for r in rows:
            self.add(
                en_term=r["en_term"], fr_term=r["fr_term"],
                alternate=r.get("alternate"),
                french_to_avoid=r.get("french_to_avoid"),
                context=r.get("context"), comments=r.get("comments"),
            )
            count += 1
        return count


class PlaceNameRepository(_TermRepoBase):
    _TABLE = "place_names"
    _ROW_TYPE = PlaceName
    _SELECT_COLS = ("id, en_term, fr_term, french_to_avoid, context, "
                    "guidance_type, link, comments, created_at")
    
    def add(self, en_term, fr_term, french_to_avoid=None, context=None,
            guidance_type=None, link=None, comments=None):
        cur = self._conn.cursor()
        cur.execute(
            "INSERT INTO place_names "
            "(en_term, fr_term, french_to_avoid, context, "
            "guidance_type, link, comments) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (en_term, fr_term, french_to_avoid, context,
             guidance_type, link, comments),
        )
        source_id = cur.lastrowid
        self._conn.commit()
        return source_id
    
    def update(self, entry_id, en_term, fr_term,
               french_to_avoid=None, context=None,
               guidance_type=None, link=None, comments=None):
        self._conn.execute(
            "UPDATE place_names SET en_term = ?, fr_term = ?, "
            "french_to_avoid = ?, context = ?, guidance_type = ?, "
            "link = ?, comments = ? WHERE id = ?",
            (en_term, fr_term, french_to_avoid, context,
             guidance_type, link, comments, entry_id),
        )
        self._conn.commit()
    
    def import_rows(self, rows):
        count = 0
        for r in rows:
            self.add(
                en_term=r["en_term"], fr_term=r["fr_term"],
                french_to_avoid=r.get("french_to_avoid"),
                context=r.get("context"),
                guidance_type=r.get("guidance_type"),
                link=r.get("link"),
                comments=r.get("comments"),
            )
            count += 1
        return count


class SpeciesNameRepository(_TermRepoBase):
    _TABLE = "species_names"
    _ROW_TYPE = SpeciesName
    _SELECT_COLS = ("id, en_term, fr_term, scientific_name, french_to_avoid, "
                    "comments, created_at")
    
    def add(self, en_term, fr_term, scientific_name=None,
            french_to_avoid=None, comments=None):
        cur = self._conn.cursor()
        cur.execute(
            "INSERT INTO species_names "
            "(en_term, fr_term, scientific_name, french_to_avoid, comments) "
            "VALUES (?, ?, ?, ?, ?)",
            (en_term, fr_term, scientific_name, french_to_avoid, comments),
        )
        source_id = cur.lastrowid
        self._conn.commit()
        return source_id
    
    def update(self, entry_id, en_term, fr_term, scientific_name=None,
               french_to_avoid=None, comments=None):
        self._conn.execute(
            "UPDATE species_names SET en_term = ?, fr_term = ?, "
            "scientific_name = ?, french_to_avoid = ?, comments = ? WHERE id = ?",
            (en_term, fr_term, scientific_name, french_to_avoid, comments,
             entry_id),
        )
        self._conn.commit()
    
    def import_rows(self, rows):
        count = 0
        for r in rows:
            self.add(
                en_term=r["en_term"], fr_term=r["fr_term"],
                scientific_name=r.get("scientific_name"),
                french_to_avoid=r.get("french_to_avoid"),
                comments=r.get("comments"),
            )
            count += 1
        return count


class TableVariableRepository(_TermRepoBase):
    _TABLE = "table_variables"
    _ROW_TYPE = TableVariable
    _SELECT_COLS = "id, en_term, fr_term, count, comments, created_at"
    
    def add(self, en_term, fr_term, count=None, comments=None):
        cur = self._conn.cursor()
        cur.execute(
            "INSERT INTO table_variables (en_term, fr_term, count, comments) "
            "VALUES (?, ?, ?, ?)",
            (en_term, fr_term, count, comments),
        )
        source_id = cur.lastrowid
        self._conn.commit()
        return source_id
    
    # count is set at import and is not user-editable, so update() leaves it
    # alone to avoid wiping it on every edit from the data_editor.
    def update(self, entry_id, en_term, fr_term, comments=None):
        self._conn.execute(
            "UPDATE table_variables SET en_term = ?, fr_term = ?, comments = ? "
            "WHERE id = ?",
            (en_term, fr_term, comments, entry_id),
        )
        self._conn.commit()
    
    def import_rows(self, rows):
        count = 0
        for r in rows:
            self.add(
                en_term=r["en_term"], fr_term=r["fr_term"],
                count=r.get("count"), comments=r.get("comments"),
            )
            count += 1
        return count


# Registry used by the UI to iterate categories without a switch statement.
TERM_REPOS = {
    "acronym": AcronymRepository,
    "technical": TechnicalTermRepository,
    "place": PlaceNameRepository,
    "species": SpeciesNameRepository,
    "table_variable": TableVariableRepository,
}
