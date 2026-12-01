import copy
import difflib
import json
from collections import namedtuple

from src.formatting.definitions import DefinitionRepository, expand_includes, export_workflow, referenced_lists
from src.repositories import WorkflowRepository

# What the Settings screens do to a definition, kept apart from the screens
# so it can be tested without them.

# message is an i18n key; a param that is a {"en", "fr"} dict is resolved to
# the reader's language when shown (the same convention as Finding).
Change = namedtuple("Change", ["message", "params"])

_WORDING = ("title", "help")
_NOT_SETTINGS = _WORDING + ("key", "off")


# What a maintainer edits: the unpublished changes when there are some,
# otherwise the published version. Returns (body, has_draft); the body is a
# copy, so it can be changed freely before it is saved.
def working_body(definitions, kind, slug):
    draft = definitions.draft(kind, slug)
    source = draft or definitions.live(kind, slug)
    if source is None:
        return None, False
    return copy.deepcopy(source.body), draft is not None


# Every edit is saved as the draft at once. Editing something back to what is
# published leaves nothing to publish, so the draft is dropped.
def save_working(definitions, kind, slug, body, author=None):
    live = definitions.live(kind, slug)
    if live is not None and live.body == body:
        definitions.discard_draft(kind, slug)
        return
    definitions.save_draft(kind, slug, body, author)


def find_stage(body, stage_key):
    return next((stage for stage in body.get("stages") or [] if stage.get("key") == stage_key), None)


def find_rule(body, stage_key, rule_key):
    stage = find_stage(body, stage_key) or {}
    return next((rule for rule in stage.get("rules") or [] if rule.get("key") == rule_key), None)


def _move(items, position, delta):
    target = position + delta
    if 0 <= target < len(items):
        items[position], items[target] = items[target], items[position]


# delta is -1 (up) or 1 (down); a move past either end does nothing.
def move_stage(body, stage_key, delta):
    stages = body.get("stages") or []
    position = next((index for index, stage in enumerate(stages) if stage.get("key") == stage_key), None)
    if position is not None:
        _move(stages, position, delta)


def move_rule(body, stage_key, rule_key, delta):
    rules = (find_stage(body, stage_key) or {}).get("rules") or []
    position = next((index for index, rule in enumerate(rules) if rule.get("key") == rule_key), None)
    if position is not None:
        _move(rules, position, delta)


# The rule goes to the end of the other stage.
def move_rule_to_stage(body, stage_key, rule_key, target_key):
    rule = find_rule(body, stage_key, rule_key)
    target = find_stage(body, target_key)
    if rule is None or target is None or target_key == stage_key:
        return
    find_stage(body, stage_key)["rules"].remove(rule)
    target.setdefault("rules", []).append(rule)


def find_input(body, input_key):
    return next((item for item in body.get("inputs") or [] if item.get("key") == input_key), None)


def move_input(body, input_key, delta):
    inputs = body.get("inputs") or []
    position = next((index for index, item in enumerate(inputs) if item.get("key") == input_key), None)
    if position is not None:
        _move(inputs, position, delta)


def delete_input(body, input_key):
    body["inputs"] = [item for item in body.get("inputs") or [] if item.get("key") != input_key]


# What a workflow can ask the user to type: the values its layout reads from
# a box (input key -> the fact's {"en", "fr"} name), and the DM Apps document
# ID. Those it already asks for are left out.
def offered_inputs(body, layout):
    offered = {}
    for fact in layout.get("facts") or []:
        if fact.get("method") == "user_input":
            input_key = fact.get("input") or fact.get("key")
            offered[input_key] = fact.get("name") or {"en": input_key, "fr": input_key}
    offered["document_id"] = {"en": "DM Apps document ID (optional)", "fr": "Numéro de document dans DM Apps (facultatif)"}
    asked = {item.get("key") for item in body.get("inputs") or []}
    return {input_key: name for input_key, name in offered.items() if input_key not in asked}


def add_input(body, input_key, name):
    item = {"key": input_key, "widget": "text", "label": dict(name)}
    if input_key == "document_id":
        item["needs"] = "dmapps"
    body.setdefault("inputs", []).append(item)


# ---- Options ----

OPTION_DEFAULTS = {
    "apply_fixes_default": True,
    "metadata_source": None,
    "return_threshold": None,
    "offer_reduce_images": False,
}


