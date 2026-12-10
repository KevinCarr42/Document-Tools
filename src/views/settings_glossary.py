import pandas as pd
import streamlit as st

from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import TERM_REPOS
from src.views import back_to_settings
from src.styles import _SETTINGS_VIEWS_CSS

DB_PATH = str(DEFAULT_DB_PATH)

CATEGORIES = tuple(TERM_REPOS)


# Per-category config: which repository, which editable columns (in display
# order — en_term and fr_term go first so they stay pinned), and how to label
# / size each column in the data_editor.
def _columns_for(category):
    if category == "acronym":
        return ["en_term", "fr_term", "detail_en", "detail_fr", "comments"]
    if category == "technical":
        return ["en_term", "fr_term", "alternate", "french_to_avoid",
                "context", "comments"]
    if category == "place":
        return ["en_term", "fr_term", "guidance_type", "french_to_avoid",
                "context", "link", "comments"]
    if category == "species":
        return ["en_term", "fr_term", "scientific_name", "french_to_avoid",
                "comments"]
    if category == "table_variable":
        return ["en_term", "fr_term", "count", "comments"]
    raise ValueError(category)


def _column_config(category):
    cfg = {
        "id": st.column_config.Column(
            required=False,
            disabled=True,
        ),
        "en_term": st.column_config.TextColumn(
            t("settings.glossary.col.en_term"),
            required=True, pinned=False, width="medium",
        ),
        "fr_term": st.column_config.TextColumn(
            t("settings.glossary.col.fr_term"),
            required=True, pinned=False, width="medium",
        ),
    }
    if category == "acronym":
        cfg.update({
            "en_term": st.column_config.TextColumn(
                t("settings.glossary.col.en_term"),
                required=True, pinned=False, width="small",
            ),
            "fr_term": st.column_config.TextColumn(
                t("settings.glossary.col.fr_term"),
                required=True, pinned=False, width="small",
            ),
            "detail_en": st.column_config.TextColumn(
                t("settings.glossary.col.detail_en"), width="medium",
            ),
            "detail_fr": st.column_config.TextColumn(
                t("settings.glossary.col.detail_fr"), width="medium",
            ),
            "comments": st.column_config.TextColumn(
                t("settings.glossary.col.comments"), width="medium",
            ),
        })
    elif category == "technical":
        cfg.update({
            "alternate": None,
            "french_to_avoid": None,
            "context": None,
            "comments": st.column_config.TextColumn(
                t("settings.glossary.col.comments"), width="medium",
            ),
        })
    elif category == "place":
        cfg.update({
            "guidance_type": None,
            "french_to_avoid": None,
            "context": None,
            "link": None,
            "comments": st.column_config.TextColumn(
                t("settings.glossary.col.comments"), width="medium",
            ),
        })
    elif category == "species":
        cfg.update({
            "scientific_name": st.column_config.TextColumn(
                t("settings.glossary.col.scientific_name"), width="medium",
            ),
            "french_to_avoid": None,
            "comments": st.column_config.TextColumn(
                t("settings.glossary.col.comments"), width="medium",
            ),
        })
    elif category == "table_variable":
        cfg.update({
            "preview": st.column_config.CheckboxColumn(
                t("settings.glossary.col.preview"), width=20,
                help=t("settings.glossary.col.preview_help"),
            ),
            "count": None,
            "comments": st.column_config.TextColumn(
                t("settings.glossary.col.comments"), width="medium",
            ),
        })
    return cfg


def _entries_to_df(entries, columns):
    rows = []
    for e in entries:
        row = {"id": e.id}
        for c in columns:
            row[c] = getattr(e, c) or ""
        rows.append(row)
    return pd.DataFrame(rows, columns=["id", *columns])


def _apply_edits(repo, before_df, after_df, columns):
    before = {
        int(r["id"]): r for _, r in before_df.iterrows() if not pd.isna(r["id"])
    }
    after_ids = set()
    added = updated = deleted = 0
    for _, row in after_df.iterrows():
        rid = row.get("id")
        if rid is None or pd.isna(rid):
            if not row.get("en_term") or not row.get("fr_term"):
                continue
            repo.add(**{c: row.get(c) or None for c in columns})
            added += 1
            continue
        rid = int(rid)
        after_ids.add(rid)
        prev = before.get(rid)
        if prev is None:
            continue
        if any(str(row[c] or "") != str(prev[c] or "") for c in columns):
            repo.update(rid, **{c: row.get(c) or None for c in columns})
            updated += 1
    for rid in before:
        if rid not in after_ids:
            repo.delete(rid)
            deleted += 1
    return added, updated, deleted


