import streamlit as st
import streamlit.components.v1 as components
from pathlib import Path
import json
import game_store

st.set_page_config(page_title="Зачарованные", layout="wide")

html_path = Path(__file__).parent / "index.html"
html_content = html_path.read_text(encoding="utf-8")

params = st.query_params
room_id = str(params.get("room", "DEFAULT") or "DEFAULT")
player_id = params.get("player")
role = str(params.get("role", "host") or "host")
raw_qs = ""
try:
    # Preserve real query params for iframe boot (components.html has empty location.search).
    from urllib.parse import urlencode
    items = []
    for k in params.keys():
        v = params.get(k)
        if isinstance(v, list):
            for vv in v:
                items.append((k, vv))
        else:
            items.append((k, v))
    raw_qs = urlencode([(k, v) for k, v in items if v is not None])
except Exception:
    raw_qs = ""

# Best-effort public base URL for QR links (components.html runs in an iframe/srcdoc).
base_url = "https://hantise-game.streamlit.app/"
try:
    headers = dict(getattr(st, "context", None).headers) if getattr(st, "context", None) and getattr(st.context, "headers", None) else {}
except Exception:
    headers = {}
host = headers.get("Host") or headers.get("host")
proto = headers.get("X-Forwarded-Proto") or headers.get("x-forwarded-proto") or "https"
if host:
    # Streamlit Cloud / reverse proxy host.
    base_url = f"{proto}://{host}/"

component_html = f"""
<script>
    const _roomId = {repr(room_id)};
    const _isHost = {repr(role == 'host')};
    const _playerId = {repr(player_id)};
    window.__serverRoom = _roomId;
    window.__serverPlayer = _playerId;
    window.__serverRole = {repr(role)};
    window.__componentMode = true;
    window.__gameBaseUrl = {repr(base_url)};
    window.__gameSearch = {repr(("?" + raw_qs) if raw_qs else "")};
</script>
{html_content}
<script>
    const _origGet = localStorage.getItem.bind(localStorage);
    const _origSet = localStorage.setItem.bind(localStorage);
    localStorage.getItem = function(key) {{
        if (key.startsWith("zacharovannye-room-")) {{
            return window.__serverState || _origGet(key);
        }}
        return _origGet(key);
    }};
    localStorage.setItem = function(key, value) {{
        _origSet(key, value);
        if (key.startsWith("zacharovannye-room-")) {{
            window.__serverState = value;
            window.parent.postMessage({{
                type: "streamlit:setComponentValue",
                value: JSON.stringify({{room: _roomId, state: value, role: {repr(role)}, player: _playerId}})
            }}, "*");
        }}
    }};
</script>
"""

result = components.html(component_html, height=900, scrolling=True)

if result:
    try:
        data = json.loads(result)
        if data.get("room") and data.get("state"):
            state_obj = json.loads(data["state"]) if isinstance(data["state"], str) else data["state"]
            player_num = None
            if data.get("player") is not None:
                try:
                    player_num = int(str(data.get("player")))
                except Exception:
                    player_num = None
            sender_role = "player" if str(data.get("role")) == "player" else "host"
            if isinstance(state_obj, dict):
                game_store.save_room(data["room"], state_obj, sender_role=sender_role, player=player_num)
    except Exception:
        pass

if role == "player" and player_id:
    try:
        game_store.register_player(room_id, int(str(player_id)))
    except Exception:
        pass

if role == "player":
    state = game_store.get_room(room_id)
    st.json(state or {}, expanded=False)
