import json
from collections import namedtuple

from src.formatting.methods import FACT_METHODS, REGION_METHODS, compile_pattern
from src.formatting.report import pick
from src.formatting.rule_types import RULE_TYPES
from src.repositories import WorkflowRepository, _connect

KINDS = ("workflow", "publication_type", "reference_list")
LANGUAGES = ("en", "fr")
MODES = ("fix", "check", "ai", "manual")
SEVERITIES = ("problem", "check_this")
SECOND_DOCUMENT = ("none", "optional", "required")
COLUMN_TYPES = ("text", "choice", "yes_no")
EXPORT_FORMAT = 1

# body is the parsed JSON, not the stored text.
Definition = namedtuple("Definition", [
    "id", "kind", "slug", "version", "status", "is_original", "body",
    "author", "note", "created_at",
])

PublicationType = namedtuple("PublicationType", [
    "slug", "name_en", "name_fr", "deleted_at", "created_at",
])

ReferenceList = namedtuple("ReferenceList", [
    "slug", "name_en", "name_fr", "description", "publication_type",
    "deleted_at", "created_at",
])

# action — "add" | "replace" | "unchanged"
ImportChange = namedtuple("ImportChange", ["kind", "slug", "action"])


class DefinitionError(ValueError):
    def __init__(self, problems):
        super().__init__(" ".join(problems))
        self.problems = problems


# ---- Validation ----
# Each validator returns a list of plain-language problems; empty means valid.
# They are worded for the Settings screens, so they name things by their
# on-screen title rather than by key.

def _missing_languages(text):
    if not isinstance(text, dict):
        return list(LANGUAGES)
    return [language for language in LANGUAGES if not str(text.get(language) or "").strip()]


def _no_language(text):
    return len(_missing_languages(text)) == len(LANGUAGES)


# The language left empty when the other one is filled in, or None. A workflow
# can be saved and published like that; the gap is pointed out, not refused.
def missing_language(text):
    missing = _missing_languages(text)
    if len(missing) == 1:
        return missing[0]
    return None


# What a workflow still needs translated: [(what, name, language)], where what
# is workflow_name, workflow_description, stage_name, rule_title, or rule_help.
def missing_translations(body):
    found = []
    for what, text in (("workflow_name", body.get("name")), ("workflow_description", body.get("description"))):
        if missing_language(text):
            found.append((what, "", missing_language(text)))
    for stage in body.get("stages") or []:
        stage_name = _label(stage.get("name"), stage.get("key") or "")
        if missing_language(stage.get("name")):
            found.append(("stage_name", stage_name, missing_language(stage.get("name"))))
        for rule in stage.get("rules") or []:
            title = _label(rule.get("title"), rule.get("key") or "")
            for what, text in (("rule_title", rule.get("title")), ("rule_help", rule.get("help"))):
                if missing_language(text):
                    found.append((what, title, missing_language(text)))
    return found


def _label(text, fallback):
    if isinstance(text, dict):
        return text.get("en") or text.get("fr") or fallback
    return fallback


def _rules(body):
    return [
        rule
        for stage in body.get("stages") or []
        if isinstance(stage, dict)
        for rule in stage.get("rules") or []
        if isinstance(rule, dict)
    ]


# Convention: any rule setting or fact that points at a reference list uses
# the key "list". Validation and export both rely on it.
def referenced_lists(body):
    slugs = set()
    for rule in _rules(body):
        list_slug = (rule.get("settings") or {}).get("list")
        if list_slug:
            slugs.add(list_slug)
    for fact in body.get("facts") or []:
        if isinstance(fact, dict) and fact.get("list"):
            slugs.add(fact["list"])
    return sorted(slugs)


def included_workflows(body):
    slugs = []
    for rule in _rules(body):
        slug = (rule.get("settings") or {}).get("workflow")
        if rule.get("type") == "include" and slug and slug not in slugs:
            slugs.append(slug)
    return slugs