def _count_pending_deletes(before_df, after_df):
    before_ids = {int(r["id"]) for _, r in before_df.iterrows() if not pd.isna(r["id"])}
    after_ids = {int(r["id"]) for _, r in after_df.iterrows() if not pd.isna(r.get("id"))}
    return len(before_ids - after_ids)


def _has_unsaved_changes(category):
    state = st.session_state.get(f"glossary_editor_{category}")
    if not state:
        return False
    edited = state.get("edited_rows") or {}
    if category == "table_variable":
        # The "preview" checkbox is a UI-only selector, not real data; ignore
        # rows whose only change is that toggle.
        edited = {p: c for p, c in edited.items() if any(k != "preview" for k in c)}
    return bool(
        edited
        or state.get("added_rows")
        or state.get("deleted_rows")
    )


def any_unsaved_changes():
    return any(_has_unsaved_changes(c) for c in CATEGORIES)


def _commit(category, before, after):
    repo = TERM_REPOS[category](DB_PATH)
    added, updated, deleted = _apply_edits(repo, before, after, _columns_for(category))
    st.session_state[f"glossary_last_save_{category}"] = {
        "added": added, "updated": updated, "deleted": deleted,
    }
    st.session_state.pop(f"glossary_snapshot_{category}", None)
    st.session_state.pop(f"glossary_snapshot_key_{category}", None)
    st.rerun()


@st.dialog(" ")
def _confirm_save(category, before, after, pending_deletes):
    st.warning(t(
        "settings.glossary.confirm_delete_body",
        count=pending_deletes,
    ))
    cols = st.columns(2)
    if cols[0].button(
            t("settings.glossary.confirm"),
            type="primary",
            key=f"confirm_save_{category}",
            width='stretch',
    ):
        _commit(category, before, after)
    if cols[1].button(
            t("common.cancel"),
            key=f"cancel_save_{category}",
            width='stretch',
    ):
        st.rerun()


@st.dialog(" ")
def _confirm_leave():
    st.warning(t("settings.glossary.confirm_leave_body"))
    cols = st.columns(2)
    if cols[0].button(
            t("settings.glossary.discard_and_leave"),
            type="primary",
            key="confirm_leave_glossary",
            width='stretch',
    ):
        back_to_settings()
    if cols[1].button(
            t("common.cancel"),
            key="cancel_leave_glossary",
            width='stretch',
    ):
        st.rerun()


_PREVIEW_TARGET_KEY = "table_variable_preview_target"


def _has_content(df, idx):
    return bool(
        str(df.loc[idx, "en_term"]).strip() or str(df.loc[idx, "fr_term"]).strip()
    )


def _resolve_preview_selection(editor_key, df):
    # Single-select radio behaviour for the "Preview" checkbox column. This runs
    # BEFORE the data_editor so it can both read the tick that triggered this
    # rerun and rewrite the input/overlay the editor renders this run.
    state = st.session_state.get(editor_key) or {}
    edited_rows = state.get("edited_rows") or {}
    first_load = _PREVIEW_TARGET_KEY not in st.session_state
    selected = st.session_state.get(_PREVIEW_TARGET_KEY)
    
    ticked = [int(p) for p, c in edited_rows.items() if c.get("preview") == True]
    unticked = [int(p) for p, c in edited_rows.items() if c.get("preview") == False]
    if ticked:
        selected = ticked[-1]
    elif selected in unticked:
        selected = None
    
    # Strip the preview toggles from the editor overlay so the previously-ticked
    # row clears (true single-select) and the toggle never counts as an edit.
    for pos in list(edited_rows):
        edited_rows[pos].pop("preview", None)
        if not edited_rows[pos]:
            del edited_rows[pos]
    
    if first_load and selected is None:
        selected = next((idx for idx in df.index if _has_content(df, idx)), None)
    if selected not in df.index:
        selected = None
    st.session_state[_PREVIEW_TARGET_KEY] = selected
    return selected


