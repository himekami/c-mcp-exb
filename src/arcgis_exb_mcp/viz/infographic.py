from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt

from arcgis_exb_mcp.errors import GuardrailViolation


def render_infographic(
    template: str,
    title: str,
    data_rows: list[dict[str, Any]],
    label_field: str,
    value_field: str,
    temp_dir: Path,
    max_file_mb: int,
) -> tuple[str, Path]:
    if not data_rows:
        raise GuardrailViolation("NO_DATA", "No aggregate rows for infographic.")

    artifact_id = str(uuid.uuid4())
    out_path = temp_dir / f"{artifact_id}.png"

    labels = [str(r.get(label_field, "")) for r in data_rows]
    values = [float(r.get(value_field, 0) or 0) for r in data_rows]

    fig, ax = plt.subplots(figsize=(8, 5))
    fig.suptitle(title)

    if template == "donut":
        ax.pie(values, labels=labels, autopct="%1.1f%%", pctdistance=0.85)
        centre_circle = plt.Circle((0, 0), 0.70, fc="white")
        fig.gca().add_artist(centre_circle)
    elif template == "time_series":
        ax.plot(range(len(values)), values, marker="o")
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=45, ha="right")
        ax.set_ylabel(value_field)
    elif template == "kpi_card":
        ax.axis("off")
        ax.text(0.5, 0.6, title, ha="center", fontsize=14)
        ax.text(0.5, 0.4, f"{values[0]:,.2f}", ha="center", fontsize=28)
        ax.text(0.5, 0.25, labels[0], ha="center", fontsize=12)
    else:
        ax.bar(labels, values)
        ax.set_ylabel(value_field)
        plt.xticks(rotation=45, ha="right")

    fig.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)

    size_mb = out_path.stat().st_size / (1024 * 1024)
    if size_mb > max_file_mb:
        out_path.unlink(missing_ok=True)
        raise GuardrailViolation("INFOGRAPHIC_TOO_LARGE", f"File {size_mb:.1f}MB exceeds limit.")

    return artifact_id, out_path