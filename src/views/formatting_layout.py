import hashlib
import json

import pandas as pd
import streamlit as st

from types import SimpleNamespace

from src.formatting.creating import (
    LAYOUT_CHOICES, LAYOUT_SETTINGS, apply_layout_settings, create_publication_type, layout_item_rest,
    layout_items_using, new_layout_item, rules_using,
)
from src.formatting.definitions import DefinitionRepository
from src.formatting.editing import layout_and_lists, save_working, set_flag, working_body
from src.formatting.methods import FACT_METHODS, REGION_METHODS, compile_pattern
from src.formatting.report import pick
from src.formatting.runner import build_context
from src.i18n import TRANSLATIONS, get_lang, t
from src.views.formatting_versions import AUTHOR, flash, render_versions
from src.views.formatting_workflow_editor import _multiselect, _select, _texts_input, _where_input

KIND = "publication_type"
_METHODS = {"regions": REGION_METHODS, "facts": FACT_METHODS}
_NAMES = {"regions": "label", "facts": "name"}


def _token(value):
    text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


def _save(db_path, slug, layout):
    save_working(DefinitionRepository(db_path), KIND, slug, layout, AUTHOR)
    st.rerun()


def _item_label(kind, item, language):
    return pick(item.get(_NAMES[kind]), language) or str(item.get("key")).replace("_", " ").capitalize()


def _method_labels(kind, current):
    labels = {method: t(f"fmt.method.{method}") for method in _METHODS[kind]}
    if current and current not in labels:
        labels[current] = current
    return labels


def _parse_details(text):
    try:
        details = json.loads(text) if text.strip() else {}
    except ValueError:
        return None
    return details if isinstance(details, dict) else None


def _render_new(db_path):
    with st.expander(t("fmt.lay.new")):
        count = st.session_state.get("fmt_lay_new_count", 0)
        with st.form(f"fmt_lay_new_form_{count}", border=False):
            name_en = st.text_input(t("fmt.lay.name_en"), key=f"fmt_lay_new_en_{count}").strip()
            name_fr = st.text_input(t("fmt.lay.name_fr"), key=f"fmt_lay_new_fr_{count}").strip()
            submitted = st.form_submit_button(t("fmt.lay.create"))
        if submitted and not (name_en and name_fr):
            st.error(t("fmt.new.need_names"))
        elif submitted:
            st.session_state["fmt_layout_pending"] = create_publication_type(db_path, name_en, name_fr, AUTHOR)
            st.session_state["fmt_lay_new_count"] = count + 1
            flash("success", t("fmt.lay.created"))
            st.rerun()


def _render_add(db_path, slug, layout, kind):
    items = layout.get(kind) or []
    key = f"fmt_lay_add_{slug}_{kind}_{len(items)}"
    labels = _method_labels(kind, None)
    with st.expander(t("fmt.lay.add")):
        with st.form(f"{key}_form", border=False):
            name_en = st.text_input(t("fmt.lay.name_en"), key=f"{key}_en").strip()
            name_fr = st.text_input(t("fmt.lay.name_fr"), key=f"{key}_fr").strip()
            method = st.selectbox(
                t("fmt.lay.method"), options=list(labels), format_func=lambda value: labels[value], key=f"{key}_method",
            )
            submitted = st.form_submit_button(t("fmt.lay.add_button"))
    if submitted and not (name_en and name_fr):
        st.error(t("fmt.new.need_names"))
    elif submitted:
        st.session_state[f"fmt_lay_pick_{slug}_{kind}_pending"] = new_layout_item(layout, kind, name_en, name_fr, method)
        _save(db_path, slug, layout)


def _setting_label(method, setting_key):
    specific = f"fmt.layset.{method}.{setting_key}"
    if specific in TRANSLATIONS["en"]:
        return t(specific)
    return t(f"fmt.layset.{setting_key}")


def _list_column_labels(lists, list_slug, language):
    columns = (lists.get(list_slug) or {}).get("columns") or []
    return {column.get("key"): pick(column.get("label"), language) or column.get("key") for column in columns}


