"""Streamlit wrapper for the single-file game "Зачарованные".

The game itself lives in ``index.html``. This module embeds it, keeps the room
state in a process-wide store (``game_store.py``) and exchanges messages with
the browser through the ``game_component`` custom component.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="Зачарованные",
    page_icon="✦",
    layout="wide",
    initial_sidebar_state="collapsed",
)

import game_store  # noqa: E402  (imported after set_page_config on purpose)
from game_component import game_component  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent
HTML_PATH = BASE_DIR / "index.html"
WIDGET_KEY = "zacharovannye_game"


@st.cache_data(show_spinner=False)
def load_game_html() -> str:
    return HTML_PATH.read_text(encoding="utf-8")


GAME_HTML = load_game_html()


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
        iframe[title="game_component"] {
            border: 0;
        }
        .server-panel {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 8px 18px;
            margin: 8px 10px 0;
            padding: 12px 16px;
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 12px;
            background: rgba(15, 15, 22, 0.92);
            color: #bbb5c1;
            font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
            font-size: 12px;
            line-height: 1.4;
        }
        .server-panel strong { color: #f1edf5; }
        .server-panel .server-tag {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            padding: 3px 9px;
            border: 1px solid rgba(255, 255, 255, 0.14);
            border-radius: 999px;
            font-size: 10px;
            letter-spacing: 0.06em;
            text-transform: uppercase;
        }
        .server-panel .server-tag.is-done { border-color: rgba(168, 218, 220, 0.35); color: #a8dadc; }
        .server-panel .server-tag.is-waiting { border-color: rgba(200, 168, 107, 0.35); color: #c8a86b; }
    </style>
    """,
    unsafe_allow_html=True,
)


def _param(name: str) -> str | None:
    value = st.query_params.get(name)
    if isinstance(value, list):
        value = value[0] if value else None
    return str(value) if value is not None else None


def _int_param(name: str) -> int | None:
    value = _param(name)
    if value is None or not value.isdigit():
        return None
    return int(value)


def process_component_value(value) -> bool:
    """Merge a value pushed by the browser into the shared store.

    Returns ``True`` when the host created a new room, so the caller can render
    the updated room on the next rerun.
    """
    if not isinstance(value, dict):
        return False
    value_type = value.get("type")
    if value_type not in ("room-save", "session-reset", "need-html"):
        return False

    marker = (value.get("token"), value.get("seq"))
    if st.session_state.get("_game_component_marker") == marker:
        return False
    st.session_state["_game_component_marker"] = marker

    if value_type == "need-html":
        # The component re-mounted without the game markup (for example after
        # the tab was restored). Send the HTML again on the next run.
        st.session_state["_game_html_sent"] = False
        return False

    if value_type == "session-reset":
        # The host started a new game: forget the old room for this session so
        # the stale URL query string cannot bring it back.
        st.session_state["host_room"] = ""
        return False

    room = game_store.normalize_room(value.get("room"))
    state = value.get("state")
    if not room or not isinstance(state, dict):
        return False
    state = dict(state)
    overrides = value.get("statusOverrides")
    if isinstance(overrides, dict):
        state["statusOverrides"] = overrides

    role = value.get("senderRole")
    role = role if role in ("host", "player") else "host"
    player = value.get("senderPlayer")
    merged = game_store.save_room(room, state, role, player)

    if role == "host" and merged and merged.get("assignments"):
        if st.session_state.get("host_room") != room:
            st.session_state["host_room"] = room
            return True
    return False


def host_panel_html(room: str, state: dict | None) -> str:
    if not room:
        return (
            '<div class="server-panel">'
            '<span class="server-tag is-waiting">Сервер</span>'
            "Комната ещё не создана — выберите режим и тему, затем нажмите «Сгенерировать QR-коды»."
            "</div>"
        )
    if not state:
        return (
            '<div class="server-panel">'
            f"<strong>Комната {escape(room)}</strong>"
            '<span class="server-tag is-waiting">ждём сервер</span>'
            "</div>"
        )

    assignments = state.get("assignments") or []
    statuses = state.get("statuses") or {}
    total = len(assignments)
    connected = sum(
        1
        for assignment in assignments
        if statuses.get(str(assignment.get("player"))) in ("playing", "done")
    )
    done = sum(
        1
        for assignment in assignments
        if statuses.get(str(assignment.get("player"))) == "done"
    )
    mode = game_store.normalize_mode(state.get("mode"))
    mode_label = game_store.MODE_CONFIG[mode]["label"]
    theme = game_store.normalize_theme(state.get("theme"))
    theme_label = game_store.THEME_CONFIG[theme]["label"]
    started = "идёт" if state.get("startedAt") and not state.get("endedAt") else "ожидание"
    return (
        '<div class="server-panel">'
        f"<strong>Комната {escape(room)}</strong>"
        f'<span class="server-tag">режим: {escape(mode_label)}</span>'
        f'<span class="server-tag">тема: {escape(theme_label)}</span>'
        f'<span class="server-tag is-waiting">игра: {started}</span>'
        f"<span>Подключились: <strong>{connected} / {total}</strong></span>"
        f'<span class="server-tag is-done">выполнили: {done} / {total}</span>'
        "</div>"
    )


def resolve_identity():
    room = _param("room") or ""
    player = _int_param("player")
    role = _param("role")
    card = _int_param("card")
    mode = game_store.normalize_mode(_param("mode"))
    is_player = player is not None
    return {
        "room": room,
        "player": player,
        "role": role,
        "card": card,
        "mode": mode,
        "is_player": is_player,
    }


@st.fragment(run_every="2s")
def play_area(identity: dict) -> None:
    is_player = identity["is_player"]
    if is_player:
        room = identity["room"]
        sender_role = "player"
        sender_player = identity["player"]
        if room and sender_player is not None:
            game_store.register_player(
                room,
                sender_player,
                identity["role"],
                identity["card"],
                identity["mode"],
            )
    else:
        room = (
            st.session_state["host_room"]
            if "host_room" in st.session_state
            else identity["room"]
        )
        sender_role = "host"
        sender_player = None

    state = game_store.get_room(room) if room else None
    if not is_player:
        st.markdown(host_panel_html(room, state), unsafe_allow_html=True)

    send_html = not st.session_state.get("_game_html_sent")
    if send_html:
        st.session_state["_game_html_sent"] = True

    value = game_component(
        html=GAME_HTML if send_html else "",
        room=room,
        sender_role=sender_role,
        sender_player=sender_player,
        server_state=state,
        server_rev=int((state or {}).get("rev") or 0),
        key=WIDGET_KEY,
    )
    process_component_value(value)


play_area(resolve_identity())
