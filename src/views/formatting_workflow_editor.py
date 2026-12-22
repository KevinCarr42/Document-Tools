import hashlib
import json
import time
from pathlib import Path

import streamlit as st

from src.doc_styler import available_templates
from src.formatting.creating import (
    RULE_STARTS, add_rule, add_stage, blank_workflow, checklist_to_body, copy_rule, create_workflow,
    delete_rule, delete_stage, duplicate_workflow, new_rule, only_rule, rule_keys,
)
from src.formatting.definitions import DefinitionRepository
from src.formatting.editing import (
    add_input, apply_only_for, apply_options, apply_settings, delete_input, expanded, find_input, find_rule,
    find_stage, layout_and_lists, move_input, move_rule, move_rule_to_stage, move_stage, offered_inputs,
    save_working, set_flag, trial_bundle, workflows_including, working_body,
)
from src.formatting.definitions import SECOND_DOCUMENT, missing_language
from src.formatting.methods import compile_pattern
from src.formatting.report import confirm_choices, outcomes_from_records, pick
from src.formatting.rule_types import RULE_TYPES, SETTING_CHOICES
from src.i18n import TRANSLATIONS, get_lang, t
from src.page_state import show_seconds
from src.repositories import PromptRepository, WorkflowRepository
from src.subprocess_helpers import run_format
from src.views.format_report import render_report
from src.views.formatting_versions import AUTHOR, flash, render_versions

LANGUAGES = ("en", "fr")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_AUDIENCES = {(True, False): "staff", (False, True): "author", (True, True): "both"}
# Text settings that hold several texts, one per line.
_LINE_LISTS = {("text_present", "text"), ("text_absent", "text"), ("replace_text", "find")}
_TEXT_WIDGETS = ("text", "texts", "labelled_texts")

# What a rule's settings can point at, each as key -> label:
# regions, facts, lists, workflows; list_bodies is slug -> body.
class _Names:
    def __init__(self, db_path, header, layout, lists, language):
        definitions = DefinitionRepository(db_path)
        self.regions = {
            region.get("key"): pick(region.get("label"), language) or region.get("key")
            for region in layout.get("regions") or []
        }
        self.facts = {
            fact.get("key"): pick(fact.get("name"), language) or str(fact.get("key")).replace("_", " ").capitalize()
            for fact in layout.get("facts") or []
        }
        self.lists = {
            reference_list.slug: reference_list.name_fr if language == "fr" else reference_list.name_en
            for reference_list in definitions.list_reference_lists()
        }
        self.list_bodies = lists
        self.prompts = {name: name for name in PromptRepository(db_path).list_active_names("format")}
        self.workflows = {
            workflow.slug: workflow.name
            for workflow in WorkflowRepository(db_path).list_active(task="format")
            if workflow.slug != header.slug
        }


# Changes whenever what is stored changes, so a form's boxes are redrawn with
# the stored values after a save, a restore, or a discard.
def _token(value):
    text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


# A field's label, in orange with "missing" when the other language is filled
# in and this one isn't.
def _language_label(label_key, text, language_code):
    label = t(label_key)
    if missing_language(text) == language_code:
        return f":orange[{label} · {t('fmt.wf.missing_field')}]"
    return label


# The mark after a stage or item in its list when a translation is missing.
def _missing_mark(*texts):
    for text in texts:
        language = missing_language(text)
        if language:
            return f" :orange[{t('fmt.wf.missing_mark', language=t(f'fmt.missing.lang_{language}'))}]"
    return ""


def _save(db_path, slug, body):
    save_working(DefinitionRepository(db_path), "workflow", slug, body, AUTHOR)
    st.rerun()


def _setting_label(rule_type_key, setting_key):
    specific = f"fmt.set.{rule_type_key}.{setting_key}"
    if specific in TRANSLATIONS["en"]:
        return t(specific)
    return t(f"fmt.set.{setting_key}")


def _select(label, labels, current, key, required):
    options = list(labels)
    if current not in (None, "") and current not in options:
        options.append(current)
    names = dict(labels)
    if not required:
        options = [None] + options
        names[None] = t("fmt.wf.not_set")
    return st.selectbox(
        label,
        options=options,
        index=options.index(current) if current in options else None,
        format_func=lambda value: names.get(value, value),
        key=key,
    )


def _multiselect(label, labels, current, key, placeholder=None):
    current = current if isinstance(current, list) else ([current] if current else [])
    names = dict(labels)
    return st.multiselect(
        label,
        options=list(labels) + [value for value in current if value not in labels],
        default=current,
        format_func=lambda value: names.get(value, value),
        key=key,
        placeholder=placeholder,
    )


def _texts_input(label, current, key, split_lines):
    if isinstance(current, dict):
        return {
            language: _texts_input(
                t(f"fmt.wf.per_language_{language}", label=label), current.get(language),
                f"{key}_{language}", split_lines,
            )
            for language in LANGUAGES
        }
    was_list = isinstance(current, list)
    typed = st.text_area(label, value="\n".join(current) if was_list else (current or ""), key=key)
    lines = [line.strip() for line in typed.splitlines() if line.strip()]
    if was_list or (split_lines and len(lines) > 1):
        return lines
    return typed.strip()


def _yes_no_input(label, setting, current, key):
    if setting.default is None:
        labels = {True: t("fmt.wf.yes"), False: t("fmt.wf.no")}
        return _select(label, labels, current, key, False)
    return st.checkbox(label, value=bool(setting.default if current is None else current), key=key)


def _column_labels(names, list_slug, language):
    columns = (names.list_bodies.get(list_slug) or {}).get("columns") or []
    return {column.get("key"): pick(column.get("label"), language) or column.get("key") for column in columns}


