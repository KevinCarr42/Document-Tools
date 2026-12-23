import json

import streamlit as st

# Header/banner colors that must follow the *Streamlit* theme the user picked
# (light / dark / system), not the OS theme. prefers-color-scheme reads the OS,
# which is why the header used to go white-on-white when the menu and the OS
# disagreed. These are applied via _build_theme_css() using st.context.theme.
_THEME_PALETTES = {
    "light": {
        "header_bg": "#FFFFFF",
        "header_border": "rgba(128, 128, 128, 0.15)",
        "header_fg": "#0F172A",
        "link": "#2563EB",
        "link_hover": "#1D4ED8",
        "tab_active_bg": "rgba(37, 99, 235, 0.08)",
        "tab_idle": "#64748B",
    },
    "dark": {
        "header_bg": "#0B1220",
        "header_border": "rgba(255, 255, 255, 0.08)",
        "header_fg": "#F1F5F9",
        "link": "#60A5FA",
        "link_hover": "#93C5FD",
        "tab_active_bg": "rgba(96, 165, 250, 0.14)",
        "tab_idle": "#94A3B8",
    },
}

_GLOBAL_CSS = """
<style>
  [data-testid="stFileUploader"] [data-testid="stBaseButton-borderlessIcon"] { display: none !important; }

  /* Hide the script-runner iframe used by inject_text_replacements. st.iframe
     requires height >= 1, so we hide its container to keep the layout flush. */
  [data-testid="stElementContainer"]:has(> iframe[srcdoc]) {
    display: none !important;
  }

  [data-testid="stMainBlockContainer"] {
    padding-top: 4rem !important;
  }

  /* Download link: underline on hover. Its blue follows the theme (_build_theme_css). */
  [data-testid="stDownloadButton"] button,
  [data-testid="stDownloadButton"] button p {
    text-decoration: none !important;
  }
  [data-testid="stDownloadButton"] button:hover,
  [data-testid="stDownloadButton"] button:hover p {
    text-decoration: underline !important;
  }
  /* Filled download buttons keep their blue background, so their text stays white. */
  [data-testid="stDownloadButton"] button:not([data-testid="stBaseButton-tertiary"]),
  [data-testid="stDownloadButton"] button:not([data-testid="stBaseButton-tertiary"]) p {
    color: #FFFFFF !important;
  }

  /* Inactive tabs: lighter weight, dimmed.
     Streamlit wraps the label in <span><div><p>; the inner span has an
     emotion-generated class with its own font-size that beats ours unless
     we cascade through descendants. */
  [data-testid="stTopNavLink"],
  [data-testid="stTopNavLink"] *,
  [data-testid="stTopNavLink"] p {
    font-size: 1.15rem !important;
    font-weight: 400 !important;
    text-decoration: none !important;
  }
  [data-testid="stTopNavLink"] {
    opacity: 0.55;
    transition: opacity 0.15s ease;
  }
  [data-testid="stTopNavLink"]:hover { opacity: 1; }

  /* Active tab: bold, slightly larger, full opacity. */
  [data-testid="stTopNavLink"][aria-current="page"],
  [data-testid="stTopNavLink"][aria-current="page"] *,
  [data-testid="stTopNavLink"][aria-current="page"] p {
    font-size: 1.35rem !important;
    font-weight: 700 !important;
  }

</style>
"""

# tighter padding for the wider settings views
_SETTINGS_VIEWS_CSS = """
<style>
  [data-testid="stMainBlockContainer"] {
    padding-top: 1rem !important;
    padding-bottom: 2rem !important;
  }
</style>
"""

# The whole card reacts to the mouse and opens on a click anywhere: the card's
# button (or link) gets an invisible layer stretched over the card. The
# wrappers between the two must not be positioned, or the layer stops at them.
CARD_CSS = """
<style>
[class*="st-key-card_"] {
    position: relative;
    transition: border-color 0.15s, background-color 0.15s, box-shadow 0.15s;
}
[class*="st-key-card_"]:hover {
    border-color: #2563EB;
    background-color: rgba(37, 99, 235, 0.06);
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.12);
}
[class*="st-key-card_"] [data-testid="stElementContainer"],
[class*="st-key-card_"] .stButton,
[class*="st-key-card_"] [data-testid="stLinkButton"] {
    position: static;
}
[class*="st-key-card_"] button::after,
[class*="st-key-card_"] a::after {
    content: "";
    position: absolute;
    inset: 0;
    z-index: 1;
}
</style>
"""


