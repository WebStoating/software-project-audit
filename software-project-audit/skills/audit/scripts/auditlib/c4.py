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
    elif not isinstance(model["scope"], str) or not re.search(r"[A-Za-z0-9]", model["scope"]):
        errors.append("model: scope must name the area the user chose (a letter or digit at least)")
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
    parents = {el.get("parent") for el in elements}
    for rel in model["relationships"]:
        who = "rel %s->%s" % (rel["from"], rel["to"])
        for end in (rel["from"], rel["to"]):
            if end not in by_id:
                errors.append("%s: %s is not an element" % (who, end))
            elif end in parents:
                errors.append("%s: %s is drawn as a boundary around its children; connect to one of its "
                              "children instead" % (who, end))
        if not rel["inferred"] and not rel["evidence"]:
            errors.append("%s: no evidence; cite a file or mark it inferred" % who)
        _check_evidence(project, rel["evidence"], who, errors)
    return errors


# --- rendering -------------------------------------------------------------------------------------

LEVEL_LABELS = {"context": "System Context", "container": "Container", "component": "Component", "code": "Code"}
_HEADERS = {"context": "C4Context", "container": "C4Container", "component": "C4Component"}
_MACROS = {
    "person": "Person", "system": "System", "container": "Container", "container_db": "ContainerDb",
    "container_queue": "ContainerQueue", "component": "Component", "component_db": "ComponentDb",
}
_BOUNDARIES = {"system": "System_Boundary", "container": "Container_Boundary"}
_DROP = re.compile(r"[`{}<>]")
_TITLE_DROP = re.compile(r"[;#]")
_CLASS_LABEL_DROP = re.compile(r"[:;]")


