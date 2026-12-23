import copy
import io
import re
import unicodedata

from docx import Document
from docx.oxml.ns import qn

from src.formatting.definitions import DefinitionRepository
from src.formatting.editing import find_stage, working_body
from src.formatting.rule_types import RULE_TYPES, Setting
from src.repositories import WorkflowRepository

# Making new things in Settings: stages, rules, workflows, and publication
# types. Kept apart from the screens so it can be tested without them.

# The answers to "What should this item do?", each leading to the few rule
# types that do it. An empty list is something no rule type does yet.
RULE_STARTS = {
    "by_hand": ["manual"],
    "text": ["text_present", "text_absent", "matches_reference"],
    "match": ["values_equal", "value_is"],
    "list": ["lookup_match"],
    "numbering": ["page_numbering"],
    "parts": ["region_present", "order", "reference_authors", "word_count", "toc", "heading_structure", "list_structure", "document_property", "matches_template", "stray_formatting"],
    "tables_figures": ["element_property", "image_matches"],
    "two_documents": ["cross_document"],
    "ai": ["ai_check"],
    "fix": ["replace_text", "insert_value", "set_property", "set_document_property", "run_pass"],
    "other": ["show_facts", "include"],
}

_SDT = qn("w:sdt")
_NUM_PR = qn("w:numPr")
_CHECKBOX_GLYPHS = "☐☑☒□■"
_SIGN_IN = re.compile(r"pass\s?word|mot de passe|user\s?name|nom d.utilisateur", re.IGNORECASE)
_MAX_TITLE = 200


# A key made from words on screen: lower-case letters, digits, and
# underscores, different from every key in "taken".
def make_key(text, taken, fallback="item"):
    plain = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")[:40].strip("_") or fallback
    key = base
    number = 2
    while key in taken:
        key = f"{base}_{number}"
        number += 1
    return key


def rule_keys(body):
    return {rule.get("key") for stage in body.get("stages") or [] for rule in stage.get("rules") or []}


def add_stage(body, name_en, name_fr):
    stages = body.setdefault("stages", [])
    key = make_key(name_en, {stage.get("key") for stage in stages}, "stage")
    stages.append({"key": key, "name": {"en": name_en, "fr": name_fr}, "on_by_default": True, "rules": []})
    return key


def delete_stage(body, stage_key):
    body["stages"] = [stage for stage in body.get("stages") or [] if stage.get("key") != stage_key]


def new_rule(body, rule_type_key, title_en, title_fr):
    return {
        "key": make_key(title_en, rule_keys(body), "rule"),
        "type": rule_type_key,
        "mode": RULE_TYPES[rule_type_key].modes[0],
        "title": {"en": title_en, "fr": title_fr},
        "settings": {},
    }


def add_rule(body, stage_key, rule):
    find_stage(body, stage_key).setdefault("rules", []).append(rule)
    return rule["key"]


def copy_rule(body, stage_key, source_rule):
    rule = copy.deepcopy(source_rule)
    rule["key"] = make_key(source_rule.get("key"), rule_keys(body), "rule")
    return add_rule(body, stage_key, rule)


def delete_rule(body, stage_key, rule_key):
    stage = find_stage(body, stage_key)
    stage["rules"] = [rule for rule in stage.get("rules") or [] if rule.get("key") != rule_key]


# "body" cut down to one rule, which is what "Try this rule" runs.
def only_rule(body, stage_key, rule_key):
    trimmed = copy.deepcopy(body)
    trimmed["stages"] = [stage for stage in trimmed.get("stages") or [] if stage.get("key") == stage_key]
    for stage in trimmed["stages"]:
        stage["rules"] = [rule for rule in stage.get("rules") or [] if rule.get("key") == rule_key]
    return trimmed


# ---- New workflows ----

def blank_workflow(name_en, name_fr):
    return {
        "name": {"en": name_en, "fr": name_fr},
        "second_document": "none",
        "options": {"apply_fixes_default": True},
        "stages": [{"key": "general", "name": {"en": "General", "fr": "Général"}, "on_by_default": True, "rules": []}],
    }


# The workflow starts as unpublished changes and is shown to staff only, so
# nobody is offered it until it is published. Returns its slug.
def create_workflow(db_path, body, publication_type=None, author=None):
    workflows = WorkflowRepository(db_path)
    name = (body.get("name") or {}).get("en") or (body.get("name") or {}).get("fr")
    taken = set()
    slug = make_key(name, taken, "workflow")
    while workflows.get(slug) is not None:
        taken.add(slug)
        slug = make_key(name, taken, "workflow")
    existing = workflows.list_active(task="format")
    workflows.create(
        slug, name,
        task="format", audience="staff", publication_type=publication_type,
        sort_order=max([workflow.sort_order for workflow in existing], default=0) + 10,
    )
    DefinitionRepository(db_path).save_draft("workflow", slug, body, author)
    return slug


