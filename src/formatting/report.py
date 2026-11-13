from functools import partial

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


def render_text(definition, outcomes, language):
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
        lines.append(f"  {_MARKS[outcome.status]} {pick(outcome.rule.get('title'), language)}")
        for finding in outcome.findings:
            lines.append(f"      {finding_text(finding, translate, language)}")
            if finding.excerpt:
                lines.append(f"      {translate('formatting.found')} {finding.excerpt}")
        if outcome.status == "manual" and pick(outcome.rule.get("help"), language):
            lines.append(f"      {pick(outcome.rule.get('help'), language)}")

    lines.extend(["", translate("formatting.not_a_guarantee")])
    return "\n".join(lines) + "\n"