# names holds what a setting can point at: regions, facts (both those above
# the item), lists, and list_bodies.
def _layout_setting_input(method, setting, item, names, key, language):
    current = item.get(setting.key)
    label = _setting_label(method, setting.key)
    widget = setting.widget
    columns = _list_column_labels(names.list_bodies, item.get("list"), language)
    if widget == "region":
        return _select(label, names.regions, current, key, setting.required)
    if widget == "regions":
        return _multiselect(label, names.regions, current, key)
    if widget == "reference_list":
        return _select(label, names.lists, current, key, setting.required)
    if widget == "list_column":
        return _select(label, columns, current, key, setting.required)
    if widget == "list_columns":
        return _multiselect(label, columns, current, key)
    if widget == "column_matches":
        return _where_input(current, columns, names, key)
    if widget == "texts":
        return _texts_input(label, current, key, True)
    if widget == "choice":
        choices = {choice: t(f"fmt.laychoice.{setting.key}.{choice}") for choice in LAYOUT_CHOICES[setting.key]}
        return _select(label, choices, current, key, setting.required)
    if widget == "number":
        return st.number_input(label, value=current, step=1, min_value=0, key=key)
    typed = st.text_input(label, value="" if current is None else str(current), key=key)
    # A space at either end of a pattern can matter (". " ends a sentence).
    if widget == "pattern":
        return typed
    return typed.strip()


def _layout_names(db_path, layout, kind, item, language):
    definitions = DefinitionRepository(db_path)
    regions = layout.get("regions") or []
    if kind == "regions":
        position = next(index for index, region in enumerate(regions) if region.get("key") == item["key"])
        regions = regions[:position]
    facts = layout.get("facts") or []
    if kind == "facts":
        position = next(index for index, fact in enumerate(facts) if fact.get("key") == item["key"])
        facts = facts[:position]
    _, lists = layout_and_lists(db_path, None)
    return SimpleNamespace(
        regions={region.get("key"): _item_label("regions", region, language) for region in regions},
        facts={fact.get("key"): _item_label("facts", fact, language) for fact in facts},
        lists={header.slug: header.name_fr if language == "fr" else header.name_en for header in definitions.list_reference_lists()},
        list_bodies=lists,
    )


# Returns setting key -> value for the settings of the item's stored method.
# Patterns, and any setting the form doesn't know, are under Advanced.
def _layout_settings_inputs(db_path, layout, kind, item, key, language):
    settings = LAYOUT_SETTINGS[kind].get(item.get("method")) or []
    names = _layout_names(db_path, layout, kind, item, language)
    plain = [setting for setting in settings if setting.widget != "pattern"]
    patterns = [setting for setting in settings if setting.widget == "pattern"]
    values = {}
    for setting in plain:
        values[setting.key] = _layout_setting_input(item.get("method"), setting, item, names, f"{key}_{setting.key}", language)
    if any(setting.widget in ("list_column", "list_columns", "column_matches") for setting in plain):
        st.caption(t("fmt.wf.column_pick_note"))
    known = {setting.key for setting in settings}
    others = {detail: value for detail, value in layout_item_rest(kind, item).items() if detail not in known}
    with st.expander(t("fmt.wf.advanced")):
        for setting in patterns:
            values[setting.key] = _layout_setting_input(item.get("method"), setting, item, names, f"{key}_{setting.key}", language)
        others_text = st.text_area(
            t("fmt.lay.others"), value=json.dumps(others, ensure_ascii=False, indent=2) if others else "",
            height=120, key=f"{key}_others",
        )
    return values, others, others_text


