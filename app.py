from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

# Streamlit Cloud runs the app with the repository root as the working directory,
# so resolve index.html relative to this file instead of relying on the CWD.
BASE_DIR = Path(__file__).resolve().parent
HTML_PATH = BASE_DIR / "index.html"

# Allow the embedded game to use the available width on phones.
st.set_page_config(
    page_title="Зачарованные",
    page_icon="✦",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Keep Streamlit's own chrome out of the way of the game.
st.markdown(
    """
    <style>
        .block-container {
            padding: 0 !important;
            max-width: 100% !important;
        }
        header[data-testid="stHeader"] {
            display: none;
        }
        footer {
            display: none;
        }
        iframe[title="streamlit_components.v1.html"] {
            border: 0;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

# Read the finished single-file game.
with HTML_PATH.open("r", encoding="utf-8") as f:
    html_content = f.read()

# components.html embeds the game through an iframe whose own address is
# "about:srcdoc". That breaks two things:
#   1. location.search inside the iframe is empty, so player links never start;
#   2. QR links built from location.href point to "about:srcdoc".
# The real address lives on the parent Streamlit page, so expose it to the game
# and teach the two URL-dependent pieces to use it.
config_script = """
<script>
(function () {
  var base = window.location.href;
  var search = "";
  try {
    base = window.parent.location.href;
    search = window.parent.location.search || "";
  } catch (e) { /* fall back to the iframe address */ }
  try {
    var parsed = new URL(base);
    parsed.hash = "";
    parsed.search = "";
    base = parsed.toString();
  } catch (e) { /* keep the raw value */ }
  window.__gameBaseUrl = base;
  window.__gameSearch = search;
})();
</script>
"""

html_content = html_content.replace("<head>", "<head>" + config_script, 1)
html_content = html_content.replace(
    "function getPlayerUrl(room, assignment) {\n      const url = new URL(location.href);",
    "function getPlayerUrl(room, assignment) {\n      const url = new URL(window.__gameBaseUrl || location.href);",
    1,
)
html_content = html_content.replace(
    "const params = new URLSearchParams(location.search);",
    "const params = new URLSearchParams(window.__gameSearch || location.search);",
    1,
)

# Embed the game. The component gets a fixed viewport height and its own scroll.
components.html(html_content, height=800, scrolling=True)
