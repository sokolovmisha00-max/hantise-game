import sys
from pathlib import Path

# Принудительно добавляем папку с этим файлом в начало sys.path
_file_dir = str(Path(__file__).resolve().parent)
if _file_dir not in sys.path:
    sys.path.insert(0, _file_dir)

import threading
"""Shared, process-wide room store for the Zacharovannye game.

Streamlit's ``st.session_state`` is private to one browser session, so it cannot
be used to synchronise players. This module keeps the room state in a single
in-memory dictionary guarded by a lock, which every Streamlit session in the
same process can read and update.

The store intentionally keeps the rules of authority simple:

* the host owns the game lifecycle (assignments, timer, events, mode);
* a player may only change their own status;
* the host can override a status explicitly through ``statusOverrides``.

All reads return deep copies so a caller can never mutate the stored object.
"""

from __future__ import annotations

import copy

import time
from typing import Any

_LOCK = threading.RLock()
_ROOMS: dict[str, dict[str, Any]] = {}

VALID_STATUSES = ("not_joined", "connected", "playing", "done")
VALID_ROLES = ("enchanted", "disperser")
VALID_MODES = ("classic", "blitz", "hardcore")
VALID_THEMES = ("enchanted", "scifi", "mystic", "detective", "detective_castle")

MODE_CONFIG: dict[str, dict[str, Any]] = {
    "classic": {"label": "Классика", "minutes": 30, "duration_ms": 30 * 60 * 1000},
    "blitz": {"label": "Блиц", "minutes": 15, "duration_ms": 15 * 60 * 1000},
    "hardcore": {"label": "Хардкор", "minutes": 45, "duration_ms": 45 * 60 * 1000},
}

THEME_CONFIG: dict[str, dict[str, Any]] = {
    "enchanted": {"label": "Фэнтези"},
    "scifi": {"label": "Sci-Fi"},
    "mystic": {"label": "Мистика"},
    "detective": {"label": "Детектив"},
    "detective_castle": {"label": "Детектив (Замок)"},
}

_LIFECYCLE_FIELDS = (
    "version",
    "playerCount",
    "assignments",
    "mode",
    "theme",
    "durationMs",
    "rolesAssigned",
    "createdAt",
    "startedAt",
    "endsAt",
    "endedAt",
    "status",
    "reason",
    "winner",
    "finalAssignments",
    "finalStatuses",
    "event",
    "lastEventIndex",
    "detectiveAction",
)


def _now_ms() -> int:
    return int(time.time() * 1000)


def normalize_room(value: Any) -> str:
    return "".join(ch for ch in str(value or "").upper() if ch.isalnum())[:8]


def normalize_mode(value: Any) -> str:
    mode = str(value or "").strip().lower()
    return mode if mode in VALID_MODES else "classic"


def normalize_theme(value: Any) -> str:
    theme = str(value or "").strip().lower()
    return theme if theme in VALID_THEMES else "enchanted"