def duplicate_workflow(db_path, source_slug, name_en, name_fr, author=None):
    body, _ = working_body(DefinitionRepository(db_path), "workflow", source_slug)
    body["name"] = {"en": name_en, "fr": name_fr}
    source = WorkflowRepository(db_path).get(source_slug)
    return create_workflow(db_path, body, source.publication_type, author)


def create_publication_type(db_path, name_en, name_fr, author=None):
    definitions = DefinitionRepository(db_path)
    taken = set()
    slug = make_key(name_en, taken, "layout")
    while definitions.get_publication_type(slug) is not None:
        taken.add(slug)
        slug = make_key(name_en, taken, "layout")
    definitions.create_publication_type(slug, name_en, name_fr)
    definitions.save_draft("publication_type", slug, {"regions": [], "facts": []}, author)
    return slug


# A list needs a column before it can be published, so it starts with one.
def create_reference_list(db_path, name_en, name_fr, column_en, column_fr, description=None, author=None):
    definitions = DefinitionRepository(db_path)
    taken = set()
    slug = make_key(name_en, taken, "list")
    while definitions.get_reference_list(slug) is not None:
        taken.add(slug)
        slug = make_key(name_en, taken, "list")
    definitions.create_reference_list(slug, name_en, name_fr, description=description or None)
    column = {"key": make_key(column_en, set(), "column"), "label": {"en": column_en, "fr": column_fr}, "type": "text"}
    definitions.save_draft("reference_list", slug, {"columns": [column], "rows": []}, author)
    return slug


# choices is only kept for a choice column. Returns the new column's key.
def add_column(body, label_en, label_fr, column_type, choices=None):
    taken = {column.get("key") for column in body.get("columns") or []}
    column = {"key": make_key(label_en, taken, "column"), "label": {"en": label_en, "fr": label_fr}, "type": column_type}
    if column_type == "choice":
        column["choices"] = list(choices or [])
    body.setdefault("columns", []).append(column)
    return column["key"]


# ---- Import a checklist ----

def _is_heading(paragraph, text):
    style = paragraph.style.name if paragraph.style is not None else ""
    if style.startswith("Heading") or style == "Title":
        return True
    runs = [run for run in paragraph.runs if run.text.strip()]
    return bool(runs) and all(run.bold for run in runs) and len(text) <= 80 and not text.endswith((":", "."))


def _is_item(paragraph, text):
    style = paragraph.style.name if paragraph.style is not None else ""
    return (
        paragraph._p.find(f".//{_SDT}") is not None
        or paragraph._p.find(f".//{_NUM_PR}") is not None
        or style.startswith("List")
        or text[0] in _CHECKBOX_GLYPHS
    )


def _manual_rule(text, taken):
    rule = {"key": make_key(text, taken, "item"), "type": "manual", "mode": "manual", "settings": {}}
    title = text
    if len(text) > _MAX_TITLE:
        first_sentence = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
        title = first_sentence if len(first_sentence) <= _MAX_TITLE else text[:_MAX_TITLE - 1].rstrip() + "…"
        rule["help"] = {"en": text, "fr": text}
    rule["title"] = {"en": title, "fr": title}
    return rule


# Headings become stages, and each tick-box, numbered, or bulleted line
# becomes an item to tick by hand, with the same words in both languages
# until someone translates them. Tables and ordinary paragraphs are left out,
# and so is any line that looks like sign-in details, which must never be
# stored. Returns (workflow body, number of lines left out for that reason).
def checklist_to_body(docx_bytes, name_en, name_fr):
    document = Document(io.BytesIO(docx_bytes))
    stages = []
    stage_keys = set()
    taken = set()
    left_out = 0
    for paragraph in document.paragraphs:
        text = " ".join(paragraph.text.split()).lstrip(_CHECKBOX_GLYPHS + " ")
        if not text:
            continue
        if _SIGN_IN.search(text):
            left_out += 1
            continue
        if _is_heading(paragraph, text):
            key = make_key(text, stage_keys, "stage")
            stage_keys.add(key)
            stages.append({"key": key, "name": {"en": text, "fr": text}, "on_by_default": True, "rules": []})
        elif _is_item(paragraph, text):
            if not stages:
                stage_keys.add("checklist")
                stages.append({
                    "key": "checklist", "name": {"en": "Checklist", "fr": "Liste de vérification"},
                    "on_by_default": True, "rules": [],
                })
            rule = _manual_rule(text, taken)
            taken.add(rule["key"])
            stages[-1]["rules"].append(rule)
    body = blank_workflow(name_en, name_fr)
    body["stages"] = [stage for stage in stages if stage["rules"]]
    return body, left_out


# ---- Document layout ----

_LAYOUT_NAMES = {"regions": "label", "facts": "name"}

