from collections import namedtuple

from docx.oxml.ns import qn

from src.formatting.changes import Change, text_changes
from src.formatting.methods import find_facts, find_regions
from src.formatting.rule_types import (
    RULE_TYPES, Context, Finding, RuleResult, rule_problems, save_document,
)
from src.formatting.snapshot import build_snapshot
from src.ooxml import iter_header_footer_roots

# stage and rule are the dicts from the workflow definition.
# status — "pass" | "problem" | "check_this" | "fixed" | "manual" | "skipped"
# changes — for "fixed": what the fix changed and where (see changes.py).
Outcome = namedtuple("Outcome", ["stage", "rule", "status", "findings", "changes"], defaults=((),))

SEVERITIES = ("problem", "check_this")


# second_bytes is the same publication in the other language, for the rules
# that compare the two; it is read with the same layout and never changed.
def build_context(docx_bytes, layout, lists=None, inputs=None, metadata=None, second_bytes=None, templates=None,
                  ai=None):
    snapshot = build_snapshot(docx_bytes)
    regions = find_regions(snapshot, layout)
    facts = find_facts(snapshot, regions, layout, lists=lists, inputs=inputs, metadata=metadata)
    labels = {region.get("key"): region.get("label") for region in layout.get("regions") or []}
    second = None
    if second_bytes is not None:
        second = build_context(second_bytes, layout, lists, None, metadata)
    return Context(snapshot, regions, facts, lists or {}, labels, docx_bytes, second, templates or {}, ai)


def _skipped(message, **params):
    return RuleResult("skipped", [Finding(message, params, None)])


# "applies_when" lists facts and the value (or values) each must have. A rule
# that doesn't apply is left out; one whose fact couldn't be read is reported,
# because we can't tell whether it applies.
def _applies(rule, context):
    for key, wanted in (rule.get("applies_when") or {}).items():
        fact = context.facts.get(key)
        if fact is None or not fact.found:
            return None
        allowed = wanted if isinstance(wanted, list) else [wanted]
        if fact.value not in allowed:
            return False
    return True


def _selected_rules(definition, stage_keys, modes):
    for stage in definition.get("stages") or []:
        # A stage brought in by an include is selected through its parent.
        if stage_keys is not None and stage.get("key") not in stage_keys and stage.get("parent") not in stage_keys:
            continue
        for rule in stage.get("rules") or []:
            if not rule.get("off") and rule.get("mode") in modes:
                yield stage, rule


def _found(context, region_key):
    region = context.regions.get(region_key)
    return region is not None and region.found


# Returns (RuleResult, docx_bytes). docx_bytes is only set by a fix that
# changed the document.
def _run_rule(stage, rule, context):
    # A stage can name one optional region or several; it is skipped, with a
    # note, when the document has none of them. A rule that names one is left
    # out without a note.
    optional = stage.get("skip_when_missing") or []
    if not isinstance(optional, list):
        optional = [optional]
    if optional and not any(_found(context, key) for key in optional):
        label = context.labels.get(optional[0]) or {"en": optional[0], "fr": optional[0]}
        return _skipped("formatting.stage_region_missing", region=label), None
    if rule.get("skip_when_missing") and not _found(context, rule["skip_when_missing"]):
        return None, None
    # "skip_without" does the same for facts: a rule that writes the DOI is
    # left out until a DOI has been given.
    without = rule.get("skip_without") or []
    if not isinstance(without, list):
        without = [without]
    if any(context.facts.get(key) is None or not context.facts[key].found for key in without):
        return None, None
    # "skip_with" is the reverse: a tick box is left out once a value lets an
    # automatic rule check the same thing.
    replaced_by = rule.get("skip_with") or []
    if not isinstance(replaced_by, list):
        replaced_by = [replaced_by]
    if any(context.facts.get(key) is not None and context.facts[key].found for key in replaced_by):
        return None, None
    applies = _applies(rule, context)
    if applies is None:
        facts = ", ".join(key.replace("_", " ") for key in rule.get("applies_when") or {})
        return RuleResult("check_this", [Finding("formatting.applies_unknown", {"fact": facts}, None)]), None
    if not applies:
        return None, None
    problems = rule_problems(rule)
    if problems:
        message, params = problems[0]
        return _skipped(message, **params), None
    if "second_document" in RULE_TYPES[rule["type"]].needs and context.second is None:
        return _skipped("formatting.needs_second_document"), None
    # With the model off, an AI item is a box to tick by hand.
    if "network" in RULE_TYPES[rule["type"]].needs and context.ai is None:
        return RuleResult("manual", []), None

    run = RULE_TYPES[rule["type"]].run
    settings = rule.get("settings") or {}
    try:
        outcome = run(context, settings)
    except Exception as error:
        return _skipped("formatting.rule_failed", error=f"{type(error).__name__}: {error}"), None
    if rule["mode"] != "fix":
        return outcome, None
    result, docx_bytes = outcome
    if result.status == "fixed" and docx_bytes is None:
        docx_bytes = save_document(context)
    return result, docx_bytes


def _status(rule, result):
    if result.status != "fail":
        return result.status
    severity = rule.get("severity", "problem")
    return severity if severity in SEVERITIES else "problem"


_P = qn("w:p")
_T = qn("w:t")


# Read before a fix runs: it may edit the document in place.
def _header_footer_texts(context):
    return [
        "".join(node.text or "" for node in paragraph.iter(_T))
        for root in iter_header_footer_roots(context.snapshot.document)
        for paragraph in root.iter(_P)
    ]


# What a fix changed, with the changes of the fixes before it moved to where
# their paragraphs are now.
def _record_changes(changes, rule, result, before, after, headers_before):
    moved, found = text_changes(
        [block.text for block in before.snapshot.blocks], [block.text for block in after.snapshot.blocks],
    )
    for earlier, items in changes.items():
        changes[earlier] = [
            item._replace(paragraph=moved.get(item.paragraph)) if item.paragraph is not None else item
            for item in items
        ]
    _, in_headers = text_changes(headers_before, _header_footer_texts(after))
    found.extend(change._replace(paragraph=None) for change in in_headers)
    if not found:
        found = [Change(place, None, None) for place in result.places]
    changes[id(rule)] = found


# Fixes run first, across every selected stage, and the document is read again
# after each one that changed it. Everything else then runs against the fixed
# document, so the report describes what the user will download.
def run_workflow(definition, layout, docx_bytes, lists=None, inputs=None, metadata=None,
                 stage_keys=None, apply_fixes=True, second_bytes=None, templates=None, ai=None):
    context = build_context(docx_bytes, layout, lists, inputs, metadata, second_bytes, templates, ai)
    results = {}
    changes = {}
    if apply_fixes:
        for stage, rule in _selected_rules(definition, stage_keys, ("fix",)):
            headers_before = _header_footer_texts(context)
            result, changed_bytes = _run_rule(stage, rule, context)
            results[id(rule)] = result
            if changed_bytes is not None:
                before = context
                context = build_context(changed_bytes, layout, lists, inputs, metadata, second_bytes, templates, ai)
                _record_changes(changes, rule, result, before, context, headers_before)

    for stage, rule in _selected_rules(definition, stage_keys, ("check", "ai", "manual")):
        results[id(rule)], _ = _run_rule(stage, rule, context)

    outcomes = []
    for stage, rule in _selected_rules(definition, stage_keys, ("fix", "check", "ai", "manual")):
        result = results.get(id(rule))
        if result is not None:
            outcomes.append(Outcome(stage, rule, _status(rule, result), result.findings, changes.get(id(rule), ())))
    return context.docx_bytes, outcomes, context