def normalize_detective_action(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    action_type = str(value.get("type") or "").strip().lower()
    if action_type not in ("kill", "accuse"):
        return None
    try:
        by_player = int(value.get("byPlayer"))
        target_player = int(value.get("targetPlayer"))
    except (TypeError, ValueError):
        return None
    if by_player < 1 or target_player < 1 or by_player == target_player:
        return None
    outcome = str(value.get("outcome") or "").strip().lower()
    if outcome not in ("success", "fail"):
        outcome = ""
    result = {
        "type": action_type,
        "byPlayer": by_player,
        "targetPlayer": target_player,
        "outcome": outcome or None,
        "at": int(value.get("at") or _now_ms()),
    }
    target_name = value.get("targetName")
    if isinstance(target_name, str) and target_name.strip():
        result["targetName"] = target_name.strip()[:80]
    by_name = value.get("byName")
    if isinstance(by_name, str) and by_name.strip():
        result["byName"] = by_name.strip()[:80]
    return result


def _blank_room(room: str) -> dict[str, Any]:
    now = _now_ms()
    return {
        "version": 1,
        "room": room,
        "playerCount": 0,
        "assignments": [],
        "statuses": {},
        "playerMeta": {},
        "mode": "classic",
        "theme": "enchanted",
        "durationMs": MODE_CONFIG["classic"]["duration_ms"],
        "createdAt": now,
        "updatedAt": now,
        "startedAt": None,
        "endsAt": None,
        "endedAt": None,
        "event": None,
        "lastEventIndex": None,
        "rev": 0,
    }


def get_room(room: Any) -> dict[str, Any] | None:
    """Return a deep copy of the room, or ``None`` if it does not exist."""
    key = normalize_room(room)
    if not key:
        return None
    with _LOCK:
        stored = _ROOMS.get(key)
        return copy.deepcopy(stored) if stored is not None else None


def list_rooms() -> list[dict[str, Any]]:
    with _LOCK:
        return [
            {
                "room": key,
                "players": len(state.get("assignments") or []),
                "statuses": copy.deepcopy(state.get("statuses") or {}),
                "mode": state.get("mode"),
                "rev": state.get("rev", 0),
                "updatedAt": state.get("updatedAt"),
            }
            for key, state in _ROOMS.items()
        ]


def register_player(
    room: Any,
    player: Any,
    role: Any = None,
    card: Any = None,
    mode: Any = None,
) -> dict[str, Any] | None:
    """Mark a player as connected without touching the rest of the room."""
    key = normalize_room(room)
    if not key:
        return None
    try:
        player_number = int(player)
    except (TypeError, ValueError):
        return None
    if player_number < 1:
        return None

    with _LOCK:
        state = _ROOMS.get(key)
        if state is None:
            state = _blank_room(key)
            _ROOMS[key] = state

        changed = False
        player_key = str(player_number)
        statuses = state.setdefault("statuses", {})
        current = statuses.get(player_key)
        desired = "playing" if state.get("startedAt") and not state.get("endedAt") else "connected"
        if current == "done":
            desired = "done"
        elif current == "playing" and not state.get("startedAt"):
            # keep playing only if actually started; otherwise normalize to connected
            desired = "connected"
        if current != desired:
            statuses[player_key] = desired
            changed = True

        now = _now_ms()
        meta = state.setdefault("playerMeta", {})
        entry = meta.get(player_key) or {}
        role_value = role if role in VALID_ROLES else entry.get("role")
        card_value = card if isinstance(card, int) else entry.get("card")
        if role_value != entry.get("role") or card_value != entry.get("card"):
            changed = True
        meta[player_key] = {
            "role": role_value,
            "card": card_value,
            "joinedAt": entry.get("joinedAt") or now,
            "lastSeenAt": now,
        }

        # The host decides the mode. Only adopt the player hint while the room
        # has no host-created configuration yet.
        if mode and not state.get("assignments"):
            normalized = normalize_mode(mode)
            if state.get("mode") != normalized:
                state["mode"] = normalized
                state["durationMs"] = MODE_CONFIG[normalized]["duration_ms"]
                changed = True

        if changed:
            state["updatedAt"] = now
            state["rev"] = int(state.get("rev") or 0) + 1
        return copy.deepcopy(state)


def save_room(
    room: Any,
    incoming: Any,
    sender_role: str = "host",
    player: Any = None,
) -> dict[str, Any] | None:
    """Merge a state pushed by the game into the shared store."""
    key = normalize_room(room)
    if not key or not isinstance(incoming, dict):
        return None

    with _LOCK:
        state = _ROOMS.get(key)
        if state is None:
            state = _blank_room(key)
            _ROOMS[key] = state

        changed = False

        if sender_role == "host":
            for field in _LIFECYCLE_FIELDS:
                if field not in incoming:
                    continue
                value = incoming[field]
                if field == "mode":
                    value = normalize_mode(value)
                elif field == "theme":
                    value = normalize_theme(value)
                elif field == "detectiveAction":
                    value = normalize_detective_action(value)
                if state.get(field) != value:
                    state[field] = value
                    changed = True

            if not state.get("statuses") and isinstance(incoming.get("statuses"), dict):
                state["statuses"] = {
                    str(k): v
                    for k, v in incoming["statuses"].items()
                    if v in VALID_STATUSES
                }
                changed = True

            # Keep the status map aligned with the current roster. This removes
            # statuses from players who are no longer part of the room and adds
            # a default for new assignments.
            assignments = state.get("assignments")
            if isinstance(assignments, list) and assignments:
                roster = {
                    str(assignment.get("player"))
                    for assignment in assignments
                    if isinstance(assignment, dict) and assignment.get("player") is not None
                }
                if roster:
                    statuses = state.setdefault("statuses", {})
                    for stale_key in [key for key in statuses if key not in roster]:
                        del statuses[stale_key]
                        changed = True
                    for roster_key in roster:
                        if roster_key not in statuses:
                            statuses[roster_key] = "not_joined"
                            changed = True

            overrides = incoming.get("statusOverrides")
            if isinstance(overrides, dict):
                statuses = state.setdefault("statuses", {})
                for k, v in overrides.items():
                    if v in VALID_STATUSES:
                        statuses[str(k)] = v
                        changed = True

        elif sender_role == "player":
            try:
                player_number = int(player)
            except (TypeError, ValueError):
                return copy.deepcopy(state)
            player_key = str(player_number)
            incoming_statuses = incoming.get("statuses")
            if isinstance(incoming_statuses, dict):
                incoming_status = incoming_statuses.get(player_key)
                if incoming_status in VALID_STATUSES:
                    statuses = state.setdefault("statuses", {})
                    if statuses.get(player_key) != incoming_status:
                        statuses[player_key] = incoming_status
                        changed = True

            incoming_meta = incoming.get("playerMeta")
            if isinstance(incoming_meta, dict):
                entry = incoming_meta.get(player_key)
                if isinstance(entry, dict):
                    meta = state.setdefault("playerMeta", {})
                    current = meta.get(player_key) or {}
                    role_value = entry.get("role") if entry.get("role") in VALID_ROLES else current.get("role")
                    card_value = entry.get("card") if isinstance(entry.get("card"), int) else current.get("card")
                    if role_value != current.get("role") or card_value != current.get("card"):
                        meta[player_key] = {
                            "role": role_value,
                            "card": card_value,
                            "joinedAt": current.get("joinedAt") or _now_ms(),
                            "lastSeenAt": _now_ms(),
                        }
                        changed = True

            if "detectiveAction" in incoming:
                action = normalize_detective_action(incoming.get("detectiveAction"))
                # Only allow the acting player to submit their own action once.
                if action and action.get("byPlayer") == player_number and state.get("detectiveAction") is None:
                    state["detectiveAction"] = action
                    changed = True

        if changed:
            state["updatedAt"] = _now_ms()
            state["rev"] = int(state.get("rev") or 0) + 1

        return copy.deepcopy(state)


def start_game(room: Any) -> dict[str, Any] | None:
    """Mark room as started and move connected players to playing."""
    key = normalize_room(room)
    if not key:
        return None
    with _LOCK:
        state = _ROOMS.get(key)
        if state is None:
            return None
        if state.get("endedAt") or state.get("status") == "ended":
            return copy.deepcopy(state)
        now = _now_ms()
        changed = False
        if not state.get("startedAt"):
            state["startedAt"] = now
            duration = int(state.get("durationMs") or MODE_CONFIG[normalize_mode(state.get("mode"))]["duration_ms"])
            state["endsAt"] = now + duration
            changed = True
        if state.get("status") != "playing":
            state["status"] = "playing"
            changed = True
        statuses = state.setdefault("statuses", {})
        for k, v in list(statuses.items()):
            if v in ("connected", "not_joined"):
                statuses[k] = "playing"
                changed = True
        # also ensure all assigned players have at least playing
        for a in (state.get("assignments") or []):
            pk = str(a.get("player"))
            if pk and statuses.get(pk) in (None, "not_joined", "connected"):
                statuses[pk] = "playing"
                changed = True
        if changed:
            state["updatedAt"] = now
            state["rev"] = int(state.get("rev") or 0) + 1
        return copy.deepcopy(state)


def end_game(room: Any, reason: str = "manual", winner: str | None = None) -> dict[str, Any] | None:
    """Mark a room as ended and persist the final outcome."""
    key = normalize_room(room)
    if not key:
        return None
    with _LOCK:
        state = _ROOMS.get(key)
        if state is None:
            return None
        if state.get("status") == "ended" or state.get("endedAt"):
            # Already ended; keep existing result but ensure status is set.
            state["status"] = "ended"
            state.setdefault("reason", reason or "manual")
            if winner:
                state.setdefault("winner", winner)
            state["updatedAt"] = _now_ms()
            state["rev"] = int(state.get("rev") or 0) + 1
            return copy.deepcopy(state)

        now = _now_ms()
        state["status"] = "ended"
        state["endedAt"] = now
        state["reason"] = str(reason or "manual")
        state["winner"] = str(winner) if winner else None
        # Snapshot roles/assignments as-is (already stored) so final screen can show them.
        state["finalAssignments"] = copy.deepcopy(state.get("assignments") or [])
        state["finalStatuses"] = copy.deepcopy(state.get("statuses") or {})
        state["updatedAt"] = now
        state["rev"] = int(state.get("rev") or 0) + 1
        return copy.deepcopy(state)


def reset_room(room: Any) -> None:
    """Drop a room. Used by tests and by the host's "new game" action."""
    key = normalize_room(room)
    if not key:
        return
    with _LOCK:
        _ROOMS.pop(key, None)

import streamlit as st
import streamlit.components.v1 as components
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