# values is option -> what the form holds. An option left at its default is
# not written into a workflow that never had it, and an emptied one is dropped.
def apply_options(body, second_document, values):
    set_flag(body, "second_document", second_document, "none")
    options = dict(body.get("options") or {})
    for key, value in values.items():
        if is_empty(value):
            options.pop(key, None)
        else:
            set_flag(options, key, value, OPTION_DEFAULTS[key])
    if options or "options" in body:
        body["options"] = options


def _includes(body, slug):
    return any(
        rule.get("type") == "include" and (rule.get("settings") or {}).get("workflow") == slug
        for stage in body.get("stages") or [] for rule in stage.get("rules") or []
    )


# The names of the other workflows that bring this one in with an "include"
# item, in what is published or in unpublished changes.
def workflows_including(db_path, slug):
    definitions = DefinitionRepository(db_path)
    names = []
    for workflow in WorkflowRepository(db_path).list_active(task="format"):
        if workflow.slug == slug:
            continue
        stored = [definitions.live("workflow", workflow.slug), definitions.draft("workflow", workflow.slug)]
        bodies = [item.body for item in stored if item is not None]
        if any(_includes(body, slug) for body in bodies):
            names.append(bodies[-1].get("name") or {"en": workflow.name, "fr": workflow.name})
    return names


# ---- Compare ----
# A plain list of what differs going from "old" to "new".

def _name(item, fallback_key="key"):
    return item.get("name") or item.get("title") or item.get("label") or item.get(fallback_key)


def _same_order(old_keys, new_keys):
    shared = set(old_keys) & set(new_keys)
    return [key for key in old_keys if key in shared] == [key for key in new_keys if key in shared]


def compare_workflows(old, new):
    changes = []
    if old.get("name") != new.get("name"):
        changes.append(Change("fmt.cmp.name_changed", {}))
    if old.get("description") != new.get("description"):
        changes.append(Change("fmt.cmp.description_changed", {}))
    if old.get("options") != new.get("options") or old.get("second_document") != new.get("second_document"):
        changes.append(Change("fmt.cmp.options_changed", {}))
    if old.get("inputs") != new.get("inputs"):
        changes.append(Change("fmt.cmp.inputs_changed", {}))

    old_stages = {stage.get("key"): stage for stage in old.get("stages") or []}
    new_stages = {stage.get("key"): stage for stage in new.get("stages") or []}
    # rule key -> (stage, rule); a rule keeps its key when it moves stage.
    old_rules = {rule.get("key"): (stage, rule) for stage in old_stages.values() for rule in stage.get("rules") or []}
    new_rules = {rule.get("key"): (stage, rule) for stage in new_stages.values() for rule in stage.get("rules") or []}

    for key, stage in new_stages.items():
        if key not in old_stages:
            changes.append(Change("fmt.cmp.stage_added", {"stage": _name(stage)}))
    for key, stage in old_stages.items():
        if key not in new_stages:
            changes.append(Change("fmt.cmp.stage_removed", {"stage": _name(stage)}))
    if not _same_order(list(old_stages), list(new_stages)):
        changes.append(Change("fmt.cmp.stages_reordered", {}))

    for key, new_stage in new_stages.items():
        old_stage = old_stages.get(key)
        if old_stage is None:
            continue
        if old_stage.get("name") != new_stage.get("name"):
            changes.append(Change("fmt.cmp.stage_renamed", {"stage": _name(new_stage)}))
        old_settings = {name: value for name, value in old_stage.items() if name not in ("name", "rules")}
        new_settings = {name: value for name, value in new_stage.items() if name not in ("name", "rules")}
        if old_settings != new_settings:
            changes.append(Change("fmt.cmp.stage_changed", {"stage": _name(new_stage)}))
        old_keys = [rule.get("key") for rule in old_stage.get("rules") or []]
        new_keys = [rule.get("key") for rule in new_stage.get("rules") or []]
        if not _same_order(old_keys, new_keys):
            changes.append(Change("fmt.cmp.rules_reordered", {"stage": _name(new_stage)}))

    for key, (stage, rule) in new_rules.items():
        params = {"rule": _name(rule), "stage": _name(stage)}
        if key not in old_rules:
            changes.append(Change("fmt.cmp.rule_added", params))
            continue
        old_stage, old_rule = old_rules[key]
        if old_stage.get("key") != stage.get("key"):
            changes.append(Change("fmt.cmp.rule_moved", params))
        if bool(old_rule.get("off")) != bool(rule.get("off")):
            changes.append(Change("fmt.cmp.rule_off" if rule.get("off") else "fmt.cmp.rule_on", params))
        if any(old_rule.get(part) != rule.get(part) for part in _WORDING):
            changes.append(Change("fmt.cmp.rule_reworded", params))
        old_rest = {name: value for name, value in old_rule.items() if name not in _NOT_SETTINGS}
        new_rest = {name: value for name, value in rule.items() if name not in _NOT_SETTINGS}
        if old_rest != new_rest:
            changes.append(Change("fmt.cmp.rule_settings", params))
    for key, (stage, rule) in old_rules.items():
        if key not in new_rules:
            changes.append(Change("fmt.cmp.rule_removed", {"rule": _name(rule), "stage": _name(stage)}))
    return changes


