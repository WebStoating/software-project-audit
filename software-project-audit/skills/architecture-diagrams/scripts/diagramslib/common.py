"""Helpers shared by the C4 and data models: evidence checks, text cleaning, Markdown tables."""
from __future__ import annotations

import re
from pathlib import Path

_EVIDENCE = re.compile(r"^(?P<path>[^:]+)(:\d+(-\d+)?)?$")
_DROP = re.compile(r"[`{}<>]")


def check_evidence(project: Path, entries: list, who: str, errors: list) -> None:
    root = project.resolve()
    for raw in entries:
        m = _EVIDENCE.match(raw)
        if not m:
            errors.append("%s: evidence %r must be a path, optionally followed by :LINE or :START-END" % (who, raw))
            continue
        path = m.group("path")
        if Path(path).is_absolute() or re.match(r"^[A-Za-z]:[\\/]", path):
            errors.append("%s: evidence %s is absolute; use a path relative to the project" % (who, raw))
            continue
        target = (root / path).resolve()
        try:
            rel = target.relative_to(root)
        except ValueError:
            errors.append("%s: evidence %s points outside the project" % (who, raw))
            continue
        if rel.parts and rel.parts[0] == "audit":
            errors.append("%s: evidence %s points into audit/; cite the project's own files" % (who, raw))
            continue
        if not target.exists():
            errors.append("%s: evidence %s does not exist in the project" % (who, raw))


def slugify(scope: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", scope.lower()).strip("-")


def text(s) -> str:
    """One-line text safe inside a quoted Mermaid label."""
    s = _DROP.sub("", str(s or "").replace('"', "'"))
    return " ".join(s.split())


def _cell(value) -> str:
    t = "" if value is None else str(value)
    return t.replace("|", "\\|").replace("\r\n", "<br>").replace("\r", "<br>").replace("\n", "<br>")


def md_table(headers, rows) -> str:
    lines = ["| " + " | ".join(_cell(h) for h in headers) + " |",
             "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(c) for c in row) + " |")
    return "\n".join(lines)


def evidence_cell(item: dict) -> str:
    if not item["evidence"]:
        return "inferred"
    t = ", ".join(item["evidence"])
    return t + " (inferred)" if item["inferred"] else t