# Which row of the list is meant: column -> the value of the document it
# must equal. Unsetting a value drops its column; the last pair adds one.
def _where_input(current, column_labels, names, key):
    current = current or {}
    if not current and not column_labels:
        return current
    st.caption(t("fmt.wf.where"))
    where = {
        column: _select(
            t("fmt.wf.where_column", column=column_labels.get(column, column)),
            names.facts, fact, f"{key}_{column}", False,
        )
        for column, fact in current.items()
    }
    unused = {column: label for column, label in column_labels.items() if column not in current}
    if unused:
        column_side, fact_side = st.columns(2)
        with column_side:
            new_column = _select(t("fmt.wf.where_add_column"), unused, None, f"{key}_new_column", False)
        with fact_side:
            new_fact = _select(t("fmt.wf.where_add_fact"), names.facts, None, f"{key}_new_fact", False)
        if new_column and new_fact:
            where[new_column] = new_fact
    return {column: fact for column, fact in where.items() if fact}


# The last row is empty, for adding a value; a row emptied out is dropped.
def _items_input(label, current, key, text_label=None):
    st.caption(label)
    items = []
    for position, item in enumerate(list(current or []) + [{}]):
        english_column, french_column, text_column = st.columns(3)
        item_label = item.get("label") or {}
        entry = dict(
            item,
            label={
                "en": english_column.text_input(t("fmt.wf.item_label_en"), value=item_label.get("en") or "", key=f"{key}_{position}_en").strip(),
                "fr": french_column.text_input(t("fmt.wf.item_label_fr"), value=item_label.get("fr") or "", key=f"{key}_{position}_fr").strip(),
            },
            text=text_column.text_input(text_label or t("fmt.wf.item_text"), value=item.get("text") or "", key=f"{key}_{position}_text").strip(),
        )
        if entry["label"]["en"] or entry["label"]["fr"] or entry["text"]:
            items.append(entry)
    st.caption(t("fmt.wf.items_note"))
    return items


def _choice_labels(rule, setting):
    if (rule["type"], setting.key) == ("run_pass", "template"):
        return dict(available_templates())
    choices = SETTING_CHOICES.get((rule["type"], setting.key), ())
    return {choice: t(f"fmt.choice.{choice}") for choice in choices}


def _setting_input(rule, setting, names, key, language):
    settings = rule.get("settings") or {}
    current = settings.get(setting.key)
    label = _setting_label(rule["type"], setting.key)
    widget = setting.widget
    if widget == "region":
        return _select(label, names.regions, current, key, setting.required)
    if widget == "regions":
        return _multiselect(label, names.regions, current, key)
    if widget == "fact":
        return _select(label, names.facts, current, key, setting.required)
    if widget == "facts":
        return _multiselect(label, names.facts, current, key)
    if widget == "reference_list":
        return _select(label, names.lists, current, key, setting.required)
    if widget == "list_column":
        return _select(label, _column_labels(names, settings.get("list"), language), current, key, setting.required)
    if widget == "column_matches":
        return _where_input(current, _column_labels(names, settings.get("list"), language), names, key)
    if widget == "workflow":
        return _select(label, names.workflows, current, key, setting.required)
    if widget == "prompt":
        return _select(label, names.prompts, current, key, setting.required)
    if widget == "texts":
        return _texts_input(label, current, key, (rule["type"], setting.key) in _LINE_LISTS)
    if widget == "labelled_texts":
        return _items_input(label, current, key)
    if widget == "yes_no":
        return _yes_no_input(label, setting, current, key)
    if widget == "choice":
        return _select(label, _choice_labels(rule, setting), current, key, setting.required)
    if widget == "number":
        return st.number_input(label, value=current, step=1, min_value=0, key=key)
    return st.text_input(label, value="" if current is None else str(current), key=key).strip()


# Returns setting key -> value for every setting of the rule's type. Search
# patterns are kept apart, under Advanced.
def _settings_inputs(rule, rule_type, names, key, language):
    plain = [setting for setting in rule_type.settings if setting.widget != "pattern"]
    patterns = [setting for setting in rule_type.settings if setting.widget == "pattern"]
    values = {}
    if plain:
        st.markdown(f"**{t('fmt.wf.settings')}**")
    for setting in plain:
        values[setting.key] = _setting_input(rule, setting, names, f"{key}_{setting.key}", language)
    if any(setting.widget == "list_column" for setting in plain):
        st.caption(t("fmt.wf.column_pick_note"))
    if any(setting.widget in _TEXT_WIDGETS for setting in plain):
        st.caption(t("fmt.wf.placeholders_note", example="{current_year}"))
    if patterns:
        with st.expander(t("fmt.wf.advanced")):
            st.caption(t("fmt.wf.advanced_note"))
            for setting in patterns:
                values[setting.key] = _setting_input(rule, setting, names, f"{key}_{setting.key}", language)
    return values


def _only_for_inputs(rule, layout, lists, key, language):
    applies = rule.get("applies_when") or {}
    selected = {}
    facts = [fact for fact in layout.get("facts") or [] if fact.get("confirm")]
    for fact, column in zip(facts, st.columns(max(len(facts), 1))):
        labels = dict(confirm_choices(fact, lists, language))
        for language_code in LANGUAGES:
            if language_code in labels:
                labels[language_code] = t(f"fmt.choice.{language_code}")
        with column:
            selected[fact["key"]] = _multiselect(
                t("fmt.wf.only_for", fact=pick(fact.get("name"), language) or fact["key"]),
                labels, applies.get(fact["key"]), f"{key}_only_{fact['key']}", placeholder=t("fmt.wf.only_for_any"),
            )
    return selected


def _bad_pattern(rule_type, values):
    for setting in rule_type.settings:
        value = values.get(setting.key)
        if setting.widget == "pattern" and value and compile_pattern(value) is None:
            return setting.key
    return None


