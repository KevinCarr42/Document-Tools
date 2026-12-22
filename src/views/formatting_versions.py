import streamlit as st

from src.formatting.definitions import DefinitionError, DefinitionRepository, missing_translations, validate
from src.formatting.editing import compare, save_working, working_body
from src.formatting.report import pick
from src.formatting.rule_types import RULE_TYPES
from src.i18n import get_lang, t
from src.repositories import WorkflowRepository

# What every versioned item (workflow, list, document layout) shows in
# Settings: whether it has unpublished changes, Publish, and its History.

AUTHOR = "user"
_FLASH_KEY = "fmt_flash"

_HISTORY_STATUS = {
    "published": "fmt.history_published",
    "draft": "fmt.history_draft",
    "original": "fmt.history_original",
}


# A message that survives the rerun that follows an action.
def flash(kind, text):
    st.session_state[_FLASH_KEY] = (kind, text)


def show_flash():
    message = st.session_state.pop(_FLASH_KEY, None)
    if message is None:
        return
    if message[0] == "success":
        st.success(message[1])
    else:
        st.error(message[1])


def change_text(change, language):
    params = {key: pick(value, language) for key, value in change.params.items()}
    return t(change.message, **params)


def draft_problems(definitions, kind, body):
    return validate(
        kind, body,
        known_rule_types=set(RULE_TYPES),
        known_lists=definitions.published_list_slugs(),
    )


def item_name(db_path, kind, slug, language):
    definitions = DefinitionRepository(db_path)
    if kind == "workflow":
        body, _ = working_body(definitions, kind, slug)
        header = WorkflowRepository(db_path).get(slug)
        return pick((body or {}).get("name"), language) or (header.name if header is not None else slug)
    header = definitions.get_reference_list(slug) if kind == "reference_list" else definitions.get_publication_type(slug)
    if header is None:
        return slug
    return header.name_fr if language == "fr" else header.name_en


def publish(db_path, kind, slug, note):
    try:
        version = DefinitionRepository(db_path).publish(kind, slug, note, AUTHOR)
    except DefinitionError as error:
        flash("error", " ".join(error.problems))
        return
    flash("success", t("fmt.published_done", version=version))


def _history_line(definition):
    status = t(_HISTORY_STATUS.get(definition.status, "fmt.history_published"))
    if definition.is_original and definition.status == "published":
        status = f"{status}, {t('fmt.history_shipped')}"
    line = t("fmt.history_row", version=definition.version, date=str(definition.created_at)[:16], status=status)
    details = [part for part in (definition.author, definition.note) if part]
    if details:
        line = f"{line} · {' · '.join(details)}"
    return line


def _render_history(definitions, kind, slug, key_prefix, language):
    st.caption(t("fmt.restore_note"))
    for definition in definitions.history(kind, slug):
        line_column, compare_column, restore_column = st.columns([6, 3, 2], vertical_alignment="center")
        line_column.markdown(_history_line(definition))
        if compare_column.button(
                t("fmt.compare"),
                key=f"{key_prefix}_compare_{definition.version}",
                type="tertiary",
                disabled=definition.status == "draft",
                help=t("fmt.already_draft") if definition.status == "draft" else None,
        ):
            st.session_state[f"{key_prefix}_compared"] = definition.version
        if restore_column.button(
                t("fmt.restore"),
                key=f"{key_prefix}_restore_{definition.version}",
                disabled=definition.status == "draft",
                help=t("fmt.already_draft") if definition.status == "draft" else None,
        ):
            save_working(definitions, kind, slug, definition.body, AUTHOR)
            st.rerun()

    original = definitions.original(kind, slug)
    if original is not None and st.button(t("fmt.restore_original"), key=f"{key_prefix}_restore_original"):
        save_working(definitions, kind, slug, original.body, AUTHOR)
        st.rerun()

    compared = st.session_state.get(f"{key_prefix}_compared")
    source = definitions.get_version(kind, slug, compared) if compared else None
    if source is None:
        return
    working, _ = working_body(definitions, kind, slug)
    changes = compare(kind, source.body, working)
    st.markdown(f"**{t('fmt.compare_title', version=compared)}**")
    if not changes:
        st.caption(t("fmt.compare_same"))
    for change in changes:
        st.markdown(f"- {change_text(change, language)}")


# Not translated yet: shown, but publishing goes ahead.
def _show_missing_translations(body):
    missing = missing_translations(body)
    if not missing:
        return
    lines = [
        t(f"fmt.missing.{what}", name=name, language=t(f"fmt.missing.lang_{language}"))
        for what, name, language in missing
    ]
    with st.expander(t("fmt.missing.title", count=len(lines)), icon=":material/translate:"):
        st.caption(t("fmt.missing.caption"))
        st.markdown("\n".join(f"- {line}" for line in lines))


def render_versions(db_path, kind, slug, key_prefix):
    definitions = DefinitionRepository(db_path)
    language = get_lang()
    live = definitions.live(kind, slug)
    draft = definitions.draft(kind, slug)

    if live is not None:
        st.caption(t("fmt.status_published", version=live.version))
    else:
        st.caption(t("fmt.status_never"))
    if definitions.original_update_available(kind, slug):
        st.info(t("fmt.original_update", version=definitions.original(kind, slug).version))

    if draft is not None:
        st.info(t("fmt.status_draft"))
        problems = draft_problems(definitions, kind, draft.body)
        if problems:
            st.warning(t("fmt.problems_title") + "\n\n" + "\n".join(f"- {problem}" for problem in problems))
        if kind == "workflow":
            _show_missing_translations(draft.body)
        with st.form(f"{key_prefix}_publish_form", border=False):
            note = st.text_input(t("fmt.publish_note"))
            publish_column, discard_column, _ = st.columns([2, 4, 4])
            publish_clicked = publish_column.form_submit_button(
                t("fmt.publish"), type="primary", disabled=bool(problems),
                help=t("fmt.publish_blocked") if problems else None,
            )
            discard_clicked = discard_column.form_submit_button(t("fmt.discard"))
        if publish_clicked and not note.strip():
            st.error(t("fmt.note_required"))
        elif publish_clicked:
            publish(db_path, kind, slug, note.strip())
            st.rerun()
        if discard_clicked:
            definitions.discard_draft(kind, slug)
            st.rerun()

    with st.expander(t("fmt.history")):
        _render_history(definitions, kind, slug, key_prefix, language)
