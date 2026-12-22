"""report status: the report skill only runs on a finished, valid audit."""
import json
import os
import time

import pytest

from helpers import make_valid_audit


def _render(paths):
    from auditlib import render

    errors = render.render_all(paths)
    return errors


@pytest.fixture
def finished(tmp_path):
    paths = make_valid_audit(tmp_path)
    narrative = paths.raw / "narrative"
    narrative.mkdir()
    for name in ["executive_summary", "architecture", "domain_assessments", "testing_confidence",
                 "conclusions", "remediation_notes", "open_questions"]:
        (narrative / (name + ".md")).write_text("Covers AUD-001.\n", encoding="utf-8")
    _render(paths)
    assert (paths.audit / "AUDIT_REPORT.md").is_file()
    return paths


def test_no_audit_folder_is_not_started(tmp_path):
    from reportlib.status import audit_status

    st = audit_status(tmp_path)
    assert st.state == "not_started"
    assert not st.complete


def test_audit_without_report_is_in_progress(tmp_path):
    from reportlib.status import audit_status

    paths = make_valid_audit(tmp_path)
    st = audit_status(paths.project)
    assert st.state == "in_progress"
    assert any("AUDIT_REPORT.md" in r for r in st.reasons)


def test_finished_audit_is_complete(finished):
    from reportlib.status import audit_status

    st = audit_status(finished.project)
    assert st.state == "complete", st.reasons
    assert st.complete


def test_missing_narrative_marker_is_in_progress(finished):
    from reportlib.status import audit_status

    report = finished.audit / "AUDIT_REPORT.md"
    report.write_text(report.read_text(encoding="utf-8") + "\n> ⚠ MISSING NARRATIVE: conclusions\n", encoding="utf-8")
    st = audit_status(finished.project)
    assert st.state == "in_progress"
    assert any("MISSING NARRATIVE" in r for r in st.reasons)


def test_artifact_changed_after_render_is_in_progress(finished):
    from reportlib.status import audit_status

    later = time.time() + 30
    ledger = finished.raw / "run-ledger.json"
    os.utime(ledger, (later, later))
    st = audit_status(finished.project)
    assert st.state == "in_progress"
    assert any("run-ledger.json" in r for r in st.reasons)


def test_report_outputs_do_not_make_the_audit_stale(finished):
    from reportlib.status import audit_status

    later = time.time() + 30
    out = finished.raw / "report"
    out.mkdir()
    (out / "content.json").write_text("{}", encoding="utf-8")
    pdf = finished.audit / "AUDIT_REPORT.pdf"
    pdf.write_bytes(b"%PDF")
    for p in (out / "content.json", pdf):
        os.utime(p, (later, later))
    assert audit_status(finished.project).state == "complete"


def test_invalid_artifacts_are_not_complete(finished):
    from reportlib.status import audit_status

    findings = json.loads((finished.audit / "FINDINGS.json").read_text(encoding="utf-8"))
    findings[0]["severity"] = "Severe"
    (finished.audit / "FINDINGS.json").write_text(json.dumps(findings), encoding="utf-8")
    report = finished.audit / "AUDIT_REPORT.md"
    later = time.time() + 30
    os.utime(report, (later, later))
    st = audit_status(finished.project)
    assert st.state == "in_progress"
    assert any("validate" in r for r in st.reasons)


def test_only_diagrams_is_not_started(tmp_path):
    from reportlib.status import audit_status

    (tmp_path / "audit" / "diagrams").mkdir(parents=True)
    (tmp_path / "audit" / "diagrams" / "c4-context.md").write_text("# x\n", encoding="utf-8")
    assert audit_status(tmp_path).state == "not_started"


def test_diagram_drawn_after_render_keeps_audit_complete(finished):
    from reportlib.status import audit_status

    later = time.time() + 30
    d = finished.audit / "diagrams" / "model"
    d.mkdir(parents=True)
    for f in (d / "context.json", finished.audit / "diagrams" / "c4-context.md"):
        f.write_text("{}\n", encoding="utf-8")
        os.utime(f, (later, later))
    st = audit_status(finished.project)
    assert st.state == "complete", st.reasons