def _render_rule_form(db_path, slug, body, stage_key, rule, names, layout, lists, language):
    rule_type = RULE_TYPES.get(rule.get("type"))
    key = f"fmt_rule_{slug}_{rule['key']}_{_token(rule)}"
    title = rule.get("title") or {}
    rule_help = rule.get("help") or {}

    if rule_type is None:
        st.warning(t("fmt.wf.unknown_type", type=rule.get("type")))
    else:
        st.caption(t("fmt.wf.rule_kind", type=t(f"fmt.rule.{rule_type.key}"), mode=t(f"fmt.wf.mode_{rule.get('mode')}")))

    with st.form(f"{key}_form", border=False):
        title_en = st.text_input(_language_label("fmt.wf.title_en", title, "en"), value=title.get("en") or "", key=f"{key}_title_en")
        title_fr = st.text_input(_language_label("fmt.wf.title_fr", title, "fr"), value=title.get("fr") or "", key=f"{key}_title_fr")
        help_en = st.text_area(_language_label("fmt.wf.help_en", rule_help, "en"), value=rule_help.get("en") or "", key=f"{key}_help_en")
        help_fr = st.text_area(_language_label("fmt.wf.help_fr", rule_help, "fr"), value=rule_help.get("fr") or "", key=f"{key}_help_fr")

        values = {}
        if rule_type is not None:
            values = _settings_inputs(rule, rule_type, names, key, language)

        severity = rule.get("severity", "problem")
        if rule.get("mode") in ("check", "ai"):
            severity_labels = {
                "problem": t("fmt.wf.severity_problem"),
                "check_this": t("fmt.wf.severity_check_this"),
            }
            severity = st.radio(
                t("fmt.wf.severity"),
                options=list(severity_labels),
                index=list(severity_labels).index(severity) if severity in severity_labels else 0,
                format_func=lambda value: severity_labels[value],
                horizontal=True,
                key=f"{key}_severity",
            )
        essential = st.checkbox(t("fmt.wf.essential"), value=bool(rule.get("essential")), key=f"{key}_essential")
        only_for = _only_for_inputs(rule, layout, lists, key, language)
        switched_off = st.checkbox(t("fmt.wf.switched_off"), value=bool(rule.get("off")), key=f"{key}_off")
        submitted = st.form_submit_button(t("fmt.wf.save_rule"), type="primary")

    if not submitted:
        return
    bad_pattern = _bad_pattern(rule_type, values) if rule_type is not None else None
    if bad_pattern is not None:
        st.error(t("fmt.wf.bad_pattern", setting=_setting_label(rule["type"], bad_pattern)))
        return

    if not (title_en.strip() or title_fr.strip()):
        st.error(t("fmt.new.need_a_name"))
        return
    stored = find_rule(body, stage_key, rule["key"])
    stored["title"] = {"en": title_en.strip(), "fr": title_fr.strip()}
    if "help" in stored or help_en.strip() or help_fr.strip():
        stored["help"] = {"en": help_en.strip(), "fr": help_fr.strip()}
    if rule_type is not None:
        apply_settings(stored, rule_type, values)
    set_flag(stored, "severity", severity, "problem")
    set_flag(stored, "essential", essential, False)
    set_flag(stored, "off", switched_off, False)
    apply_only_for(stored, only_for)
    flash("success", t("fmt.saved"))
    _save(db_path, slug, body)


def _render_about(db_path, slug, body):
    name = body.get("name") or {}
    description = body.get("description") or {}
    key = f"fmt_about_{slug}_{_token([name, description])}"
    with st.form(f"{key}_form", border=False):
        name_en = st.text_input(_language_label("fmt.wf.name_en", name, "en"), value=name.get("en") or "", key=f"{key}_name_en")
        name_fr = st.text_input(_language_label("fmt.wf.name_fr", name, "fr"), value=name.get("fr") or "", key=f"{key}_name_fr")
        description_en = st.text_area(_language_label("fmt.wf.description_en", description, "en"), value=description.get("en") or "", key=f"{key}_description_en")
        description_fr = st.text_area(_language_label("fmt.wf.description_fr", description, "fr"), value=description.get("fr") or "", key=f"{key}_description_fr")
        submitted = st.form_submit_button(t("fmt.wf.save_about"))
    if submitted and not (name_en.strip() or name_fr.strip()):
        st.error(t("fmt.new.need_a_name"))
    elif submitted:
        body["name"] = {"en": name_en.strip(), "fr": name_fr.strip()}
        if "description" in body or description_en.strip() or description_fr.strip():
            body["description"] = {"en": description_en.strip(), "fr": description_fr.strip()}
        _save(db_path, slug, body)


def _render_options(db_path, slug, body):
    options = body.get("options") or {}
    key = f"fmt_options_{slug}_{_token([body.get('second_document'), options])}"
    second_labels = {choice: t(f"fmt.wf.second_{choice}") for choice in SECOND_DOCUMENT}
    with st.form(f"{key}_form", border=False):
        second_document = st.selectbox(
            t("fmt.wf.second_document"), options=list(second_labels),
            index=list(second_labels).index(body.get("second_document", "none")),
            format_func=lambda value: second_labels[value], key=f"{key}_second",
        )
        apply_fixes = st.checkbox(
            t("fmt.wf.opt_apply_fixes"), value=bool(options.get("apply_fixes_default", True)), key=f"{key}_fixes",
        )
        dmapps = st.checkbox(
            t("fmt.wf.opt_dmapps"), value=options.get("metadata_source") == "dmapps", key=f"{key}_dmapps",
        )
        threshold = st.number_input(
            t("fmt.wf.opt_return_threshold"), value=int(options.get("return_threshold") or 0),
            min_value=0, step=1, key=f"{key}_threshold",
        )
        reduce_images = st.checkbox(
            t("fmt.wf.opt_reduce_images"), value=bool(options.get("offer_reduce_images")), key=f"{key}_reduce",
        )
        submitted = st.form_submit_button(t("fmt.wf.save_options"))
    if submitted:
        apply_options(body, second_document, {
            "apply_fixes_default": apply_fixes,
            "metadata_source": "dmapps" if dmapps else None,
            "return_threshold": int(threshold) or None,
            "offer_reduce_images": reduce_images,
        })
        _save(db_path, slug, body)


