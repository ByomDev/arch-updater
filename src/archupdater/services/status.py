"""Estado persistido y salida para Waybar."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from ..models import UpdateItem
from .checker import Report

APP_DIR = "arch-updater"


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME")
    return Path(base) / APP_DIR if base else Path.home() / ".local" / "state" / APP_DIR


def counts(items) -> dict[str, int]:
    return {
        "total": len(items),
        "repo": sum(1 for item in items if item.kind == "repo"),
        "aur": sum(1 for item in items if item.kind == "aur"),
        "held": sum(1 for item in items if item.held),
    }


def report_to_dict(report: Report) -> dict:
    data = counts(report.items)
    return {
        "timestamp": int(report.generated_at),
        "datetime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(report.generated_at)),
        **data,
        "tools": report.tools,
        "errors": report.errors,
        "fatal": report.fatal,
        "updates": [item.to_dict() for item in report.items],
    }


def waybar_output(report: Report) -> dict:
    data = counts(report.items)
    if data["total"] == 0:
        text = "✓"
        css_class = "up-to-date"
        tooltip = "Sistema actualizado"
    else:
        text = f" {data['total']} "
        css_class = "has-updates"
        lines = [f"{item.name}  {item.current} → {item.new}  [{item.source}]" for item in report.items[:15]]
        if len(report.items) > 15:
            lines.append(f"… y {len(report.items) - 15} más")
        tooltip = (
            f"{data['total']} actualizaciones · {data['repo']} repos · {data['aur']} AUR"
            f" · {data['held']} en espera\n" + "\n".join(lines)
        )
    if report.errors:
        tooltip += "\n\nAvisos:\n" + "\n".join(report.errors)
    return {"text": text, "tooltip": tooltip, "class": css_class, **data}


def write_status(report: Report, path: Path | str | None = None) -> Path:
    target = Path(path) if path else state_dir() / "status.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(report_to_dict(report), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, target)
    return target


def read_status(path: Path | str | None = None) -> Report | None:
    """Lee el último informe guardado en disco, o devuelve None si no existe."""
    target = Path(path) if path else state_dir() / "status.json"
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None

    items: list[UpdateItem] = []
    for entry in raw.get("updates", []):
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        kind = entry.get("kind")
        current = entry.get("current")
        new = entry.get("new")
        if not (name and kind and current and new):
            continue
        items.append(
            UpdateItem(
                name=str(name),
                kind=str(kind),
                repo=str(entry.get("repo") or ""),
                current=str(current),
                new=str(new),
                url=str(entry.get("url") or ""),
                description=str(entry.get("description") or ""),
                arch=str(entry.get("arch") or ""),
                size=int(entry.get("size") or 0),
                held=bool(entry.get("held", False)),
                votes=entry.get("votes"),
                popularity=entry.get("popularity"),
                out_of_date=bool(entry.get("out_of_date", False)),
            )
        )

    try:
        generated_at = float(raw.get("timestamp") or 0.0)
    except (TypeError, ValueError):
        generated_at = 0.0

    tools = raw.get("tools")
    errors = raw.get("errors")
    return Report(
        items=items,
        errors=[str(e) for e in errors] if isinstance(errors, list) else [],
        generated_at=generated_at or time.time(),
        tools=tools if isinstance(tools, dict) else {},
        fatal=bool(raw.get("fatal", False)),
    )
