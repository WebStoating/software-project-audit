"""Data model: validation against the project and rendering as ER diagrams plus a data dictionary."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from . import SKILL_ROOT
from .common import check_evidence, evidence_cell, md_table, text
from .jsonschema_lite import validate as schema_errors

STORE_KINDS = ("relational", "document", "key_value", "graph", "search", "wide_column")
CARDINALITIES = ("exactly_one", "zero_or_one", "zero_or_many", "one_or_many")


def _schema() -> dict:
    return json.loads((SKILL_ROOT / "assets" / "data-model.schema.json").read_text(encoding="utf-8"))


def _needs_evidence(item: dict, who: str, project: Path, errors: list) -> None:
    if not item["inferred"] and not item["evidence"]:
        errors.append("%s: no evidence; cite a file or mark it inferred" % who)
    check_evidence(project, item["evidence"], who, errors)


def _check_fields(fields: list, who: str, project: Path, errors: list) -> None:
    seen = set()
    for f in fields:
        if f["name"] in seen:
            errors.append("%s: duplicate field %s" % (who, f["name"]))
        seen.add(f["name"])
        check_evidence(project, f.get("evidence", []), "%s.%s" % (who, f["name"]), errors)


def validate_data_model(model: object, project: Path, scope: Optional[str]) -> list:
    """Errors for a data model, one string each; empty when the model can be drawn."""
    errors = ["model: %s" % e for e in schema_errors(model, _schema())]
    if errors:
        return errors
    project = Path(project)
    if scope is None:
        if model["scope"] is not None:
            errors.append("model: scope must be null when every store is drawn (no --scope)")
    elif model["scope"] != scope:
        errors.append("model: scope is %r but %r was requested" % (model["scope"], scope))
    elif len(model["stores"]) != 1:
        errors.append("model: a data model scoped to one store must have exactly one store")

    ids = set()
    for item in model["stores"] + model["entities"]:
        if item["id"] in ids:
            errors.append("%s: duplicate id" % item["id"])
        ids.add(item["id"])
    stores = {s["id"]: s for s in model["stores"]}
    for s in model["stores"]:
        _needs_evidence(s, s["id"], project, errors)
    entities = {}
    for e in model["entities"]:
        who = e["id"]
        entities.setdefault(who, e)
        store = stores.get(e["store"])
        if store is None:
            errors.append("%s: store %s is not a store" % (who, e["store"]))
        elif store["kind"] != "key_value" and ("redis_type" in e or "ttl" in e):
            errors.append("%s: redis_type and ttl are only for key_value stores" % who)
        _check_fields(e["fields"], who, project, errors)
        _needs_evidence(e, who, project, errors)

    def kind_of(eid):
        store = stores.get(entities[eid]["store"])
        return store["kind"] if store else None

    for r in model["relationships"]:
        who = "rel %s->%s" % (r["from"], r["to"])
        ends = [end for end in (r["from"], r["to"]) if end in entities]
        for end in (r["from"], r["to"]):
            if end not in entities:
                errors.append("%s: %s is not an entity" % (who, end))
            elif kind_of(end) == "key_value":
                errors.append("%s: %s is in a key_value store; key patterns have no relationships" % (who, end))
        same = len(ends) == 2 and entities[ends[0]]["store"] == entities[ends[1]]["store"]
        if "fields" in r:
            if not (same and kind_of(ends[0]) == "graph"):
                errors.append("%s: fields are only for relationships inside one graph store" % who)
            else:
                _check_fields(r["fields"], who, project, errors)
        if r.get("embedded") and not (same and kind_of(ends[0]) == "document"):
            errors.append("%s: embedded is only for relationships inside one document store" % who)
        _needs_evidence(r, who, project, errors)
    return errors


# --- rendering -------------------------------------------------------------------------------------

_ER_KINDS = ("relational", "document", "search", "wide_column")
_FROM = dict(zip(CARDINALITIES, ("||", "|o", "}o", "}|")))
_TO = dict(zip(CARDINALITIES, ("||", "o|", "o{", "|{")))
_ER_BAD = re.compile(r"[^A-Za-z0-9_\-()\[\]]+")


def _er_word(s: str) -> str:
    out = _ER_BAD.sub("_", s)
    return out if re.match(r"[A-Za-z_]", out) else "_" + out


def _er_type(s: str) -> str:
    out = _ER_BAD.sub("_", s)
    return out if re.match(r"[A-Za-z]", out) else "t" + out


def _label(item: dict, key: str) -> str:
    t = " ".join(re.sub(r"[\[\]]", "", text(item[key])).split())
    return t + " (inferred)" if item["inferred"] else t


def _store_parts(model: dict, store_id: str):
    ents = [e for e in model["entities"] if e["store"] == store_id]
    ids = {e["id"] for e in ents}
    rels = [r for r in model["relationships"] if r["from"] in ids and r["to"] in ids]
    return ents, rels


def _er_lines(ents: list, rels: list) -> list:
    lines = ["erDiagram"]
    for e in ents:
        head = '  e_%s["%s"]' % (e["id"], _label(e, "name"))
        if not e["fields"]:
            lines.append(head)
            continue
        lines.append(head + " {")
        for f in e["fields"]:
            parts = [_er_type(f["type"]), _er_word(f["name"])]
            if f.get("keys"):
                parts.append(", ".join(f["keys"]))
            if text(f.get("description")):
                parts.append('"%s"' % text(f["description"]))
            lines.append("    " + " ".join(parts))
        lines.append("  }")
    for r in rels:
        label = _label(r, "label") + (" (embedded)" if r.get("embedded") else "")
        lines.append('  e_%s %s--%s e_%s : "%s"' % (r["from"], _FROM[r["from_cardinality"]],
                                                    _TO[r["to_cardinality"]], r["to"], label))
    return lines


def _graph_lines(ents: list, rels: list) -> list:
    lines = ["flowchart LR"]
    lines += ['  n_%s["%s"]' % (e["id"], _label(e, "name")) for e in ents]
    lines += ['  n_%s -->|"%s"| n_%s' % (r["from"], _label(r, "label"), r["to"]) for r in rels]
    return lines


def store_mermaid(model: dict, store_id: str) -> Optional[str]:
    """Mermaid source for one store, or None for key-value stores and stores with no entities."""
    store = next(s for s in model["stores"] if s["id"] == store_id)
    ents, rels = _store_parts(model, store_id)
    if not ents or store["kind"] == "key_value":
        return None
    if store["kind"] == "graph":
        return "\n".join(_graph_lines(ents, rels))
    return "\n".join(_er_lines(ents, rels))


_MD_SPECIAL = re.compile(r"([\\`*_<>\[\]])")


def _md(s) -> str:
    """Markdown-safe text: the original wording, with characters Markdown would interpret escaped."""
    return _MD_SPECIAL.sub(r"\\\1", "" if s is None else str(s))


def _line(s) -> str:
    """One-line Markdown text for headings and paragraphs: escaped, line breaks collapsed."""
    return _md(" ".join(str(s or "").split()))


def _name(item: dict) -> str:
    t = _line(item["name"])
    return t + " (inferred)" if item["inferred"] else t


def _ttl(e: dict) -> str:
    """`ttl: null` means no expiry was found; a missing `ttl` means it was not determined."""
    if "ttl" not in e:
        return "unknown"
    return _md(e["ttl"]) if e["ttl"] else "none"


def _yes_no(v) -> str:
    return "" if v is None else ("yes" if v else "no")


def _fields_table(fields: list) -> str:
    rows = [(_md(f["name"]), _md(f["type"]), ", ".join(f.get("keys", [])), _yes_no(f.get("nullable")),
             _md(f.get("default")), _md(f.get("description", "")),
             ", ".join(f.get("evidence", []))) for f in fields]
    return md_table(["Field", "Type", "Key", "Nullable", "Default", "Description", "Evidence"], rows)


def _props(fields: list) -> str:
    return ", ".join("%s: %s" % (_md(f["name"]), _md(f["type"])) for f in fields)


def _store_section(model: dict, store: dict, names: dict) -> list:
    kind = store["kind"] + (", " + _line(store["technology"]) if store.get("technology") else "")
    parts = ["## %s (%s)" % (_name(store), kind)]
    if store.get("description"):
        parts.append(_line(store["description"]))
    ents, rels = _store_parts(model, store["id"])
    if not ents:
        return parts + ["No entities found in code."]
    diagram = store_mermaid(model, store["id"])
    if diagram:
        parts.append("```mermaid\n%s\n```" % diagram)
    if store["kind"] == "key_value":
        parts.append(md_table(["Key pattern", "Type", "TTL", "Description", "Evidence"],
                              [(_md(e["name"]), e.get("redis_type", ""), _ttl(e),
                                _md(e.get("description", "")), evidence_cell(e)) for e in ents]))
        for e in ents:
            if e["fields"]:
                parts += ["### %s" % _name(e), _fields_table(e["fields"])]
        return parts
    for e in ents:
        parts.append("### %s" % _name(e))
        if e.get("description"):
            parts.append(_line(e["description"]))
        parts.append(_fields_table(e["fields"]) if e["fields"] else "No fields found in code.")
    if store["kind"] == "graph" and rels:
        parts.append(md_table(["Relationship", "From", "To", "Properties", "Evidence"],
                              [(_md(r["label"]), names[r["from"]], names[r["to"]], _props(r.get("fields", [])),
                                evidence_cell(r)) for r in rels]))
    return parts


def render_data_file(model: dict) -> str:
    """The Markdown file for a data model: stores, a diagram and data dictionary per store, evidence."""
    stores = {s["id"]: s for s in model["stores"]}
    names = {e["id"]: _line(e["name"]) for e in model["entities"]}
    store_of = {e["id"]: e["store"] for e in model["entities"]}
    scope = model["scope"] if model["scope"] is not None else "all stores"
    parts = [
        "# %s" % _line(model["title"]),
        "Level: Data. Scope: %s. Items marked (inferred) were not confirmed in code." % _line(scope),
        "## Stores",
        md_table(["Store", "Kind", "Technology", "Evidence"],
                 [(_name(s), s["kind"], _md(s.get("technology", "")), evidence_cell(s)) for s in model["stores"]]),
    ]
    for s in model["stores"]:
        parts += _store_section(model, s, names)
    cross = [r for r in model["relationships"] if store_of.get(r["from"]) != store_of.get(r["to"])]
    if cross:
        def end(eid):
            return "%s (%s)" % (names[eid], _line(stores[store_of[eid]]["name"]))
        parts += ["## Cross-store references",
                  md_table(["From", "To", "Label", "Evidence"],
                           [(end(r["from"]), end(r["to"]), _md(r["label"]), evidence_cell(r)) for r in cross])]
    items = [(_name(s), "store", evidence_cell(s)) for s in model["stores"]]
    items += [(_name(e), "entity in %s" % _line(stores[e["store"]]["name"]), evidence_cell(e))
              for e in model["entities"]]
    parts += ["## Evidence", md_table(["Item", "Kind", "Evidence"], items)]
    if model["relationships"]:
        parts.append(md_table(["Relationship", "Evidence"],
                              [("%s → %s: %s" % (names[r["from"]], names[r["to"]], _line(r["label"])),
                                evidence_cell(r)) for r in model["relationships"]]))
    return "\n\n".join(parts) + "\n"
