import pandas as pd
import streamlit as st

from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import (
    AcronymRepository, PlaceNameRepository, SpeciesNameRepository,
    TableVariableRepository, TechnicalTermRepository,
)
from src.views import back_to_settings
from src.styles import _SETTINGS_VIEWS_CSS

DB_PATH = str(DEFAULT_DB_PATH)

CATEGORIES = ("acronym", "technical", "place", "species", "table_variable")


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
        return ["en_term", "fr_term", "comments"]
    raise ValueError(category)


CATEGORY_REPOS = {
    "acronym": AcronymRepository,
    "technical": TechnicalTermRepository,
    "place": PlaceNameRepository,
    "species": SpeciesNameRepository,
    "table_variable": TableVariableRepository,
}


def _column_config(category):
    # Common pinned terms.
    cfg = {
        "id": None,
        "en_term": st.column_config.TextColumn(
            t("settings.glossary.col.en_term"),
            required=True, pinned=True, width="medium",
        ),
        "fr_term": st.column_config.TextColumn(
            t("settings.glossary.col.fr_term"),
            required=True, pinned=True, width="medium",
        ),
    }
    if category == "acronym":
        cfg.update({
            "detail_en": st.column_config.TextColumn(
                t("settings.glossary.col.detail_en"), width="large",
            ),
            "detail_fr": st.column_config.TextColumn(
                t("settings.glossary.col.detail_fr"), width="large",
            ),
            "comments": st.column_config.TextColumn(
                t("settings.glossary.col.comments"), width="large",
            ),
        })
    elif category == "technical":
        cfg.update({
            "alternate": st.column_config.TextColumn(
                t("settings.glossary.col.alternate"), width="medium",
            ),
            "french_to_avoid": st.column_config.TextColumn(
                t("settings.glossary.col.french_to_avoid"), width="medium",
            ),
            "context": st.column_config.TextColumn(
                t("settings.glossary.col.context"), width="large",
            ),
            "comments": st.column_config.TextColumn(
                t("settings.glossary.col.comments"), width="large",
            ),
        })
    elif category == "place":
        cfg.update({
            "guidance_type": st.column_config.TextColumn(
                t("settings.glossary.col.guidance_type"), width="medium",
            ),
            "french_to_avoid": st.column_config.TextColumn(
                t("settings.glossary.col.french_to_avoid"), width="medium",
            ),
            "context": st.column_config.TextColumn(
                t("settings.glossary.col.context"), width="large",
            ),
            "link": st.column_config.LinkColumn(
                t("settings.glossary.col.link"), width="medium",
            ),
            "comments": st.column_config.TextColumn(
                t("settings.glossary.col.comments"), width="large",
            ),
        })
    elif category == "species":
        cfg.update({
            "scientific_name": st.column_config.TextColumn(
                t("settings.glossary.col.scientific_name"), width="medium",
            ),
            "french_to_avoid": st.column_config.TextColumn(
                t("settings.glossary.col.french_to_avoid"), width="medium",
            ),
            "comments": st.column_config.TextColumn(
                t("settings.glossary.col.comments"), width="large",
            ),
        })
    elif category == "table_variable":
        cfg["comments"] = st.column_config.TextColumn(
            t("settings.glossary.col.comments"), width="large",
        )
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
    return bool(
        state.get("edited_rows")
        or state.get("added_rows")
        or state.get("deleted_rows")
    )


def any_unsaved_changes():
    return any(_has_unsaved_changes(c) for c in CATEGORIES)


def _commit(category, before, after):
    repo = CATEGORY_REPOS[category](DB_PATH)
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
            use_container_width=True,
    ):
        _commit(category, before, after)
    if cols[1].button(
            t("common.cancel"),
            key=f"cancel_save_{category}",
            use_container_width=True,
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
            use_container_width=True,
    ):
        back_to_settings()
    if cols[1].button(
            t("common.cancel"),
            key="cancel_leave_glossary",
            use_container_width=True,
    ):
        st.rerun()


def _render_category(category):
    repo = CATEGORY_REPOS[category](DB_PATH)
    columns = _columns_for(category)
    
    col_query, col_save = st.columns([5, 1], vertical_alignment="bottom")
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
    
    edited = st.data_editor(
        df,
        height="auto",
        num_rows="dynamic",
        row_height=24,
        use_container_width=True,
        column_order=columns,
        column_config=_column_config(category),
        key=f"glossary_editor_{category}",
    )
    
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
    
    col1, col2 = st.columns([1, 9], vertical_alignment="bottom")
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