def _build_theme_css(palette):
    return f"""
<style>
  /* Header banner — colors keyed to the Streamlit theme the user selected.
     The header is a sibling of .stApp so its theme vars don't resolve; we set
     explicit colors here instead. */
  header[data-testid="stHeader"] {{
    background-color: {palette["header_bg"]} !important;
    border-bottom: 1px solid {palette["header_border"]};
  }}
  header[data-testid="stHeader"]::before {{
    color: {palette["header_fg"]};
  }}
  /* Native header content — hamburger, "Running…" status text, spinner icons
     (SVGs use fill:currentColor). */
  header[data-testid="stHeader"] * {{
    color: {palette["header_fg"]} !important;
  }}

  [data-testid="stDownloadButton"] [data-testid="stBaseButton-tertiary"],
  [data-testid="stDownloadButton"] [data-testid="stBaseButton-tertiary"] p {{
    color: {palette["link"]} !important;
  }}
  [data-testid="stDownloadButton"] [data-testid="stBaseButton-tertiary"]:hover,
  [data-testid="stDownloadButton"] [data-testid="stBaseButton-tertiary"]:hover p {{
    color: {palette["link_hover"]} !important;
  }}

  /* Tabs inside a page: the open one is blue on a tint, the others are grey. */
  [data-testid="stTabs"] [role="tab"] {{
    padding: 0.5rem 1rem;
    border-radius: 6px 6px 0 0;
    transition: background-color 0.15s ease, color 0.15s ease;
  }}
  [data-testid="stTabs"] [role="tab"],
  [data-testid="stTabs"] [role="tab"] * {{
    color: {palette["tab_idle"]} !important;
  }}
  [data-testid="stTabs"] [role="tab"]:hover {{
    background-color: {palette["tab_active_bg"]};
  }}
  [data-testid="stTabs"] [role="tab"]:hover,
  [data-testid="stTabs"] [role="tab"]:hover * {{
    color: {palette["link_hover"]} !important;
  }}
  [data-testid="stTabs"] [role="tab"][aria-selected="true"] {{
    background-color: {palette["tab_active_bg"]};
  }}
  [data-testid="stTabs"] [role="tab"][aria-selected="true"],
  [data-testid="stTabs"] [role="tab"][aria-selected="true"] * {{
    color: {palette["link"]} !important;
    font-weight: 600;
  }}
</style>
"""


def inject_global_styles():
    theme = getattr(st.context, "theme", None)
    theme_type = getattr(theme, "type", None)
    if theme_type not in _THEME_PALETTES:
        # st.context.theme can be None on the very first run before the frontend
        # reports it; fall back to the configured base ("dark").
        theme_type = "dark"
    st.markdown(_GLOBAL_CSS, unsafe_allow_html=True)
    st.markdown(_build_theme_css(_THEME_PALETTES[theme_type]), unsafe_allow_html=True)


def inject_text_replacements(mapping: dict):
    """Translate hardcoded Streamlit widget strings (e.g. 'Drag and drop file here',
    'Browse files') by replacing their text nodes via JS. `mapping` is
    {found_text: replacement_text}.

    Runs in an iframe (st.iframe) because st.markdown sanitizes <script> tags.
    A MutationObserver on the parent document re-applies replacements whenever
    Streamlit re-renders DOM subtrees."""
    mapping_json = json.dumps(mapping or {})
    # height=1 (minimum st.iframe allows); the container is hidden via CSS in _GLOBAL_CSS.
    st.iframe(
        f"""
        <script>
          (function() {{
            const map = {mapping_json};
            const doc = window.parent.document;
            const w = window.parent;

            // Tear down any prior observer so they don't accumulate across reruns.
            if (w.__st_text_observer) w.__st_text_observer.disconnect();
            if (Object.keys(map).length === 0) return;

            const norm = (s) => s.replace(/\\s+/g, ' ').trim();
            const isLeafText = (el) => {{
              for (const c of el.childNodes) {{
                if (c.nodeType === Node.ELEMENT_NODE) return false;
              }}
              return true;
            }};

            function replace(root) {{
              // Pass 1: text-node walker (handles single-node strings: button labels etc.)
              const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT);
              let node;
              while ((node = walker.nextNode())) {{
                const t = norm(node.textContent);
                if (map[t]) {{
                  node.textContent = map[t];
                }}
              }}
              // Pass 2: element walker for leaf elements (handles strings split across
              // multiple text nodes inside one element, e.g. "200MB per file • DOCX"
              // which lives across two text nodes inside a single <span>).
              if (root.nodeType !== Node.ELEMENT_NODE) return;
              const elements = root.querySelectorAll('*');
              for (const el of elements) {{
                if (!isLeafText(el)) continue;
                const t = norm(el.textContent);
                if (map[t]) {{
                  el.textContent = map[t];
                }}
              }}
              if (isLeafText(root)) {{
                const t = norm(root.textContent);
                if (map[t]) {{
                  root.textContent = map[t];
                }}
              }}
            }}
            replace(doc.body);

            const obs = new MutationObserver((mutations) => {{
              for (const m of mutations) {{
                for (const n of m.addedNodes) {{
                  if (n.nodeType === Node.ELEMENT_NODE) replace(n);
                  else if (n.nodeType === Node.TEXT_NODE) {{
                    const t = n.textContent.trim();
                    if (map[t]) n.textContent = n.textContent.replace(t, map[t]);
                  }}
                }}
              }}
            }});
            obs.observe(doc.body, {{ childList: true, subtree: true }});
            w.__st_text_observer = obs;
          }})();
        </script>
        """,
        height=1,
    )
