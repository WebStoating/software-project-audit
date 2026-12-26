"""Data model: validation against the project and rendering as ER diagrams plus a data dictionary."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from . import SKILL_ROOT
from .common import check_evidence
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