def _validate_rule(rule, rule_keys, known_rule_types, known_lists):
    problems = []
    title = _label(rule.get("title"), rule.get("key") or "untitled rule")
    key = rule.get("key")
    if not key:
        problems.append(f"The rule '{title}' has no key.")
    elif key in rule_keys:
        problems.append(f"Two rules share the key '{key}'.")
    rule_keys.add(key)
    if _no_language(rule.get("title")):
        problems.append(f"The rule '{title}' needs a title in English or in French.")
    rule_type = rule.get("type")
    if not rule_type:
        problems.append(f"The rule '{title}' has no rule type.")
    elif known_rule_types is not None and rule_type not in known_rule_types:
        problems.append(
            f"The rule '{title}' uses the rule type '{rule_type}', which this version "
            "of the app does not have. It needs a developer."
        )
    elif known_rule_types is not None and rule_type in RULE_TYPES:
        known = RULE_TYPES[rule_type]
        settings = rule.get("settings") if isinstance(rule.get("settings"), dict) else {}
        if rule.get("mode") in MODES and rule.get("mode") not in known.modes:
            problems.append(f"The rule '{title}' can't be used as that kind of item.")
        for setting in known.settings:
            if setting.required and settings.get(setting.key) in (None, "", [], {}):
                problems.append(f"The rule '{title}' is missing its '{setting.key}' setting.")
    if rule.get("mode") not in MODES:
        problems.append(f"The rule '{title}' must be a fix, a check, an AI check, or a manual item.")
    if rule.get("severity", "problem") not in SEVERITIES:
        problems.append(f"The rule '{title}' must report either 'Problem' or 'Check this'.")
    if not isinstance(rule.get("settings", {}), dict) or not isinstance(rule.get("applies_when", {}), dict):
        problems.append(f"The rule '{title}' has settings in the wrong shape.")
        return problems
    list_slug = rule.get("settings", {}).get("list")
    if list_slug and known_lists is not None and list_slug not in known_lists:
        problems.append(
            f"The rule '{title}' points at the list '{list_slug}', which does not exist "
            "or has not been published."
        )
    return problems


def validate_workflow(body, known_rule_types=None, known_lists=None):
    problems = []
    if _no_language(body.get("name")):
        problems.append("The workflow needs a name in English or in French.")
    if body.get("second_document", "none") not in SECOND_DOCUMENT:
        problems.append("The workflow must say whether a second document is not used, optional, or required.")
    stages = body.get("stages")
    if not isinstance(stages, list) or not stages:
        problems.append("The workflow has no stages.")
        return problems
    stage_keys = set()
    rule_keys = set()
    for position, stage in enumerate(stages, start=1):
        if not isinstance(stage, dict):
            problems.append(f"Stage {position} is in the wrong shape.")
            continue
        name = _label(stage.get("name"), f"stage {position}")
        key = stage.get("key")
        if not key:
            problems.append(f"The stage '{name}' has no key.")
        elif key in stage_keys:
            problems.append(f"Two stages share the key '{key}'.")
        stage_keys.add(key)
        if _no_language(stage.get("name")):
            problems.append(f"The stage '{name}' needs a name in English or in French.")
        for rule in stage.get("rules") or []:
            if not isinstance(rule, dict):
                problems.append(f"A rule in the stage '{name}' is in the wrong shape.")
                continue
            problems.extend(_validate_rule(rule, rule_keys, known_rule_types, known_lists))
    return problems