def _render_item_form(db_path, slug, layout, kind, item):
    language = get_lang()
    key = f"fmt_lay_item_{slug}_{kind}_{item['key']}_{_token(item)}"
    name = item.get(_NAMES[kind]) or {}
    labels = _method_labels(kind, item.get("method"))
    if kind == "facts":
        st.caption(t("fmt.lay.written_as", placeholder=f"{{{item['key']}}}"))
    with st.form(f"{key}_form", border=False):
        name_en = st.text_input(t("fmt.lay.name_en"), value=name.get("en") or "", key=f"{key}_en").strip()
        name_fr = st.text_input(t("fmt.lay.name_fr"), value=name.get("fr") or "", key=f"{key}_fr").strip()
        method = st.selectbox(
            t("fmt.lay.method"), options=list(labels),
            index=list(labels).index(item["method"]) if item.get("method") in labels else None,
            format_func=lambda value: labels[value], key=f"{key}_method",
        )
        st.caption(t("fmt.lay.method_note"))
        confirm = bool(item.get("confirm"))
        if kind == "facts":
            confirm = st.checkbox(t("fmt.lay.confirm"), value=confirm, key=f"{key}_confirm")
        values, others, others_text = _layout_settings_inputs(db_path, layout, kind, item, key, language)
        submitted = st.form_submit_button(t("fmt.lay.save"), type="primary")
    if not submitted:
        return
    new_others = _parse_details(others_text)
    if new_others is None:
        st.error(t("fmt.lay.rest_bad"))
        return
    settings = LAYOUT_SETTINGS[kind].get(item.get("method")) or []
    bad_pattern = next(
        (setting.key for setting in settings if setting.widget == "pattern" and values.get(setting.key)
         and compile_pattern(values[setting.key]) is None),
        None,
    )
    if bad_pattern is not None:
        st.error(t("fmt.wf.bad_pattern", setting=_setting_label(item.get("method"), bad_pattern)))
        return
    updated = apply_layout_settings(kind, item, method, values)
    for detail in others:
        if detail not in new_others:
            updated.pop(detail, None)
    updated.update({detail: value for detail, value in new_others.items() if detail not in ("key", "method", _NAMES[kind])})
    if _NAMES[kind] in item or name_en or name_fr:
        updated[_NAMES[kind]] = {"en": name_en, "fr": name_fr}
    if kind == "facts":
        set_flag(updated, "confirm", confirm, False)
    items = layout[kind]
    position = next(index for index, other in enumerate(items) if other.get("key") == item["key"])
    # Unchanged, the item keeps the order its settings were stored in, so
    # saving a form as it was drawn changes nothing.
    items[position] = item if updated == item else updated
    flash("success", t("fmt.saved"))
    _save(db_path, slug, layout)


def _render_items(db_path, slug, layout, kind, language):
    items = layout.get(kind) or []
    list_column, form_column = st.columns([2, 3], gap="large")
    with list_column:
        if not items:
            st.caption(t("fmt.lay.empty"))
            _render_add(db_path, slug, layout, kind)
            return
        st.caption(t("fmt.lay.order_note"))
        labels = {item["key"]: _item_label(kind, item, language) for item in items}
        pick_key = f"fmt_lay_pick_{slug}_{kind}"
        pending = st.session_state.pop(f"{pick_key}_pending", None)
        if pending in labels:
            st.session_state[pick_key] = pending
        if st.session_state.get(pick_key) not in labels:
            st.session_state.pop(pick_key, None)
        chosen = st.radio(
            t(f"fmt.lay.kind_{kind}"), options=list(labels), format_func=lambda value: labels[value],
            label_visibility="collapsed", key=pick_key,
        )
        position = next(index for index, item in enumerate(items) if item["key"] == chosen)
        used_by_rules = rules_using(db_path, slug, chosen)
        used_by_layout = layout_items_using(layout, chosen)

        up_column, down_column, delete_column, _ = st.columns([1, 1, 1, 3])
        target = None
        if up_column.button(" ", icon=":material/arrow_upward:", help=t("fmt.lay.up"), key=f"{pick_key}_up"):
            target = position - 1
        if down_column.button(" ", icon=":material/arrow_downward:", help=t("fmt.lay.down"), key=f"{pick_key}_down"):
            target = position + 1
        if target is not None and 0 <= target < len(items):
            items[position], items[target] = items[target], items[position]
            _save(db_path, slug, layout)
        if delete_column.button(
                " ", icon=":material/delete:", key=f"{pick_key}_delete",
                help=t("fmt.lay.delete_in_use" if used_by_rules or used_by_layout else "fmt.lay.delete"),
                disabled=bool(used_by_rules or used_by_layout),
        ):
            del items[position]
            _save(db_path, slug, layout)
        if used_by_rules:
            st.caption(t("fmt.lay.used_by", count=len(used_by_rules), example=pick(used_by_rules[0], language)))
        if used_by_layout:
            st.caption(t("fmt.lay.used_by_layout", names=", ".join(used_by_layout)))
        _render_add(db_path, slug, layout, kind)
    with form_column:
        _render_item_form(db_path, slug, layout, kind, items[position])