def _row_label(row, columns):
    values = [str(row.get(column.get("key"))) for column in columns if row.get(column.get("key")) not in (None, "")]
    label = " · ".join(values[:3])
    if len(label) > 80:
        return label[:79] + "…"
    return label


def compare_reference_lists(old, new):
    changes = []
    if old.get("columns") != new.get("columns"):
        changes.append(Change("fmt.cmp.columns_changed", {}))
    columns = new.get("columns") or []
    old_rows = old.get("rows") or []
    new_rows = new.get("rows") or []
    old_keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in old_rows]
    new_keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in new_rows]
    matcher = difflib.SequenceMatcher(None, old_keys, new_keys, autojunk=False)
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            continue
        paired = min(old_end - old_start, new_end - new_start)
        for offset in range(paired):
            changes.append(Change("fmt.cmp.row_changed", {"row": _row_label(new_rows[new_start + offset], columns)}))
        for row in new_rows[new_start + paired:new_end]:
            changes.append(Change("fmt.cmp.row_added", {"row": _row_label(row, columns)}))
        for row in old_rows[old_start + paired:old_end]:
            changes.append(Change("fmt.cmp.row_removed", {"row": _row_label(row, columns)}))
    return changes


def _compare_keyed(old_items, new_items, prefix):
    changes = []
    old_by_key = {item.get("key"): item for item in old_items or []}
    new_by_key = {item.get("key"): item for item in new_items or []}
    for key, item in new_by_key.items():
        name = _name(item) or key
        if key not in old_by_key:
            changes.append(Change(f"fmt.cmp.{prefix}_added", {"name": name}))
        elif old_by_key[key] != item:
            changes.append(Change(f"fmt.cmp.{prefix}_changed", {"name": name}))
    for key, item in old_by_key.items():
        if key not in new_by_key:
            changes.append(Change(f"fmt.cmp.{prefix}_removed", {"name": _name(item) or key}))
    return changes


def compare_publication_types(old, new):
    return (
        _compare_keyed(old.get("regions"), new.get("regions"), "region")
        + _compare_keyed(old.get("facts"), new.get("facts"), "fact")
    )


_COMPARERS = {
    "workflow": compare_workflows,
    "reference_list": compare_reference_lists,
    "publication_type": compare_publication_types,
}


def compare(kind, old, new):
    return _COMPARERS[kind](old or {}, new or {})


# ---- Testing unpublished changes ----

# A bundle (see export_workflow) that runs "body" as the workflow, with the
# workflows it includes, its layout, and its lists as published.
def trial_bundle(db_path, slug, body):
    return export_workflow(db_path, slug, body=body)


# "body" with its includes expanded from what is published, which is what a
# test run reports against.
def expanded(db_path, body):
    definitions = DefinitionRepository(db_path)

    def find_body(slug):
        live = definitions.live("workflow", slug) if slug else None
        return live.body if live is not None else None

    return expand_includes(body, find_body)


