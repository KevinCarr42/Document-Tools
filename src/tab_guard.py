import gc
import json

import streamlit as st

from src.page_state import DOWNLOAD_KEYS, JOB_KEYS, PAGE_RESULT_KEYS, PAGE_UPLOADER_KEYS
from src.subprocess_helpers import release_upload


def has_finished_downloads():
    for key in DOWNLOAD_KEYS:
        if st.session_state.get(key) is not None:
            return True
    return False


def any_job_running():
    for key in JOB_KEYS:
        if st.session_state.get(key) is not None:
            return True
    return False


def _pop_keys(keys):
    for key in keys:
        if key in st.session_state:
            st.session_state.pop(key)


def _release_uploader_keys(keys):
    for key in keys:
        val = st.session_state.get(key)
        if val is None:
            continue
        # file_uploader returns either a single UploadedFile or a list
        # (accept_multiple_files=True). Handle both.
        items = val if isinstance(val, list) else [val]
        for item in items:
            release_upload(item)
        st.session_state.pop(key, None)


def clear_stale_results(active_url_path, previous_url_path):
    # On tab change, drop result data and uploader widgets belonging to the
    # pages we just left so their (potentially multi-GB) buffers are reclaimed.
    st.session_state["_active_page"] = active_url_path
    if previous_url_path is None or previous_url_path == active_url_path:
        return
    
    for path, keys in PAGE_RESULT_KEYS.items():
        if path != active_url_path:
            _pop_keys(keys)
            _release_uploader_keys(PAGE_UPLOADER_KEYS.get(path, []))
    gc.collect()


def inject_nav_guard(has_pending, confirm_message):
    # The iframe's JS realm is torn down on every Streamlit rerun, so an event
    # listener installed from inside the iframe goes stale. Instead, we update
    # parent-window flags from inside the iframe, and inject the actual click
    # listener as a <script> element into the parent document on first use so
    # the handler lives in the parent's JS realm.
    payload = json.dumps({"pending": bool(has_pending), "message": confirm_message})
    st.iframe(
        f"""
        <script>
          (function() {{
            const cfg = {payload};
            const w = window.parent;
            w.__pendingDownloads = cfg.pending;
            w.__pendingNavMessage = cfg.message;
            if (w.__stNavGuardInstalled) return;
            w.__stNavGuardInstalled = true;
            const installer = w.document.createElement('script');
            installer.textContent = `
              (function() {{
                document.addEventListener('click', function(ev) {{
                  if (!window.__pendingDownloads) return;
                  const t = ev.target;
                  const link = t && t.closest && t.closest('[data-testid="stTopNavLink"]');
                  if (!link) return;
                  const ok = window.confirm(window.__pendingNavMessage);
                  if (!ok) {{
                    ev.preventDefault();
                    ev.stopImmediatePropagation();
                  }}
                }}, true);
                window.addEventListener('beforeunload', function(ev) {{
                  if (!window.__pendingDownloads) return;
                  ev.preventDefault();
                  ev.returnValue = '';
                }});
              }})();
            `;
            w.document.head.appendChild(installer);
          }})();
        </script>
        """,
        height=1,
    )

