import sqlite3
from collections import namedtuple
from pathlib import Path

from src.nlp import lemma

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema.sql"

Prompt = namedtuple("Prompt", [
    "id", "step", "name", "version", "body", "author", "created_at",
])

GlossaryEntry = namedtuple("GlossaryEntry", [
    "id", "category", "en_term", "en_lemma", "fr_term", "fr_lemma",
    "alternate", "french_to_avoid", "scientific_name",
    "context", "comments", "created_at",
])


def _connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def apply_schema(conn):
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


class PromptRepository:
    def __init__(self, db_path):
        self._conn = _connect(db_path)
        apply_schema(self._conn)
    
    def active(self, step, name="default"):
        row = self._conn.execute(
            "SELECT id, step, name, version, body, author, created_at "
            "FROM prompts WHERE step = ? AND name = ? "
            "ORDER BY version DESC LIMIT 1",
            (step, name),
        ).fetchone()
        return Prompt(*row) if row else None
    
    def save_version(self, step, name, body, author):
        row = self._conn.execute(
            "SELECT MAX(version) FROM prompts WHERE step = ? AND name = ?",
            (step, name),
        ).fetchone()
        next_version = (row[0] or 0) + 1
        self._conn.execute(
            "INSERT INTO prompts (step, name, version, body, author) "
            "VALUES (?, ?, ?, ?, ?)",
            (step, name, next_version, body, author),
        )
        self._conn.commit()
        return next_version
    
    def list_versions(self, step, name="default"):
        rows = self._conn.execute(
            "SELECT id, step, name, version, body, author, created_at "
            "FROM prompts WHERE step = ? AND name = ? "
            "ORDER BY version DESC",
            (step, name),
        ).fetchall()
        return [Prompt(*row) for row in rows]
    
    def list_steps(self):
        rows = self._conn.execute(
            "SELECT DISTINCT step, name FROM prompts ORDER BY step, name"
        ).fetchall()
        return [(step, name) for step, name in rows]


class GlossaryRepository:
    _COLS = (
        "id, category, en_term, en_lemma, fr_term, fr_lemma, "
        "alternate, french_to_avoid, scientific_name, "
        "context, comments, created_at"
    )
    
    def __init__(self, db_path):
        self._conn = _connect(db_path)
        apply_schema(self._conn)
    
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
