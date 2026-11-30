import streamlit as st

from src.formatting.definitions import DefinitionRepository
from src.formatting.editing import layout_and_lists
from src.formatting.report import confirm_choices, pick
from src.formatting.templates import derive
from src.i18n import get_lang, t
from src.repositories import TemplateRepository
from src.views.formatting_versions import AUTHOR, flash

LANGUAGES = ("en", "fr")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


# What a template can be for: the choices of the first value the layout asks
# the user to confirm, other than the language (the series, for secondary
# publications). Empty when the layout has no such value. A "template" fact
# that looks up a list adds that list's templates (the FSAR and FSRR).
def _template_keys(layout, lists, language):
    keys = {}
    for fact in layout.get("facts") or []:
        if not keys and fact.get("confirm") and fact.get("key") != "language":
            keys = dict(confirm_choices(fact, lists, language))
        if fact.get("key") == "template" and fact.get("list"):
            extra = {"list": fact["list"], "returns": fact.get("column"), "columns": ["label"]}
            keys.update(confirm_choices(extra, lists, language))
    return keys


def _derive(docx_bytes, layout):
    try:
        return derive(docx_bytes, layout)
    except Exception:
        return None


def _render_upload(db_path, publication_type, layout, key_labels):
    language_labels = {code: t(f"fmt.choice.{code}") for code in LANGUAGES}
    count = st.session_state.get("fmt_tpl_count", 0)
    st.markdown(f"##### {t('fmt.tpl.upload_title')}")
    if key_labels:
        template_key = st.selectbox(
            t("fmt.tpl.for"), options=list(key_labels),
            format_func=lambda value: key_labels[value], help=t("fmt.tpl.for_help"),
            key=f"fmt_tpl_key_{publication_type}",
        )
    else:
        template_key = st.text_input(
            t("fmt.tpl.for"), help=t("fmt.tpl.for_help"), key=f"fmt_tpl_key_{publication_type}_{count}",
        ).strip()
    template_language = st.radio(
        t("fmt.tpl.language"), options=LANGUAGES,
        format_func=lambda value: language_labels[value], horizontal=True,
        key=f"fmt_tpl_language_{publication_type}",
    )
    uploaded = st.file_uploader(t("fmt.tpl.uploader"), type=["docx"], key=f"fmt_tpl_upload_{publication_type}_{count}")
    if not st.button(t("fmt.tpl.upload"), type="primary", key=f"fmt_tpl_add_{publication_type}"):
        return
    if not template_key or uploaded is None:
        st.error(t("fmt.tpl.need_all"))
        return
    docx_bytes = uploaded.getvalue()
    derived = _derive(docx_bytes, layout)
    if derived is None:
        st.error(t("fmt.tpl.unreadable"))
        return
    TemplateRepository(db_path).add(
        publication_type, template_key, template_language, uploaded.name, docx_bytes, derived, AUTHOR,
    )
    st.session_state["fmt_tpl_count"] = count + 1
    flash("success", t("fmt.tpl.uploaded", found=len(derived["regions"]), total=len(layout.get("regions") or [])))
    st.rerun()


def _render_derived(template, region_labels):
    derived = template.derived
    regions = derived.get("regions") or {}
    st.caption(t("fmt.tpl.derived_caption"))
    for key, text in regions.items():
        if text:
            st.markdown(f"**{region_labels.get(key, key)}**")
            st.code(text, language=None, wrap_lines=True)
    missing = [label for key, label in region_labels.items() if key not in regions]
    if missing:
        st.caption(t("fmt.tpl.not_found", names=", ".join(missing)))
    if derived.get("styles"):
        st.caption(t("fmt.tpl.styles", names=", ".join(derived["styles"])))
    st.caption(t("fmt.tpl.images", count=len(derived.get("images") or [])))


def _render_template(db_path, template, key_labels, region_labels):
    templates = TemplateRepository(db_path)
    line = t(
        "fmt.tpl.row",
        name=key_labels.get(template.template_key, template.template_key),
        language=t(f"fmt.choice.{template.language}"),
        filename=template.filename,
        date=str(template.created_at)[:10],
    )
    if not template.active:
        line = f"{line} {t('fmt.tpl.not_in_use')}"
    line_column, button_column = st.columns([7, 2], vertical_alignment="center")
    line_column.markdown(line if template.active else f":gray[{line}]")
    if button_column.button(
            t("fmt.tpl.stop") if template.active else t("fmt.tpl.use"),
            key=f"fmt_tpl_active_{template.id}",
    ):
        templates.set_active(template.id, not template.active)
        st.rerun()
    with st.expander(t("fmt.tpl.derived")):
        _render_derived(template, region_labels)
        st.download_button(
            label=t("fmt.tpl.download", filename=template.filename),
            data=templates.get_docx(template.id),
            file_name=template.filename,
            mime=DOCX_MIME,
            type="tertiary",
            key=f"fmt_tpl_download_{template.id}",
        )


def render_templates(db_path):
    language = get_lang()
    definitions = DefinitionRepository(db_path)
    layouts = {
        header.slug: header.name_fr if language == "fr" else header.name_en
        for header in definitions.list_publication_types()
    }
    if not layouts:
        st.info(t("fmt.tpl.none"))
        return
    st.caption(t("fmt.tpl.caption"))
    publication_type = st.selectbox(
        t("fmt.tpl.layout"), options=list(layouts), format_func=lambda value: layouts[value], key="fmt_tpl_layout",
    )
    layout, lists = layout_and_lists(db_path, publication_type)
    key_labels = _template_keys(layout, lists, language)
    region_labels = {
        region.get("key"): pick(region.get("label"), language) or region.get("key")
        for region in layout.get("regions") or []
    }

    _render_upload(db_path, publication_type, layout, key_labels)
    st.divider()
    templates = TemplateRepository(db_path).list(publication_type)
    if not templates:
        st.caption(t("fmt.tpl.empty"))
    for template in templates:
        _render_template(db_path, template, key_labels, region_labels)