def validate_reference_list(body, known_rule_types=None, known_lists=None):
    problems = []
    columns = body.get("columns")
    if not isinstance(columns, list) or not columns:
        return ["The list has no columns."]
    choices_by_column = {}
    for column in columns:
        key = column.get("key")
        name = _label(column.get("label"), key or "untitled column")
        if not key:
            problems.append(f"The column '{name}' has no key.")
        elif key in choices_by_column:
            problems.append(f"Two columns share the key '{key}'.")
        if _missing_languages(column.get("label")):
            problems.append(f"The column '{name}' needs a label in English and in French.")
        column_type = column.get("type", "text")
        if column_type not in COLUMN_TYPES:
            problems.append(f"The column '{name}' has an unknown type.")
        if column_type == "choice" and not column.get("choices"):
            problems.append(f"The column '{name}' is a choice but lists no choices.")
        choices_by_column[key] = column.get("choices") if column_type == "choice" else None
    for position, row in enumerate(body.get("rows") or [], start=1):
        unknown = [key for key in row if key not in choices_by_column]
        if unknown:
            problems.append(f"Row {position} has values for columns that don't exist: {', '.join(unknown)}.")
        for key, choices in choices_by_column.items():
            if choices and key in row and row[key] not in choices:
                problems.append(f"Row {position} has '{row[key]}' in '{key}', which is not one of its choices.")
    return problems


def validate_publication_type(body, known_rule_types=None, known_lists=None):
    problems = []
    region_keys = set()
    for region in body.get("regions") or []:
        key = region.get("key")
        name = _label(region.get("label"), key or "untitled region")
        if not key:
            problems.append(f"The region '{name}' has no key.")
        elif key in region_keys:
            problems.append(f"Two regions share the key '{key}'.")
        region_keys.add(key)
        if _missing_languages(region.get("label")):
            problems.append(f"The region '{name}' needs a label in English and in French.")
        if not region.get("method"):
            problems.append(f"The region '{name}' does not say how to find it.")
        elif region["method"] not in REGION_METHODS:
            problems.append(
                f"The region '{name}' is found with '{region['method']}', which this version "
                "of the app does not have. It needs a developer."
            )
        # A region can only build on regions defined before it.
        earlier = [region.get("region"), region.get("after")] + list(region.get("regions") or [])
        for other in earlier:
            if other and (other == key or other not in region_keys):
                problems.append(f"The region '{name}' depends on '{other}', which must be defined before it.")
    fact_keys = set()
    for fact in body.get("facts") or []:
        key = fact.get("key")
        if not key:
            problems.append("A fact has no key.")
        elif key in fact_keys:
            problems.append(f"Two facts share the key '{key}'.")
        fact_keys.add(key)
        if not fact.get("method"):
            problems.append(f"The fact '{key}' does not say how to find it.")
        elif fact["method"] not in FACT_METHODS:
            problems.append(
                f"The fact '{key}' is found with '{fact['method']}', which this version "
                "of the app does not have. It needs a developer."
            )
        if fact.get("method") == "pattern" and compile_pattern(fact.get("pattern")) is None:
            problems.append(f"The fact '{key}' has a pattern that is not valid.")
        if fact.get("region") and fact["region"] not in region_keys:
            problems.append(f"The fact '{key}' looks in the region '{fact['region']}', which is not defined.")
        if fact.get("list") and known_lists is not None and fact["list"] not in known_lists:
            problems.append(
                f"The fact '{key}' points at the list '{fact['list']}', which does not exist "
                "or has not been published."
            )
    return problems


_VALIDATORS = {
    "workflow": validate_workflow,
    "publication_type": validate_publication_type,
    "reference_list": validate_reference_list,
}


def validate(kind, body, known_rule_types=None, known_lists=None):
    if not isinstance(body, dict):
        return ["The definition is in the wrong shape."]
    return _VALIDATORS[kind](body, known_rule_types=known_rule_types, known_lists=known_lists)


# ---- Repository ----

