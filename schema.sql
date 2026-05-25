CREATE TABLE IF NOT EXISTS prompts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    step        TEXT NOT NULL,
    name        TEXT NOT NULL,
    version     INTEGER NOT NULL,
    body        TEXT NOT NULL,
    author      TEXT,
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (step, name, version)
);

CREATE INDEX IF NOT EXISTS idx_prompts_active
    ON prompts (step, name, version DESC);

CREATE TABLE IF NOT EXISTS glossary (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    category        TEXT NOT NULL,
    en_term         TEXT NOT NULL,
    en_lemma        TEXT NOT NULL,
    fr_term         TEXT NOT NULL,
    fr_lemma        TEXT NOT NULL,
    alternate       TEXT,
    french_to_avoid TEXT,
    scientific_name TEXT,
    context         TEXT,
    comments        TEXT,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_glossary_en_lemma
    ON glossary (en_lemma, category);

CREATE INDEX IF NOT EXISTS idx_glossary_fr_lemma
    ON glossary (fr_lemma, category);
