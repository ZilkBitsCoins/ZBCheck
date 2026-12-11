"""Generate a self-contained, offline-capable HTML report."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.utils.i18n import Translator
from app.utils.sanitize import human_bytes


def _format_datetime(value: Any) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (ValueError, TypeError):
        return str(value)


class ReportGenerator:
    def __init__(self, templates_dir: Path, translator: Translator) -> None:
        self.translator = translator
        self.environment = Environment(
            loader=FileSystemLoader(str(templates_dir)),
            autoescape=select_autoescape(enabled_extensions=("html", "xml"), default=True),
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.environment.filters["datetime"] = _format_datetime
        self.environment.filters["bytes"] = human_bytes

    def render(self, report: dict[str, Any]) -> str:
        language = report.get("language") or "es"

        def t(key: str, **values: Any) -> str:
            return self.translator.translate(key, language=language, **values)

        def status_label(status: str) -> str:
            return t(f"status.{status}")

        def activation_label(status: str | None) -> str:
            return t(f"activation.status.{status or 'unknown'}")

        def service_class(status: str | None) -> str:
            normalized = (status or "").lower()
            if normalized == "running":
                return "state-ok"
            if normalized == "stopped":
                return "state-muted"
            if normalized in {"startpending", "stoppending", "pausependiente", "paused"}:
                return "state-warning"
            return "state-muted"

        template = self.environment.get_template("report.html")
        return template.render(
            report=report,
            t=t,
            status_label=status_label,
            activation_label=activation_label,
            service_class=service_class,
            html_lang=language,
        )
