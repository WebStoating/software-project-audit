"""C4 diagrams: validate an agent-written model and render it as Mermaid under audit/diagrams/."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from . import SKILL_ROOT
from .jsonschema_lite import validate as schema_errors

LEVELS = ("context", "container", "component", "code")
_DEPLOYABLES = ("person", "system", "container", "container_db", "container_queue")
KINDS = {
    "context": ("person", "system"),
    "container": _DEPLOYABLES,
    "component": _DEPLOYABLES + ("component", "component_db"),
    "code": ("class", "function", "module", "external"),
}
_PARENT_KINDS = ("system", "container")
_EVIDENCE = re.compile(r"^(?P<path>[^:]+)(:\d+(-\d+)?)?$")


def _schema() -> dict:
    return json.loads((SKILL_ROOT / "assets" / "c4-model.schema.json").read_text(encoding="utf-8"))


def _check_evidence(project: Path, entries: list, who: str, errors: list) -> None:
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


def validate_model(model: object, project: Path, level: str, scope: Optional[str]) -> list:
    """Errors for a C4 model, as one string each; empty when the model can be drawn."""
    errors = ["model: %s" % e for e in schema_errors(model, _schema())]
    if errors:
        return errors
    if model["level"] != level:
        errors.append("model: level is %r but %r was requested" % (model["level"], level))
    if level == "context":
        if model["scope"] is not None:
            errors.append("model: scope must be null for the context level (it covers the whole system)")
    elif model["scope"] != scope:
        errors.append("model: scope is %r but %r was requested" % (model["scope"], scope))

    elements = model["elements"]
    by_id = {}
    for el in elements:
        if el["id"] in by_id:
            errors.append("%s: duplicate element id" % el["id"])
        by_id[el["id"]] = el
    allowed = KINDS.get(level, ())
    for el in elements:
        who = el["id"]
        if el["kind"] not in allowed:
            errors.append("%s: kind %r is not allowed at the %s level (allowed: %s)"
                          % (who, el["kind"], level, ", ".join(allowed)))
        parent = el.get("parent")
        if parent is not None:
            if parent not in by_id:
                errors.append("%s: parent %s is not an element" % (who, parent))
            elif by_id[parent]["kind"] not in _PARENT_KINDS:
                errors.append("%s: parent %s must be a system or container" % (who, parent))
        if not el["inferred"] and not el["evidence"]:
            errors.append("%s: no evidence; cite a file or mark it inferred" % who)
        _check_evidence(project, el["evidence"], who, errors)
    for el in elements:
        seen = {el["id"]}
        cur = el.get("parent")
        while cur in by_id:
            if cur in seen:
                errors.append("%s: parent cycle" % el["id"])
                break
            seen.add(cur)
            cur = by_id[cur].get("parent")
    for rel in model["relationships"]:
        who = "rel %s->%s" % (rel["from"], rel["to"])
        for end in (rel["from"], rel["to"]):
            if end not in by_id:
                errors.append("%s: %s is not an element" % (who, end))
        if not rel["inferred"] and not rel["evidence"]:
            errors.append("%s: no evidence; cite a file or mark it inferred" % who)
        _check_evidence(project, rel["evidence"], who, errors)
    return errors