class DefinitionRepository:
    _COLS = "id, kind, slug, version, status, is_original, body, author, note, created_at"

    def __init__(self, db_path):
        self._conn = _connect(db_path)

    def _one(self, where, params):
        row = self._conn.execute(
            f"SELECT {self._COLS} FROM format_definitions WHERE kind = ? AND slug = ? AND {where} "
            "ORDER BY version DESC LIMIT 1",
            params,
        ).fetchone()
        if row is None:
            return None
        return Definition(*row[:6], json.loads(row[6]), *row[7:])

    def live(self, kind, slug):
        return self._one("status = 'published'", (kind, slug))

    def draft(self, kind, slug):
        return self._one("status = 'draft'", (kind, slug))

    def original(self, kind, slug):
        return self._one("is_original = 1", (kind, slug))

    def get_version(self, kind, slug, version):
        return self._one("version = ?", (kind, slug, version))

    def history(self, kind, slug):
        rows = self._conn.execute(
            f"SELECT {self._COLS} FROM format_definitions WHERE kind = ? AND slug = ? "
            "ORDER BY version DESC",
            (kind, slug),
        ).fetchall()
        return [Definition(*row[:6], json.loads(row[6]), *row[7:]) for row in rows]

    def _next_version(self, kind, slug):
        row = self._conn.execute(
            "SELECT MAX(version) FROM format_definitions WHERE kind = ? AND slug = ?",
            (kind, slug),
        ).fetchone()
        return (row[0] or 0) + 1

    def _insert(self, kind, slug, status, is_original, body, author, note=None):
        version = self._next_version(kind, slug)
        self._conn.execute(
            "INSERT INTO format_definitions (kind, slug, version, status, is_original, body, author, note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, slug, version, status, is_original, json.dumps(body, ensure_ascii=False), author, note),
        )
        self._conn.commit()
        return version

    def save_draft(self, kind, slug, body, author=None):
        existing = self.draft(kind, slug)
        if existing is None:
            return self._insert(kind, slug, "draft", 0, body, author)
        self._conn.execute(
            "UPDATE format_definitions SET body = ?, author = ?, created_at = CURRENT_TIMESTAMP WHERE id = ?",
            (json.dumps(body, ensure_ascii=False), author, existing.id),
        )
        self._conn.commit()
        return existing.version

    # Everything with unpublished changes: [(kind, slug)], in the order it
    # must be published (a workflow needs its lists and layout first).
    def list_drafts(self):
        rows = self._conn.execute(
            "SELECT kind, slug FROM format_definitions WHERE status = 'draft' ORDER BY slug"
        ).fetchall()
        order = ("reference_list", "publication_type", "workflow")
        return sorted(((kind, slug) for kind, slug in rows), key=lambda item: order.index(item[0]))

    def discard_draft(self, kind, slug):
        self._conn.execute(
            "DELETE FROM format_definitions WHERE kind = ? AND slug = ? AND status = 'draft'",
            (kind, slug),
        )
        self._conn.commit()

    def published_list_slugs(self):
        rows = self._conn.execute(
            "SELECT DISTINCT d.slug FROM format_definitions d "
            "JOIN reference_lists l ON l.slug = d.slug "
            "WHERE d.kind = 'reference_list' AND d.status = 'published' AND l.deleted_at IS NULL"
        ).fetchall()
        return {row[0] for row in rows}

    def publish(self, kind, slug, note, author=None, known_rule_types=None):
        draft = self.draft(kind, slug)
        if draft is None:
            raise ValueError(f"{kind} '{slug}' has no draft to publish")
        problems = validate(
            kind, draft.body,
            known_rule_types=set(RULE_TYPES) if known_rule_types is None else known_rule_types,
            known_lists=self.published_list_slugs(),
        )
        if problems:
            raise DefinitionError(problems)
        self._conn.execute(
            "UPDATE format_definitions SET status = 'published', note = ?, author = ?, "
            "created_at = CURRENT_TIMESTAMP WHERE id = ?",
            (note, author or draft.author, draft.id),
        )
        self._conn.commit()
        return draft.version

    # A restore never changes what users run: it makes a draft, which then goes
    # through publish like any other edit.
    def restore(self, kind, slug, version, author=None):
        source = self.get_version(kind, slug, version)
        if source is None:
            raise ValueError(f"{kind} '{slug}' has no version {version}")
        return self.save_draft(kind, slug, source.body, author)

    def restore_original(self, kind, slug, author=None):
        source = self.original(kind, slug)
        if source is None:
            raise ValueError(f"{kind} '{slug}' has no original version")
        return self.save_draft(kind, slug, source.body, author)

    # Called by the seed script. The first original of a new item is published.
    # A changed original for an item that is already live is stored but not
    # published, so a release never overrides a maintainer's edits.
    def add_original(self, kind, slug, body, author="seed"):
        latest = self.original(kind, slug)
        if latest is not None and latest.body == body:
            return None
        status = "published" if self.live(kind, slug) is None else "original"
        return self._insert(kind, slug, status, 1, body, author)

    def original_update_available(self, kind, slug):
        latest = self.original(kind, slug)
        live = self.live(kind, slug)
        if latest is None or live is None:
            return False
        return latest.status == "original" and latest.version > live.version and latest.body != live.body

    def create_publication_type(self, slug, name_en, name_fr):
        self._conn.execute(
            "INSERT INTO publication_types (slug, name_en, name_fr) VALUES (?, ?, ?)",
            (slug, name_en, name_fr),
        )
        self._conn.commit()
        return self.get_publication_type(slug)

    def get_publication_type(self, slug):
        row = self._conn.execute(
            "SELECT slug, name_en, name_fr, deleted_at, created_at FROM publication_types WHERE slug = ?",
            (slug,),
        ).fetchone()
        return PublicationType(*row) if row else None

    def list_publication_types(self):
        rows = self._conn.execute(
            "SELECT slug, name_en, name_fr, deleted_at, created_at FROM publication_types "
            "WHERE deleted_at IS NULL ORDER BY name_en"
        ).fetchall()
        return [PublicationType(*row) for row in rows]

    def create_reference_list(self, slug, name_en, name_fr, description=None, publication_type=None):
        self._conn.execute(
            "INSERT INTO reference_lists (slug, name_en, name_fr, description, publication_type) "
            "VALUES (?, ?, ?, ?, ?)",
            (slug, name_en, name_fr, description, publication_type),
        )
        self._conn.commit()
        return self.get_reference_list(slug)

    def get_reference_list(self, slug):
        row = self._conn.execute(
            "SELECT slug, name_en, name_fr, description, publication_type, deleted_at, created_at "
            "FROM reference_lists WHERE slug = ?",
            (slug,),
        ).fetchone()
        return ReferenceList(*row) if row else None

    def list_reference_lists(self):
        rows = self._conn.execute(
            "SELECT slug, name_en, name_fr, description, publication_type, deleted_at, created_at "
            "FROM reference_lists WHERE deleted_at IS NULL ORDER BY name_en"
        ).fetchall()
        return [ReferenceList(*row) for row in rows]


