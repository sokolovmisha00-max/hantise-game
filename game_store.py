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
import threading
import time
from typing import Any

_LOCK = threading.RLock()
_ROOMS: dict[str, dict[str, Any]] = {}

VALID_STATUSES = ("not_joined", "connected", "playing", "done")
VALID_ROLES = ("enchanted", "disperser")
VALID_MODES = ("classic", "blitz", "hardcore")
VALID_THEMES = ("enchanted", "scifi", "mystic", "detective", "detective_dinner", "detective_castle", "detective_mousetrap", "detective_radio", "detective_cyber", "survival", "historical_detective")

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
    "detective_mousetrap": {"label": "Детектив (Мышеловка)"},
    "detective_radio": {"label": "Детектив (Последний эфир)"},
    "detective_cyber": {"label": "Детектив (Сбой в системе)"},
    "survival": {"label": "Выживание"},
    "historical_detective": {"label": "Исторический детектив"},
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
    "eventLog",
    "round",
    "lastEventIndex",
    "newYear",
    "crimeType",
    "roomNames",
    "difficulty",
    "observersEnabled",
    "observerConnected",
    "teamMode",
    "series",
    "historical",
)

# These fields are produced by players while the game is running. A host only
# mirrors them for display, so its (possibly stale) copy must never overwrite
# what the players have already published to the shared store.
_PLAYER_OWNED_FIELDS = ("actionLog", "investigation", "detectiveAction", "playerNames", "historical")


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


VALID_ACTION_TYPES = ("kill", "accuse", "steal", "accuse_thief", "witness", "search")