def _render_latex_preview(df, selected):
    st.markdown(f"### {t('settings.glossary.preview.header')}", text_alignment="center")
    
    if selected is None or not _has_content(df, selected):
        st.caption(t("settings.glossary.preview.empty"))
        return
    
    en = str(df.loc[selected, "en_term"] or "")
    fr = str(df.loc[selected, "fr_term"] or "")
    
    col1, col2 = st.columns([1, 2])
    with col1:
        st.markdown(f"**{t('settings.glossary.col.en_term')}**")
    with col2:
        st.markdown(f"{en}" if en else "—")
        st.markdown(f"#### ${en}$" if en else "—")
    
    st.divider()
    col1, col2 = st.columns([1, 2])
    with col1:
        st.markdown(f"**{t('settings.glossary.col.fr_term')}**")
    with col2:
        st.markdown(f"{fr}" if fr else "—")
        st.markdown(f"#### ${fr}$" if fr else "—")
    
    with st.expander(t("settings.glossary.preview.help")):
        st.markdown(t("settings.glossary.preview.help_body"))


def _render_category(category):
    repo = TERM_REPOS[category](DB_PATH)
    columns = _columns_for(category)
    
    col_query, col_save = st.columns([3, 1], vertical_alignment="bottom")
    query = col_query.text_input(
        t("settings.glossary.search"), key=f"q_{category}",
    )
    
    entries = repo.search(query=query or None)
    total = repo.count()
    st.caption(
        t("settings.glossary.showing", shown=len(entries), total=total)
    )
    
    summary_key = f"glossary_last_save_{category}"
    if summary_key in st.session_state:
        summary = st.session_state.pop(summary_key)
        st.success(t("settings.glossary.save_summary", **summary))
    
    df = _entries_to_df(entries, columns)
    snapshot_key = f"glossary_snapshot_{category}"
    snapshot_key_key = f"glossary_snapshot_key_{category}"
    filter_key = query
    if snapshot_key not in st.session_state or st.session_state.get(snapshot_key_key) != filter_key:
        st.session_state[snapshot_key] = df.copy()
        st.session_state[snapshot_key_key] = filter_key
    
    if category == "table_variable":
        # UI-only selector column; excluded from `columns` so it's never saved.
        # Bake the single resolved selection so only that row stays ticked.
        selected = _resolve_preview_selection(f"glossary_editor_{category}", df)
        # Force bool dtype: an empty search result makes this an empty list,
        # which pandas would type as float64 and CheckboxColumn then rejects.
        df["preview"] = pd.Series(
            [idx == selected for idx in df.index], index=df.index, dtype=bool,
        )
        display_columns = ["preview", *columns]
        editor_col, preview_col = st.columns([3, 1])
    else:
        display_columns = columns
        editor_col = st.container()
        preview_col = None
    
    with editor_col:
        edited = st.data_editor(
            df,
            height="auto",
            num_rows="dynamic",
            row_height=24,
            width='stretch',
            column_order=display_columns,
            column_config=_column_config(category),
            key=f"glossary_editor_{category}",
        )
    
    if preview_col is not None:
        with preview_col:
            _render_latex_preview(edited, selected)
    
    has_changes = _has_unsaved_changes(category)
    with col_save:
        if st.button(
                t("settings.glossary.save_changes"),
                type="primary",
                width="stretch",
                key=f"glossary_save_{category}",
                disabled=not has_changes,
        ):
            pending = _count_pending_deletes(
                st.session_state[snapshot_key], edited,
            )
            if pending > 0:
                _confirm_save(
                    category, st.session_state[snapshot_key], edited, pending,
                )
            else:
                _commit(category, st.session_state[snapshot_key], edited)


def render():
    st.markdown(_SETTINGS_VIEWS_CSS, unsafe_allow_html=True)
    
    col1, col2 = st.columns([2, 9], vertical_alignment="bottom")
    with col1:
        if st.button(
                t("settings.breadcrumb_home"),
                icon=":material/arrow_back:",
                key="back_glossary",
                type="tertiary",
        ):
            if any_unsaved_changes():
                _confirm_leave()
            else:
                back_to_settings()
    with col2:
        st.markdown(f"## {t('settings.lexical_constraints')}")
    
    tabs = st.tabs([
        t("settings.glossary.tab.acronym"),
        t("settings.glossary.tab.technical"),
        t("settings.glossary.tab.place"),
        t("settings.glossary.tab.species"),
        t("settings.glossary.tab.table_variable"),
    ])
    for category, tab in zip(CATEGORIES, tabs):
        with tab:
            _render_category(category)