def _render_input_form(db_path, slug, body, item, language):
    label = item.get("label") or {}
    item_help = item.get("help") or {}
    empty_label = item.get("empty_label") or {}
    key = f"fmt_input_form_{slug}_{item['key']}_{_token(item)}"
    stage_labels = {stage["key"]: pick(stage.get("name"), language) for stage in body.get("stages") or []}
    widget_labels = {"text": t("fmt.wf.widget_text"), "choice": t("fmt.wf.widget_choice")}
    with st.form(f"{key}_form", border=False):
        label_en = st.text_input(t("fmt.wf.input_label_en"), value=label.get("en") or "", key=f"{key}_label_en")
        label_fr = st.text_input(t("fmt.wf.input_label_fr"), value=label.get("fr") or "", key=f"{key}_label_fr")
        help_en = st.text_area(t("fmt.wf.help_en"), value=item_help.get("en") or "", key=f"{key}_help_en")
        help_fr = st.text_area(t("fmt.wf.help_fr"), value=item_help.get("fr") or "", key=f"{key}_help_fr")
        stages = _multiselect(t("fmt.wf.input_stages"), stage_labels, item.get("stages"), f"{key}_stages")
        widget = st.radio(
            t("fmt.wf.input_widget"), options=list(widget_labels), index=list(widget_labels).index(item.get("widget", "text")),
            format_func=lambda value: widget_labels[value], horizontal=True, key=f"{key}_widget",
        )
        choices = None
        if item.get("widget") == "choice":
            empty_en = st.text_input(t("fmt.wf.input_empty_en"), value=empty_label.get("en") or "", key=f"{key}_empty_en")
            empty_fr = st.text_input(t("fmt.wf.input_empty_fr"), value=empty_label.get("fr") or "", key=f"{key}_empty_fr")
            current = [{"label": choice.get("label") or {}, "text": choice.get("value")} for choice in item.get("choices") or []]
            choices = _items_input(t("fmt.wf.input_choices"), current, f"{key}_choices", t("fmt.wf.input_value"))
        else:
            st.caption(t("fmt.wf.input_choices_note"))
        submitted = st.form_submit_button(t("fmt.wf.save_input"))
    if not submitted:
        return
    stored = find_input(body, item["key"])
    stored["label"] = {"en": label_en.strip(), "fr": label_fr.strip()}
    if "help" in stored or help_en.strip() or help_fr.strip():
        stored["help"] = {"en": help_en.strip(), "fr": help_fr.strip()}
    if stages:
        stored["stages"] = stages
    else:
        stored.pop("stages", None)
    stored["widget"] = widget
    if choices is not None:
        stored["empty_label"] = {"en": empty_en.strip(), "fr": empty_fr.strip()}
        stored["choices"] = [{"value": choice["text"], "label": choice["label"]} for choice in choices if choice["text"]]
    _save(db_path, slug, body)


def _render_inputs(db_path, slug, body, layout, language):
    st.markdown(f"**{t('fmt.wf.inputs')}**")
    inputs = body.get("inputs") or []
    if not inputs:
        st.caption(t("fmt.wf.no_inputs"))
    else:
        input_labels = {item["key"]: pick(item.get("label"), language) or item["key"] for item in inputs}
        input_key = _pick(t("fmt.wf.inputs_pick"), input_labels, f"fmt_input_pick_{slug}")
        action = _move_buttons(
            t("fmt.wf.input_up"), t("fmt.wf.input_down"), t("fmt.wf.delete_input"), False, f"fmt_input_move_{slug}",
        )
        if action == "delete":
            delete_input(body, input_key)
            _save(db_path, slug, body)
        elif action:
            move_input(body, input_key, action)
            _save(db_path, slug, body)
        _render_input_form(db_path, slug, body, find_input(body, input_key), language)

    offered = offered_inputs(body, layout)
    if not offered:
        st.caption(t("fmt.wf.add_input_none"))
        return
    offered_labels = {input_key: pick(name, language) or input_key for input_key, name in offered.items()}
    add_column, button_column = st.columns([3, 1], vertical_alignment="bottom")
    new_key = add_column.selectbox(
        t("fmt.wf.add_input"), options=list(offered_labels),
        format_func=lambda value: offered_labels[value], key=f"fmt_add_input_{slug}",
    )
    if button_column.button(t("fmt.wf.add_input_button"), key=f"fmt_add_input_button_{slug}"):
        add_input(body, new_key, offered[new_key])
        st.session_state[f"fmt_input_pick_{slug}_pending"] = new_key
        _save(db_path, slug, body)


def _render_inputs_and_options(db_path, slug, body, layout, language):
    _render_options(db_path, slug, body)
    st.divider()
    _render_inputs(db_path, slug, body, layout, language)


# A workflow is set aside, not erased: it can be restored from "Restore a
# deleted workflow", drafts and history included.
def _render_delete(db_path, header, language):
    with st.expander(t("fmt.wf.delete_workflow")):
        including = workflows_including(db_path, header.slug)
        if including:
            st.info(t("fmt.wf.delete_included", names=", ".join(pick(name, language) for name in including)))
            return
        st.caption(t("fmt.wf.delete_caption"))
        confirmed = st.checkbox(t("fmt.wf.delete_confirm"), key=f"fmt_delete_confirm_{header.slug}")
        if st.button(t("fmt.wf.delete_button"), disabled=not confirmed, key=f"fmt_delete_{header.slug}",
                     help=None if confirmed else t("fmt.wf.delete_tick_first")):
            WorkflowRepository(db_path).soft_delete(header.id)
            flash("success", t("fmt.wf.deleted"))
            st.rerun()


