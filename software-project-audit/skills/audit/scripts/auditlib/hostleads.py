"""Leads from the host step (.NET and JVM analyzers and vulnerable-package lookups), kept apart from scanner output.

`scan` and `test --run` both rebuild leads.json from scanner leads plus these, so neither erases the other's.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .models import Lead, RunRecord
from .paths import AuditPaths

HOST_TOOLS = {"dotnet": ("dotnet-analyzers", "dotnet-vulnerable"), "jvm": ("jvm-analyzers", "jvm-vulnerable")}
NOT_RUN = "host step not run: the developer did not agree to run project code, or test --run was not run"


def _path(paths: AuditPaths):
    return paths.raw / "host-leads.json"


def write(paths: AuditPaths, leads: list) -> None:
    paths.raw.mkdir(parents=True, exist_ok=True)
    _path(paths).write_text(json.dumps([lead.to_dict() for lead in leads], indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")


def load(paths: AuditPaths) -> list:
    try:
        data = json.loads(_path(paths).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [Lead(**d) for d in data if isinstance(d, dict)]


def missing_records(inventory: dict, runs: list) -> list:
    """`not_requested` records for host tools (.NET, JVM) that never ran, so the report never leaves them out."""
    have = {r.tool for r in runs}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for pkg in inventory.get("packages") or []:
        for tool in HOST_TOOLS.get(pkg.get("ecosystem"), ()):
            name = "%s:%s" % (tool, pkg["path"])
            if name not in have:
                out.append(RunRecord(name, None, [], now, 0.0, None, "not_requested", reason=NOT_RUN))
    return out