def _read(docx_bytes, layout, lists):
    try:
        return build_context(docx_bytes, layout, lists), None
    except Exception as error:
        return None, str(error)


def _render_try(slug, layout, lists, language):
    with st.expander(t("fmt.lay.try")):
        st.caption(t("fmt.lay.try_caption"))
        uploaded = st.file_uploader(t("fmt.lay.try_uploader"), type=["docx"], key=f"fmt_lay_try_{slug}")
        if uploaded is None:
            return
        context, error = _read(uploaded.getvalue(), layout, lists)
        if context is None:
            st.error(t("fmt.lay.try_failed", error=error))
            return
        yes_no = {True: t("fmt.wf.yes"), False: t("fmt.wf.no")}
        region_rows = []
        for item in layout.get("regions") or []:
            region = context.regions.get(item["key"])
            blocks = [block for block in region.blocks if block.text.strip()] if region is not None else []
            region_rows.append({
                t("fmt.lay.try_part"): _item_label("regions", item, language),
                t("fmt.lay.try_found"): yes_no[bool(region is not None and region.found)],
                t("fmt.lay.try_page"): str(blocks[0].page) if blocks else "",
                t("fmt.lay.try_starts"): blocks[0].text[:80] if blocks else "",
            })
        fact_rows = []
        for item in layout.get("facts") or []:
            fact = context.facts.get(item["key"])
            found = fact is not None and fact.found
            fact_rows.append({
                t("fmt.lay.try_value_name"): _item_label("facts", item, language),
                t("fmt.lay.try_found"): yes_no[bool(found)],
                t("fmt.lay.try_read"): str(fact.value)[:120] if found else "",
            })
        if region_rows:
            st.dataframe(pd.DataFrame(region_rows), hide_index=True, width="stretch")
        if fact_rows:
            st.dataframe(pd.DataFrame(fact_rows), hide_index=True, width="stretch")


def render_layout(db_path):
    language = get_lang()
    definitions = DefinitionRepository(db_path)
    st.warning(t("fmt.lay.advanced"))
    _render_new(db_path)
    layouts = {
        header.slug: header.name_fr if language == "fr" else header.name_en
        for header in definitions.list_publication_types()
        if working_body(definitions, KIND, header.slug)[0] is not None
    }
    if not layouts:
        st.info(t("fmt.lay.none"))
        return
    pending = st.session_state.pop("fmt_layout_pending", None)
    if pending in layouts:
        st.session_state["fmt_layout"] = pending
    slug = st.selectbox(
        t("fmt.lay.pick"), options=list(layouts), format_func=lambda value: layouts[value], key="fmt_layout",
    )
    render_versions(db_path, KIND, slug, f"fmt_versions_layout_{slug}")
    layout, _ = working_body(definitions, KIND, slug)
    _, lists = layout_and_lists(db_path, slug)
    if not layout.get("regions") and not layout.get("facts"):
        st.info(t("fmt.lay.generic"))
    _render_try(slug, layout, lists, language)
    st.divider()

    kinds = {kind: t(f"fmt.lay.kind_{kind}") for kind in _METHODS}
    kind = st.radio(
        t("fmt.lay.kind"), options=list(kinds), format_func=lambda value: kinds[value],
        horizontal=True, key=f"fmt_lay_kind_{slug}",
    )
    _render_items(db_path, slug, layout, kind, language)