def _render_restore(db_path, deleted):
    labels = {workflow.id: workflow.name for workflow in deleted}
    chosen = st.selectbox(
        t("fmt.wf.restore_pick"), options=list(labels), format_func=lambda value: labels[value],
        key="fmt_restore_pick",
    )
    if st.button(t("fmt.wf.restore_button"), key="fmt_restore_button"):
        WorkflowRepository(db_path).restore(chosen)
        st.session_state["fmt_workflow_pending"] = next(workflow.slug for workflow in deleted if workflow.id == chosen)
        flash("success", t("fmt.wf.restored"))
        st.rerun()


# Every formatting workflow in one list, in the order users see them.
# headers is slug -> workflow header, already in that order.
def _render_order(db_path, headers, labels):
    audience_labels = {
        "staff": t("fmt.wf.audience_staff"),
        "author": t("fmt.wf.audience_author"),
        "both": f"{t('fmt.wf.audience_staff')} · {t('fmt.wf.audience_author')}",
    }
    slugs = list(headers)
    st.caption(t("fmt.wf.order_caption"))
    for position, slug in enumerate(slugs):
        name_column, up_column, down_column = st.columns([8, 1, 1], vertical_alignment="center")
        name_column.markdown(f"{labels[slug]}  \n:gray[{audience_labels.get(headers[slug].audience, '')}]")
        moved = None
        if up_column.button(
                " ", icon=":material/arrow_upward:", help=t("fmt.wf.order_up" if position else "fmt.wf.order_first"),
                key=f"fmt_order_up_{slug}", disabled=position == 0,
        ):
            moved = position - 1
        if down_column.button(
                " ", icon=":material/arrow_downward:", help=t("fmt.wf.order_down" if position < len(slugs) - 1 else "fmt.wf.order_last"),
                key=f"fmt_order_down_{slug}", disabled=position == len(slugs) - 1,
        ):
            moved = position + 1
        if moved is not None:
            slugs[position], slugs[moved] = slugs[moved], slugs[position]
            WorkflowRepository(db_path).reorder(slugs)
            st.rerun()


def _render_audience(db_path, header):
    st.caption(t("fmt.wf.shown_to"))
    staff_column, author_column, _ = st.columns([1, 1, 4])
    staff = staff_column.checkbox(
        t("fmt.wf.audience_staff"), value=header.audience in ("staff", "both"), key=f"fmt_staff_{header.slug}",
    )
    authors = author_column.checkbox(
        t("fmt.wf.audience_author"), value=header.audience in ("author", "both"), key=f"fmt_authors_{header.slug}",
    )
    audience = _AUDIENCES.get((staff, authors))
    if audience is None:
        st.warning(t("fmt.wf.audience_none"))
    elif audience != header.audience:
        WorkflowRepository(db_path).set_audience(header.slug, audience)


# What was just added is selected on the next draw: a box can't be set once
# it has been drawn, so the choice waits under "<key>_pending".
def _pick(label, labels, key):
    pending = st.session_state.pop(f"{key}_pending", None)
    if pending in labels:
        st.session_state[key] = pending
    if st.session_state.get(key) not in labels:
        st.session_state.pop(key, None)
    return st.radio(label, options=list(labels), format_func=lambda value: labels[value], key=key)


# Returns -1 (up), 1 (down), "delete", or 0 when nothing was pressed.
def _move_buttons(up_help, down_help, delete_help, delete_disabled, key):
    action = 0
    with st.container(horizontal=True, gap="small"):
        if st.button(t("fmt.wf.up"), icon=":material/arrow_upward:", help=up_help, key=f"{key}_up"):
            action = -1
        if st.button(t("fmt.wf.down"), icon=":material/arrow_downward:", help=down_help, key=f"{key}_down"):
            action = 1
        if st.button(
                t("fmt.wf.delete"), icon=":material/delete:", help=delete_help, key=f"{key}_delete",
                disabled=delete_disabled,
        ):
            action = "delete"
    return action


# The rule stays selected in the stage it moved to.
def _render_move_to_stage(db_path, slug, body, stage_key, rule_key, stage_labels):
    targets = {key: label for key, label in stage_labels.items() if key != stage_key}
    if not targets:
        return
    with st.expander(t("fmt.wf.move_to_stage")):
        target = st.selectbox(
            t("fmt.wf.move_to_stage_pick"), options=list(targets), format_func=lambda value: targets[value],
            key=f"fmt_move_to_{slug}_{stage_key}",
        )
        if st.button(t("fmt.wf.move_to_stage_button"), key=f"fmt_move_to_button_{slug}_{stage_key}"):
            move_rule_to_stage(body, stage_key, rule_key, target)
            st.session_state[f"fmt_tree_{slug}_pending"] = _tree_value(target, rule_key)
            _save(db_path, slug, body)


def _render_add_stage(db_path, slug, body):
    key = f"fmt_add_stage_{slug}_{len(body.get('stages') or [])}"
    with st.expander(t("fmt.wf.add_stage")):
        with st.form(f"{key}_form", border=False):
            name_en = st.text_input(t("fmt.wf.name_en"), key=f"{key}_en").strip()
            name_fr = st.text_input(t("fmt.wf.name_fr"), key=f"{key}_fr").strip()
            submitted = st.form_submit_button(t("fmt.wf.add_stage_button"))
    if submitted and not (name_en or name_fr):
        st.error(t("fmt.new.need_a_name"))
    elif submitted:
        st.session_state[f"fmt_tree_{slug}_pending"] = _tree_value(add_stage(body, name_en, name_fr))
        _save(db_path, slug, body)


def _added_rule(db_path, slug, body, stage_key, rule_key):
    st.session_state[f"fmt_tree_{slug}_pending"] = _tree_value(stage_key, rule_key)
    flash("success", t("fmt.wf.added_rule"))
    _save(db_path, slug, body)


