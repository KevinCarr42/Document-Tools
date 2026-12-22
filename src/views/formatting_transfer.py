import json

import streamlit as st

from src.formatting.definitions import (
    DefinitionRepository, describe_import, export_workflow, import_bundle,
)
from src.formatting.editing import working_body
from src.formatting.report import pick
from src.i18n import get_lang, t
from src.repositories import WorkflowRepository
from src.views.formatting_versions import AUTHOR, draft_problems, flash, item_name, publish


def _bundle_name(kind, item, language):
    if kind == "workflow":
        return pick(item["body"].get("name"), language) or item["slug"]
    return item.get("name_fr" if language == "fr" else "name_en") or item["slug"]


def _read_bundle(uploaded):
    try:
        return json.loads(uploaded.getvalue().decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def _render_export(db_path, language):
    st.markdown(f"##### {t('fmt.io.export_title')}")
    st.caption(t("fmt.io.export_caption"))
    definitions = DefinitionRepository(db_path)
    labels = {}
    for header in WorkflowRepository(db_path).list_active(task="format"):
        body, _ = working_body(definitions, "workflow", header.slug)
        if body is not None:
            labels[header.slug] = pick(body.get("name"), language) or header.name
    if not labels:
        st.caption(t("fmt.wf.none"))
        return
    slug = st.selectbox(
        t("fmt.wf.pick"), options=list(labels), format_func=lambda value: labels[value], key="fmt_export_workflow",
    )
    file_name = f"{slug}.json"
    st.download_button(
        label=t("fmt.io.export_button", filename=file_name),
        data=json.dumps(export_workflow(db_path, slug), ensure_ascii=False, indent=2).encode("utf-8"),
        file_name=file_name,
        mime="application/json",
        key="fmt_export_download",
    )


def _render_import(db_path, language):
    st.markdown(f"##### {t('fmt.io.import_title')}")
    st.caption(t("fmt.io.import_caption"))
    uploaded = st.file_uploader(t("fmt.io.import_uploader"), type=["json"], key="fmt_import_upload")
    if uploaded is None:
        return
    bundle = _read_bundle(uploaded)
    changes = None
    if bundle is not None:
        try:
            changes = describe_import(db_path, bundle)
        except ValueError:
            changes = None
    if changes is None:
        st.error(t("fmt.io.import_unreadable"))
        return

    sections = {"workflow": "workflows", "reference_list": "reference_lists", "publication_type": "publication_types"}
    items = {
        (kind, item["slug"]): item
        for kind, section in sections.items()
        for item in bundle.get(section) or []
    }
    for change in changes:
        name = _bundle_name(change.kind, items[(change.kind, change.slug)], language)
        st.markdown(f"- {t(f'fmt.io.kind_{change.kind}')}: **{name}** {t(f'fmt.io.action_{change.action}')}")
    if all(change.action == "unchanged" for change in changes):
        st.caption(t("fmt.io.import_nothing"))
        return
    if st.button(t("fmt.io.import_button"), type="primary", key="fmt_import_run"):
        try:
            import_bundle(db_path, bundle, AUTHOR)
        except ValueError as error:
            st.error(str(error))
            return
        flash("success", t("fmt.io.import_done"))
        st.rerun()


def _render_waiting(db_path, language):
    st.markdown(f"##### {t('fmt.io.waiting_title')}")
    definitions = DefinitionRepository(db_path)
    # A deleted workflow keeps its unpublished changes for when it is restored.
    deleted = {workflow.slug for workflow in WorkflowRepository(db_path).list_deleted(task="format")}
    drafts = [(kind, slug) for kind, slug in definitions.list_drafts() if not (kind == "workflow" and slug in deleted)]
    if not drafts:
        st.caption(t("fmt.io.waiting_none"))
        return
    st.caption(t("fmt.io.waiting_caption"))
    for kind, slug in drafts:
        problems = draft_problems(definitions, kind, definitions.draft(kind, slug).body)
        name_column, button_column = st.columns([7, 2], vertical_alignment="center")
        name_column.markdown(f"{t(f'fmt.io.kind_{kind}')}: **{item_name(db_path, kind, slug, language)}**")
        if button_column.button(
                t("fmt.publish"), key=f"fmt_waiting_publish_{kind}_{slug}", disabled=bool(problems),
                help=t("fmt.publish_blocked") if problems else None,
        ):
            publish(db_path, kind, slug, t("fmt.io.publish_note"))
            st.rerun()
        if problems:
            st.warning(t("fmt.problems_title") + "\n\n" + "\n".join(f"- {problem}" for problem in problems))


def render_transfer(db_path):
    language = get_lang()
    _render_export(db_path, language)
    st.divider()
    _render_import(db_path, language)
    st.divider()
    _render_waiting(db_path, language)