def normalize_detective_action(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    action_type = str(value.get("type") or "").strip().lower()
    if action_type not in VALID_ACTION_TYPES:
        return None
    try:
        by_player = int(value.get("byPlayer"))
    except (TypeError, ValueError):
        return None
    if by_player < 1:
        return None
    target_player_raw = value.get("targetPlayer")
    target_player = None
    if target_player_raw is not None and target_player_raw != "":
        try:
            target_player = int(target_player_raw)
        except (TypeError, ValueError):
            target_player = None
    if action_type in ("kill", "accuse", "accuse_thief"):
        if target_player is None or target_player < 1 or by_player == target_player:
            return None
    elif action_type == "steal":
        # Theft is a personal action: the thief steals an item, not from a player.
        target_player = None
    outcome = str(value.get("outcome") or "").strip().lower()
    if outcome not in ("success", "fail", "done"):
        outcome = ""
    result = {
        "type": action_type,
        "byPlayer": by_player,
        "targetPlayer": target_player,
        "outcome": outcome or None,
        "at": int(value.get("at") or _now_ms()),
    }
    for key_src, key_dst, limit in (("targetName", "targetName", 80), ("byName", "byName", 80), ("label", "label", 120), ("message", "message", 240), ("room", "room", 60)):
        val = value.get(key_src)
        if isinstance(val, str) and val.strip():
            result[key_dst] = val.strip()[:limit]
    found = value.get("found")
    if isinstance(found, bool):
        result["found"] = found
    return result


def normalize_action_log(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value[-80:]:
        normalized = normalize_detective_action(item)
        if normalized:
            out.append(normalized)
    return out


def normalize_room_names(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    out: dict[str, str] = {}
    for key in ("living", "kitchen", "bedroom", "storage", "corridor"):
        v = str(value.get(key) or "").strip()
        if v:
            out[key] = v[:28]
    return out


def normalize_player_names(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    out = {}
    for k, v in value.items():
        key = str(k).strip()
        if not key.isdigit():
            continue
        name = str(v or "").strip()[:80]
        if name:
            out[key] = name
    return out


def normalize_investigation(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    out = {}
    for k, v in value.items():
        key = str(k).strip()
        if not key.isdigit() or not isinstance(v, dict):
            continue
        found = v.get("found")
        found_list = []
        if isinstance(found, list):
            for item in found[:20]:
                if isinstance(item, str) and item.strip():
                    found_list.append(item.strip()[:80])
                elif isinstance(item, dict):
                    room = str(item.get("room") or "").strip()[:60]
                    text = str(item.get("text") or "").strip()[:240]
                    if room or text:
                        found_list.append({"room": room, "text": text, "at": int(item.get("at") or _now_ms())})
        try:
            count = int(v.get("count"))
        except (TypeError, ValueError):
            count = len(v.get("log") or []) if isinstance(v.get("log"), list) else 0
        log = []
        if isinstance(v.get("log"), list):
            for item in v["log"][-20:]:
                if isinstance(item, dict):
                    room = str(item.get("room") or "").strip()[:60]
                    log.append({"room": room, "found": bool(item.get("found")), "at": int(item.get("at") or _now_ms())})
        out[key] = {"count": max(0, min(10, count)), "found": found_list, "log": log}
    return out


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
        "crimeType": None,
        "durationMs": MODE_CONFIG["classic"]["duration_ms"],
        "createdAt": now,
        "updatedAt": now,
        "startedAt": None,
        "endsAt": None,
        "endedAt": None,
        "event": None,
        "eventLog": [],
        "round": 0,
        "lastEventIndex": None,
        "difficulty": 2,
        "teamMode": False,
        "series": None,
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

        # If assignments are known, store a readable player name for host UI.
        try:
            assignments = state.get("assignments") if isinstance(state.get("assignments"), list) else []
            assignment = next((a for a in assignments if str(a.get("player")) == player_key), None)
            if isinstance(assignment, dict):
                pnames = state.setdefault("playerNames", {})
                if not str(pnames.get(player_key) or "").strip():
                    # Keep a stable fallback label; UI can resolve full role/card name from assignments.
                    pnames[player_key] = f"Игрок {player_number}"
                    changed = True
        except Exception:
            pass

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

                elif field == "roomNames":
                    value = normalize_room_names(value)
                elif field == "difficulty":
                    try:
                        value = int(value)
                    except Exception:
                        value = 2
                    value = max(1, min(3, value))
                elif field == "eventLog":
                    value = [e for e in value[-20:] if isinstance(e, dict)] if isinstance(value, list) else []
                elif field == "round":
                    try:
                        value = max(0, int(value))
                    except (TypeError, ValueError):
                        value = 0
                elif field in ("observersEnabled", "observerConnected", "teamMode"):
                    value = bool(value)
                elif field == "series":
                    value = value if isinstance(value, dict) else None
                elif field == "historical":
                    if not isinstance(value, dict):
                        value = None
                    else:
                        incoming_h = value
                        current_h = state.get("historical") if isinstance(state.get("historical"), dict) else {}
                        # allow explicit reset from host (new game/start)
                        is_reset = (
                            int(incoming_h.get("actionsUsed", 0) or 0) == 0
                            and not (incoming_h.get("revealedFacts") or [])
                            and not bool(incoming_h.get("final"))
                            and not bool(incoming_h.get("answersShown"))
                        )
                        if is_reset:
                            value = {
                                "actionsUsed": 0,
                                "revealedFacts": [],
                                "final": False,
                                "answersShown": False,
                                "log": incoming_h.get("log") if isinstance(incoming_h.get("log"), list) else [],
                            }
                        else:
                            try:
                                actions_used = max(0, int(incoming_h.get("actionsUsed", current_h.get("actionsUsed", 0)) or 0))
                            except (TypeError, ValueError):
                                actions_used = max(0, int(current_h.get("actionsUsed", 0) or 0))
                            try:
                                old_used = max(0, int(current_h.get("actionsUsed", 0) or 0))
                            except (TypeError, ValueError):
                                old_used = 0
                            if actions_used < old_used:
                                actions_used = old_used
                            revealed_set = []
                            for src in (current_h.get("revealedFacts"), incoming_h.get("revealedFacts")):
                                if not isinstance(src, list):
                                    continue
                                for v in src:
                                    try:
                                        n = int(v)
                                    except (TypeError, ValueError):
                                        continue
                                    if n >= 0 and n not in revealed_set:
                                        revealed_set.append(n)
                            value = {
                                **current_h,
                                "actionsUsed": actions_used,
                                "revealedFacts": revealed_set[-60:],
                                "final": bool(current_h.get("final")) or bool(incoming_h.get("final")),
                                "answersShown": bool(current_h.get("answersShown")) or bool(incoming_h.get("answersShown")),
                                "log": current_h.get("log") if isinstance(current_h.get("log"), list) else (incoming_h.get("log") if isinstance(incoming_h.get("log"), list) else []),
                            }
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
                # Guest/observer is not a game player and must not affect role roster.
                if state.get("observersEnabled"):
                    roster.add("guest")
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
            raw_player = str(player).strip().lower() if player is not None else ""
            if raw_player in ("guest", "observer", "0") or player == 0:
                player_key = "guest"
            else:
                try:
                    player_number = int(player)
                except (TypeError, ValueError):
                    return copy.deepcopy(state)
                player_key = str(player_number)
            incoming_statuses = incoming.get("statuses")
            if isinstance(incoming_statuses, dict):
                incoming_status = incoming_statuses.get(player_key)
                if incoming_status is None and player_key == "guest":
                    incoming_status = incoming_statuses.get("guest")
                if incoming_status in VALID_STATUSES:
                    current_status = (state.get("statuses") or {}).get(player_key)
                    if current_status == "done" and incoming_status != "done":
                        pass
                    else:
                        statuses = state.setdefault("statuses", {})
                        if statuses.get(player_key) != incoming_status:
                            statuses[player_key] = incoming_status
                            changed = True
                    if player_key == "guest":
                        state["observerConnected"] = incoming_status in ("connected", "playing")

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

            # Generic action log append - idempotent per (type, byPlayer), except search (max 2 attempts).
            if "detectiveAction" in incoming:
                action = normalize_detective_action(incoming.get("detectiveAction"))
                if action and action.get("byPlayer") == player_number:
                    log = normalize_action_log(state.get("actionLog"))
                    action_type = action.get("type")
                    if action_type == "search":
                        same_player_searches = [a for a in log if a.get("type") == "search" and a.get("byPlayer") == action.get("byPlayer")]
                        exists = any(
                            a.get("room") == action.get("room") and abs(int(a.get("at") or 0) - int(action.get("at") or 0)) < 5000
                            for a in same_player_searches
                        ) or len(same_player_searches) >= 2
                    else:
                        key = (action_type, action.get("byPlayer"))
                        exists = any((a.get("type"), a.get("byPlayer")) == key for a in log)
                    if not exists:
                        log.append(action)
                        state["actionLog"] = log
                        changed = True
                    # Backward compat: first kill/accuse fills legacy field
                    if action.get("type") in ("kill", "accuse", "accuse_thief") and state.get("detectiveAction") is None:
                        state["detectiveAction"] = action
                        changed = True

            # Player can publish own displayed name (character name)
            if "playerNames" in incoming and isinstance(incoming.get("playerNames"), dict):
                pnames = normalize_player_names(state.get("playerNames"))
                incoming_name = incoming["playerNames"].get(player_key)
                if isinstance(incoming_name, str) and incoming_name.strip():
                    clean = incoming_name.strip()[:80]
                    if pnames.get(player_key) != clean:
                        pnames[player_key] = clean
                        state["playerNames"] = pnames
                        changed = True

            # Player can publish cooperative historical-detective progress.
            if "historical" in incoming and isinstance(incoming.get("historical"), dict):
                h_in = incoming.get("historical") or {}
                h = state.get("historical") if isinstance(state.get("historical"), dict) else {}
                try:
                    actions_used = max(0, int(h_in.get("actionsUsed", h.get("actionsUsed", 0)) or 0))
                except (TypeError, ValueError):
                    actions_used = max(0, int(h.get("actionsUsed", 0) or 0))
                try:
                    old_used = max(0, int(h.get("actionsUsed", 0) or 0))
                except (TypeError, ValueError):
                    old_used = 0
                if actions_used < old_used:
                    actions_used = old_used
                revealed_set = []
                for src in (h.get("revealedFacts"), h_in.get("revealedFacts")):
                    if not isinstance(src, list):
                        continue
                    for v in src:
                        try:
                            n = int(v)
                        except (TypeError, ValueError):
                            continue
                        if n >= 0 and n not in revealed_set:
                            revealed_set.append(n)
                final = bool(h.get("final")) or bool(h_in.get("final"))
                answers_shown = bool(h.get("answersShown")) or bool(h_in.get("answersShown"))
                new_h = {
                    "actionsUsed": actions_used,
                    "revealedFacts": revealed_set[-60:],
                    "final": final,
                    "answersShown": answers_shown,
                    "log": h.get("log") if isinstance(h.get("log"), list) else [],
                }
                merged = dict(h)
                merged.update(new_h)
                if merged != h:
                    state["historical"] = merged
                    changed = True

            # Player can publish own investigation result (merge by player key)
            if "investigation" in incoming and isinstance(incoming.get("investigation"), dict):
                inv = normalize_investigation(state.get("investigation"))
                incoming_inv = incoming["investigation"].get(player_key)
                if isinstance(incoming_inv, dict):
                    norm = normalize_investigation({player_key: incoming_inv}).get(player_key)
                    if norm is not None and inv.get(player_key) != norm:
                        inv[player_key] = norm
                        state["investigation"] = inv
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