def _render_copy_rule(db_path, slug, body, stage_key, key, language):
    definitions = DefinitionRepository(db_path)
    sources = {}
    for workflow in WorkflowRepository(db_path).list_active(task="format"):
        source_body, _ = working_body(definitions, "workflow", workflow.slug)
        if workflow.slug != slug and source_body is not None:
            sources[workflow.slug] = source_body
    if not sources:
        st.caption(t("fmt.wf.copy_none"))
        return
    source_labels = {source: pick(source_body.get("name"), language) or source for source, source_body in sources.items()}
    source = st.selectbox(
        t("fmt.wf.copy_from"), options=list(sources),
        format_func=lambda value: source_labels[value], key=f"{key}_source",
    )
    rules = {}
    rule_labels = {}
    for stage in sources[source].get("stages") or []:
        for rule in stage.get("rules") or []:
            rules[rule["key"]] = rule
            rule_labels[rule["key"]] = f"{pick(stage.get('name'), language)}: {pick(rule.get('title'), language)}"
    chosen = st.selectbox(
        t("fmt.wf.copy_rule"), options=list(rules),
        format_func=lambda value: rule_labels[value], key=f"{key}_rule_{source}",
    )
    if chosen is not None and st.button(t("fmt.wf.copy_button"), key=f"{key}_copy"):
        _added_rule(db_path, slug, body, stage_key, copy_rule(body, stage_key, rules[chosen]))


def _render_add_rule(db_path, slug, body, stage_key, language):
    key = f"fmt_add_rule_{slug}_{stage_key}_{len(rule_keys(body))}"
    with st.expander(t("fmt.wf.add_rule")):
        start_labels = {start: t(f"fmt.start.{start}") for start in RULE_STARTS}
        start_labels["copy"] = t("fmt.start.copy")
        start = st.selectbox(
            t("fmt.wf.add_question"), options=list(start_labels),
            format_func=lambda value: start_labels[value], key=f"{key}_start",
        )
        if start == "copy":
            _render_copy_rule(db_path, slug, body, stage_key, key, language)
            return
        rule_types = RULE_STARTS[start]
        if not rule_types:
            st.info(t("fmt.wf.needs_developer"))
            return
        rule_type = rule_types[0]
        if len(rule_types) > 1:
            type_labels = {rule_type_key: t(f"fmt.rule.{rule_type_key}") for rule_type_key in rule_types}
            rule_type = st.radio(
                t("fmt.wf.add_kind"), options=rule_types,
                format_func=lambda value: type_labels[value], key=f"{key}_type_{start}",
            )
        title_en = st.text_input(t("fmt.wf.title_en"), key=f"{key}_title_en").strip()
        title_fr = st.text_input(t("fmt.wf.title_fr"), key=f"{key}_title_fr").strip()
        if not st.button(t("fmt.wf.add_rule_button"), key=f"{key}_add"):
            return
        if not (title_en or title_fr):
            st.error(t("fmt.new.need_a_name"))
            return
        _added_rule(db_path, slug, body, stage_key, add_rule(body, stage_key, new_rule(body, rule_type, title_en, title_fr)))


# Runs the one rule, as last saved, on the document uploaded under "Test on
# a document".
def _render_try_rule(db_path, slug, body, stage_key, rule, language):
    if rule.get("type") in ("manual", "include"):
        return
    state_key = f"fmt_try_{slug}"
    token = _token([stage_key, rule])
    st.caption(t("fmt.wf.try_caption"))
    if st.button(t("fmt.wf.try_rule"), key=f"fmt_try_button_{slug}_{rule['key']}"):
        uploaded = st.session_state.get(f"fmt_test_upload_{slug}")
        if uploaded is None:
            st.info(t("fmt.wf.try_need_document"))
            return
        typed = {
            item["key"]: st.session_state.get(f"fmt_test_input_{slug}_{item['key']}")
            for item in body.get("inputs") or []
        }
        result = None
        started = time.time()
        with st.spinner(t("fmt.wf.test_running"), show_time=True):
            try:
                result = run_format(
                    uploaded.getvalue(), uploaded.name, slug, db_path,
                    inputs={input_key: value for input_key, value in typed.items() if value},
                    bundle=trial_bundle(db_path, slug, only_rule(body, stage_key, rule["key"])),
                )
            except Exception as error:
                st.error(t("fmt.wf.test_failed", error=str(error)))
        if result is not None:
            st.session_state[state_key] = {
                "token": token, "records": result[1]["records"], "seconds": time.time() - started,
            }

    result = st.session_state.get(state_key)
    if result is None or result["token"] != token:
        return
    definition = expanded(db_path, only_rule(body, stage_key, rule["key"]))
    outcomes = outcomes_from_records(definition, result["records"])
    if not outcomes:
        st.caption(t("fmt.wf.try_not_run"))
        return
    show_seconds(result["seconds"])
    render_report(outcomes)


def _read_checklist(uploaded, name_en, name_fr):
    try:
        return checklist_to_body(uploaded.getvalue(), name_en, name_fr)
    except Exception:
        return None


