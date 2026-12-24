from pathlib import Path

import pytest

from auditlib import coverage_parse as cp

DATA = Path(__file__).resolve().parent / "data" / "test-output"


def test_parse_pytest_junit():
    assert cp.parse_junit(DATA / "pytest-junit.xml") == {"passed": 2, "failed": 1, "skipped": 1, "errors": 1}


def test_parse_vitest_junit():
    assert cp.parse_junit(DATA / "vitest-junit.xml") == {"passed": 1, "failed": 1, "skipped": 1, "errors": 0}


def test_parse_junit_rejects_entity_declarations(tmp_path):
    bomb = tmp_path / "junit.xml"
    bomb.write_text('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><testsuite><testcase name="&a;"/></testsuite>')
    with pytest.raises(ValueError):
        cp.parse_junit(bomb)


def test_parse_jest_json():
    assert cp.parse_jest_json(DATA / "jest.json") == {"passed": 1, "failed": 1, "skipped": 2, "errors": 1}


def test_parse_coveragepy_with_branches():
    assert cp.parse_coveragepy(DATA / "coveragepy.json") == {"line_pct": pytest.approx(89.47, abs=0.01),
                                                              "branch_pct": 100.0, "files": 2}


def test_parse_coveragepy_without_branches():
    r = cp.parse_coveragepy(DATA / "coveragepy-nobranch.json")
    assert r == {"line_pct": 70.0, "branch_pct": None, "files": 6}
    assert isinstance(r["line_pct"], float)


def test_parse_istanbul_summary():
    assert cp.parse_istanbul_summary(DATA / "istanbul-summary.json") == {"line_pct": 33.33, "branch_pct": 33.33, "files": 3}


def test_parse_istanbul_unknown_pct_is_an_error(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"total": {"lines": {"total": 0, "covered": 0, "skipped": 0, "pct": "Unknown"}, "branches": {"total": 0, "covered": 0, "skipped": 0, "pct": "Unknown"}}}')
    with pytest.raises(ValueError):
        cp.parse_istanbul_summary(p)


def test_parse_trx_counts(tmp_path):
    assert cp.parse_trx([DATA / "dotnet.trx"]) == {"passed": 2, "failed": 0, "skipped": 0, "errors": 0}
    assert cp.parse_trx([DATA / "dotnet.trx", DATA / "dotnet.trx"])["passed"] == 4
    mixed = tmp_path / "mixed.trx"
    mixed.write_text('<TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><Results>'
                     '<UnitTestResult outcome="Passed"/><UnitTestResult outcome="Failed"/>'
                     '<UnitTestResult outcome="NotExecuted"/><UnitTestResult outcome="Inconclusive"/>'
                     '<UnitTestResult outcome="Timeout"/><UnitTestResult outcome="Error"/>'
                     '<UnitTestResult outcome="Aborted"/></Results></TestRun>')
    assert cp.parse_trx([mixed]) == {"passed": 1, "failed": 1, "skipped": 2, "errors": 3}


def test_parse_trx_rejects_doctype(tmp_path):
    bad = tmp_path / "bad.trx"
    bad.write_text('<!DOCTYPE x [<!ENTITY e "y">]><TestRun><Results/></TestRun>')
    with pytest.raises(ValueError):
        cp.parse_trx([bad])


def test_parse_cobertura_merges_by_sum(tmp_path):
    one = cp.parse_cobertura([DATA / "dotnet-coverage.cobertura.xml"])
    assert one == {"line_pct": round(3 / 44 * 100, 2), "branch_pct": None, "files": 4}
    second = tmp_path / "second.cobertura.xml"
    second.write_text('<coverage lines-covered="40" lines-valid="56" branches-covered="1" branches-valid="4">'
                      '<packages><package><classes><class filename="/x/Other.cs"/></classes></package>'
                      '</packages></coverage>')
    both = cp.parse_cobertura([DATA / "dotnet-coverage.cobertura.xml", second])
    assert both == {"line_pct": round(43 / 100 * 100, 2), "branch_pct": 25.0, "files": 5}


def test_parse_cobertura_rejects_doctype(tmp_path):
    bad = tmp_path / "bad.xml"
    bad.write_text('<!DOCTYPE c><coverage lines-covered="1" lines-valid="1"/>')
    with pytest.raises(ValueError):
        cp.parse_cobertura([bad])


# ---- JVM ------------------------------------------------------------------------------------------
def test_jacoco_xml_with_doctype_parses():
    # JaCoCo 0.8.16 writes <!DOCTYPE report PUBLIC "-//JACOCO//DTD Report 1.1//EN" "report.dtd">
    assert b"<!DOCTYPE report PUBLIC" in (DATA / "jvm-jacoco.xml").read_bytes()
    result = cp.parse_jacoco([DATA / "jvm-jacoco.xml"])
    assert result == {"line_pct": cp._pct(4, 36), "branch_pct": 100.0, "files": 6}


def test_doctype_with_internal_subset_rejected(tmp_path):
    bad = tmp_path / "j.xml"
    bad.write_text('<?xml version="1.0"?><!DOCTYPE report SYSTEM "r.dtd" [<!ELEMENT report ANY>]><report/>')
    with pytest.raises(ValueError):
        cp.parse_jacoco([bad])
    bad.write_text('<!DOCTYPE testsuite><testsuite/>')
    with pytest.raises(ValueError):
        cp.parse_junit(bad)


def test_entity_still_rejected(tmp_path):
    bad = tmp_path / "j.xml"
    bad.write_text('<!DOCTYPE r PUBLIC "a" "b"><!ENTITY x "y"><report/>')
    with pytest.raises(ValueError):
        cp.parse_jacoco([bad])


def _jacoco(path, name, line, branch=None):
    counters = '<counter type="LINE" missed="%d" covered="%d"/>' % line
    if branch:
        counters += '<counter type="BRANCH" missed="%d" covered="%d"/>' % branch
    path.write_text('<?xml version="1.0"?><!DOCTYPE report PUBLIC "-//JACOCO//DTD Report 1.1//EN" "report.dtd">'
                    '<report name="r"><package name="p"><sourcefile name="%s">%s</sourcefile>%s</package>%s</report>'
                    % (name, counters, counters, counters))
    return path


def test_jacoco_sums_counters_across_files(tmp_path):
    a = _jacoco(tmp_path / "a.xml", "A.java", (1, 3), (1, 1))
    b = _jacoco(tmp_path / "b.xml", "B.kt", (4, 2))
    assert cp.parse_jacoco([a, b]) == {"line_pct": cp._pct(5, 10), "branch_pct": 50.0, "files": 2}
    assert cp.parse_jacoco([b])["branch_pct"] is None


def test_junit_many_sums_modules(tmp_path):
    surefire = DATA / "jvm-surefire-TEST-PriceCalculatorTest.xml"
    assert cp.parse_junit(surefire) == {"passed": 2, "failed": 0, "skipped": 0, "errors": 0}
    assert cp.parse_junit_many([surefire, DATA / "vitest-junit.xml"]) == {"passed": 3, "failed": 1, "skipped": 1,
                                                                         "errors": 0}
    assert cp.parse_junit_many([]) == {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
