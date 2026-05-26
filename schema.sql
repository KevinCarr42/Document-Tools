CREATE TABLE IF NOT EXISTS prompts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    version INTEGER NOT NULL,
    body TEXT NOT NULL,
    author TEXT,
    deleted_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (name, version)
);

CREATE INDEX IF NOT EXISTS idx_prompts_active ON prompts (name, version DESC);

CREATE TABLE IF NOT EXISTS workflows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT,
    requires_source INTEGER NOT NULL DEFAULT 0,
    locked INTEGER NOT NULL DEFAULT 0,
    deleted_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS workflow_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workflow_id INTEGER NOT NULL REFERENCES workflows (id) ON DELETE CASCADE,
    order_index INTEGER NOT NULL CHECK (order_index BETWEEN 1 AND 9999),
    step_kind TEXT NOT NULL,
    prompt_name TEXT,
    locked_order INTEGER NOT NULL DEFAULT 0,
    UNIQUE (workflow_id, order_index)
);

CREATE INDEX IF NOT EXISTS idx_workflow_steps_workflow ON workflow_steps (workflow_id, order_index);

CREATE TABLE IF NOT EXISTS glossary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    en_term TEXT NOT NULL,
    en_lemma TEXT NOT NULL,
    fr_term TEXT NOT NULL,
    fr_lemma TEXT NOT NULL,
    alternate TEXT,
    french_to_avoid TEXT,
    scientific_name TEXT,
    context TEXT,
    comments TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_glossary_en_lemma ON glossary (en_lemma, category);

CREATE INDEX IF NOT EXISTS idx_glossary_fr_lemma ON glossary (fr_lemma, category);
