import streamlit as st

from src.proofreader import DEFAULT_DB_PATH
from src.repositories import UsageRepository

USAGE_COOKIE = "doc_tools_uid"
ADMIN_COOKIE = "doc_tools_admin"

# Admin mode is not security: anyone can set the cookie. It only hides the
# settings that are easy to break by accident. The cookie has no expiry, so
# the browser drops it when it closes.

# Writes or clears the admin cookie to match the "Show advanced settings"
# switch, so the choice lasts until the browser closes.
_ADMIN_COOKIE_JS = f"""
export default function(component) {{
    if (component.data.shown) {{
        document.cookie = "{ADMIN_COOKIE}=1; path=/; SameSite=Strict";
    }} else {{
        document.cookie = "{ADMIN_COOKIE}=; path=/; max-age=0; SameSite=Strict";
    }}
}}
"""

# st.context.cookies only reflects the cookies sent when the session opened, so
# a first-time visitor's new ID is handed back to Python as component state.
_USAGE_ID_JS = f"""
export default function(component) {{
    const existing = document.cookie.split("; ").find(function(pair) {{
        return pair.startsWith("{USAGE_COOKIE}=");
    }});
    if (existing) {{
        component.setStateValue("usage_id", existing.split("=")[1]);
        return;
    }}
    // crypto.randomUUID() needs HTTPS; getRandomValues works over plain HTTP.
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    const usageId = Array.from(bytes, function(byte) {{
        return byte.toString(16).padStart(2, "0");
    }}).join("");
    document.cookie = "{USAGE_COOKIE}=" + usageId + "; path=/; max-age=63072000; SameSite=Lax";
    component.setStateValue("usage_id", usageId);
}}
"""

_admin_cookie_writer = st.components.v2.component("admin_cookie_writer", js=_ADMIN_COOKIE_JS)
_usage_id_creator = st.components.v2.component("usage_id_creator", js=_USAGE_ID_JS)


def is_admin():
    if "is_admin" not in st.session_state:
        st.session_state.is_admin = st.context.cookies.get(ADMIN_COOKIE) == "1"
    return st.session_state.is_admin


def remember_admin(shown):
    _admin_cookie_writer(key="admin_cookie_writer", data={"shown": shown})


def _record_usage(usage_id):
    if not usage_id or len(usage_id) > 64:
        return
    UsageRepository(str(DEFAULT_DB_PATH)).record_session(usage_id)
    st.session_state.usage_id = usage_id


def track_usage():
    if st.session_state.get("usage_id"):
        return
    cookie_id = st.context.cookies.get(USAGE_COOKIE)
    if cookie_id:
        _record_usage(cookie_id)
        return
    result = _usage_id_creator(key="usage_id_creator", on_usage_id_change=lambda: None)
    _record_usage(result.usage_id)
