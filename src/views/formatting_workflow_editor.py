import hashlib
import json
from pathlib import Path

import streamlit as st

from src.doc_styler import available_templates
from src.formatting.definitions import DefinitionRepository
from src.formatting.editing import (
    apply_only_for, apply_settings, expanded, find_rule, find_stage, layout_and_lists,
    move_rule, move_stage, save_working, set_flag, trial_bundle, working_body,
)
from src.formatting.methods import compile_pattern
from src.formatting.report import confirm_choices, outcomes_from_records, pick
from src.formatting.rule_types import RULE_TYPES, SETTING_CHOICES
from src.i18n import TRANSLATIONS, get_lang, t
from src.repositories import WorkflowRepository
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


def _multiselect(label, labels, current, key):
    current = current if isinstance(current, list) else ([current] if current else [])
    names = dict(labels)
    return st.multiselect(
        label,
        options=list(labels) + [value for value in current if value not in labels],
        default=current,
        format_func=lambda value: names.get(value, value),
        key=key,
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


def _where_input(current, column_labels, names, key):
    if not current:
        return current
    st.caption(t("fmt.wf.where"))
    return {
        column: _select(
            t("fmt.wf.where_column", column=column_labels.get(column, column)),
            names.facts, fact, f"{key}_{column}", True,
        )
        for column, fact in current.items()
    }


def _items_input(label, current, key):
    st.caption(label)
    items = []
    for position, item in enumerate(current or []):
        english_column, french_column, text_column = st.columns(3)
        item_label = item.get("label") or {}
        items.append(dict(
            item,
            label={
                "en": english_column.text_input(t("fmt.wf.item_label_en"), value=item_label.get("en") or "", key=f"{key}_{position}_en"),
                "fr": french_column.text_input(t("fmt.wf.item_label_fr"), value=item_label.get("fr") or "", key=f"{key}_{position}_fr"),
            },
            text=text_column.text_input(t("fmt.wf.item_text"), value=item.get("text") or "", key=f"{key}_{position}_text"),
        ))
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
                labels, applies.get(fact["key"]), f"{key}_only_{fact['key']}",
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
        title_en = st.text_input(t("fmt.wf.title_en"), value=title.get("en") or "", key=f"{key}_title_en")
        title_fr = st.text_input(t("fmt.wf.title_fr"), value=title.get("fr") or "", key=f"{key}_title_fr")
        help_en = st.text_area(t("fmt.wf.help_en"), value=rule_help.get("en") or "", key=f"{key}_help_en")
        help_fr = st.text_area(t("fmt.wf.help_fr"), value=rule_help.get("fr") or "", key=f"{key}_help_fr")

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
    with st.expander(t("fmt.wf.about")):
        with st.form(f"{key}_form", border=False):
            name_en = st.text_input(t("fmt.wf.name_en"), value=name.get("en") or "", key=f"{key}_name_en")
            name_fr = st.text_input(t("fmt.wf.name_fr"), value=name.get("fr") or "", key=f"{key}_name_fr")
            description_en = st.text_area(t("fmt.wf.description_en"), value=description.get("en") or "", key=f"{key}_description_en")
            description_fr = st.text_area(t("fmt.wf.description_fr"), value=description.get("fr") or "", key=f"{key}_description_fr")
            submitted = st.form_submit_button(t("fmt.wf.save_about"))
    if submitted:
        body["name"] = {"en": name_en.strip(), "fr": name_fr.strip()}
        if "description" in body or description_en.strip() or description_fr.strip():
            body["description"] = {"en": description_en.strip(), "fr": description_fr.strip()}
        _save(db_path, slug, body)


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


def _pick(label, labels, key):
    if st.session_state.get(key) not in labels:
        st.session_state.pop(key, None)
    return st.radio(label, options=list(labels), format_func=lambda value: labels[value], key=key)


def _move_buttons(up_help, down_help, key):
    up_column, down_column, _ = st.columns([1, 1, 4])
    if up_column.button(" ", icon=":material/arrow_upward:", help=up_help, key=f"{key}_up"):
        return -1
    if down_column.button(" ", icon=":material/arrow_downward:", help=down_help, key=f"{key}_down"):
        return 1
    return 0


def _render_stage_form(db_path, slug, body, stage):
    name = stage.get("name") or {}
    key = f"fmt_stage_form_{slug}_{stage['key']}_{_token({name_key: value for name_key, value in stage.items() if name_key != 'rules'})}"
    with st.expander(t("fmt.wf.stage_settings")):
        with st.form(f"{key}_form", border=False):
            name_en = st.text_input(t("fmt.wf.name_en"), value=name.get("en") or "", key=f"{key}_name_en")
            name_fr = st.text_input(t("fmt.wf.name_fr"), value=name.get("fr") or "", key=f"{key}_name_fr")
            on_by_default = st.checkbox(
                t("fmt.wf.on_by_default"), value=bool(stage.get("on_by_default", True)), key=f"{key}_on",
            )
            submitted = st.form_submit_button(t("fmt.wf.save_stage"))
    if submitted:
        stored = find_stage(body, stage["key"])
        stored["name"] = {"en": name_en.strip(), "fr": name_fr.strip()}
        set_flag(stored, "on_by_default", on_by_default, True)
        _save(db_path, slug, body)


def _render_test(db_path, slug, body, language):
    state_key = f"fmt_test_{slug}"
    with st.expander(t("fmt.wf.test")):
        st.caption(t("fmt.wf.test_caption"))
        typed = {}
        for item in body.get("inputs") or []:
            typed[item["key"]] = st.text_input(
                pick(item.get("label"), language), key=f"fmt_test_input_{slug}_{item['key']}",
            ).strip()
        uploaded = st.file_uploader(t("fmt.wf.test_uploader"), type=["docx"], key=f"fmt_test_upload_{slug}")
        if uploaded is not None and st.button(t("fmt.wf.test_button"), key=f"fmt_test_run_{slug}"):
            result = None
            with st.spinner(t("fmt.wf.test_running")):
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
                    "docx": result[0], "records": result[1]["records"],
                }

        result = st.session_state.get(state_key)
        if result is None:
            return
        if result["token"] != _token(body):
            st.warning(t("fmt.wf.test_stale"))
            return
        st.markdown(f"**{t('fmt.wf.test_result', name=result['name'])}**")
        definition = expanded(db_path, body)
        outcomes = outcomes_from_records(definition, result["records"])
        render_report(outcomes, f"fmt_test_report_{slug}_{result['token']}", definition)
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
    if not headers:
        st.info(t("fmt.wf.none"))
        return

    slug = st.selectbox(
        t("fmt.wf.pick"), options=list(headers), format_func=lambda value: labels[value], key="fmt_workflow",
    )
    header = headers[slug]
    body, _ = working_body(definitions, "workflow", slug)

    _render_audience(db_path, header)
    render_versions(db_path, "workflow", slug, f"fmt_versions_workflow_{slug}")
    _render_about(db_path, slug, body)
    _render_test(db_path, slug, body, language)
    st.divider()

    layout, lists = layout_and_lists(db_path, header.publication_type)
    names = _Names(db_path, header, layout, lists, language)
    stages = body.get("stages") or []
    if not stages:
        return

    list_column, form_column = st.columns([2, 3], gap="large")
    with list_column:
        stage_labels = {
            stage["key"]: f"{pick(stage.get('name'), language)} ({len(stage.get('rules') or [])})" for stage in stages
        }
        stage_key = _pick(t("fmt.wf.stages"), stage_labels, f"fmt_stage_{slug}")
        delta = _move_buttons(t("fmt.wf.stage_up"), t("fmt.wf.stage_down"), f"fmt_stage_move_{slug}")
        if delta:
            move_stage(body, stage_key, delta)
            _save(db_path, slug, body)
        stage = find_stage(body, stage_key)
        _render_stage_form(db_path, slug, body, stage)

        rules = stage.get("rules") or []
        rule_key = None
        if not rules:
            st.caption(t("fmt.wf.no_rules"))
        else:
            rule_labels = {
                rule["key"]: pick(rule.get("title"), language) + (f" {t('fmt.wf.off_mark')}" if rule.get("off") else "")
                for rule in rules
            }
            rule_key = _pick(t("fmt.wf.rules"), rule_labels, f"fmt_rule_pick_{slug}_{stage_key}")
            delta = _move_buttons(t("fmt.wf.rule_up"), t("fmt.wf.rule_down"), f"fmt_rule_move_{slug}_{stage_key}")
            if delta:
                move_rule(body, stage_key, rule_key, delta)
                _save(db_path, slug, body)

    with form_column:
        if rule_key is not None:
            _render_rule_form(
                db_path, slug, body, stage_key, find_rule(body, stage_key, rule_key),
                names, layout, lists, language,
            )
