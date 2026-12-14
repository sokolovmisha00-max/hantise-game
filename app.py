import json
import os
from pathlib import Path

import streamlit as st

import game_store
from game_component import game_component

# Public URL used for QR codes (must be the real Streamlit app URL, public app).
DEFAULT_PUBLIC_APP_URL = "https://hantise-test.streamlit.app/"


def get_public_base_url() -> str:
    # Priority: Streamlit secrets -> env var -> default constant.
    base_url = ""
    try:
        base_url = str(st.secrets.get("PUBLIC_APP_URL", "") or "").strip()
    except Exception:
        base_url = ""
    if not base_url:
        base_url = str(os.environ.get("PUBLIC_APP_URL", "") or "").strip()
    if not base_url:
        base_url = DEFAULT_PUBLIC_APP_URL
    if not base_url.endswith("/"):
        base_url += "/"
    return base_url


st.set_page_config(page_title="Зачарованные", layout="wide")

# Minimal chrome hiding; keep rendering simple for both host and player links.
st.markdown(
    """
    <style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    .block-container {padding-top: 0rem; padding-bottom: 0rem; padding-left: 0rem; padding-right: 0rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

html_path = Path(__file__).parent / "index.html"
html_content = html_path.read_text(encoding="utf-8")

params = st.query_params
query_room = str(params.get("room", "") or "").strip()
player_raw = params.get("player")
role = str(params.get("role", "host") or "host").strip().lower()
player_id = None
if player_raw is not None and str(player_raw).strip().isdigit():
    player_id = int(str(player_raw).strip())
if player_id is not None:
    role = "player"

# A host creates its room inside the component, so the browser URL may not carry
# ?room= on the first run. Remember the active room in this Streamlit session and
# keep polling it instead of the placeholder "DEFAULT" room.
if role == "player":
    room_id = query_room or "DEFAULT"
    st.session_state["active_room"] = room_id
else:
    room_id = query_room or str(st.session_state.get("active_room") or "DEFAULT")
    if query_room:
        st.session_state["active_room"] = room_id

# Register player presence early (idempotent).
if role == "player" and player_id is not None:
    try:
        card_raw = params.get("card")
        card_id = int(str(card_raw).strip()) if card_raw is not None and str(card_raw).strip().isdigit() else None
        role_raw = str(params.get("role", "disperser") or "disperser").strip().lower()
        game_store.register_player(room_id, player_id, role=role_raw, card=card_id)
    except Exception:
        pass

# Ensure room exists for host so component has state.
if role != "player":
    try:
        game_store.get_room(room_id)
    except Exception:
        pass

@st.fragment(run_every=2.0)
def render_game():
    active_room = room_id
    if role != "player":
        active_room = str(st.session_state.get("active_room") or room_id)
    room_state = game_store.get_room(active_room)
    rev = int((room_state or {}).get("rev") or 0)
    # Public app base URL for QR links (never use internal Streamlit component iframe URL).
    base_url = get_public_base_url()
    payload = game_component(
        html=html_content,
        room=active_room,
        sender_role="player" if role == "player" else "host",
        sender_player=player_id,
        server_state=room_state,
        server_rev=rev,
        base_url=base_url,
        # Keep the component identity stable when the host room changes, otherwise
        # the game iframe would remount on every room creation.
        key=f"game-{role}-{player_id if player_id is not None else 'host'}",
    )

    if not isinstance(payload, dict):
        return

    ptype = payload.get("type")

    # Streamlit keeps returning the last component value on every fragment run.
    # Process each bridge message once, otherwise a stale host save (with an empty
    # action log) is re-applied every two seconds and erases player actions.
    token = str(payload.get("token") or "")
    seq = payload.get("seq")
    if token or seq is not None:
        signature = f"{ptype}:{token}:{seq}"
        if st.session_state.get("last_payload_signature") == signature:
            return
        st.session_state["last_payload_signature"] = signature

    if ptype == "session-reset":
        # Host requested reset; drop the remembered room so a new one can be made.
        if role != "player":
            st.session_state.pop("active_room", None)
            st.session_state.pop("last_payload_signature", None)
        return

    if ptype != "room-save":
        return

    incoming_room = str(payload.get("room") or active_room)
    if role != "player":
        st.session_state["active_room"] = incoming_room
    state_obj = payload.get("state")
    if isinstance(state_obj, str):
        try:
            state_obj = json.loads(state_obj)
        except Exception:
            state_obj = None
    if not isinstance(state_obj, dict):
        return

    sender_role = str(payload.get("senderRole") or role)
    sender_player = payload.get("senderPlayer")
    try:
        sender_player = int(sender_player) if sender_player is not None and str(sender_player).strip() != "" else None
    except Exception:
        sender_player = player_id

    try:
        game_store.save_room(
            incoming_room,
            state_obj,
            sender_role="player" if sender_role == "player" else "host",
            player=sender_player,
        )
        if sender_role == "player" and sender_player is not None:
            game_store.register_player(incoming_room, sender_player)
    except Exception:
        return


render_game()
