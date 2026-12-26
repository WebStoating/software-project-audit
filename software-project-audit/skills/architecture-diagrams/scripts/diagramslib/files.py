"""C4 and data diagram files under audit/diagrams/: draw, list and check."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from . import datamodel
from .model import diagram_name, render_file, slugify, validate_model

# --- files -----------------------------------------------------------------------------------------

class DiagramError(Exception):
    """A problem that stops `diagrams.py draw` before validation (exit 2)."""


def model_path(project: Path, name: str) -> Path:
    return Path(project) / "audit" / "diagrams" / "model" / (name + ".json")


def _is_data(name: str) -> bool:
    return name == "data" or name.startswith("data-")


def diagram_path(project: Path, name: str) -> Path:
    base = Path(project) / "audit" / "diagrams"
    return base / (name + ".md") if _is_data(name) else base / ("c4-%s.md" % name)


def _validate(model, project: Path, level, scope) -> list:
    if level == "data":
        return datamodel.validate_data_model(model, project, scope)
    return validate_model(model, project, level, scope)


def _render(model: dict) -> str:
    return datamodel.render_data_file(model) if model["level"] == "data" else render_file(model)


def _refuse_links(project: Path, target: Path) -> None:
    audit = Path(project) / "audit"
    for p in (audit, audit / "diagrams", target):
        if p.is_symlink():
            raise DiagramError("%s is a symbolic link; refusing to write through it" % p)


def draw(project: Path, level: str, scope: Optional[str]) -> list:
    """Validate the model for (level, scope) and write its diagram. Returns validation errors (nothing is
    written when there are any). Raises DiagramError for a bad scope, a missing or unreadable model, or a link."""
    needs_scope = level not in ("context", "data")
    if (needs_scope or scope is not None) and not slugify(scope or ""):
        raise DiagramError("scope must contain a letter or digit")
    name = diagram_name(level, scope)
    src, out = model_path(project, name), diagram_path(project, name)
    _refuse_links(project, out)
    try:
        model = json.loads(src.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DiagramError("model not found: write it to %s" % src)
    except (OSError, ValueError) as e:
        raise DiagramError("cannot read model %s: %s" % (src, e))
    errors = _validate(model, Path(project), level, scope)
    if errors:
        return errors
    out.write_text(_render(model), encoding="utf-8")
    return []


def list_diagrams(project: Path) -> list:
    """One tab-separated line per model: name, level, scope (or -), drawn or not drawn."""
    lines = []
    for src in sorted((Path(project) / "audit" / "diagrams" / "model").glob("*.json")):
        try:
            model = json.loads(src.read_text(encoding="utf-8"))
            level, scope = model.get("level", "?"), model.get("scope")
        except (OSError, ValueError, AttributeError):
            level, scope = "?", None
        drawn = "drawn" if diagram_path(project, src.stem).is_file() else "not drawn"
        lines.append("\t".join([src.stem, str(level), scope if isinstance(scope, str) else "-", drawn]))
    return lines


# --- check -------------------------------------------------------------

def check_diagrams(project: Path) -> list:
    """Errors for every diagram model and Markdown file under audit/diagrams/, each prefixed 'diagrams: '."""
    errors = []
    project = Path(project)
    base = project / "audit" / "diagrams"
    names = set()
    for src in sorted((base / "model").glob("*.json")):
        names.add(src.stem)
        label = "diagrams: model/%s" % src.name
        try:
            model = json.loads(src.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            errors.append("%s: cannot read: %s" % (label, e))
            continue
        if not isinstance(model, dict):
            errors.append("%s: must be a JSON object" % label)
            continue
        level, scope = model.get("level"), model.get("scope")
        errs = _validate(model, project, level, scope)
        if errs:
            errors += ["%s: %s" % (label, e) for e in errs]
            continue
        expected = diagram_name(level, scope)
        if src.stem != expected:
            errors.append("%s: a %s model for scope %r must be named %s.json" % (label, level, scope, expected))
            continue
        out = diagram_path(project, src.stem)
        if not out.is_file():
            errors.append("diagrams: %s is missing; run diagrams.py draw for %s" % (out.name, src.name))
        elif out.read_text(encoding="utf-8") != _render(model):
            errors.append("diagrams: %s is stale or was edited; run diagrams.py draw again for %s" % (out.name, src.name))
    drawn = [(md, md.stem[len("c4-"):]) for md in base.glob("c4-*.md")]
    drawn += [(md, md.stem) for md in base.glob("data*.md") if _is_data(md.stem)]
    for md, stem in sorted(drawn):
        if stem not in names:
            errors.append("diagrams: %s has no model in diagrams/model/; remove it or write its model" % md.name)
    return errors