# What each method reads, for the Settings form: method -> [Setting]. The
# widgets are those of the rule forms, plus "list_columns" (several columns of
# the chosen list). Patterns are shown under Advanced.
_HEADER_FOOTER = [Setting("page", "choice", False, "first"), Setting("section", "choice", False, "first")]
_READ = [Setting("extract", "pattern", False, None), Setting("default", "text", False, None)]
LAYOUT_SETTINGS = {
    "regions": {
        "whole_document": [],
        "first_page": [],
        "header": _HEADER_FOOTER,
        "footer": _HEADER_FOOTER,
        "page_containing": [Setting("text", "texts", True, None), Setting("after", "region", False, None)],
        "page_after": [Setting("region", "region", True, None)],
        "between_headings": [Setting("heading", "texts", True, None), Setting("until", "texts", False, None)],
        "after": [Setting("regions", "regions", True, None)],
        "before": [Setting("region", "region", True, None)],
        "paragraphs_with_style": [Setting("style", "texts", True, None)],
    },
    "facts": {
        "pattern": [Setting("region", "region", False, None), Setting("pattern", "pattern", True, None),
                    Setting("value", "text", False, None)] + _READ,
        "line_after": [Setting("region", "region", False, None), Setting("label", "texts", True, None)] + _READ,
        "line_before": [Setting("region", "region", False, None), Setting("label", "texts", True, None)] + _READ,
        "table_row": [Setting("region", "region", False, None), Setting("row", "number", True, None)] + _READ,
        "paragraph_with_style": [Setting("region", "region", False, None), Setting("style", "texts", True, None),
                                 Setting("after", "texts", False, None)] + _READ,
        "heading_text": [Setting("region", "region", True, None)] + _READ,
        "list_scan": [Setting("region", "region", False, None), Setting("list", "reference_list", True, None),
                      Setting("columns", "list_columns", True, None), Setting("returns", "list_column", False, None),
                      Setting("followed_by", "pattern", False, None)] + _READ,
        "lookup": [Setting("list", "reference_list", True, None), Setting("where", "column_matches", True, None),
                   Setting("column", "list_column", True, None)] + _READ,
        "detected_language": [Setting("region", "region", False, None)],
        "user_input": [Setting("input", "text", True, None), Setting("or_metadata", "text", False, None),
                       Setting("default", "text", False, None)],
        "metadata": [Setting("field", "text", True, None), Setting("default", "text", False, None)],
        "today": [Setting("part", "choice", False, None)],
    },
}
LAYOUT_CHOICES = {"page": ("first", "running"), "section": ("first", "last"), "part": ("year",)}


# Writes what a layout item's form holds (setting key -> value) into a copy of
# the item. A setting emptied out is dropped, and one left at its default is
# not written into an item that never had it. After a change of method, the
# old method's settings that the new one doesn't read are dropped; settings
# the form doesn't know are kept.
def apply_layout_settings(kind, item, method, values):
    updated = dict(item)
    old_settings = LAYOUT_SETTINGS[kind].get(item.get("method")) or []
    for setting in old_settings:
        value = values.get(setting.key)
        if value in (None, "", [], {}):
            updated.pop(setting.key, None)
        elif setting.key in updated or value != setting.default:
            updated[setting.key] = value
    if method != item.get("method"):
        kept = {setting.key for setting in LAYOUT_SETTINGS[kind].get(method) or []}
        for setting in old_settings:
            if setting.key not in kept:
                updated.pop(setting.key, None)
    updated["method"] = method
    return updated


# What a region or fact holds besides its key, its name, and its method.
def layout_item_rest(kind, item):
    return {key: value for key, value in item.items() if key not in ("key", "method", "confirm", _LAYOUT_NAMES[kind])}


def new_layout_item(layout, kind, name_en, name_fr, method):
    items = layout.setdefault(kind, [])
    key = make_key(name_en, {item.get("key") for item in items}, kind[:-1])
    items.append({"key": key, _LAYOUT_NAMES[kind]: {"en": name_en, "fr": name_fr}, "method": method})
    return key


def _mentions(value, key):
    if isinstance(value, dict):
        return any(_mentions(item, key) for item in value.values())
    if isinstance(value, list):
        return any(_mentions(item, key) for item in value)
    return value == key or (isinstance(value, str) and f"{{{key}}}" in value)


# The titles of the rules, in the workflows of a publication type, that
# point at one of its regions or facts: [{"en", "fr"} title].
def rules_using(db_path, publication_type, key):
    definitions = DefinitionRepository(db_path)
    titles = []
    for workflow in WorkflowRepository(db_path).list_active(task="format"):
        body, _ = working_body(definitions, "workflow", workflow.slug)
        if workflow.publication_type != publication_type or body is None:
            continue
        for stage in body.get("stages") or []:
            for rule in stage.get("rules") or []:
                pointers = [rule.get("settings"), rule.get("skip_when_missing"), rule.get("skip_without"),
                            rule.get("skip_with"), list(rule.get("applies_when") or {})]
                if _mentions(pointers, key) or _mentions(stage.get("skip_when_missing"), key):
                    titles.append(rule.get("title") or {"en": rule.get("key"), "fr": rule.get("key")})
    return titles


# The same for the other regions and facts of the layout itself.
def layout_items_using(layout, key):
    return [
        item.get("key")
        for kind in _LAYOUT_NAMES
        for item in layout.get(kind) or []
        if item.get("key") != key and _mentions(layout_item_rest(kind, item), key)
    ]