# ---- Export and import ----
# A bundle is one workflow with everything it needs to run elsewhere: the
# workflows it includes, their publication types, and the reference lists any
# of them point at.

# An "include" rule is replaced by the stages of the workflow it names, at the
# place the rule stands. Each of those stages keeps its own name and rules,
# and remembers the stage it was included into ("parent"), which is what the
# user ticks. find_body(slug) returns a workflow body, or None; an include it
# can't resolve is left as a rule and reports itself when run. Included
# workflows are not expanded again, so includes go one level deep.
def expand_includes(body, find_body):
    stages = []
    for stage in body.get("stages") or []:
        rules = []
        for rule in stage.get("rules") or []:
            slug = (rule.get("settings") or {}).get("workflow")
            included = find_body(slug) if rule.get("type") == "include" and not rule.get("off") else None
            if included is None:
                rules.append(rule)
                continue
            if rules:
                stages.append(dict(stage, rules=rules))
                rules = []
            for child in included.get("stages") or []:
                stages.append(dict(
                    child,
                    key=f"{stage.get('key')}.{child.get('key')}",
                    parent=stage.get("key"),
                    parent_name=stage.get("name"),
                    included_from=slug,
                    rules=[item for item in child.get("rules") or [] if item.get("type") != "include"],
                ))
        if rules:
            stages.append(dict(stage, rules=rules))
    return dict(body, stages=stages)