# labels is slug -> name for the workflows that can be copied.
def _render_new_workflow(db_path, labels, language):
    definitions = DefinitionRepository(db_path)
    starts = ["duplicate", "checklist", "blank"] if labels else ["checklist", "blank"]
    start_labels = {start: t(f"fmt.new.start_{start}") for start in starts}
    start = st.radio(
        t("fmt.new.start"), options=starts,
        format_func=lambda value: start_labels[value], horizontal=True, key="fmt_new_start",
    )
    # The count changes after a workflow is made, which empties the boxes.
    count = st.session_state.get("fmt_new_count", 0)
    name_en = st.text_input(t("fmt.wf.name_en"), key=f"fmt_new_name_en_{count}").strip()
    name_fr = st.text_input(t("fmt.wf.name_fr"), key=f"fmt_new_name_fr_{count}").strip()
    source = None
    publication_type = None
    uploaded = None
    if start == "duplicate":
        source = st.selectbox(
            t("fmt.new.source"), options=list(labels),
            format_func=lambda value: labels[value], key="fmt_new_source",
        )
    else:
        layouts = {None: t("fmt.new.layout_none")}
        for header in definitions.list_publication_types():
            layouts[header.slug] = header.name_fr if language == "fr" else header.name_en
        publication_type = st.selectbox(
            t("fmt.new.layout"), options=list(layouts),
            format_func=lambda value: layouts[value], key="fmt_new_layout",
        )
    if start == "checklist":
        st.caption(t("fmt.new.checklist_caption"))
        uploaded = st.file_uploader(t("fmt.new.checklist_uploader"), type=["docx"], key=f"fmt_new_checklist_{count}")

    if not st.button(t("fmt.new.create"), key="fmt_new_create"):
        return
    if not (name_en or name_fr):
        st.error(t("fmt.new.need_a_name"))
        return
    message = t("fmt.new.created")
    if start == "duplicate":
        slug = duplicate_workflow(db_path, source, name_en, name_fr, AUTHOR)
    elif start == "blank":
        slug = create_workflow(db_path, blank_workflow(name_en, name_fr), publication_type, AUTHOR)
    else:
        if uploaded is None:
            st.error(t("fmt.new.need_file"))
            return
        imported = _read_checklist(uploaded, name_en, name_fr)
        if imported is None:
            st.error(t("fmt.new.unreadable"))
            return
        checklist, left_out = imported
        if not checklist["stages"]:
            st.error(t("fmt.new.no_items"))
            return
        slug = create_workflow(db_path, checklist, publication_type, AUTHOR)
        message = t("fmt.new.created_checklist", stages=len(checklist["stages"]), rules=len(rule_keys(checklist)))
        if left_out:
            message = f"{message} {t('fmt.new.left_out', count=left_out)}"
    st.session_state["fmt_workflow_pending"] = slug
    st.session_state["fmt_new_count"] = count + 1
    flash("success", message)
    st.rerun()


def _render_stage_form(db_path, slug, body, stage):
    name = stage.get("name") or {}
    key = f"fmt_stage_form_{slug}_{stage['key']}_{_token({name_key: value for name_key, value in stage.items() if name_key != 'rules'})}"
    st.caption(t("fmt.wf.stage_settings"))
    with st.form(f"{key}_form", border=False):
        name_en = st.text_input(_language_label("fmt.wf.name_en", name, "en"), value=name.get("en") or "", key=f"{key}_name_en")
        name_fr = st.text_input(_language_label("fmt.wf.name_fr", name, "fr"), value=name.get("fr") or "", key=f"{key}_name_fr")
        on_by_default = st.checkbox(
            t("fmt.wf.on_by_default"), value=bool(stage.get("on_by_default", True)), key=f"{key}_on",
        )
        submitted = st.form_submit_button(t("fmt.wf.save_stage"))
    if submitted and not (name_en.strip() or name_fr.strip()):
        st.error(t("fmt.new.need_a_name"))
    elif submitted:
        stored = find_stage(body, stage["key"])
        stored["name"] = {"en": name_en.strip(), "fr": name_fr.strip()}
        set_flag(stored, "on_by_default", on_by_default, True)
        _save(db_path, slug, body)


def _render_test(db_path, slug, body, language):
    state_key = f"fmt_test_{slug}"
    st.caption(t("fmt.wf.test_caption"))
    typed = {}
    for item in body.get("inputs") or []:
        typed[item["key"]] = st.text_input(
            pick(item.get("label"), language), key=f"fmt_test_input_{slug}_{item['key']}",
        ).strip()
    uploaded = st.file_uploader(t("fmt.wf.test_uploader"), type=["docx"], key=f"fmt_test_upload_{slug}")
    if uploaded is not None and st.button(t("fmt.wf.test_button"), key=f"fmt_test_run_{slug}"):
        result = None
        started = time.time()
        with st.spinner(t("fmt.wf.test_running"), show_time=True):
            try:
                result = run_format(
                    uploaded.getvalue(), uploaded.name, slug, db_path,
                    inputs={key: value for key, value in typed.items() if value},
                    bundle=trial_bundle(db_path, slug, body),
                )
            except Exception as error:
                st.error(t("fmt.wf.test_failed", error=str(error)))
        if result is not None:
            st.session_state[state_key] = {
                "token": _token(body), "name": uploaded.name,
                "docx": result[0], "records": result[1]["records"], "seconds": time.time() - started,
            }

    result = st.session_state.get(state_key)
    if result is None:
        return
    if result["token"] != _token(body):
        st.warning(t("fmt.wf.test_stale"))
        return
    st.markdown(f"**{t('fmt.wf.test_result', name=result['name'])}**")
    show_seconds(result["seconds"])
    definition = expanded(db_path, body)
    outcomes = outcomes_from_records(definition, result["records"])
    render_report(outcomes, definition)
    if any(outcome.status == "fixed" for outcome in outcomes):
        file_name = f"{Path(result['name']).stem}_checked.docx"
        st.download_button(
            label=t("fmt.wf.test_download", filename=file_name),
            data=result["docx"],
            file_name=file_name,
            mime=DOCX_MIME,
            type="tertiary",
            key=f"fmt_test_download_{slug}",
        )


