"""Bidirectional Streamlit component that hosts the single-file game."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit.components.v1 as components

_FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"

_component = components.declare_component(
    "game_component",
    path=str(_FRONTEND_DIR),
)


def game_component(
    *,
    html: str,
    room: str,
    sender_role: str,
    sender_player: int | None,
    server_state: dict[str, Any] | None,
    server_rev: int,
    base_url: str = "",
    key: str,
):
    """Render the game and return the latest value sent by its bridge."""
    return _component(
        html=html,
        room=room,
        senderRole=sender_role,
        senderPlayer=sender_player,
        serverState=server_state,
        serverRev=server_rev,
        baseUrl=base_url,
        key=key,
    )
