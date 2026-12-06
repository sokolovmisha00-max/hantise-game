import sys
from pathlib import Path

# Принудительно добавляем папку с этим файлом в начало sys.path
_file_dir = str(Path(__file__).resolve().parent)
if _file_dir not in sys.path:
    sys.path.insert(0, _file_dir)

import streamlit as st
import streamlit.components.v1 as components
from game_store import game_store
from game_component import game_component

st.set_page_config(layout="wide", page_title="Зачарованные")

# --- CSS, который прячет стандартный интерфейс Streamlit ---
hide_streamlit_style = """
            <style>
            #MainMenu {visibility: hidden;}
            footer {visibility: hidden;}
            header {visibility: hidden;}
            .block-container {padding-top: 0rem; padding-bottom: 0rem; padding-left: 0rem; padding-right: 0rem;}
            div[data-testid="stVerticalBlock"] > div:has(> div > div > p) {display: none;}
            div[data-testid="stVerticalBlock"] > div:has(> div > button) {display: none;}
            </style>
            """
st.markdown(hide_streamlit_style, unsafe_allow_html=True)

html_path = Path(__file__).resolve().parent / "index.html"
raw_html = html_path.read_text(encoding="utf-8")

patched_html = raw_html.replace(
    "localStorage.getItem", "window.__serverState"
).replace(
    "localStorage.setItem", "window.parent.postMessage({type: 'room-save', room_id: window.__serverRoom, state: window.__serverState, role: window.__senderRole, player: window.__senderPlayer}, '*');"
)

query_params = st.query_params
room_id = query_params.get("room")
player_id = query_params.get("player")

if not player_id:
    if room_id:
        game_store.save_room(room_id, {"status": "waiting", "players": {}}, "host", None)

    with st.container():
        st.write("") 
        @st.fragment(run_every="2s")
        def render_host_panel():
            if room_id:
                state = game_store.get_room(room_id)
                # Логика обновления статусов
        
        render_host_panel()

    game_component(patched_html, room_id=room_id or "default", role="host", player_id="host")

else:
    if room_id:
        game_store.register_player(room_id, player_id)
    
    state = game_store.get_room(room_id) if room_id else {}
    game_component(patched_html, room_id=room_id or "default", role="player", player_id=player_id)
