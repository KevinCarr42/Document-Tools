import streamlit as st

from src.access import is_admin
from src.helpers import low_data_mode, low_data_model
from src.i18n import t
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import AppSettingRepository

DB_PATH = str(DEFAULT_DB_PATH)
CONFIRM_FLAG = "_confirm_low_data_off"


def _set_low_data_mode(enabled):
    AppSettingRepository(DB_PATH).set("low_data_mode", "yes" if enabled else "no")


# Turning the mode on is immediate. Turning it off puts the switch back on
# until the confirmation dialog says otherwise.
def _on_toggle(key):
    if st.session_state[key]:
        _set_low_data_mode(True)
        return
    st.session_state[key] = True
    st.session_state[CONFIRM_FLAG] = True


@st.dialog(" ")
def _confirm_turn_off():
    st.warning(t("low_data.confirm_body"))
    cols = st.columns(2)
    if cols[0].button(t("low_data.confirm_off"), type="primary", key="confirm_low_data_off", width="stretch"):
        _set_low_data_mode(False)
        st.rerun()
    if cols[1].button(t("common.cancel"), key="cancel_low_data_off", width="stretch"):
        st.rerun()


def _render_switch(key):
    # Synced from the database each run, since another page or user may have changed it.
    st.session_state[key] = low_data_mode(DB_PATH)
    st.toggle(t("low_data.toggle_label"), key=key, on_change=_on_toggle, args=(key,))
    if st.session_state.pop(CONFIRM_FLAG, False):
        _confirm_turn_off()


def render_settings_toggle():
    _render_switch("low_data_settings_toggle")


def render_banner():
    if not low_data_mode(DB_PATH):
        return
    message = t("low_data.banner", model=low_data_model(DB_PATH))
    _, col, _ = st.columns([1, 8, 1])
    with col:
        if not is_admin():
            st.warning(message, icon=":material/data_saver_on:")
            return
        banner_col, switch_col = st.columns([5, 1], vertical_alignment="center")
        with banner_col:
            st.warning(message, icon=":material/data_saver_on:")
        with switch_col:
            _render_switch("low_data_banner_toggle")