def render_workflows(db_path):
    language = get_lang()
    definitions = DefinitionRepository(db_path)
    headers = {}
    labels = {}
    for header in WorkflowRepository(db_path).list_active(task="format"):
        body, _ = working_body(definitions, "workflow", header.slug)
        if body is not None:
            headers[header.slug] = header
            labels[header.slug] = pick(body.get("name"), language) or header.name
            missing = missing_language(body.get("name"))
            if missing:
                labels[header.slug] += f" ({t('fmt.wf.missing_mark', language=t(f'fmt.missing.lang_{missing}'))})"
    slug = None
    if headers:
        pending = st.session_state.pop("fmt_workflow_pending", None)
        if pending in headers:
            st.session_state["fmt_workflow"] = pending
        slug = st.selectbox(
            t("fmt.wf.pick"), options=list(headers), format_func=lambda value: labels[value], key="fmt_workflow",
        )
    deleted = WorkflowRepository(db_path).list_deleted(task="format")
    with st.container(horizontal=True, gap="small"):
        with st.popover(t("fmt.new.title"), icon=":material/add:"):
            _render_new_workflow(db_path, labels, language)
        if len(headers) > 1:
            with st.popover(t("fmt.wf.order"), icon=":material/swap_vert:"):
                _render_order(db_path, headers, labels)
        if deleted:
            with st.popover(t("fmt.wf.restore_workflow"), icon=":material/restore_from_trash:"):
                _render_restore(db_path, deleted)
    if slug is None:
        st.info(t("fmt.wf.none"))
        return
    header = headers[slug]
    body, _ = working_body(definitions, "workflow", slug)
    layout, lists = layout_and_lists(db_path, header.publication_type)

    # Publishing applies to everything below; who sees the workflow does not
    # wait for it, so it sits here, apart from the rest.
    with st.container(border=True):
        render_versions(db_path, "workflow", slug, f"fmt_versions_workflow_{slug}")
        _render_audience(db_path, header)

    items_tab, details_tab, options_tab, test_tab = st.tabs([
        t("fmt.wf.tab_items"), t("fmt.wf.tab_details"), t("fmt.wf.tab_options"), t("fmt.wf.test"),
    ])
    with details_tab:
        _render_about(db_path, slug, body)
        st.divider()
        _render_delete(db_path, header, language)
    with options_tab:
        _render_inputs_and_options(db_path, slug, body, layout, language)
    with test_tab:
        _render_test(db_path, slug, body, language)
    with items_tab:
        _render_items(db_path, slug, body, header, layout, lists, language)


# Items are indented under their stage. A stage's row is the one with a bold
# name, so the rows without one are moved in, wrapped lines included.
TREE_CSS = """
<style>
[class*="st-key-fmt_tree_"] label[data-baseweb="radio"]:not(:has(strong)) {
    margin-left: 1.75rem;
}
</style>
"""


# The selection in the tree: "stage:<stage key>" or "item:<stage key>:<item key>".
def _tree_value(stage_key, rule_key=None):
    if rule_key is None:
        return f"stage:{stage_key}"
    return f"item:{stage_key}:{rule_key}"


# One list of the stages, each followed by its items, indented. Returns
# (stage key, item key or None) for what is selected. Nothing new is selected
# until the tree has been drawn, so actions leave theirs under
# "fmt_tree_<slug>_pending".
def _render_tree(slug, stages, language):
    labels = {}
    for stage in stages:
        rules = stage.get("rules") or []
        labels[_tree_value(stage["key"])] = (
            f"**{pick(stage.get('name'), language)}** ({len(rules)}){_missing_mark(stage.get('name'))}"
        )
        for rule in rules:
            labels[_tree_value(stage["key"], rule["key"])] = (
                pick(rule.get("title"), language)
                + (f" {t('fmt.wf.off_mark')}" if rule.get("off") else "")
                + _missing_mark(rule.get("title"), rule.get("help"))
            )
    key = f"fmt_tree_{slug}"
    pending = st.session_state.pop(f"{key}_pending", None)
    if pending is not None:
        st.session_state[key] = pending
    if st.session_state.get(key) not in labels:
        first_rules = stages[0].get("rules") or []
        st.session_state[key] = _tree_value(stages[0]["key"], first_rules[0]["key"] if first_rules else None)
    st.markdown(TREE_CSS, unsafe_allow_html=True)
    # A long workflow scrolls inside its own box, so the buttons stay in view.
    with st.container(height=560 if len(labels) > 18 else "content", border=False):
        value = st.radio(
            t("fmt.wf.tab_items"), options=list(labels), format_func=lambda option: labels[option],
            key=key, label_visibility="collapsed",
        )
    parts = value.split(":", 2)
    return parts[1], parts[2] if len(parts) == 3 else None


def _render_items(db_path, slug, body, header, layout, lists, language):
    names = _Names(db_path, header, layout, lists, language)
    stages = body.get("stages") or []
    list_column, form_column = st.columns([2, 3], gap="large")
    if not stages:
        with list_column:
            _render_add_stage(db_path, slug, body)
        return
    stage_labels = {stage["key"]: pick(stage.get("name"), language) for stage in stages}

    with list_column:
        stage_key, rule_key = _render_tree(slug, stages, language)
        stage = find_stage(body, stage_key)
        if rule_key is None:
            action = _move_buttons(
                t("fmt.wf.stage_up"), t("fmt.wf.stage_down"), t("fmt.wf.delete_stage"), bool(stage.get("rules")),
                f"fmt_tree_move_{slug}",
            )
            if action == "delete":
                delete_stage(body, stage_key)
                _save(db_path, slug, body)
            elif action:
                move_stage(body, stage_key, action)
                _save(db_path, slug, body)
        else:
            action = _move_buttons(
                t("fmt.wf.rule_up"), t("fmt.wf.rule_down"), t("fmt.wf.delete_rule"), False,
                f"fmt_tree_move_{slug}",
            )
            if action == "delete":
                delete_rule(body, stage_key, rule_key)
                st.session_state[f"fmt_tree_{slug}_pending"] = _tree_value(stage_key)
                _save(db_path, slug, body)
            elif action:
                move_rule(body, stage_key, rule_key, action)
                _save(db_path, slug, body)
        _render_add_stage(db_path, slug, body)

    with form_column:
        if rule_key is None:
            st.markdown(f"**{stage_labels[stage_key]}**")
            _render_stage_form(db_path, slug, body, stage)
            if not stage.get("rules"):
                st.caption(t("fmt.wf.no_rules"))
        else:
            rule = find_rule(body, stage_key, rule_key)
            _render_rule_form(db_path, slug, body, stage_key, rule, names, layout, lists, language)
            _render_try_rule(db_path, slug, body, stage_key, rule, language)
            _render_move_to_stage(db_path, slug, body, stage_key, rule_key, stage_labels)
        _render_add_rule(db_path, slug, body, stage_key, language)
