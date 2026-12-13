from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

ActionType = Literal[
    "extent",
    "filter",
    "select",
    "flash",
    "clear_selection",
    "show_popup",
    "apply_scenario",
    "animation_start",
    "animation_stop",
]


@dataclass
class MapActionCommand:
    command_id: str
    action_type: ActionType
    target: dict[str, str]
    payload: dict[str, Any] = field(default_factory=dict)
    delivered: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "action_type": self.action_type,
            "target": self.target,
            "payload": self.payload,
        }


def new_command_id() -> str:
    return str(uuid.uuid4())