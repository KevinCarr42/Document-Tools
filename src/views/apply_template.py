import streamlit as st

from src.formatting.definitions import ANY_DOCUMENT, top_level_stages
from src.formatting.rule_types import OWN_TEMPLATE
from src.formatting.templates import template_labels
from src.i18n import get_lang, t
from src.repositories import TemplateRepository
from src.views.format_check import choice_stages, combined_workflow, offered_workflows

# The switch to apply a template's formatting, on the author page and the staff
# Format page.

CLEANUP = "cleanup"
# The stages of the clean-up workflow that go with applying a template.
TEMPLATE_STAGES = ("cleanup", "tidy", "template_styles", "finalize")


# The templates in use, by kind of document.
def templates_in_use(db_path, kinds):
    repository = TemplateRepository(db_path)
    return {kind: [template for template in repository.list(kind) if template.active] for kind in kinds}


# The templates to choose from, as "publication type/template key" -> name:
# those in the document's language, its own kind of document first.
def _template_choices(db_path, workflows, workflow, document_language, language):
    kinds = {workflow.publication_type: workflow}
    for other in workflows.values():
        kinds.setdefault(other.publication_type, other)
    choices = {}
    for kind, templates in templates_in_use(db_path, kinds).items():
        labels = template_labels(kinds[kind].layout or {}, kinds[kind].lists, language)
        for template in templates:
            if document_language in (None, template.language):
                choices[f"{kind}/{template.template_key}"] = labels.get(template.template_key, template.template_key)
    return choices


# The switch that runs the clean-up workflow, with a template, before a
# checklist. When the kind of document has a template for each document type
# (CSAS), that one is used and the switch starts on; otherwise the user picks
# one. parts are the workflows that run together; workflow is all of them, and
# workflows is what the page offers. Returns what to run, its stages, what was
# chosen, and whether a template still has to be picked.
def render_apply_template(db_path, key_prefix, workflows, workflow, parts, stage_keys, facts, running):
    nothing = workflow, stage_keys, {}, False
    # A clean-up that already runs has its own choice of template.
    if workflow.publication_type == ANY_DOCUMENT or any(part.slug == CLEANUP for part in parts):
        return nothing
    cleanup = _cleanup_workflow(db_path)
    if cleanup is None:
        return nothing
    language = get_lang()
    own_template = any(fact.get("key") == "template" for fact in (workflow.layout or {}).get("facts") or [])
    document_language = facts.get("language")
    choices = _template_choices(db_path, workflows, workflow, document_language, language)
    if own_template:
        document_type = next((value for key, value in facts.items() if key != "language"), None)
        available = document_type is None or f"{workflow.publication_type}/{document_type}" in choices
    else:
        available = bool(choices)
    wanted = st.toggle(
        t("author.apply_template"),
        value=own_template,
        help=t("author.apply_template_help"),
        key=f"{key_prefix}_apply_template_{workflow.publication_type}",
        disabled=running or not available,
    )
    if not available:
        st.caption(t("author.apply_template_none"))
        return nothing
    if not wanted:
        return nothing
    chosen = OWN_TEMPLATE
    if own_template:
        st.caption(t("author.apply_template_own"))
    else:
        template_key = f"{key_prefix}_template_to_apply_{workflow.publication_type}"
        if st.session_state.get(template_key) not in choices:
            st.session_state.pop(template_key, None)
        chosen = st.selectbox(
            t("author.template_to_apply"),
            options=list(choices),
            index=None,
            format_func=lambda option: choices[option],
            placeholder=t("author.template_placeholder"),
            key=template_key,
            disabled=running,
        )
        if chosen is None:
            return workflow, stage_keys, {}, True
    combined = combined_workflow([cleanup, *parts])
    template_input = choice_stages(combined.definition)[f"{cleanup.slug}/template_styles"]
    before = [key for key, _, _ in top_level_stages(cleanup.definition) if key in TEMPLATE_STAGES]
    # The stages of workflows already run together have their workflow's name in front.
    if workflow.parts is None:
        stage_keys = [f"{workflow.slug}/{key}" for key in stage_keys]
    all_keys = [f"{cleanup.slug}/{key}" for key in before] + stage_keys
    return combined, all_keys, {template_input["key"]: chosen}, False


# The clean-up workflow, whoever it is shown to; None when it isn't published
# or its template stage was taken out.
def _cleanup_workflow(db_path):
    cleanup = offered_workflows(db_path, ("staff", "author", "both")).get(CLEANUP)
    if cleanup is None or "template_styles" not in choice_stages(cleanup.definition):
        return None
    return cleanup
