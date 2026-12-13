from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Keyframe:
    t: int
    extent: dict[str, Any] | None = None
    scenario_id: str | None = None
    scenario_patch: dict[str, Any] = field(default_factory=dict)
    layer_visibility: dict[str, bool] = field(default_factory=dict)


@dataclass
class AnimationTimeline:
    timeline_id: str
    fps: int = 2
    keyframes: list[Keyframe] = field(default_factory=list)
    loop: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "timeline_id": self.timeline_id,
            "fps": self.fps,
            "loop": self.loop,
            "keyframes": [
                {
                    "t": k.t,
                    "extent": k.extent,
                    "scenario_id": k.scenario_id,
                    "scenario_patch": k.scenario_patch,
                    "layer_visibility": k.layer_visibility,
                }
                for k in self.keyframes
            ],
        }


def new_timeline_id() -> str:
    return str(uuid.uuid4())