CREATE TABLE IF NOT EXISTS prompts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    version INTEGER NOT NULL,
    body TEXT NOT NULL,
    author TEXT,
    category TEXT NOT NULL DEFAULT 'proofread',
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
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- task: 'proofread' | 'format'. Proofreading workflows keep their steps in
    -- workflow_steps; formatting workflows keep theirs in format_definitions.
    task TEXT NOT NULL DEFAULT 'proofread',
    audience TEXT NOT NULL DEFAULT 'staff' CHECK (audience IN ('staff', 'author', 'both')),
    publication_type TEXT,
    sort_order INTEGER NOT NULL DEFAULT 100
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

-- Which MODELS registry entries run each model task (src/helpers.MODEL_TASKS):
-- a fast and a high-quality model, and which of the two is the default.
-- A task with no row uses src/helpers.TASK_DEFAULTS.
CREATE TABLE IF NOT EXISTS model_assignments (
    task TEXT PRIMARY KEY,
    fast_model TEXT NOT NULL,
    high_model TEXT NOT NULL,
    default_mode TEXT NOT NULL DEFAULT 'fast' CHECK (default_mode IN ('fast', 'high')),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Per-category source tables. Each mirrors a sheet from the original CSAS
-- terms spreadsheet; columns reflect only the fields that category actually
-- carries, so there are no "this field doesn't apply" nulls.

CREATE TABLE IF NOT EXISTS acronyms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    en_term TEXT NOT NULL,
    fr_term TEXT NOT NULL,
    detail_en TEXT,
    detail_fr TEXT,
    comments TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS technical_terms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    en_term TEXT NOT NULL,
    fr_term TEXT NOT NULL,
    alternate TEXT,
    french_to_avoid TEXT,
    context TEXT,
    comments TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS place_names (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    en_term TEXT NOT NULL,
    fr_term TEXT NOT NULL,
    french_to_avoid TEXT,
    context TEXT,
    guidance_type TEXT,
    link TEXT,
    comments TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS species_names (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    en_term TEXT NOT NULL,
    fr_term TEXT NOT NULL,
    scientific_name TEXT,
    french_to_avoid TEXT,
    comments TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS table_variables (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    en_term TEXT NOT NULL,
    fr_term TEXT NOT NULL,
    count INTEGER,
    comments TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Anonymous usage IDs: a random ID stored in a browser cookie (src/access.py).
-- Counts distinct users without storing names, emails, or IP addresses.
CREATE TABLE IF NOT EXISTS usage_ids (
    usage_id TEXT PRIMARY KEY,
    sessions INTEGER NOT NULL DEFAULT 1,
    first_seen TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- One row per proofread or summary run that made LLM calls: tokens summed over
-- every call, and the cost at our billed price (src/helpers.call_cost). models
-- lists every MODELS key the run used, comma-separated. usage_id is the
-- anonymous ID above, when the run came from the app. instruction is the
-- reviewer's text for a refinement run, kept so recurring instructions can be
-- turned into prompt revisions or glossary entries.
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task TEXT NOT NULL,
    model_mode TEXT,
    models TEXT NOT NULL,
    status TEXT NOT NULL,
    calls INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL,
    cached_input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    cost_cad REAL NOT NULL,
    usage_id TEXT,
    instruction TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_runs_created ON runs (created_at);

-- Formatting (src/formatting). A publication type is a family of documents
-- with a shared layout; a reference list is an editable lookup table that
-- formatting rules point at.
CREATE TABLE IF NOT EXISTS publication_types (
    slug TEXT PRIMARY KEY,
    name_en TEXT NOT NULL,
    name_fr TEXT NOT NULL,
    deleted_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reference_lists (
    slug TEXT PRIMARY KEY,
    name_en TEXT NOT NULL,
    name_fr TEXT NOT NULL,
    description TEXT,
    publication_type TEXT,
    deleted_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Append-only version history for everything a maintainer can edit: a
-- workflow's stages and rules, a publication type's regions and facts, and a
-- reference list's columns and rows. body is JSON. The live version is the
-- highest 'published' one; there is at most one 'draft' per (kind, slug).
-- 'original' is a newer shipped version that has not been published over the
-- maintainer's own edits.
CREATE TABLE IF NOT EXISTS format_definitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('workflow', 'publication_type', 'reference_list')),
    slug TEXT NOT NULL,
    version INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft', 'published', 'original')),
    is_original INTEGER NOT NULL DEFAULT 0,
    body TEXT NOT NULL,
    author TEXT,
    note TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (kind, slug, version)
);

CREATE TABLE IF NOT EXISTS templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    publication_type TEXT NOT NULL,
    template_key TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('en', 'fr')),
    filename TEXT NOT NULL,
    docx BLOB NOT NULL,
    derived TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    uploaded_by TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    used_at TIMESTAMP
);

-- A key with no row uses src/repositories.APP_SETTING_DEFAULTS.
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- One row per formatting run. results is JSON: one entry per rule with its
-- status, findings, and whether a manual item was ticked.
CREATE TABLE IF NOT EXISTS format_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workflow_slug TEXT NOT NULL,
    workflow_version INTEGER NOT NULL,
    app TEXT NOT NULL CHECK (app IN ('staff', 'author')),
    stages TEXT NOT NULL,
    document_name TEXT,
    results TEXT NOT NULL,
    usage_id TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- For workflows run together: JSON [[slug, version], ...] in the order they
    -- ran. Empty for a run of one workflow.
    parts TEXT
);

CREATE INDEX IF NOT EXISTS idx_format_runs_created ON format_runs (created_at);

-- Formatting workflows saved on the Format page to run together, shared by
-- everyone. name is JSON {"en", "fr"}; workflows is a JSON list of workflow
-- slugs in the order they run.
CREATE TABLE IF NOT EXISTS format_combinations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    workflows TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Word templates uploaded in Settings. template_key says what the template
-- is for within its publication type (a series, a document type). derived is
-- JSON read from the file on upload: the text of each region, the styles in
-- use, and a fingerprint of each image. One template per (publication_type,
-- template_key, language) is active; earlier uploads are kept, inactive.
-- used_at is empty for a new upload that has not been put into use yet.
CREATE TABLE IF NOT EXISTS templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    publication_type TEXT NOT NULL,
    template_key TEXT NOT NULL,
    language TEXT NOT NULL CHECK (language IN ('en', 'fr')),
    filename TEXT NOT NULL,
    docx BLOB NOT NULL,
    derived TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    uploaded_by TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    used_at TIMESTAMP
);
