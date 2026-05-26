import sqlite3
from collections import namedtuple
from pathlib import Path

from src.nlp import lemma

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema.sql"

# Cascade pivot: collisions at order < PIVOT push displaced rows up (+1),
# collisions at order >= PIVOT push them down (-1). Keeps the "1 = first,
# 9999 = last" intuition stable when inserting near either end.
ORDER_CASCADE_PIVOT = 5000
ORDER_MIN = 1
ORDER_MAX = 9999

VALID_STEP_KINDS = ("prompt", "lexical")


class OrderCollisionError(ValueError):
    pass


Prompt = namedtuple("Prompt", [
    "id", "name", "version", "body", "author", "deleted_at", "created_at",
])

Workflow = namedtuple("Workflow", [
    "id", "slug", "name", "description", "requires_source", "locked",
    "deleted_at", "created_at",
])

WorkflowStep = namedtuple("WorkflowStep", [
    "id", "workflow_id", "order_index", "step_kind", "prompt_name",
    "locked_order",
])

GlossaryEntry = namedtuple("GlossaryEntry", [
    "id", "category", "en_term", "en_lemma", "fr_term", "fr_lemma",
    "alternate", "french_to_avoid", "scientific_name",
    "context", "comments", "created_at",
])


def _connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    _migrate(conn)
    apply_schema(conn)
    return conn


def apply_schema(conn):
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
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
    
    # Some older versions may have created prompts without deleted_at.
    prompts_cols = _table_columns(conn, "prompts")
    if prompts_cols and "deleted_at" not in prompts_cols:
        cursor.execute("ALTER TABLE prompts ADD COLUMN deleted_at TIMESTAMP")
        conn.commit()