# The stages the user can tick, in order: [(key, name, on_by_default)].
# Stages brought in by an include are represented by their parent.
def top_level_stages(body):
    stages = {}
    for stage in body.get("stages") or []:
        key = stage.get("parent") or stage.get("key")
        if key not in stages:
            name = stage.get("parent_name") if stage.get("parent") else stage.get("name")
            stages[key] = (key, name, stage.get("on_by_default", True) if not stage.get("parent") else True)
    return list(stages.values())


# The kind of document of a workflow that fits every Word document.
ANY_DOCUMENT = "any_document"


# Writes other names in place of the fact names a rule uses: "{template}" in
# its settings, and the names listed under its conditions.
def _rename_facts(value, names):
    if isinstance(value, dict):
        return {key: _rename_facts(item, names) for key, item in value.items()}
    if isinstance(value, list):
        return [_rename_facts(item, names) for item in value]
    if isinstance(value, str):
        for old, new in names.items():
            value = value.replace("{" + old + "}", "{" + new + "}")
    return value


def _rename_conditions(rule, names):
    renamed = dict(rule, settings=_rename_facts(rule.get("settings") or {}, names))
    for condition in ("skip_without", "skip_with"):
        keys = rule.get(condition)
        if isinstance(keys, list):
            renamed[condition] = [names.get(key, key) for key in keys]
        elif keys:
            renamed[condition] = names.get(keys, keys)
    if rule.get("applies_when"):
        renamed["applies_when"] = {names.get(key, key): wanted for key, wanted in rule["applies_when"].items()}
    return renamed


# A workflow for any document, made ready to run beside one for a particular
# kind. What the user chooses for it gets a name of its own, because the other
# layout can use the same name for something else: "template" is a style set
# for the clean-up, and the publication's own template for CSAS. Returns
# (body, the facts to add to the other layout).
def with_own_choices(slug, body, layout):
    facts = [fact for fact in (layout or {}).get("facts") or [] if fact.get("method") == "user_input"]
    names = {fact["key"]: f"{slug}_{fact['key']}" for fact in facts}
    input_names = {fact.get("input"): f"{slug}_{fact.get('input')}" for fact in facts}
    stages = [
        dict(stage, rules=[_rename_conditions(rule, names) for rule in stage.get("rules") or []])
        for stage in body.get("stages") or []
    ]
    inputs = [dict(item, key=input_names.get(item["key"], item["key"])) for item in body.get("inputs") or []]
    own_facts = [dict(fact, key=names[fact["key"]], input=input_names[fact.get("input")]) for fact in facts]
    return dict(body, stages=stages, inputs=inputs), own_facts


SECOND_DOCUMENT_RANK = ("none", "optional", "required")


# Several workflows run as one: their stages one after the other. Each stage
# and item key starts with its workflow's slug, so none collide, and each stage
# keeps its workflow's name for the headings. parts is [(slug, body)] with the
# includes already expanded. A box the user fills in that two workflows ask
# for is asked once.
def combine_workflows(parts):
    stages = []
    inputs = {}
    second_document = "none"
    for slug, body in parts:
        for stage in body.get("stages") or []:
            combined = dict(
                stage,
                key=f"{slug}/{stage.get('key')}",
                workflow_name=body.get("name"),
                rules=[dict(rule, key=f"{slug}/{rule.get('key')}") for rule in stage.get("rules") or []],
            )
            if stage.get("parent"):
                combined["parent"] = f"{slug}/{stage['parent']}"
            stages.append(combined)
        for item in body.get("inputs") or []:
            item_stages = [f"{slug}/{key}" for key in item.get("stages") or []]
            earlier = inputs.get(item["key"])
            if earlier is None:
                inputs[item["key"]] = dict(item, stages=item_stages)
            elif earlier["stages"] and item_stages:
                earlier["stages"] = earlier["stages"] + item_stages
            else:
                earlier["stages"] = []
        wanted = body.get("second_document", "none")
        if SECOND_DOCUMENT_RANK.index(wanted) > SECOND_DOCUMENT_RANK.index(second_document):
            second_document = wanted
    # A box no stage list limits is shown whichever stages are ticked.
    for item in inputs.values():
        if not item["stages"]:
            del item["stages"]
    options_list = [body.get("options") or {} for _, body in parts]
    options = {
        "apply_fixes_default": any(options.get("apply_fixes_default", True) for options in options_list),
        "offer_reduce_images": any(options.get("offer_reduce_images") for options in options_list),
    }
    for key in ("metadata_source", "return_threshold"):
        value = next((options[key] for options in options_list if options.get(key)), None)
        if value:
            options[key] = value
    names = [body.get("name") or {} for _, body in parts]
    return {
        "name": {language: " + ".join(pick(name, language) for name in names) for language in ("en", "fr")},
        "stages": stages,
        "inputs": list(inputs.values()),
        "options": options,
        "second_document": second_document,
    }


