"""Parsers for test-result and coverage files produced by the test run.

Inputs come from the audited project's own test run, so they are untrusted: sizes are capped and
XML with entity declarations is rejected.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_BYTES = 50_000_000


def _read(path) -> bytes:
    p = Path(path)
    if p.stat().st_size > MAX_BYTES:
        raise ValueError("%s is larger than %d bytes" % (p.name, MAX_BYTES))
    return p.read_bytes()


def _json(path) -> dict:
    data = json.loads(_read(path).decode("utf-8", errors="replace"))
    if not isinstance(data, dict):
        raise ValueError("%s: expected a JSON object" % Path(path).name)
    return data


# A DOCTYPE that only names an external DTD (JaCoCo writes one) is allowed; it is never fetched or
# resolved. An internal subset ([...]) or any entity declaration is rejected.
_EXTERNAL_DOCTYPE = re.compile(
    rb'<!DOCTYPE\s+[A-Za-z_][\w.\-]*\s+(?:PUBLIC\s+"[^"\[\]<>]*"\s+"[^"\[\]<>]*"|SYSTEM\s+"[^"\[\]<>]*")\s*>')


def _checked(raw: bytes, path) -> bytes:
    if b"<!ENTITY" in raw:
        raise ValueError("%s: DTD/entity declarations are not accepted" % Path(path).name)
    if b"<!DOCTYPE" in raw:
        stripped, n = _EXTERNAL_DOCTYPE.subn(b"", raw, count=1)
        if n != 1 or b"<!DOCTYPE" in stripped:
            raise ValueError("%s: DTD/entity declarations are not accepted" % Path(path).name)
        raw = stripped
    return raw


def parse_junit(path) -> dict:
    root = ET.fromstring(_checked(_read(path), path))
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    for case in root.iter("testcase"):
        tags = {child.tag for child in case}
        if "error" in tags:
            counts["errors"] += 1
        elif "failure" in tags:
            counts["failed"] += 1
        elif "skipped" in tags:
            counts["skipped"] += 1
        else:
            counts["passed"] += 1
    return counts


def parse_jest_json(path) -> dict:
    data = _json(path)
    suite_errors = sum(1 for s in data.get("testResults", [])
                       if s.get("status") == "failed" and not s.get("assertionResults"))
    return {"passed": int(data.get("numPassedTests", 0)),
            "failed": int(data.get("numFailedTests", 0)),
            "skipped": int(data.get("numPendingTests", 0)) + int(data.get("numTodoTests", 0)),
            "errors": suite_errors}


def _pct(covered, total) -> float:
    return round(covered / total * 100.0, 2) if total else 0.0


def parse_coveragepy(path) -> dict:
    data = _json(path)
    totals = data["totals"]
    branches = totals.get("num_branches") or 0
    return {"line_pct": _pct(totals["covered_lines"], totals["num_statements"]),
            "branch_pct": _pct(totals.get("covered_branches", 0), branches) if branches else None,
            "files": len(data.get("files", {}))}


def _istanbul_pct(entry) -> float:
    pct = entry.get("pct")
    if isinstance(pct, bool) or not isinstance(pct, (int, float)):
        raise ValueError("coverage percentage is not numeric: %r" % (pct,))
    return float(pct)


def parse_istanbul_summary(path) -> dict:
    data = _json(path)
    total = data["total"]
    branches = total.get("branches", {})
    return {"line_pct": _istanbul_pct(total["lines"]),
            "branch_pct": _istanbul_pct(branches) if branches.get("total") else None,
            "files": len(data) - 1}


def parse_junit_many(paths: list) -> dict:
    """Test counts summed over the JUnit XML files of one run (one per Surefire or Gradle test class)."""
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    for path in paths:
        for key, value in parse_junit(path).items():
            counts[key] += value
    return counts


def _xml_root(path):
    root = ET.fromstring(_checked(_read(path), path))
    for el in root.iter():  # TRX uses the TeamTest namespace
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


_TRX_OUTCOME = {"passed": "passed", "failed": "failed", "notexecuted": "skipped", "inconclusive": "skipped",
                "error": "errors", "timeout": "errors", "aborted": "errors"}


def parse_trx(paths: list) -> dict:
    """Test counts summed over the TRX files of one `dotnet test` run."""
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    for path in paths:
        for res in _xml_root(path).iter("UnitTestResult"):
            counts[_TRX_OUTCOME.get((res.get("outcome") or "").lower(), "errors")] += 1
    return counts


def _int_attr(el, name) -> int:
    value = el.get(name)
    if value is None or not value.strip().isdigit():
        raise ValueError("cobertura %s is not a whole number: %r" % (name, value))
    return int(value)


def parse_cobertura(paths: list) -> dict:
    """Line/branch coverage over several Cobertura files: summed counts, never averaged rates."""
    lines = valid = branches = branches_valid = 0
    files = set()
    for path in paths:
        root = _xml_root(path)
        lines += _int_attr(root, "lines-covered")
        valid += _int_attr(root, "lines-valid")
        if root.get("branches-valid") is not None:
            branches += _int_attr(root, "branches-covered")
            branches_valid += _int_attr(root, "branches-valid")
        files.update(c.get("filename") for c in root.iter("class") if c.get("filename"))
    return {"line_pct": _pct(lines, valid), "branch_pct": _pct(branches, branches_valid) if branches_valid else None,
            "files": len(files)}


def parse_jacoco(paths: list) -> dict:
    """Line/branch coverage over JaCoCo XML reports: the report-level counters summed, never averaged."""
    lines = valid = branches = branches_valid = 0
    files = set()
    for path in paths:
        root = _xml_root(path)
        if root.tag != "report":
            raise ValueError("%s: not a JaCoCo report" % Path(path).name)
        for counter in root.findall("counter"):
            missed, covered = _int_attr(counter, "missed"), _int_attr(counter, "covered")
            if counter.get("type") == "LINE":
                lines += covered
                valid += missed + covered
            elif counter.get("type") == "BRANCH":
                branches += covered
                branches_valid += missed + covered
        for pkg in root.iter("package"):
            files.update("%s/%s" % (pkg.get("name"), sf.get("name")) for sf in pkg.findall("sourcefile"))
    return {"line_pct": _pct(lines, valid), "branch_pct": _pct(branches, branches_valid) if branches_valid else None,
            "files": len(files)}