# The names of the published workflows that point at a list, directly or
# through their document layout: [{"en", "fr"} name].
def workflows_using_list(db_path, list_slug):
    definitions = DefinitionRepository(db_path)
    names = []
    for workflow in WorkflowRepository(db_path).list_active(task="format"):
        live = definitions.live("workflow", workflow.slug)
        if live is None:
            continue
        layout = definitions.live("publication_type", workflow.publication_type) if workflow.publication_type else None
        used = set(referenced_lists(live.body))
        if layout is not None:
            used |= set(referenced_lists(layout.body))
        if list_slug in used:
            names.append(live.body.get("name") or {"en": workflow.name, "fr": workflow.name})
    return names


# ---- List columns ----

def find_column(body, column_key):
    return next((column for column in body.get("columns") or [] if column.get("key") == column_key), None)


def move_column(body, column_key, delta):
    columns = body.get("columns") or []
    position = next((index for index, column in enumerate(columns) if column.get("key") == column_key), None)
    if position is not None:
        _move(columns, position, delta)


# choices is only kept for a choice column.
def update_column(body, column_key, label_en, label_fr, column_type, choices=None):
    column = find_column(body, column_key)
    column["label"] = {"en": label_en, "fr": label_fr}
    column["type"] = column_type
    if column_type == "choice":
        column["choices"] = list(choices or [])
    else:
        column.pop("choices", None)


# The column's values go with it, so no row keeps a value for a column that
# no longer exists.
def delete_column(body, column_key):
    body["columns"] = [column for column in body.get("columns") or [] if column.get("key") != column_key]
    for row in body.get("rows") or []:
        row.pop(column_key, None)


def _list_settings(value, list_slug):
    if isinstance(value, dict):
        if value.get("list") == list_slug:
            yield value
        for item in value.values():
            yield from _list_settings(item, list_slug)
    elif isinstance(value, list):
        for item in value:
            yield from _list_settings(item, list_slug)


# The columns of a list that a workflow or a document layout reads, in what
# is published or in unpublished changes. Deleting one would break them.
def columns_in_use(db_path, list_slug):
    definitions = DefinitionRepository(db_path)
    items = [("workflow", workflow.slug) for workflow in WorkflowRepository(db_path).list_active(task="format")]
    items += [("publication_type", header.slug) for header in definitions.list_publication_types()]
    used = set()
    for kind, slug in items:
        for stored in (definitions.live(kind, slug), definitions.draft(kind, slug)):
            if stored is None:
                continue
            for settings in _list_settings(stored.body, list_slug):
                columns = settings.get("columns") or [settings.get("column")]
                used.update(column for column in columns if column)
                used.update(column for column in [settings.get("returns")] if column)
                used.update((settings.get("where") or {}).keys())
                # The Templates screen names a "template" fact's templates
                # from these two columns.
                if settings.get("key") == "template":
                    used.update(("label", "language"))
    return used


# ---- Rule forms ----

def is_empty(value):
    if isinstance(value, dict):
        return all(is_empty(item) for item in value.values())
    return value in (None, "", [])


# Sets a value that has a default without writing the default into an item
# that never had it, so saving a form unchanged changes nothing.
def set_flag(item, key, value, default):
    if key in item or value != default:
        item[key] = value


# values is setting key -> what the form holds for it.
def apply_settings(rule, rule_type, values):
    settings = dict(rule.get("settings") or {})
    for setting in rule_type.settings:
        if setting.key not in values:
            continue
        value = values[setting.key]
        if is_empty(value):
            settings.pop(setting.key, None)
        elif setting.key in settings or value != setting.default:
            settings[setting.key] = value
    rule["settings"] = settings


# selected is fact key -> the values the rule is limited to; none means any.
def apply_only_for(rule, selected):
    applies = dict(rule.get("applies_when") or {})
    for key, values in selected.items():
        if not values:
            applies.pop(key, None)
        elif len(values) == 1 and not isinstance(applies.get(key), list):
            applies[key] = values[0]
        else:
            applies[key] = list(values)
    if applies:
        rule["applies_when"] = applies
    else:
        rule.pop("applies_when", None)


# The published layout and lists a workflow's rules can point at:
# (layout body, {list slug: body}).
def layout_and_lists(db_path, publication_type):
    definitions = DefinitionRepository(db_path)
    layout = definitions.live("publication_type", publication_type) if publication_type else None
    lists = {}
    for header in definitions.list_reference_lists():
        live = definitions.live("reference_list", header.slug)
        if live is not None:
            lists[header.slug] = live.body
    return (layout.body if layout is not None else {}), lists
