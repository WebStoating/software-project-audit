"""Facts computed from a finished audit. Every number in the PDF comes from here, never from the agent."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from . import AUDIT_SKILL_ROOT

SEVERITIES = ("Critical", "High", "Medium", "Low", "Info")
PRIORITIES = ("P0", "P1", "P2", "P3")
OUTCOMES = ("verified_fail", "needs_verification", "not_reviewed", "verified_pass", "reviewed_no_issue",
            "not_applicable")
DOMAIN_NAMES = {
    "D01": "Architecture and design",
    "D02": "Code quality and maintainability",
    "D03": "Security and privacy",
    "D04": "Dependencies and supply chain",
    "D05": "Data architecture and integrity",
    "D06": "Testing and quality assurance",
    "D07": "CI/CD and developer experience",
    "D08": "Infrastructure and configuration",
    "D09": "Observability and operations",
    "D10": "Performance and resilience",
    "D11": "Documentation and readiness",
}
# Finding "domain" values (methodology names) -> domain id, and the short label the PDF uses.
DOMAIN_IDS = {
    "Architecture and design": "D01", "Code quality and maintainability": "D02",
    "Security and privacy": "D03", "Dependencies and software supply chain": "D04",
    "Data architecture and integrity": "D05", "Testing and quality assurance": "D06",
    "CI/CD and developer experience": "D07", "Infrastructure and configuration": "D08",
    "Observability and operations": "D09", "Performance, scalability, and resilience": "D10",
    "Documentation and engineering readiness": "D11",
}
DOMAIN_SHORT = {name: DOMAIN_NAMES[did] for name, did in DOMAIN_IDS.items()}
BAD_TOOL_STATES = ("failed", "partial", "unavailable", "blocked_by_permissions")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _standard_names() -> dict:
    data = _read(AUDIT_SKILL_ROOT / "assets" / "standards.json", {})
    names = {}
    for block in data.values():
        if isinstance(block, dict):
            for item in block.get("items", []):
                names[item["id"]] = item.get("name", "")
    return names


def _audit_date(ctx: dict, runs: list) -> date:
    for raw in [ctx.get("date")] + [r.get("started_at") for r in runs]:
        if raw:
            try:
                return date.fromisoformat(str(raw)[:10])
            except ValueError:
                continue
    return date.today()


def _tests(ctx: dict, results: dict) -> dict:
    declined = ctx.get("test_run_consent") is not True
    packages = []
    for r in results.get("results", []):
        if not r.get("tests_planned", True):  # a .NET build-only package: listed under skipped instead
            continue
        counts = r.get("counts") or {}
        cov = r.get("coverage") or {}
        packages.append({"path": r.get("package_path", "."), "status": r.get("status", "failed"),
                         "passed": counts.get("passed", 0), "failed": counts.get("failed", 0),
                         "errors": counts.get("errors", 0), "skipped": counts.get("skipped", 0),
                         "line_pct": cov.get("line_pct"), "branch_pct": cov.get("branch_pct")})
    skipped = [{"path": s.get("package_path", s.get("path", "?")), "reason": s.get("reason", "")}
               for s in results.get("skipped", [])]
    totals = {k: sum(p[k] for p in packages) for k in ("passed", "failed", "errors", "skipped")}
    lines = [p["line_pct"] for p in packages if p["line_pct"] is not None]
    return {"declined": declined, "ran": bool(packages), "packages": packages, "skipped": skipped,
            "totals": totals, "line_pct": round(sum(lines) / len(lines), 1) if lines else None}


def load_facts(project: Path) -> dict:
    project = Path(project).resolve()
    audit = project / "audit"
    raw = audit / "raw"
    findings = sorted(_read(audit / "FINDINGS.json", []), key=lambda f: f["id"])
    cov = _read(audit / "AUDIT_COVERAGE.json", {})
    ctx = _read(raw / "context.json", {})
    inventory = _read(raw / "inventory.json", {})
    runs = _read(raw / "run-ledger.json", [])
    names = _standard_names()

    by_domain_name = {}
    for f in findings:
        by_domain_name[f["domain"]] = by_domain_name.get(f["domain"], 0) + 1
    findings_per_domain = {DOMAIN_IDS.get(k, k): v for k, v in by_domain_name.items()}

    domains = []
    check_totals = {o: 0 for o in OUTCOMES}
    for d in sorted(cov.get("domains", []), key=lambda d: d["id"]):
        counts = {o: 0 for o in OUTCOMES}
        for c in d.get("checks", []):
            counts[c["outcome"]] = counts.get(c["outcome"], 0) + 1
            check_totals[c["outcome"]] = check_totals.get(c["outcome"], 0) + 1
        domains.append({"id": d["id"], "name": DOMAIN_NAMES.get(d["id"], d["id"]),
                        "applicable": d.get("applicable", True), "maturity": d.get("maturity", "Not verified"),
                        "counts": counts, "total": sum(counts.values()),
                        "findings": findings_per_domain.get(d["id"], 0)})
    total_checks = sum(check_totals.values())
    assessed = total_checks - check_totals["not_reviewed"] - check_totals["not_applicable"]

    std = cov.get("standards", {})
    owasp = [{"id": o["id"], "name": names.get(o["id"], ""), "outcome": o["outcome"],
              "findings": o.get("findings", [])} for o in std.get("owasp", [])]
    cwe_counts = {o: 0 for o in OUTCOMES}
    cwe_fail = []
    for c in std.get("cwe", []):
        cwe_counts[c["outcome"]] = cwe_counts.get(c["outcome"], 0) + 1
        if c["outcome"] == "verified_fail":
            cwe_fail.append({"id": c["id"], "name": names.get(c["id"], ""), "findings": c.get("findings", [])})

    tools = [{"tool": r["tool"], "status": r["status"], "reason": r.get("reason") or "", "version": r.get("version")}
             for r in runs if not r["tool"].startswith("tests:")]
    usable = [t for t in tools if t["status"] == "completed"]
    failed = [t for t in tools if t["status"] in BAD_TOOL_STATES]
    tests = _tests(ctx, _read(raw / "test-results.json", {}))

    limits = ["Repository review: no running system was tested and no finding was exploited."]
    if tests["declined"]:
        limits.append("Unit tests were not run, at the developer's request; testing was assessed from source.")
    elif not tests["ran"]:
        limits.append("Unit tests could not be run; testing was assessed from source.")
    if failed:
        limits.append("No usable results from: %s." % ", ".join(t["tool"] for t in failed))
    if check_totals["not_reviewed"]:
        limits.append("%d checks were not reviewed." % check_totals["not_reviewed"])
    if inventory.get("unsupported_stacks"):
        limits.append("Out of scope (unsupported stacks): %s." % ", ".join(inventory["unsupported_stacks"]))

    d = _audit_date(ctx, runs)
    return {
        "project_name": project.name,
        "date": d.isoformat(),
        "date_label": "%s %d" % (MONTHS[d.month - 1], d.year),
        "context": {k: ctx.get(k) for k in ("goal", "stage", "data_sensitivity", "critical_workflows",
                                            "agent", "model_provider", "assumptions")},
        "stacks": inventory.get("stacks", []),
        "findings": findings,
        "severity_counts": {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITIES},
        "priority_counts": {p: sum(1 for f in findings if f.get("priority") == p) for p in PRIORITIES},
        "readiness": cov.get("readiness", {}),
        "domains": domains,
        "checks": {"total": total_checks, "assessed": assessed, "by_outcome": check_totals},
        "workflows": cov.get("workflows", []),
        "owasp": owasp,
        "cwe": {"total": sum(cwe_counts.values()), "by_outcome": cwe_counts, "failing": cwe_fail},
        "tools": tools,
        "tools_usable": len(usable),
        "tools_failed": [t["tool"] for t in failed],
        "tests": tests,
        "limits": limits,
    }
