import streamlit as st

from src.formatting.report import counts, essential_problems, finding_text, pick, translator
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


# Draws the results of a run, grouped by stage: what needs attention first,
# then the items to confirm by hand as tick boxes, then the passes folded
# away. Returns the keys of the manual items that are ticked.
def render_report(outcomes, key_prefix):
    language = get_lang()
    translate = translator(language)
    totals = counts(outcomes)
    st.markdown("**" + translate(
        "formatting.summary",
        passed=totals["pass"] + totals["fixed"], check=totals["check_this"],
        problems=totals["problem"], manual=totals["manual"],
    ) + "**")
    essential = essential_problems(outcomes)
    if essential:
        st.error(translate("formatting.essential_problems", count=len(essential)))

    stages = []
    for outcome in outcomes:
        if not stages or stages[-1][0] is not outcome.stage:
            stages.append((outcome.stage, []))
        stages[-1][1].append(outcome)

    ticked = set()
    for stage, stage_outcomes in stages:
        st.markdown(f"#### {pick(stage.get('name'), language)}")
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
        passed = [outcome for outcome in stage_outcomes if outcome.status == "pass"]
        if passed:
            with st.expander(translate("formatting.passed_count", count=len(passed))):
                st.markdown("\n".join(
                    f"- :green[:material/check_circle:] {pick(outcome.rule.get('title'), language)}"
                    for outcome in passed
                ))

    st.caption(translate("formatting.not_a_guarantee"))
    return ticked
