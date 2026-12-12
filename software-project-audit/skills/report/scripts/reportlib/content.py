"""Validate the agent-written report content against the schema and the validated audit."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import ASSETS_DIR
from .jsonschema_lite import validate

SCHEMA = ASSETS_DIR / "content.schema.json"
AUD = re.compile(r"\bAUD-\d{3}\b")
# Blocker cards beyond this are allowed only when the audit has more P0 findings, each of which needs a card.
MAX_BLOCKERS = 12


def _strings(value, ptr=""):
    if isinstance(value, str):
        yield ptr or "/", value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, "%s/%s" % (ptr, k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _strings(v, "%s/%d" % (ptr, i))


def load_content(path: Path):
    """(content, errors). content is None when the file is missing or not JSON."""
    path = Path(path)
    if not path.is_file():
        return None, ["%s is missing: write the report content first" % path]
    try:
        return json.loads(path.read_text(encoding="utf-8")), []
    except ValueError as exc:
        return None, ["%s is not valid JSON: %s" % (path, exc)]


def check_content(content, facts: dict) -> list:
    errors = validate(content, json.loads(SCHEMA.read_text(encoding="utf-8")))
    if errors or not isinstance(content, dict):
        return errors
    findings = {f["id"]: f for f in facts["findings"]}

    for where, text in _strings(content):
        for fid in sorted(set(AUD.findall(text)) - set(findings)):
            errors.append("%s: cites %s, which is not in FINDINGS.json" % (where, fid))

    blockers = [b["finding"] for b in content.get("blockers", [])]
    for i, fid in enumerate(blockers):
        f = findings.get(fid)
        if f is not None and f.get("priority") not in ("P0", "P1"):
            errors.append("/blockers/%d: %s is %s; blockers must be P0 or P1 findings"
                          % (i, fid, f.get("priority", "unprioritised")))
    p0_count = sum(1 for f in findings.values() if f.get("priority") == "P0")
    limit = max(MAX_BLOCKERS, p0_count)
    if len(blockers) > limit:
        errors.append("/blockers: %d cards; at most %d allowed (%d, or one per P0 finding when there are more): "
                      "keep every P0 and drop the least important P1 cards" % (len(blockers), limit, MAX_BLOCKERS))
    for fid in sorted({x for x in blockers if blockers.count(x) > 1}):
        errors.append("/blockers: %s appears more than once" % fid)
    for fid, f in sorted(findings.items()):
        if f.get("priority") == "P0" and fid not in blockers:
            errors.append("/blockers: P0 finding %s must have a blocker card" % fid)
    if not blockers and any(f.get("priority") in ("P0", "P1") for f in findings.values()):
        errors.append("/blockers: the audit has P0/P1 findings; describe the most important ones")

    known = {w["name"] for w in facts["workflows"]}
    for i, w in enumerate(content.get("workflows", [])):
        if w["name"] not in known:
            errors.append("/workflows/%d: %r is not a workflow in AUDIT_COVERAGE.json (known: %s)"
                          % (i, w["name"], ", ".join(sorted(known)) or "none"))
    return errors
