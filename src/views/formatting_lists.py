import hashlib
import json

import pandas as pd
import streamlit as st

from src.formatting.definitions import DefinitionRepository
from src.formatting.editing import save_working, working_body, workflows_using_list
from src.formatting.report import pick
from src.i18n import get_lang, t
from src.views.formatting_versions import AUTHOR, flash, render_versions

# Text longer than this, or with line breaks, is edited in a box of its own.
_LONG_TEXT = 150
_POSITION = "_position"


def _token(value):
    text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


def _is_blank(value):
    return value is None or value == "" or (isinstance(value, float) and pd.isna(value))


def _long_columns(body):
    return [
        column["key"] for column in body.get("columns") or []
        if column.get("type", "text") == "text" and any(
            "\n" in str(row.get(column["key"]) or "") or len(str(row.get(column["key"]) or "")) > _LONG_TEXT
            for row in body.get("rows") or []
        )
    ]


def _column_config(columns, language):
    config = {}
    for column in columns:
        label = pick(column.get("label"), language) or column["key"]
        if column.get("type") == "choice":
            config[column["key"]] = st.column_config.SelectboxColumn(label, options=column.get("choices") or [])
        elif column.get("type") == "yes_no":
            config[column["key"]] = st.column_config.CheckboxColumn(label, default=False)
        else:
            config[column["key"]] = st.column_config.TextColumn(label)
    return config


# The grid's rows as list rows. A row keeps what the grid doesn't show (long
# text) by its position in the stored list; a new row has no position.
def rows_from_grid(edited, stored_rows, columns):
    rows = []
    for record in edited.to_dict("records"):
        position = record.get(_POSITION)
        row = dict(stored_rows[int(position)]) if not _is_blank(position) else {}
        filled = False
        for column in columns:
            key = column["key"]
            value = record.get(key)
            if column.get("type") == "yes_no":
                value = bool(value) if not _is_blank(value) else False
                if key in row or value:
                    row[key] = value
            elif _is_blank(value):
                if key in row:
                    row[key] = ""
            else:
                row[key] = str(value).strip()
                filled = True
        if filled or not _is_blank(position):
            rows.append(row)
    return rows


def _render_grid(db_path, slug, body, language):
    long_columns = _long_columns(body)
    columns = [column for column in body.get("columns") or [] if column["key"] not in long_columns]
    stored_rows = body.get("rows") or []
    frame = pd.DataFrame(
        [{column["key"]: row.get(column["key"]) for column in columns} for row in stored_rows],
        columns=[column["key"] for column in columns],
    )
    for column in columns:
        if column.get("type") == "yes_no":
            frame[column["key"]] = frame[column["key"]].fillna(False).astype(bool)
    frame[_POSITION] = range(len(stored_rows))

    st.caption(t("fmt.list.grid_note"))
    edited = st.data_editor(
        frame,
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_order=[column["key"] for column in columns],
        column_config=_column_config(columns, language),
        key=f"fmt_list_grid_{slug}_{_token(body)}",
    )
    if st.button(t("fmt.list.save"), type="primary", key=f"fmt_list_save_{slug}"):
        body["rows"] = rows_from_grid(edited, stored_rows, columns)
        save_working(DefinitionRepository(db_path), "reference_list", slug, body, AUTHOR)
        flash("success", t("fmt.saved"))
        st.rerun()
    return long_columns


def _render_long_text(db_path, slug, body, long_columns, language):
    rows = body.get("rows") or []
    if not long_columns or not rows:
        return
    short_columns = [column["key"] for column in body.get("columns") or [] if column["key"] not in long_columns]
    row_labels = {
        position: " · ".join(str(row.get(key)) for key in short_columns if row.get(key) not in (None, "")) or str(position + 1)
        for position, row in enumerate(rows)
    }
    column_labels = {
        column["key"]: pick(column.get("label"), language) or column["key"]
        for column in body.get("columns") or [] if column["key"] in long_columns
    }
    with st.expander(t("fmt.list.long_text")):
        st.caption(t("fmt.list.long_caption"))
        position = st.selectbox(
            t("fmt.list.long_row"), options=list(row_labels),
            format_func=lambda value: row_labels[value], key=f"fmt_list_long_row_{slug}",
        )
        key = f"fmt_list_long_{slug}_{position}_{_token(rows[position])}"
        with st.form(f"{key}_form", border=False):
            typed = {
                column: st.text_area(
                    column_labels[column], value=str(rows[position].get(column) or ""),
                    height=300, key=f"{key}_{column}",
                )
                for column in long_columns
            }
            submitted = st.form_submit_button(t("fmt.list.save_text"))
        if submitted:
            for column, text in typed.items():
                rows[position][column] = text.strip()
            save_working(DefinitionRepository(db_path), "reference_list", slug, body, AUTHOR)
            flash("success", t("fmt.saved"))
            st.rerun()


def render_lists(db_path):
    language = get_lang()
    definitions = DefinitionRepository(db_path)
    labels = {
        header.slug: header.name_fr if language == "fr" else header.name_en
        for header in definitions.list_reference_lists()
        if working_body(definitions, "reference_list", header.slug)[0] is not None
    }
    if not labels:
        st.info(t("fmt.list.none"))
        return

    slug = st.selectbox(
        t("fmt.list.pick"), options=list(labels), format_func=lambda value: labels[value], key="fmt_list",
    )
    header = definitions.get_reference_list(slug)
    if header.description:
        st.caption(header.description)
    used_by = [pick(name, language) for name in workflows_using_list(db_path, slug)]
    st.caption(t("fmt.list.used_by", names=", ".join(used_by)) if used_by else t("fmt.list.unused"))

    render_versions(db_path, "reference_list", slug, f"fmt_versions_list_{slug}")
    st.divider()
    body, _ = working_body(definitions, "reference_list", slug)
    long_columns = _render_grid(db_path, slug, body, language)
    _render_long_text(db_path, slug, body, long_columns, language)
