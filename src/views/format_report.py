import streamlit as st

from src.formatting.report import (
    OUTCOME_MESSAGES, counts, essential_problems, finding_text, pick, problems_text,
    review_outcome, stage_name, translator,
)
from src.i18n import get_lang

# status -> (label key, markdown colour, icon)
_STATUS_STYLES = {
    "problem": ("formatting.status_problem", "red", ":material/error:"),
    "check_this": ("formatting.status_check_this", "orange", ":material/help:"),
    "fixed": ("formatting.status_fixed", "blue", ":material/build:"),
    "skipped": ("formatting.status_skipped", "gray", ":material/remove_circle_outline:"),
}


def _render_outcome(outcome, translate, language):
    label_key, colour, icon = _STATUS_STYLES[outcome.status]
    title = pick(outcome.rule.get("title"), language)
    st.markdown(f":{colour}[{icon} **{translate(label_key)}**] &nbsp; {title}")
    details = []
    for finding in outcome.findings:
        details.append(finding_text(finding, translate, language))
        if finding.excerpt:
            details.append(f"{translate('formatting.found')} *{finding.excerpt}*")
    rule_help = pick(outcome.rule.get("help"), language)
    if rule_help and outcome.status in ("problem", "check_this"):
        details.append(rule_help)
    if details:
        st.caption("  \n".join(details))


# A value to copy, beside its label; the code box has a copy button.
def _render_copy_value(finding, translate, language):
    if not finding.excerpt:
        st.caption(finding_text(finding, translate, language))
        return
    label_column, value_column = st.columns([1, 3], vertical_alignment="center")
    with label_column:
        st.caption(finding_text(finding, translate, language))
    with value_column:
        st.code(finding.excerpt, language=None, wrap_lines=True)


# Draws the results of a run, grouped by stage: what needs attention first,
# then the items to confirm by hand as tick boxes, then the passes folded
# away. A workflow that reviews a checklist opens with what to do next (see
# review_outcome). Returns the keys of the manual items that are ticked.
def render_report(outcomes, key_prefix, definition=None):
    language = get_lang()
    translate = translator(language)
    decision, problems = review_outcome(definition or {}, outcomes)
    if decision is not None:
        banner = st.success if decision == "ready" else st.error
        banner(translate(OUTCOME_MESSAGES[decision], count=len(problems)))
    if problems:
        with st.expander(translate("formatting.problems_for_author")):
            st.code(problems_text(problems, language), language=None, wrap_lines=True)

    totals = counts(outcomes)
    st.markdown("**" + translate(
        "formatting.summary",
        passed=totals["pass"] + totals["fixed"], check=totals["check_this"],
        problems=totals["problem"], manual=totals["manual"],
    ) + "**")
    st.caption(translate("formatting.legend"))
    essential = essential_problems(outcomes)
    if essential and decision != "essential":
        st.error(translate("formatting.essential_problems", count=len(essential)))

    stages = []
    for outcome in outcomes:
        if not stages or stages[-1][0] is not outcome.stage:
            stages.append((outcome.stage, []))
        stages[-1][1].append(outcome)

    ticked = set()
    # Workflows run together each get a heading of their own.
    workflow_name = None
    for stage, stage_outcomes in stages:
        if stage.get("workflow_name") and stage["workflow_name"] != workflow_name:
            workflow_name = stage["workflow_name"]
            st.markdown(f"### {pick(workflow_name, language)}")
        st.markdown(f"#### {stage_name(stage, language)}")
        if all(outcome.status == "skipped" for outcome in stage_outcomes):
            st.caption(finding_text(stage_outcomes[0].findings[0], translate, language))
            continue
        for outcome in stage_outcomes:
            if outcome.status in _STATUS_STYLES:
                _render_outcome(outcome, translate, language)
        for outcome in stage_outcomes:
            if outcome.status == "manual":
                is_ticked = st.checkbox(
                    pick(outcome.rule.get("title"), language),
                    help=pick(outcome.rule.get("help"), language) or None,
                    key=f"{key_prefix}_tick_{outcome.rule.get('key')}",
                )
                if is_ticked:
                    ticked.add(outcome.rule.get("key"))
                for finding in outcome.findings:
                    _render_copy_value(finding, translate, language)
        passed = [outcome for outcome in stage_outcomes if outcome.status == "pass"]
        if passed:
            with st.expander(translate("formatting.passed_count", count=len(passed))):
                st.markdown("\n".join(
                    f"- :green[:material/check_circle:] {pick(outcome.rule.get('title'), language)}"
                    for outcome in passed
                ))

    st.caption(translate("formatting.not_a_guarantee"))
    return ticked
