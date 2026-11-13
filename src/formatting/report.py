from functools import partial

from src.formatting.rule_types import Finding
from src.formatting.runner import Outcome
from src.i18n import TRANSLATIONS

# In the order the summary line lists them.
STATUSES = ("problem", "check_this", "manual", "fixed", "pass", "skipped")

_MARKS = {
    "pass": "[ok]",
    "fixed": "[fixed]",
    "problem": "[PROBLEM]",
    "check_this": "[check]",
    "manual": "[ ]",
    "skipped": "[skipped]",
}


def _translate(language, key, **params):
    text = TRANSLATIONS.get(language, {}).get(key) or TRANSLATIONS["en"].get(key, key)
    if params:
        return text.format(**params)
    return text


# A translator that doesn't depend on a Streamlit session, for the command
# line and for reports written in a chosen language.
def translator(language):
    return partial(_translate, language)


def pick(text, language):
    if isinstance(text, dict):
        return text.get(language) or text.get("en") or ""
    return text


def finding_text(finding, translate, language):
    params = {key: pick(value, language) for key, value in finding.params.items()}
    return translate(finding.message, **params)


def counts(outcomes):
    totals = {status: 0 for status in STATUSES}
    for outcome in outcomes:
        totals[outcome.status] += 1
    return totals


def essential_problems(outcomes):
    return [outcome for outcome in outcomes if outcome.rule.get("essential") and outcome.status == "problem"]


# JSON-ready, for the subprocess boundary and for format_runs.results.
def to_records(outcomes):
    return [
        {
            "stage": outcome.stage.get("key"),
            "rule": outcome.rule.get("key"),
            "type": outcome.rule.get("type"),
            "mode": outcome.rule.get("mode"),
            "status": outcome.status,
            "essential": bool(outcome.rule.get("essential")),
            "title": outcome.rule.get("title"),
            "help": outcome.rule.get("help"),
            "findings": [
                {"message": finding.message, "params": finding.params, "excerpt": finding.excerpt}
                for finding in outcome.findings
            ],
        }
        for outcome in outcomes
    ]


# The reverse of to_records, for the page that receives them from the
# subprocess. Stage names and rule wording come from the definition.
def outcomes_from_records(definition, records):
    stages = {stage.get("key"): stage for stage in definition.get("stages") or []}
    outcomes = []
    for record in records:
        stage = stages.get(record["stage"]) or {}
        rule = next((rule for rule in stage.get("rules") or [] if rule.get("key") == record["rule"]), None)
        if rule is None:
            continue
        findings = [
            Finding(finding["message"], finding["params"], finding["excerpt"])
            for finding in record["findings"]
        ]
        outcomes.append(Outcome(stage, rule, record["status"], findings))
    return outcomes


# The facts the user is asked to confirm, as read from the document:
# key -> value, or None when it could not be read.
def confirmed_facts(layout, context):
    detected = {}
    for fact in layout.get("facts") or []:
        if fact.get("confirm"):
            found = context.facts.get(fact.get("key"))
            detected[fact.get("key")] = found.value if found is not None and found.found else None
    return detected


# What the user can correct a confirmed fact to: [(value, label)], taken from
# the list the fact is read from. A value from a fixed set of choices is its
# own label; any other is labelled with the row's first search column, in the
# reader's language when the list has one row per language.
def confirm_choices(fact, lists, language):
    reference_list = lists.get(fact.get("list")) or {}
    returns = fact.get("returns")
    label_column = (fact.get("columns") or [fact.get("column")])[0]
    fixed = any(
        column.get("key") == returns and column.get("type") == "choice"
        for column in reference_list.get("columns") or []
    )
    choices = {}
    for row in reference_list.get("rows") or []:
        value = row.get(returns)
        if value in (None, ""):
            continue
        if fixed:
            choices[value] = value
        elif value not in choices or row.get("language") == language:
            choices[value] = row.get(label_column) or value
    return list(choices.items())


def render_text(definition, outcomes, language, ticked=None):
    translate = translator(language)
    totals = counts(outcomes)
    lines = [
        pick(definition.get("name"), language),
        translate(
            "formatting.summary",
            passed=totals["pass"] + totals["fixed"], check=totals["check_this"],
            problems=totals["problem"], manual=totals["manual"],
        ),
    ]
    essential = essential_problems(outcomes)
    if essential:
        lines.append(translate("formatting.essential_problems", count=len(essential)))

    current_stage = None
    for outcome in outcomes:
        if outcome.stage is not current_stage:
            current_stage = outcome.stage
            lines.extend(["", pick(outcome.stage.get("name"), language)])
        mark = _MARKS[outcome.status]
        if outcome.status == "manual" and outcome.rule.get("key") in (ticked or ()):
            mark = "[x]"
        lines.append(f"  {mark} {pick(outcome.rule.get('title'), language)}")
        for finding in outcome.findings:
            lines.append(f"      {finding_text(finding, translate, language)}")
            if finding.excerpt:
                lines.append(f"      {translate('formatting.found')} {finding.excerpt}")
        if outcome.status == "manual" and pick(outcome.rule.get("help"), language):
            lines.append(f"      {pick(outcome.rule.get('help'), language)}")

    lines.extend(["", translate("formatting.not_a_guarantee")])
    return "\n".join(lines) + "\n"
