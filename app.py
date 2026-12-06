"""Streamlit wrapper for the single-file game "Зачарованные".

The game itself lives in ``index.html``. This module embeds it, keeps the room
state in a process-wide store (``game_store.py``) and exchanges messages with
the browser through the ``game_component`` custom component.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
import time

import streamlit as st


# --- КАСТОМНЫЙ ВЫВОД РЕЗУЛЬТАТОВ ---
def render_beautiful_results(final_assignments, final_statuses, winner, reason):
    st.markdown("""
    <style>
        .results-container {
            background: rgba(255,255,255,0.03);
            border: 1px solid rgba(255,255,255,0.1);
            border-radius: 12px;
            padding: 20px;
            margin-bottom: 20px;
            font-family: 'Inter', sans-serif;
        }
        .results-header {
            font-family: 'Playfair Display', serif;
            font-size: 24px;
            color: #fff;
            margin-bottom: 10px;
        }
        .results-winner {
            font-size: 18px;
            color: #e63946;
            margin-bottom: 20px;
            font-weight: bold;
        }
        .results-table {
            width: 100%;
            border-collapse: collapse;
            color: #ddd;
            font-size: 14px;
        }
        .results-table th {
            text-align: left;
            padding: 10px;
            border-bottom: 1px solid rgba(255,255,255,0.1);
            color: #aaa;
            font-size: 12px;
            text-transform: uppercase;
            letter-spacing: 1px;
        }
        .results-table td {
            padding: 12px 10px;
            border-bottom: 1px solid rgba(255,255,255,0.05);
        }
        .role-killer { color: #e63946; font-weight: bold; }
        .role-detective { color: #a8dadc; font-weight: bold; }
        .role-witness { color: #ccc; }
    </style>
    """, unsafe_allow_html=True)
    
    winner_text = "Убийца" if winner == "killer" else "Детектив" if winner == "detective" else "Игроки"
    
    html = f"""
    <div class="results-container">
        <div class="results-header">Результаты игры</div>
        <div class="results-winner">Победил: {winner_text} ({reason})</div>
        <table class="results-table">
            <thead>
                <tr>
                    <th>Игрок</th>
                    <th>Персонаж</th>
                    <th>Роль</th>
                    <th>Статус</th>
                </tr>
            </thead>
            <tbody>
    """
    
    for p_id in sorted(final_assignments.keys()):
        assignment = final_assignments[p_id]
        card = assignment.get("card", {})
        role = assignment.get("role", "unknown")
        status = final_statuses.get(p_id, "connected")
        
        name = card.get("name", f"Игрок {p_id}")
        
        if role == "enchanted" or role == "killer":
            role_display = '<span class="role-killer">Убийца</span>'
        elif role == "disperser" and card.get("isDetective"):
            role_display = '<span class="role-detective">Детектив</span>'
        else:
            role_display = '<span class="role-witness">Свидетель</span>'
            
        html += f"""
        <tr>
            <td>{p_id}</td>
            <td>{name}</td>
            <td>{role_display}</td>
            <td>{status}</td>
        </tr>
        """
        
    html += """
            </tbody>
        </table>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)

# --- ВЫЗОВ ФУНКЦИИ ---
# (Вставляем вызов там, где раньше был st.table)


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


def _is_detective_theme(state: dict | None) -> bool:
    return game_store.normalize_theme((state or {}).get("theme")).startswith("detective")


def _compute_outcome(state: dict | None) -> tuple[str, str]:
    """Return (reason, winner) for the current room state."""
    state = state or {}
    theme = game_store.normalize_theme(state.get("theme"))
    action = state.get("detectiveAction") or {}
    if theme.startswith("detective"):
        if action.get("type") == "accuse" and action.get("outcome") == "success":
            return "accusation", "detective"
        if action.get("type") == "kill" and action.get("outcome") == "success":
            return "kill", "killer"
        # timeout/manual with no successful detective accusation => killer survives
        return "timeout", "killer"

    assignments = state.get("assignments") or []
    statuses = state.get("statuses") or {}
    possessed = [a for a in assignments if a.get("role") == "enchanted"]
    dispersers = [a for a in assignments if a.get("role") != "enchanted"]
    done_dispersers = sum(1 for a in dispersers if statuses.get(str(a.get("player"))) == "done")
    # Simple heuristic: if at least half of dispersers completed, players win.
    if dispersers and done_dispersers >= max(1, (len(dispersers) + 1) // 2):
        return "tasks", "players"
    return "timeout", "possessed"


def _reason_label(reason: str | None) -> str:
    return {
        "accusation": "Детектив обвинил убийцу",
        "kill": "Убийца устранил детектива",
        "timeout": "Время вышло",
        "timer": "Время вышло",
        "tasks": "Задания выполнены",
        "manual": "Игра завершена ведущим",
    }.get(str(reason or ""), "Игра завершена")


def _winner_label(winner: str | None, theme: str | None = None) -> str:
    theme = game_store.normalize_theme(theme)
    if theme.startswith("detective"):
        return {
            "detective": "Победил детектив",
            "killer": "Победил убийца",
            "players": "Победили свидетели",
        }.get(str(winner or ""), "Победитель не определён")
    return {
        "players": "Победили игроки",
        "possessed": "Победили зачарованные",
        "killer": "Победил убийца",
        "detective": "Победил детектив",
    }.get(str(winner or ""), "Победитель не определён")


def _role_label(assignment: dict, theme: str) -> str:
    role = assignment.get("role")
    card = assignment.get("card")
    deck = []
    try:
        # lazy import-free mapping via names stored is not available; infer by role/card index only coarsely
        pass
    except Exception:
        pass
    if theme.startswith("detective"):
        if role == "enchanted":
            return "Убийца"
        # detective is card 0 in dispersers by our generation
        if role == "disperser" and int(card or -1) == 0:
            return "Детектив"
        return "Свидетель"
    return "Зачарованный" if role == "enchanted" else "Рассеиватель"


def _card_name(assignment: dict, theme: str) -> str:
    # We don't have card data in Python; show role+card index fallback.
    # The browser index.html has the full names and will show them; this is for the host panel.
    role = assignment.get("role")
    card = assignment.get("card")
    if theme.startswith("detective"):
        # common names for known scenarios
        names = {
            "detective": {
                ("enchanted", 0): "Мистер Рэтчет",
                ("disperser", 0): "Эркюль Пуаро",
                ("disperser", 1): "Полковник Арбэтнот",
                ("disperser", 2): "Мисс Марпл",
                ("disperser", 3): "Дворецкий",
                ("disperser", 4): "Графиня",
            },
            "detective_castle": {
                ("enchanted", 0): "Лорд Блэквуд (Убийца)",
                ("disperser", 0): "Инспектор Лейстрейд",
                ("disperser", 1): "Дворецкий",
                ("disperser", 2): "Племянница",
                ("disperser", 3): "Доктор",
                ("disperser", 4): "Горничная",
            },
        }
        name = names.get(theme, {}).get((role, int(card if card is not None else -1)))
        if name:
            return name
    return f"Карточка {card}" if card is not None else "—"


def host_panel_html(room: str, state: dict | None) -> str:
    if not room:
        return (
            '<div class="server-panel">'
            '<span class="server-tag is-waiting">Сервер</span>'
            "Комната ещё не создана — выберите режим и тему, нажмите «Получить QR-код»."
            "</div>"
        )
    if not state:
        return (
            '<div class="server-panel">'
            f"<strong>Комната {escape(room)}</strong>"
            '<span class="server-tag is-waiting">Ждёт данных</span>'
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
    ended = state.get("status") == "ended" or bool(state.get("endedAt"))
    if ended:
        game_status = "завершена"
    elif state.get("startedAt"):
        game_status = "идёт"
    else:
        game_status = "ожидание"
    result_html = ""
    if ended:
        result_html = (
            f"<span class=\"server-tag is-done\">{escape(_winner_label(state.get('winner'), theme))}</span>"
            f"<span>{escape(_reason_label(state.get('reason')))}</span>"
        )
    return (
        '<div class="server-panel">'
        f"<strong>Комната {escape(room)}</strong>"
        f'<span class="server-tag">Режим: {escape(mode_label)}</span>'
        f'<span class="server-tag">Тема: {escape(theme_label)}</span>'
        f'<span class="server-tag is-waiting">Игра: {game_status}</span>'
        f"<span>Подключились: <strong>{connected} / {total}</strong></span>"
        f'<span class="server-tag is-done">Выполнили: {done} / {total}</span>'
        f"{result_html}"
        "</div>"
    )


def render_host_results(state: dict) -> None:
    theme = game_store.normalize_theme(state.get("theme"))
    winner = _winner_label(state.get("winner"), theme)
    reason = _reason_label(state.get("reason"))
    st.markdown(f"### Результаты игры")
    st.markdown(f"**{winner}**  \n{reason}")

    assignments = state.get("assignments") or []
    statuses = state.get("statuses") or {}
    action = state.get("detectiveAction") or {}
    rows = []
    for a in assignments:
        player = a.get("player")
        status = statuses.get(str(player), "not_joined")
        status_label = {"playing": "в игре", "done": "выполнил", "not_joined": "не подключился"}.get(status, status)
        # mark detective action outcome
        if action and int(action.get("targetPlayer") or 0) == int(player or -1):
            if action.get("type") == "accuse":
                status_label = status_label + " / обвинён"
            elif action.get("type") == "kill":
                status_label = status_label + " / цель убийцы"
        rows.append({
            "Игрок": player,
            "Персонаж": _card_name(a, theme),
            "Роль": _role_label(a, theme),
            "Статус": status_label,
        })
    if rows:
        st.table(rows)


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

    # Auto-end by timer (host-side check in fragment).
    if (not is_player and state and state.get("assignments")
            and not state.get("endedAt") and state.get("status") != "ended"):
        ends_at = int(state.get("endsAt") or 0)
        if state.get("startedAt") and ends_at > 0 and int(time.time() * 1000) >= ends_at:
            reason, winner = _compute_outcome(state)
            # timer expiry requested as timeout/timer
            if reason not in ("accusation", "kill"):
                reason = "timeout"
            state = game_store.end_game(room, reason=reason, winner=winner) or state

    if not is_player:
        st.markdown(host_panel_html(room, state), unsafe_allow_html=True)

        if room and state and state.get("assignments"):
            ended = state.get("status") == "ended" or bool(state.get("endedAt"))
            if ended:
                render_host_results(state)
                if st.button("Новая игра", key="host_new_game", type="primary"):
                    game_store.reset_room(room)
                    st.session_state["host_room"] = ""
                    st.session_state["_game_html_sent"] = False
                    st.rerun()
            else:
                started = bool(state.get("startedAt"))
                c1, c2, c3 = st.columns([1, 1, 3])
                with c1:
                    if not started:
                        if st.button("Старт игры", key="host_start_game", type="primary"):
                            state = game_store.start_game(room) or state
                            st.rerun()
                    else:
                        st.caption("Игра уже запущена")
                with c2:
                    if st.button("Завершить игру", key="host_end_game"):
                        reason, winner = _compute_outcome(state)
                        action = state.get("detectiveAction") or {}
                        decisive = action.get("outcome") == "success" and action.get("type") in ("accuse", "kill")
                        if decisive:
                            reason = "accusation" if action.get("type") == "accuse" else "kill"
                        else:
                            if game_store.normalize_theme(state.get("theme")).startswith("detective"):
                                reason = "timer"
                                winner = "killer"
                            else:
                                reason = "manual"
                        state = game_store.end_game(room, reason=reason, winner=winner) or state
                        st.rerun()
                with c3:
                    st.caption("Старт переведёт игроков из лобби в игру. Завершение зафиксирует результат и покажет роли.")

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