# Everything a run needs: the live workflow (with its includes expanded), its
# publication type's layout, and every published list. Returns (definition,
# layout, lists) as bodies.
def load_workflow(db_path, slug):
    header = WorkflowRepository(db_path).get(slug)
    definitions = DefinitionRepository(db_path)
    workflow = definitions.live("workflow", slug)
    if header is None or workflow is None:
        raise ValueError(f"'{slug}' is not a published formatting workflow")
    body = expand_includes(workflow.body, lambda other: _live_body(definitions, other))
    layout = definitions.live("publication_type", header.publication_type)
    lists = {}
    for reference_list in definitions.list_reference_lists():
        live = definitions.live("reference_list", reference_list.slug)
        if live is not None:
            lists[reference_list.slug] = live.body
    return body, layout.body if layout else {}, lists


def _live_body(definitions, slug):
    live = definitions.live("workflow", slug) if slug else None
    return live.body if live is not None else None


# "body", when given, stands in for the stored definition of the workflow
# itself; this is how unpublished changes are tried out.
def export_workflow(db_path, slug, body=None):
    workflows = WorkflowRepository(db_path)
    definitions = DefinitionRepository(db_path)
    main = definitions.live("workflow", slug) or definitions.draft("workflow", slug)
    if main is None:
        raise ValueError(f"workflow '{slug}' has no definition")
    main_body = main.body if body is None else body

    bundle = {"format": EXPORT_FORMAT, "workflows": [], "publication_types": [], "reference_lists": []}
    type_slugs = []
    list_slugs = set()
    for workflow_slug in [slug] + [other for other in included_workflows(main_body) if other != slug]:
        header = workflows.get(workflow_slug)
        definition = definitions.live("workflow", workflow_slug) or definitions.draft("workflow", workflow_slug)
        if header is None or definition is None:
            continue
        workflow_body = main_body if workflow_slug == slug else definition.body
        bundle["workflows"].append({
            "slug": header.slug,
            "audience": header.audience,
            "publication_type": header.publication_type,
            "sort_order": header.sort_order,
            "body": workflow_body,
        })
        list_slugs.update(referenced_lists(workflow_body))
        if header.publication_type and header.publication_type not in type_slugs:
            type_slugs.append(header.publication_type)

    for type_slug in type_slugs:
        header = definitions.get_publication_type(type_slug)
        definition = definitions.live("publication_type", type_slug) or definitions.draft("publication_type", type_slug)
        if header is None or definition is None:
            continue
        bundle["publication_types"].append({
            "slug": header.slug,
            "name_en": header.name_en,
            "name_fr": header.name_fr,
            "body": definition.body,
        })
        list_slugs.update(referenced_lists(definition.body))

    for list_slug in sorted(list_slugs):
        header = definitions.get_reference_list(list_slug)
        definition = definitions.live("reference_list", list_slug) or definitions.draft("reference_list", list_slug)
        if header is None or definition is None:
            continue
        bundle["reference_lists"].append({
            "slug": header.slug,
            "name_en": header.name_en,
            "name_fr": header.name_fr,
            "description": header.description,
            "publication_type": header.publication_type,
            "body": definition.body,
        })
    return bundle


