# Running the staff app and the author app

*Decided 2026-11-30: option C. `scripts/run_apps.py` starts both apps locally.*

How to serve the staff tools and the author page as two "semi-linked" apps:
the staff app links to the author page, the author page links nowhere, both
use the same settings, and starting them both locally takes one command.

## What we need

1. **Shared settings.** Low-data mode, the model assignments, the largest
   document authors may submit, and whether author runs use AI should be set once,
   in the staff app's Settings, and apply to authors too.
2. **One command to start everything locally**, with no port clash.
3. **A link from staff to authors only.** Authors should not stumble onto staff
   tools.
4. **Simple deployment** with the existing Docker image.

## Settings are already shared

Every setting in question lives in the `app_settings` table of the database,
not in Streamlit's session or in `.streamlit/config.toml`:

- Low-data mode and its model: `low_data_mode()` and `low_data_model()` in
  `src/helpers.py`. Every AI call goes through `task_model()` →
  `active_task_assignment()`, which checks low-data mode on each run. That
  includes the author page's AI checks (`src/formatting/ai.py`).
- The largest document authors may submit: `AppSettingRepository.max_document_mb()`,
  read by `author_pages/check.py` on each run.
- AI checks for authors: the `author_ai_checks` setting, read on each run.

So any process that points at the same database (`DOCUMENT_TOOLS_DB`) picks
up a change made in the staff app on its next run, with no restart. **Requirement 1
does not decide between one process and two.** It only rules out giving
each app its own database.

The only settings that are *not* shared this way are Streamlit's server
options (port, `maxUploadSize`, and `baseUrlPath`). They are set per process.

## The options

### A. One process, author page as a hidden page (what was just tried)

`streamlit_app.py` serves both. `/author` is an `st.Page(visibility="hidden")`
and the staff tabs are not drawn when it is opened.

- **For:** one command (`streamlit run streamlit_app.py`), one port, and one container.
- **Against:**
  - Streamlit draws the navigation when `st.navigation()` is called, so the
    app must know beforehand whether `/author` was asked for. There is no
    public API for that; it reads Streamlit internals
    (`pages_manager.intended_page_*`), which can change in any release.
  - It gives a "page not found" notice on opening `/author`, which may
    come from the same timing problem. The cause hasn't been tracked down.
  - Authors can type the staff pages' URLs; they are served by the same app.
    This is what `FORMAT_REVIEW_PLAN.md` chose a separate entry point to avoid.
  - `maxUploadSize` is per server, so authors get the staff limit (2048 MB)
    instead of 200 MB.

### B. One process, hidden navigation everywhere, staff tabs drawn by hand

As A, but `st.navigation(..., position="hidden")` always, and the staff pages
draw their own tab bar with `st.page_link` (or `st.segmented_control` +
`st.switch_page`). The author page simply doesn't draw it.

- **For:** no Streamlit internals, no "page not found", and one command.
- **Against:** the staff app loses Streamlit's own top navigation and its
  styling; the navigation guard in `src/tab_guard.py` listens for clicks on
  Streamlit's own tabs and would need rework. It still shares the staff app's
  URLs and upload limit, as in A.

### C. Two processes, one launcher command (recommended for local use)

Keep `author_app.py` as its own entry point (as before the merge) and add a
small launcher that starts both on fixed ports:

```bash
uv run python scripts/run_apps.py
# staff:   http://localhost:8501
# authors: http://localhost:8502
```

The launcher starts both with `subprocess.Popen`, passing each its own
`--server.port`, and the author app also gets `--server.maxUploadSize 200`.
It waits on both and stops both on Ctrl+C. It needs only the standard library.

- **For:**
  - No Streamlit internals.
  - Authors cannot reach staff pages, because they don't exist in that process.
  - Each app has its own upload limit.
  - Settings are shared through the database (see above).
  - It is the same shape as deployment (two containers), so local and
    production match.
- **Against:**
  - Two Python processes use roughly twice the idle memory.
  - The Settings link needs the author app's address (`AUTHOR_APP_URL`,
    defaulting to `http://localhost:8502`).
  - Low-data mode's banner and Settings toggle exist only in the staff app,
    which is what we want.

Why not just two `uv run streamlit run` commands? Both read
`.streamlit/config.toml`, which sets no port, so both default to 8501. Which
port the second one ends up on is then up to Streamlit, and the Settings link
breaks if it isn't 8502. The launcher pins the ports.

A one-line alternative without a script (bash only; not PowerShell):

```bash
uv run streamlit run streamlit_app.py --server.port 8501 & \
uv run streamlit run author_app.py --server.port 8502 --server.maxUploadSize 200
```

Ctrl+C stops only the second, so the first is left running in the background.
That's why a script is better.

Off-the-shelf alternatives to the script are a `Procfile` with `honcho`
(Python) or `concurrently` (Node). Both work, but each adds a dependency for
what about 25 lines of standard library already does.

### D. Two processes behind a reverse proxy (production, one hostname)

In deployment, run the image twice (`APP=streamlit_app.py` and
`APP=author_app.py`) on one database volume, e.g. two services in a
`docker-compose.yml`. If both must sit under one hostname, put a reverse proxy
(nginx, Caddy, Traefik, or the department's existing gateway) in front:

| Public path | Goes to | Streamlit option |
| --- | --- | --- |
| `https://host/` | staff container :8501 | — |
| `https://host/author/` | author container :8502 | `server.baseUrlPath=author` |

The proxy must pass WebSocket upgrades (`/_stcore/stream`). The staff app's
link is then just `/author/`, so `AUTHOR_APP_URL` can be relative.

- **For:** one public address, two isolated processes, and access rules (e.g.
  sign-in on staff only) can be set at the proxy. This is the common pattern
  for hosting several Streamlit apps.
- **Against:** a third moving part to configure. It is only worth it if the two
  apps can't simply have two hostnames or ports.

### E. Multiple pages, one process, and separate access control

Streamlit's documented way to hide pages from some users is to build the
`st.navigation` page list per user, e.g. from `st.user` after sign-in.
That suits "staff sign in, authors don't". But we have no sign-in today, and
it doesn't fix A's problem of drawing the navigation before knowing the page.

## Comparison

| | A hidden page | B hand-drawn tabs | C two processes + launcher | D two + proxy |
| --- | --- | --- | --- | --- |
| One local command | ✅ | ✅ | ✅ (script) | ✅ (script) |
| Shared settings (DB) | ✅ | ✅ | ✅ | ✅ |
| Authors can't reach staff pages | ❌ | ❌ | ✅ | ✅ |
| Separate upload limits | ❌ | ❌ | ✅ | ✅ |
| Uses only public Streamlit API | ❌ | ✅ | ✅ | ✅ |
| Keeps Streamlit's own staff tabs | ✅ | ❌ | ✅ | ✅ |
| Extra memory / moving parts | none | none | second process | second process + proxy |

## Recommendation

**C locally, and two containers in production (adding D's proxy only if one
hostname is required).** Specifically:

1. Restore `author_app.py` and the two-container Dockerfile notes (undo the
   merge).
2. Add `scripts/run_apps.py` to start both on 8501 and 8502, and document it in
   the README as the usual way to run locally.
3. Keep **Settings → References** linking to `AUTHOR_APP_URL`, defaulting to
   `http://localhost:8502`.
4. Rely on the database for shared settings. No code change is needed for
   low-data mode to apply to authors.
