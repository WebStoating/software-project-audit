"""Is the audit in <project>/audit/ finished? Read-only: it never writes anything.

An audit is complete when the audit skill's Step 7 has run on valid artifacts and nothing changed since:
  - FINDINGS.json, AUDIT_COVERAGE.json, AUDIT_REPORT.md and REMEDIATION_PLAN.md exist;
  - the report has no MISSING NARRATIVE marker;
  - no audit file is newer than AUDIT_REPORT.md (a newer one means a step is running or was rerun);
  - no temporary coverage tools are left (a test run is in progress or was interrupted);
  - the audit skill's `validate` passes.
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import AUDIT_SKILL_ROOT

REQUIRED = ("FINDINGS.json", "AUDIT_COVERAGE.json", "AUDIT_REPORT.md", "REMEDIATION_PLAN.md")
# Written by the audit's render step or by this skill; they never make the audit stale.
OUTPUTS = {"AUDIT_REPORT.md", "REMEDIATION_PLAN.md", "AUDIT_REPORT.pdf"}
SKIP_DIRS = {"history", "report"}
# Not part of the audit: earlier runs, and diagrams from the architecture-diagrams skill, which may change at any time.
NOT_AUDIT = {"history", "diagrams"}
MTIME_SLACK_S = 2.0
VALIDATE_TIMEOUT = 300


@dataclass
class AuditStatus:
    state: str  # not_started | in_progress | complete
    reasons: list = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return self.state == "complete"


def _newer_files(audit: Path, than: float) -> list:
    newer = []
    for p in sorted(audit.rglob("*")):
        rel = p.relative_to(audit)
        if rel.parts[0] in NOT_AUDIT or (len(rel.parts) > 1 and rel.parts[:2] == ("raw", "report")):
            continue
        if p.is_file() and p.name not in OUTPUTS and p.stat().st_mtime > than + MTIME_SLACK_S:
            newer.append(str(rel))
    return newer


def _validate(project: Path) -> list:
    cli = AUDIT_SKILL_ROOT / "scripts" / "audit.py"
    if not cli.is_file():
        return ["the audit skill's validator was not found at %s" % cli]
    try:
        r = subprocess.run([sys.executable, str(cli), "validate", "--project", str(project)],
                           capture_output=True, text=True, timeout=VALIDATE_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        return ["audit validate could not run: %s" % exc]
    if r.returncode == 0:
        return []
    lines = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip()]
    return ["audit validate fails: %s" % ln for ln in lines[:10]] or ["audit validate fails"]


def audit_status(project: Path) -> AuditStatus:
    project = Path(project)
    audit = project / "audit"
    if not audit.is_dir() or not any(c.name not in NOT_AUDIT for c in audit.iterdir()):
        return AuditStatus("not_started", ["no audit found in %s" % audit])
    missing = [n for n in REQUIRED if not (audit / n).is_file()]
    if missing:
        return AuditStatus("in_progress", ["audit/%s is missing: the audit has not finished its report step" % n
                                           for n in missing])
    reasons = []
    report = audit / "AUDIT_REPORT.md"
    if "MISSING NARRATIVE" in report.read_text(encoding="utf-8", errors="replace"):
        reasons.append("audit/AUDIT_REPORT.md still has a MISSING NARRATIVE marker")
    if (audit / "raw" / ".tools").exists():
        reasons.append("audit/raw/.tools exists: a test run is in progress or was interrupted")
    for rel in _newer_files(audit, report.stat().st_mtime):
        reasons.append("audit/%s changed after AUDIT_REPORT.md was rendered" % rel)
    if reasons:
        return AuditStatus("in_progress", reasons)
    errors = _validate(project)
    if errors:
        return AuditStatus("in_progress", errors)
    return AuditStatus("complete", [])