_BUNDLE_SECTIONS = (
    ("publication_type", "publication_types"),
    ("reference_list", "reference_lists"),
    ("workflow", "workflows"),
)


def _bundle_items(bundle):
    if not isinstance(bundle, dict) or bundle.get("format") != EXPORT_FORMAT:
        raise ValueError("This is not a formatting export file, or it was made by a newer version of the app.")
    items = []
    for kind, section in _BUNDLE_SECTIONS:
        for item in bundle.get(section) or []:
            if not isinstance(item, dict) or not item.get("slug") or not isinstance(item.get("body"), dict):
                raise ValueError(f"The export file has a damaged entry under '{section}'.")
            items.append((kind, item))
    return items


def _import_action(definitions, kind, item):
    working = definitions.draft(kind, item["slug"]) or definitions.live(kind, item["slug"])
    if working is None:
        return "add"
    if working.body == item["body"]:
        return "unchanged"
    return "replace"


def describe_import(db_path, bundle):
    definitions = DefinitionRepository(db_path)
    return [
        ImportChange(kind, item["slug"], _import_action(definitions, kind, item))
        for kind, item in _bundle_items(bundle)
    ]


# Everything lands as a draft; nothing users run changes until it is published.
def import_bundle(db_path, bundle, author=None):
    workflows = WorkflowRepository(db_path)
    definitions = DefinitionRepository(db_path)
    items = _bundle_items(bundle)
    for kind, item in items:
        existing = workflows.get(item["slug"]) if kind == "workflow" else None
        if existing is not None and existing.task != "format":
            raise ValueError(f"'{item['slug']}' is already the name of a {existing.task} workflow.")

    changes = []
    for kind, item in items:
        _ensure_header(workflows, definitions, kind, item)
        action = _import_action(definitions, kind, item)
        if action != "unchanged":
            definitions.save_draft(kind, item["slug"], item["body"], author)
        changes.append(ImportChange(kind, item["slug"], action))
    return changes


def _ensure_header(workflows, definitions, kind, item):
    slug = item["slug"]
    body = item["body"]
    if kind == "publication_type" and definitions.get_publication_type(slug) is None:
        definitions.create_publication_type(slug, item.get("name_en") or slug, item.get("name_fr") or slug)
    if kind == "reference_list" and definitions.get_reference_list(slug) is None:
        definitions.create_reference_list(
            slug, item.get("name_en") or slug, item.get("name_fr") or slug,
            description=item.get("description"), publication_type=item.get("publication_type"),
        )
    if kind == "workflow" and workflows.get(slug) is None:
        workflows.create(
            slug, _label(body.get("name"), slug),
            description=_label(body.get("description"), None),
            task="format",
            audience=item.get("audience") or "staff",
            publication_type=item.get("publication_type"),
            sort_order=item.get("sort_order") or 100,
        )


# Used by scripts/seed_formatting.py. Each item becomes a shipped original:
# published when the item is new, stored beside the live version when a
# maintainer already has one (see add_original). Returns (kind, slug, version)
# for what was added; an unchanged original adds nothing.
def seed_bundle(db_path, bundle, author="seed"):
    workflows = WorkflowRepository(db_path)
    definitions = DefinitionRepository(db_path)
    items = _bundle_items(bundle)
    known_lists = definitions.published_list_slugs() | {item["slug"] for kind, item in items if kind == "reference_list"}
    problems = []
    for kind, item in items:
        existing = workflows.get(item["slug"]) if kind == "workflow" else None
        if existing is not None and existing.task != "format":
            problems.append(f"'{item['slug']}' is already the name of a {existing.task} workflow.")
        found = validate(kind, item["body"], known_rule_types=set(RULE_TYPES), known_lists=known_lists)
        problems.extend(f"{item['slug']}: {problem}" for problem in found)
    if problems:
        raise DefinitionError(problems)

    added = []
    for kind, item in items:
        _ensure_header(workflows, definitions, kind, item)
        version = definitions.add_original(kind, item["slug"], item["body"], author)
        if version is not None:
            added.append((kind, item["slug"], version))
    return added