class PromptRepository:
    _COLS = "id, name, version, body, author, deleted_at, created_at"
    
    def __init__(self, db_path):
        self._conn = _connect(db_path)
    
    def active(self, name):
        # Latest non-deleted version of `name`, or None.
        row = self._conn.execute(
            f"SELECT {self._COLS} FROM prompts "
            "WHERE name = ? AND deleted_at IS NULL "
            "ORDER BY version DESC LIMIT 1",
            (name,),
        ).fetchone()
        return Prompt(*row) if row else None
    
    def save_version(self, name, body, author):
        # Next version is max(version) + 1 regardless of deletion state, so a
        # restored prompt keeps a monotonic version sequence.
        row = self._conn.execute(
            "SELECT MAX(version) FROM prompts WHERE name = ?", (name,),
        ).fetchone()
        next_version = (row[0] or 0) + 1
        self._conn.execute(
            "INSERT INTO prompts (name, version, body, author) VALUES (?, ?, ?, ?)",
            (name, next_version, body, author),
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
    
    def list_active_names(self):
        # Names with at least one non-deleted version, sorted alphabetically,
        # paired with their latest version number.
        rows = self._conn.execute(
            "SELECT name, MAX(version) FROM prompts "
            "WHERE deleted_at IS NULL "
            "GROUP BY name ORDER BY name"
        ).fetchall()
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
        "deleted_at, created_at"
    )
    _STEP_COLS = (
        "id, workflow_id, order_index, step_kind, prompt_name, locked_order"
    )
    
    def __init__(self, db_path):
        self._conn = _connect(db_path)
    
    # ---- workflows ----
    
    def list_active(self):
        rows = self._conn.execute(
            f"SELECT {self._WF_COLS} FROM workflows "
            "WHERE deleted_at IS NULL ORDER BY name"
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
    
    def create(self, slug, name, description=None, requires_source=False, locked=False):
        self._conn.execute(
            "INSERT INTO workflows (slug, name, description, requires_source, locked) "
            "VALUES (?, ?, ?, ?, ?)",
            (slug, name, description, int(bool(requires_source)), int(bool(locked))),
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
    
    def restore(self, workflow_id):
        self._conn.execute(
            "UPDATE workflows SET deleted_at = NULL WHERE id = ?",
            (workflow_id,),
        )
        self._conn.commit()
    
    # ---- workflow steps ----
    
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
        # Returns [(order_index, locked_order), ...] for the workflow's steps,
        # ordered ascending. Useful for the UI's "in use" hint.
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
    
    def delete_step(self, step_id):
        self._conn.execute("DELETE FROM workflow_steps WHERE id = ?", (step_id,))
        self._conn.commit()
    
    def _make_room(self, workflow_id, target_order, exclude_step_id):
        # If the target slot is occupied by a non-locked step, cascade
        # consecutive occupants in the pivot-derived direction. Raise if a
        # locked occupant or the [1, 9999] boundary blocks the cascade.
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
        # SQLite enforces UNIQUE per row inside an UPDATE, so a single
        # arithmetic statement over the chain would collide mid-walk. Shift
        # rows individually, starting from the farthest end of the chain.
        for old_order in reversed(chain_orders):
            self._conn.execute(
                "UPDATE workflow_steps SET order_index = ? "
                "WHERE workflow_id = ? AND order_index = ? AND id != ?",
                (old_order + direction, workflow_id, old_order, exclude),
            )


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


class GlossaryRepository:
    _COLS = (
        "id, category, en_term, en_lemma, fr_term, fr_lemma, "
        "alternate, french_to_avoid, scientific_name, "
        "context, comments, created_at"
    )
    
    def __init__(self, db_path):
        self._conn = _connect(db_path)
    
    def add(self, category, en_term, fr_term,
            alternate=None, french_to_avoid=None, scientific_name=None,
            context=None, comments=None):
        en_lemma = lemma(en_term, "en", category=category)
        fr_lemma = lemma(fr_term, "fr", category=category)
        self._conn.execute(
            "INSERT INTO glossary (category, en_term, en_lemma, fr_term, fr_lemma, "
            "alternate, french_to_avoid, scientific_name, context, comments) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (category, en_term, en_lemma, fr_term, fr_lemma,
             alternate, french_to_avoid, scientific_name, context, comments),
        )
        self._conn.commit()
    
    def update(self, entry_id, category=None, en_term=None, fr_term=None,
               alternate=None, french_to_avoid=None, scientific_name=None,
               context=None, comments=None):
        existing = self._conn.execute(
            "SELECT category, en_term, fr_term FROM glossary WHERE id = ?",
            (entry_id,),
        ).fetchone()
        if existing is None:
            raise ValueError(f"glossary entry {entry_id} not found")
        cur_category, cur_en, cur_fr = existing
        new_category = cur_category if category is None else category
        new_en = cur_en if en_term is None else en_term
        new_fr = cur_fr if fr_term is None else fr_term
        en_lemma = lemma(new_en, "en", category=new_category)
        fr_lemma = lemma(new_fr, "fr", category=new_category)
        self._conn.execute(
            "UPDATE glossary SET category = ?, en_term = ?, en_lemma = ?, "
            "fr_term = ?, fr_lemma = ?, alternate = ?, french_to_avoid = ?, "
            "scientific_name = ?, context = ?, comments = ? WHERE id = ?",
            (new_category, new_en, en_lemma, new_fr, fr_lemma,
             alternate, french_to_avoid, scientific_name, context, comments,
             entry_id),
        )
        self._conn.commit()
    
    def delete(self, entry_id):
        self._conn.execute("DELETE FROM glossary WHERE id = ?", (entry_id,))
        self._conn.commit()
    
    def import_rows(self, rows):
        # rows: iterable of dicts with keys 'category', 'en_term', 'fr_term' and
        # optional 'alternate', 'french_to_avoid', 'scientific_name', 'context',
        # 'comments'. Bulk-insert; computes both lemmas per row.
        prepared = []
        for row in rows:
            category = row["category"]
            en_term = row["en_term"]
            fr_term = row["fr_term"]
            prepared.append((
                category, en_term, lemma(en_term, "en", category=category),
                fr_term, lemma(fr_term, "fr", category=category),
                row.get("alternate"), row.get("french_to_avoid"),
                row.get("scientific_name"),
                row.get("context"), row.get("comments"),
            ))
        self._conn.executemany(
            "INSERT INTO glossary (category, en_term, en_lemma, fr_term, fr_lemma, "
            "alternate, french_to_avoid, scientific_name, context, comments) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            prepared,
        )
        self._conn.commit()
        return len(prepared)
    
    def wipe(self):
        self._conn.execute("DELETE FROM glossary")
        self._conn.commit()
    
    def entries(self, categories=None):
        sql = f"SELECT {self._COLS} FROM glossary"
        params = []
        if categories:
            placeholders = ",".join("?" * len(categories))
            sql += f" WHERE category IN ({placeholders})"
            params.extend(categories)
        rows = self._conn.execute(sql, params).fetchall()
        return [GlossaryEntry(*row) for row in rows]
    
    def search(self, query=None, categories=None, limit=200):
        # Case-insensitive substring match across en_term and fr_term.
        clauses = []
        params = []
        if query:
            clauses.append("(en_term LIKE ? OR fr_term LIKE ?)")
            params.extend([f"%{query}%", f"%{query}%"])
        if categories:
            placeholders = ",".join("?" * len(categories))
            clauses.append(f"category IN ({placeholders})")
            params.extend(categories)
        sql = f"SELECT {self._COLS} FROM glossary"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY category, en_term LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [GlossaryEntry(*row) for row in rows]
    
    def lookup_lemma(self, lemma_text, lang, categories=None):
        if lang == "en":
            col = "en_lemma"
        elif lang == "fr":
            col = "fr_lemma"
        else:
            raise ValueError(f"lang must be 'en' or 'fr', got {lang!r}")
        sql = f"SELECT {self._COLS} FROM glossary WHERE {col} = ?"
        params = [lemma_text]
        if categories:
            placeholders = ",".join("?" * len(categories))
            sql += f" AND category IN ({placeholders})"
            params.extend(categories)
        rows = self._conn.execute(sql, params).fetchall()
        return [GlossaryEntry(*row) for row in rows]
    
    def count(self, category=None):
        if category is None:
            row = self._conn.execute("SELECT COUNT(*) FROM glossary").fetchone()
        else:
            row = self._conn.execute(
                "SELECT COUNT(*) FROM glossary WHERE category = ?", (category,),
            ).fetchone()
        return row[0]
    
    def categories(self):
        rows = self._conn.execute(
            "SELECT DISTINCT category FROM glossary ORDER BY category"
        ).fetchall()
        return [row[0] for row in rows]
    
    def recompute_lemmas(self):
        # Refresh en_lemma and fr_lemma for every row. Call from a maintenance
        # script when the spaCy model version changes.
        rows = self._conn.execute(
            "SELECT id, category, en_term, fr_term FROM glossary"
        ).fetchall()
        updates = [
            (lemma(en_term, "en", category=category),
             lemma(fr_term, "fr", category=category),
             row_id)
            for row_id, category, en_term, fr_term in rows
        ]
        self._conn.executemany(
            "UPDATE glossary SET en_lemma = ?, fr_lemma = ? WHERE id = ?",
            updates,
        )
        self._conn.commit()
        return len(updates)
