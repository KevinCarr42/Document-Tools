from collections import namedtuple

from src.formatting.methods import find_facts, find_regions
from src.formatting.rule_types import (
    RULE_TYPES, Context, Finding, RuleResult, rule_problems, save_document,
)
from src.formatting.snapshot import build_snapshot

# stage and rule are the dicts from the workflow definition.
# status — "pass" | "problem" | "check_this" | "fixed" | "manual" | "skipped"
Outcome = namedtuple("Outcome", ["stage", "rule", "status", "findings"])

SEVERITIES = ("problem", "check_this")


def build_context(docx_bytes, layout, lists=None, inputs=None, metadata=None):
    snapshot = build_snapshot(docx_bytes)
    regions = find_regions(snapshot, layout)
    facts = find_facts(snapshot, regions, layout, lists=lists, inputs=inputs, metadata=metadata)
    labels = {region.get("key"): region.get("label") for region in layout.get("regions") or []}
    return Context(snapshot, regions, facts, lists or {}, labels, docx_bytes)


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
        if stage_keys is not None and stage.get("key") not in stage_keys:
            continue
        for rule in stage.get("rules") or []:
            if not rule.get("off") and rule.get("mode") in modes:
                yield stage, rule


# Returns (RuleResult, docx_bytes). docx_bytes is only set by a fix that
# changed the document.
def _run_rule(stage, rule, context):
    missing_region = stage.get("skip_when_missing")
    if missing_region and not (context.regions.get(missing_region) and context.regions[missing_region].found):
        label = context.labels.get(missing_region) or {"en": missing_region, "fr": missing_region}
        return _skipped("formatting.stage_region_missing", region=label), None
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


# Fixes run first, across every selected stage, and the document is read again
# after each one that changed it. Everything else then runs against the fixed
# document, so the report describes what the user will download.
def run_workflow(definition, layout, docx_bytes, lists=None, inputs=None, metadata=None,
                 stage_keys=None, apply_fixes=True):
    context = build_context(docx_bytes, layout, lists, inputs, metadata)
    results = {}
    if apply_fixes:
        for stage, rule in _selected_rules(definition, stage_keys, ("fix",)):
            result, changed_bytes = _run_rule(stage, rule, context)
            results[id(rule)] = result
            if changed_bytes is not None:
                context = build_context(changed_bytes, layout, lists, inputs, metadata)

    for stage, rule in _selected_rules(definition, stage_keys, ("check", "ai", "manual")):
        results[id(rule)], _ = _run_rule(stage, rule, context)

    outcomes = []
    for stage, rule in _selected_rules(definition, stage_keys, ("fix", "check", "ai", "manual")):
        result = results.get(id(rule))
        if result is not None:
            outcomes.append(Outcome(stage, rule, _status(rule, result), result.findings))
    return context.docx_bytes, outcomes, context
