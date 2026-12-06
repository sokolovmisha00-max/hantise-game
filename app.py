import streamlit as st
import streamlit.components.v1 as components
from pathlib import Path
import threading

class GameStore:
    def __init__(self):
        self._lock = threading.RLock()
        self._rooms = {}

    def get_room(self, room_id):
        with self._lock:
            return self._rooms.get(room_id, {"status": "waiting", "players": {}, "timer": 0}).copy()

    def save_room(self, room_id, state, sender_role, sender_player):
        with self._lock:
            if room_id not in self._rooms:
                self._rooms[room_id] = {"status": "waiting", "players": {}, "timer": 0}
            room = self._rooms[room_id]
            if sender_role == "host":
                room.update(state)
            elif sender_role == "player" and sender_player:
                if "players" not in room:
                    room["players"] = {}
                p_status = state.get("players", {}).get(str(sender_player), "in_game")
                room["players"][str(sender_player)] = p_status

    def register_player(self, room_id, player_id):
        with self._lock:
            if room_id not in self._rooms:
                self._rooms[room_id] = {"status": "waiting", "players": {}, "timer": 0}
            if "players" not in self._rooms[room_id]:
                self._rooms[room_id]["players"] = {}
            self._rooms[room_id]["players"][str(player_id)] = "connected"

game_store = GameStore()

st.set_page_config(layout="wide", page_title="Зачарованные")

hide_streamlit_style = """
            <style>
            #MainMenu {visibility: hidden;}
            footer {visibility: hidden;}
            header {visibility: hidden;}
            .block-container {padding-top: 0rem; padding-bottom: 0rem; padding-left: 0rem; padding-right: 0rem;}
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
        @st.fragment(run_every="2s")
        def render_host_panel():
            if room_id:
                state = game_store.get_room(room_id)
        
        render_host_panel()

    try:
        from game_component import game_component
        game_component(patched_html, room_id=room_id or "default", role="host", player_id="host")
    except ImportError:
        components.html(patched_html, height=900, scrolling=True)

else:
    if room_id:
        game_store.register_player(room_id, player_id)
    
    try:
        from game_component import game_component
        game_component(patched_html, room_id=room_id or "default", role="player", player_id=player_id)
    except ImportError:
        components.html(patched_html, height=900, scrolling=True)
