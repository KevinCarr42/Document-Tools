from functools import partial

from src.formatting.changes import Change
from src.formatting.rule_types import Finding
from src.formatting.runner import Outcome
from src.formatting.snapshot import unaccent
from src.formatting.wording import CHECK_TITLES, PROBLEM_TITLES, SENTENCE_TITLES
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
        return text.get(language) or text.get("en") or text.get("fr") or ""
    return text


def _check_that(title, language):
    # The first letter becomes lowercase, but not in "ISSN" or "DFO".
    if not title[1:2].isupper():
        title = title[:1].lower() + title[1:]
    if language == "fr" and unaccent(title[:1]) in "aeiou":
        return f"Vérifiez qu'{title}"
    if language == "fr":
        return f"Vérifiez que {title}"
    return f"Check that {title}"


# The title of a result: what is wrong for a problem, "Check that ..." for
# something to check, and the item's own title for the rest (see wording.py).
def outcome_title(outcome, language):
    title = pick(outcome.rule.get("title"), language) or ""
    english = pick(outcome.rule.get("title"), "en")
    position = 1 if language == "fr" else 0
    if outcome.status == "problem":
        if english in PROBLEM_TITLES:
            return PROBLEM_TITLES[english][position]
        return _translate(language, "formatting.title_not_met", title=title)
    if outcome.status == "check_this":
        if english in CHECK_TITLES:
            return CHECK_TITLES[english][position]
        if english in PROBLEM_TITLES or english in SENTENCE_TITLES:
            return _check_that(title, language)
    return title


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
                {
                    "message": finding.message, "params": finding.params, "excerpt": finding.excerpt,
                    "places": list(finding.places),
                }
                for finding in outcome.findings
            ],
            "changes": [list(change) for change in outcome.changes],
        }
        for outcome in outcomes
    ]


# The reverse of to_records, for the page that receives them from the
# subprocess. Stage names and rule wording come from the definition.
def outcomes_from_records(definition, records):
    # A stage split around an include appears twice with the same key, so
    # rules are found by stage key and rule key together.
    placed = {
        (stage.get("key"), rule.get("key")): (stage, rule)
        for stage in definition.get("stages") or []
        for rule in stage.get("rules") or []
    }
    outcomes = []
    for record in records:
        if (record["stage"], record["rule"]) not in placed:
            continue
        stage, rule = placed[(record["stage"], record["rule"])]
        findings = [
            Finding(finding["message"], finding["params"], finding["excerpt"], tuple(finding.get("places") or ()))
            for finding in record["findings"]
        ]
        changes = [Change(*change) for change in record.get("changes") or []]
        outcomes.append(Outcome(stage, rule, record["status"], findings, changes))
    return outcomes


OUTCOME_MESSAGES = {
    "return": "formatting.outcome_return",
    "essential": "formatting.outcome_essential",
    "ready": "formatting.outcome_ready",
}


def stage_name(stage, language):
    name = pick(stage.get("name"), language)
    if stage.get("parent"):
        return f"{pick(stage.get('parent_name'), language)}: {name}"
    return name


# The one piece of workflow-level logic. When a workflow sets
# options.return_threshold and includes a checklist, the problems found by
# that checklist decide what happens next:
#   "return"    — as many problems as the threshold: back to the author
#   "essential" — fewer, but one is in information that must be exact
#   "ready"     — neither
# Returns (decision, problems), or (None, []) when it doesn't apply.
def review_outcome(definition, outcomes):
    threshold = (definition.get("options") or {}).get("return_threshold")
    reviewed = [outcome for outcome in outcomes if outcome.stage.get("included_from")]
    if not threshold or not reviewed:
        return None, []
    problems = [outcome for outcome in reviewed if outcome.status == "problem"]
    if len(problems) >= threshold:
        return "return", problems
    if any(outcome.rule.get("essential") for outcome in problems):
        return "essential", problems
    return "ready", problems


# The problems as a list to paste into the email to the author.
def problems_text(problems, language):
    translate = translator(language)
    lines = []
    for outcome in problems:
        lines.append(f"- {stage_name(outcome.stage, language)}: {outcome_title(outcome, language)}")
        for finding in outcome.findings:
            text = finding_text(finding, translate, language)
            if finding.excerpt:
                text = f"{text} {translate('formatting.found')} {finding.excerpt}"
            lines.append(f"    {text}")
    return "\n".join(lines)


# What goes in format_runs. Findings quote the document, so a run can be kept
# with or without them.
def run_record(records, keep_findings=True):
    kept = []
    for record in records:
        findings = record["findings"] if keep_findings else [
            {"message": finding["message"], "params": {}, "excerpt": None} for finding in record["findings"]
        ]
        kept.append({
            "stage": record["stage"], "rule": record["rule"], "status": record["status"],
            "essential": record["essential"], "findings": findings,
        })
    return kept


# What the user can choose for a fact: [(value, label)], taken from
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
    decision, problems = review_outcome(definition, outcomes)
    if decision is not None:
        lines.append(translate(OUTCOME_MESSAGES[decision], count=len(problems)))

    current_stage = None
    workflow_name = None
    for outcome in outcomes:
        if outcome.stage.get("workflow_name") and outcome.stage["workflow_name"] != workflow_name:
            workflow_name = outcome.stage["workflow_name"]
            heading = pick(workflow_name, language)
            lines.extend(["", heading, "=" * len(heading)])
        if outcome.stage is not current_stage:
            current_stage = outcome.stage
            lines.extend(["", stage_name(outcome.stage, language)])
        mark = _MARKS[outcome.status]
        if outcome.status == "manual" and outcome.rule.get("key") in (ticked or ()):
            mark = "[x]"
        lines.append(f"  {mark} {outcome_title(outcome, language)}")
        if outcome.status == "manual" and pick(outcome.rule.get("help"), language):
            lines.append(f"      {pick(outcome.rule.get('help'), language)}")
        for finding in outcome.findings:
            if outcome.status == "manual":
                # A value to copy sits on one line with its label.
                lines.append(f"      {finding_text(finding, translate, language)} {finding.excerpt or ''}".rstrip())
                continue
            lines.append(f"      {finding_text(finding, translate, language)}")
            if finding.excerpt:
                lines.append(f"      {translate('formatting.found')} {finding.excerpt}")

    lines.extend(["", translate("formatting.not_a_guarantee")])
    return "\n".join(lines) + "\n"