def slugify(scope: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", scope.lower()).strip("-")


def diagram_name(level: str, scope: Optional[str]) -> str:
    return "context" if level == "context" else "%s-%s" % (level, slugify(scope or ""))


def _text(s) -> str:
    s = _DROP.sub("", str(s or "").replace('"', "'"))
    return " ".join(s.split())


def _label(item: dict, key: str) -> str:
    text = _text(item[key])
    return text + " (inferred)" if item["inferred"] else text


def _element_line(el: dict) -> str:
    macro = _MACROS[el["kind"]] + ("_Ext" if el.get("external") else "")
    args = [el["id"], '"%s"' % _label(el, "name")]
    if el["kind"] not in ("person", "system"):
        args.append('"%s"' % _text(el.get("technology")))
    args.append('"%s"' % _text(el.get("description")))
    return "%s(%s)" % (macro, ", ".join(args))


def _c4_body(model: dict) -> list:
    elements = model["elements"]
    children = {}
    for el in elements:
        children.setdefault(el.get("parent"), []).append(el)
    lines = []

    def emit(el, depth):
        pad = "  " * depth
        kids = children.get(el["id"])
        if kids:
            lines.append('%s%s(%s, "%s") {' % (pad, _BOUNDARIES[el["kind"]], el["id"], _label(el, "name")))
            for kid in kids:
                emit(kid, depth + 1)
            lines.append(pad + "}")
        else:
            lines.append(pad + _element_line(el))

    for el in children.get(None, []):
        emit(el, 1)
    for rel in model["relationships"]:
        args = [rel["from"], rel["to"], '"%s"' % _label(rel, "label")]
        if rel.get("technology"):
            args.append('"%s"' % _text(rel["technology"]))
        lines.append("  Rel(%s)" % ", ".join(args))
    return lines


def _cid(element_id: str) -> str:
    """classDiagram id: prefixed so ids such as `note`, `style` or `class` are not read as keywords."""
    return "n_" + element_id


def _class_body(model: dict) -> list:
    lines = []
    for el in model["elements"]:
        lines.append('  class %s["%s"]' % (_cid(el["id"]), _label(el, "name")))
        if el["kind"] != "class":
            lines.append("  <<%s>> %s" % (el["kind"], _cid(el["id"])))
    for rel in model["relationships"]:
        label = " ".join(_CLASS_LABEL_DROP.sub(" ", _label(rel, "label")).split())
        lines.append("  %s --> %s : %s" % (_cid(rel["from"]), _cid(rel["to"]), label))
    return lines


def to_mermaid(model: dict) -> str:
    """Mermaid source for a validated model: C4 diagrams, or a class diagram at the code level."""
    if model["level"] == "code":
        head = ["---", "title: " + json.dumps(_text(model["title"]), ensure_ascii=False), "---", "classDiagram"]
        return "\n".join(head + _class_body(model))
    title = " ".join(_TITLE_DROP.sub("", _text(model["title"])).split())
    head = [_HEADERS[model["level"]], "  title " + title]
    return "\n".join(head + _c4_body(model))


def _evidence_cell(item: dict) -> str:
    if not item["evidence"]:
        return "inferred"
    text = ", ".join(item["evidence"])
    return text + " (inferred)" if item["inferred"] else text


def render_file(model: dict) -> str:
    """The Markdown file for one diagram: heading, scope line, Mermaid block and evidence tables."""
    from .render import md_table

    names = {el["id"]: _text(el["name"]) for el in model["elements"]}
    el_rows = [(names[el["id"]], el["kind"] + (" (external)" if el.get("external") else ""), _evidence_cell(el))
               for el in model["elements"]]
    rel_rows = [("%s → %s: %s" % (names.get(r["from"], r["from"]), names.get(r["to"], r["to"]), _text(r["label"])),
                 _evidence_cell(r)) for r in model["relationships"]]
    scope = model["scope"] if model["scope"] is not None else "whole system"
    parts = [
        "# %s" % _text(model["title"]),
        "Level: %s. Scope: %s. Elements marked (inferred) were not confirmed in code."
        % (LEVEL_LABELS[model["level"]], _text(scope)),
        "```mermaid\n%s\n```" % to_mermaid(model),
        "## Evidence",
        md_table(["Element", "Kind", "Evidence"], el_rows),
    ]
    if rel_rows:
        parts.append(md_table(["Relationship", "Evidence"], rel_rows))
    return "\n\n".join(parts) + "\n"


# --- files -----------------------------------------------------------------------------------------

class C4Error(Exception):
    """A problem that stops `audit.py c4` before validation (exit 2)."""


def model_path(paths, name: str) -> Path:
    return paths.audit / "diagrams" / "model" / (name + ".json")


def diagram_path(paths, name: str) -> Path:
    return paths.audit / "diagrams" / ("c4-%s.md" % name)


def _refuse_links(paths, target: Path) -> None:
    for p in (paths.audit, paths.audit / "diagrams", target):
        if p.is_symlink():
            raise C4Error("%s is a symbolic link; refusing to write through it" % p)


def draw(paths, level: str, scope: Optional[str]) -> list:
    """Validate the model for (level, scope) and write its diagram. Returns validation errors (nothing is
    written when there are any). Raises C4Error for a bad scope, a missing or unreadable model, or a link."""
    if level != "context" and not slugify(scope or ""):
        raise C4Error("scope must contain a letter or digit")
    name = diagram_name(level, scope)
    src, out = model_path(paths, name), diagram_path(paths, name)
    _refuse_links(paths, out)
    try:
        model = json.loads(src.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise C4Error("model not found: write it to %s" % src)
    except (OSError, ValueError) as e:
        raise C4Error("cannot read model %s: %s" % (src, e))
    errors = validate_model(model, paths.project, level, scope)
    if errors:
        return errors
    out.write_text(render_file(model), encoding="utf-8")
    return []


def list_diagrams(paths) -> list:
    """One tab-separated line per model: name, level, scope (or -), drawn or not drawn."""
    lines = []
    for src in sorted((paths.audit / "diagrams" / "model").glob("*.json")):
        try:
            model = json.loads(src.read_text(encoding="utf-8"))
            level, scope = model.get("level", "?"), model.get("scope")
        except (OSError, ValueError, AttributeError):
            level, scope = "?", None
        drawn = "drawn" if diagram_path(paths, src.stem).is_file() else "not drawn"
        lines.append("\t".join([src.stem, str(level), scope if isinstance(scope, str) else "-", drawn]))
    return lines


# --- audit-wide check (used by validate) -------------------------------------------------------------

def check_diagrams(paths) -> list:
    """Errors for every diagram model and Markdown file under audit/diagrams/, each prefixed 'diagrams: '."""
    errors = []
    base = paths.audit / "diagrams"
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
        errs = validate_model(model, paths.project, level, scope)
        if errs:
            errors += ["%s: %s" % (label, e) for e in errs]
            continue
        expected = diagram_name(level, scope)
        if src.stem != expected:
            errors.append("%s: a %s model for scope %r must be named %s.json" % (label, level, scope, expected))
            continue
        out = diagram_path(paths, src.stem)
        if not out.is_file():
            errors.append("diagrams: %s is missing; run audit.py c4 for %s" % (out.name, src.name))
        elif out.read_text(encoding="utf-8") != render_file(model):
            errors.append("diagrams: %s is stale or was edited; run audit.py c4 again for %s" % (out.name, src.name))
    for md in sorted(base.glob("c4-*.md")):
        if md.stem[len("c4-"):] not in names:
            errors.append("diagrams: %s has no model in diagrams/model/; remove it or write its model" % md.name)
    return errors
