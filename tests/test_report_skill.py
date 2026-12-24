"""The report skill: packaging rules, content validation, page building and the PDF build."""
import ast
import copy
import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest

from helpers import FORBIDDEN_TOOL_NAMES, PLUGIN_DIR, make_valid_audit, tree_hash

REPORT_DIR = PLUGIN_DIR / "skills" / "report"
CONTENT = Path(__file__).resolve().parent / "data" / "report-content.json"


def _frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m
    data = {}
    for line in m.group(1).splitlines():
        if line and not line.startswith((" ", "\t")) and ":" in line:
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip().strip('"')
    return data


def _content():
    return json.loads(CONTENT.read_text(encoding="utf-8"))


@pytest.fixture
def finished(tmp_path):
    """A complete, rendered audit (the valid-audit baseline after the audit's render step)."""
    from auditlib import render

    paths = make_valid_audit(tmp_path)
    narrative = paths.raw / "narrative"
    narrative.mkdir()
    for name in ["executive_summary", "architecture", "domain_assessments", "testing_confidence",
                 "conclusions", "remediation_notes", "open_questions"]:
        (narrative / (name + ".md")).write_text("Covers AUD-001.\n", encoding="utf-8")
    assert render.render_all(paths) == []
    return paths


@pytest.fixture
def facts(finished):
    from reportlib.facts import load_facts

    return load_facts(finished.project)


# --- packaging (AGENTS.md hard rules) ---

def test_frontmatter_and_limits():
    text = (REPORT_DIR / "SKILL.md").read_text(encoding="utf-8")
    fm = _frontmatter(text)
    assert fm["name"] == REPORT_DIR.name == "report"
    assert 0 < len(fm["description"]) <= 1024
    assert len(fm["compatibility"]) <= 500
    assert len(text.splitlines()) < 500


def test_version_matches_plugin_and_audit_skill():
    import auditlib
    import reportlib

    assert reportlib.SKILL_VERSION == auditlib.SKILL_VERSION
    for manifest in (PLUGIN_DIR / "plugin.json", PLUGIN_DIR / ".claude-plugin" / "plugin.json"):
        assert json.loads(manifest.read_text(encoding="utf-8"))["version"] == reportlib.SKILL_VERSION


def test_no_agent_specific_tool_names():
    for f in [REPORT_DIR / "SKILL.md"] + sorted((REPORT_DIR / "references").glob("*.md")):
        text = f.read_text(encoding="utf-8")
        for bad in FORBIDDEN_TOOL_NAMES:
            assert bad not in text, "%s in %s" % (bad, f)


def test_skill_md_links_and_reference_index_resolve():
    text = (REPORT_DIR / "SKILL.md").read_text(encoding="utf-8")
    for rel in re.findall(r"`((?:references|assets|scripts)/[^`*]+?)`", text):
        assert (REPORT_DIR / rel).exists(), rel
    for f in (REPORT_DIR / "references").iterdir():
        assert "references/%s" % f.name in text


def test_skill_md_mentions_every_subcommand():
    import report

    text = (REPORT_DIR / "SKILL.md").read_text(encoding="utf-8")
    for name in report.SUBCOMMANDS:
        assert "report.py %s" % name in text


def test_skill_md_stops_when_audit_is_unfinished():
    text = (REPORT_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "**Stop.**" in text and "finish the audit first" in text


def _py_files():
    return [REPORT_DIR / "scripts" / "report.py"] + sorted((REPORT_DIR / "scripts" / "reportlib").glob("*.py"))


def test_scripts_are_stdlib_only_without_shell_or_match():
    stdlib = set(getattr(sys, "stdlib_module_names", ())) or None
    for f in _py_files():
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            assert type(node).__name__ != "Match", f
            if isinstance(node, ast.keyword) and node.arg == "shell":
                pytest.fail("shell= in %s" % f)
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module]
            for n in names:
                top = n.split(".")[0]
                assert top in ("reportlib", "__future__") or stdlib is None or top in stdlib, "%s imports %s" % (f, n)


def test_renderer_pins():
    versions = json.loads((REPORT_DIR / "assets" / "tool-versions.json").read_text(encoding="utf-8"))
    assert re.search(r"@sha256:[0-9a-f]{64}$", versions["base_image"])
    assert {"weasyprint", "pypdfium2", "pillow", "cffi", "fonttools", "pydyf"} <= set(versions["pip"])
    for name, pin in versions["pip"].items():
        assert re.fullmatch(r"\d+(\.\d+)+", pin["version"]), name
        assert pin["sha256"] and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in pin["sha256"]), name
    for name, font in versions["fonts"].items():
        assert re.fullmatch(r"[0-9a-f]{64}", font["sha256"]), name
        assert font["version"] in font["url"]
    dockerfile = (REPORT_DIR / "assets" / "report.Dockerfile").read_text(encoding="utf-8")
    for text in (dockerfile, json.dumps(versions)):
        assert "latest" not in text
    assert not re.search(r"^ARG \w+=", dockerfile, re.M), "ARGs must not have defaults"
    assert "sha256sum -c" in dockerfile
    # Every Python package in the image, transitive ones included, is pinned and hash-checked.
    for flag in ("--require-hashes", "--no-deps", "--only-binary=:all:"):
        assert flag in dockerfile, flag


def test_build_args_pass_a_hash_locked_requirements_list():
    from reportlib import docker

    versions = docker.load_versions()
    argv = docker.build_args(versions)
    args = dict(argv[i + 1].split("=", 1) for i, a in enumerate(argv) if a == "--build-arg")
    lines = args["PY_REQUIREMENTS"].split("\n")
    assert len(lines) == len(versions["pip"])
    for name, pin in versions["pip"].items():
        line = next(x for x in lines if x.startswith("%s==" % name))
        assert line.startswith("%s==%s " % (name, pin["version"]))
        assert sorted(re.findall(r"--hash=sha256:([0-9a-f]{64})", line)) == sorted(pin["sha256"])


def test_render_container_is_offline_and_sees_only_the_work_dir(tmp_path):
    from reportlib import docker

    argv = docker.render_argv(tmp_path)
    assert argv[argv.index("--network") + 1] == "none"
    assert "--read-only" in argv
    mounts = [argv[i + 1] for i, a in enumerate(argv) if a == "-v"]
    assert mounts == ["%s:/work" % tmp_path.resolve()]


# --- facts ---

def test_facts_come_from_the_audit(facts):
    assert [f["id"] for f in facts["findings"]] == ["AUD-001", "AUD-002"]
    assert facts["severity_counts"]["High"] == 1
    assert facts["priority_counts"] == {"P0": 0, "P1": 1, "P2": 0, "P3": 1}
    assert facts["readiness"]["decision"] == "Ready with conditions"
    assert len(facts["domains"]) == 11
    assert facts["checks"]["total"] == sum(d["total"] for d in facts["domains"])
    assert facts["tests"]["ran"] and facts["tests"]["totals"]["passed"] == 3
    assert [o["id"] for o in facts["owasp"]][0] == "A01:2025"


# --- content validation ---

def test_fixture_content_is_valid(facts):
    from reportlib.content import check_content

    assert check_content(_content(), facts) == []


def test_unknown_finding_id_is_rejected(facts):
    from reportlib.content import check_content

    c = _content()
    c["verdict"]["points"][0] = "See AUD-099."
    assert any("AUD-099" in e for e in check_content(c, facts))


def test_every_p0_needs_a_blocker_card(facts):
    from reportlib.content import check_content

    facts = copy.deepcopy(facts)
    facts["findings"][1]["priority"] = "P0"
    assert any("P0 finding AUD-002" in e for e in check_content(_content(), facts))


def _many_findings(facts, priorities):
    facts = copy.deepcopy(facts)
    template = facts["findings"][0]
    facts["findings"] = [dict(template, id="AUD-%03d" % (i + 1), priority=p) for i, p in enumerate(priorities)]
    return facts


def _cards(n):
    return [{"finding": "AUD-%03d" % (i + 1), "headline": "Risk %d" % (i + 1), "text": "What can happen."}
            for i in range(n)]


def test_more_than_twelve_p0_findings_all_get_cards(facts):
    from reportlib.content import check_content
    from reportlib.html import build_html

    facts = _many_findings(facts, ["P0"] * 14)
    c = _content()
    c["blockers"] = _cards(14)
    assert check_content(c, facts) == []
    doc, _ = build_html(facts, c)
    assert "The main blockers (4 of 4)" in doc


def test_p1_cards_stay_capped_at_twelve(facts):
    from reportlib.content import check_content

    facts = _many_findings(facts, ["P0"] * 2 + ["P1"] * 11)
    c = _content()
    c["blockers"] = _cards(13)
    assert any("/blockers" in e and "at most 12" in e for e in check_content(c, facts))


def test_blockers_must_be_p0_or_p1(facts):
    from reportlib.content import check_content

    c = _content()
    c["blockers"].append({"finding": "AUD-002", "headline": "Docs", "text": "Missing docstring."})
    assert any("P3" in e for e in check_content(c, facts))


def test_text_longer_than_the_page_is_rejected(facts):
    from reportlib.content import check_content

    c = _content()
    c["verdict"]["headline"] = "x" * 71
    assert any("/verdict/headline" in e and "shorten" in e for e in check_content(c, facts))


def test_unknown_workflow_is_rejected(facts):
    from reportlib.content import check_content

    c = _content()
    c["workflows"][0]["name"] = "checkout"
    assert any("checkout" in e for e in check_content(c, facts))


def test_numbers_are_not_accepted_from_the_agent(facts):
    from reportlib.content import check_content

    c = _content()
    c["findings_count"] = 3
    assert any("findings_count" in e for e in check_content(c, facts))


# --- pages ---

def test_page_structure_follows_the_summary_deck(facts):
    from reportlib.html import build_html

    doc, sections = build_html(facts, _content())
    order = ["What we did", "What this report covers", "Ready once the query input is validated",
             "The project at a glance", "The main blockers", "Structural issues and strengths", "Coverage by domain",
             "OWASP Top 10:2025 and CWE Top 25", "How the critical workflows hold up", "Testing confidence",
             "Validate input, then release", "Remediation by priority", "Next steps", "About this audit",
             "Findings register"]
    positions = [doc.find("<h1>%s</h1>" % t) for t in order]
    assert all(p > 0 for p in positions), dict(zip(order, positions))
    assert positions == sorted(positions)
    assert "thank you" not in doc.lower()
    assert [s.flowing for s in sections].count(True) == 1  # only the register may span sheets
    assert len(sections) == 16


def test_text_is_escaped(facts):
    from reportlib.html import build_html

    c = _content()
    c["scope"]["summary"] = "<script>alert(1)</script> reviewed"
    doc, _ = build_html(facts, c)
    assert "<script>alert" not in doc and "&lt;script&gt;" in doc


def _long_report(facts):
    """Facts and content with at least two items in every list a page can be split by."""
    facts = _many_findings(facts, ["P0", "P1", "P1"])
    facts["workflows"] = [dict(facts["workflows"][0], name="lookup"), dict(facts["workflows"][0], name="export")]
    c = _content()
    c["blockers"] = _cards(3)
    c["workflows"] = [{"name": "lookup", "comment": "Holds up."}, {"name": "export", "comment": "Holds up."}]
    c["next_steps"]["actions"].append("Fix AUD-002 next.")
    return facts, c


SPLITTABLE = {"verdict": "", "glance": "The project at a glance", "blockers": "The main blockers",
              "assessment": "Structural issues and strengths", "domains": "Coverage by domain",
              "security": "OWASP Top 10:2025 and CWE Top 25", "workflows": "How the critical workflows hold up",
              "roadmap": "Validate input, then release", "plan": "Remediation by priority", "next_steps": "Next steps"}


@pytest.mark.parametrize("key", sorted(SPLITTABLE))
def test_a_page_that_does_not_fit_can_be_split_into_numbered_pages(facts, key):
    from reportlib.content import check_content
    from reportlib.html import build_html

    facts, c = _long_report(facts)
    assert check_content(c, facts) == []
    _, before = build_html(facts, c)
    doc, sections = build_html(facts, c, {key: 2})
    mine = [s for s in sections if s.key == key]
    assert len(mine) == 2 and all(s.max_parts >= 2 for s in mine)
    assert len(sections) == len(before) + 1
    if SPLITTABLE[key]:
        assert "<h1>%s (1 of 2)</h1>" % SPLITTABLE[key] in doc and "<h1>%s (2 of 2)</h1>" % SPLITTABLE[key] in doc
    else:
        assert "(1 of 2)" in doc and "(2 of 2)" in doc


def test_split_pages_share_out_the_items_without_repeating_them(facts):
    from reportlib.html import build_html

    doc, _ = build_html(facts, _content(), {"domains": 3})
    assert doc.count('<div class="legend">') == 3
    for d in facts["domains"]:
        assert doc.count('<div class="name">%s</div>' % d["name"]) == 1
    assert "Coverage by domain (3 of 3)" in doc


def test_a_split_never_makes_an_empty_page(facts):
    from reportlib.html import build_html

    _, sections = build_html(facts, _content(), {"verdict": 9})
    assert len([s for s in sections if s.key == "verdict"]) == 2  # two points, so at most two pages


def _fake_renderer(monkeypatch, spills):
    """Stand in for the report image: a section spills onto an extra sheet while spills(section html) is true."""
    from reportlib import docker

    calls = []

    def render(work):
        text = (work / "report.html").read_text(encoding="utf-8")
        calls.append(text)
        sheets = []
        for section in re.findall(r'<section class="page.*?</section>', text):
            sheets.append({"page": len(sheets) + 1, "anchors": re.findall(r'id="(page-\d+)"', section)})
            if spills(section):
                sheets.append({"page": len(sheets) + 1, "anchors": []})
        (work / "report.pdf").write_bytes(b"%PDF-1.7 fake")
        return docker.CompletedRun(0, json.dumps({"pages": sheets}), "", False, 0.0)

    monkeypatch.setattr(docker, "build_image", lambda force=False: docker.CompletedRun(0, "", "", False, 0.0))
    monkeypatch.setattr(docker, "render", render)
    return calls


def test_build_splits_a_page_that_spills_and_keeps_the_rest(finished, monkeypatch):
    from reportlib import build

    _write_content(finished)
    calls = _fake_renderer(monkeypatch, lambda s: "<h1>Coverage by domain</h1>" in s)
    work, sections, errors = build.prepare(finished.project)
    assert errors == []
    pdf, errors, sheets = build.render_pdf(finished.project, work, sections)
    assert errors == [] and pdf.read_bytes().startswith(b"%PDF")
    assert len(calls) == 2
    final = (work / "report.html").read_text(encoding="utf-8")
    assert "Coverage by domain (1 of 2)" in final and "Coverage by domain (2 of 2)" in final
    assert len(sheets) == 17


def test_build_asks_to_shorten_a_page_it_cannot_split(finished, monkeypatch):
    from reportlib import build

    _write_content(finished)
    _fake_renderer(monkeypatch, lambda s: "<h1>Testing confidence</h1>" in s)
    work, sections, _ = build.prepare(finished.project)
    pdf, errors, _ = build.render_pdf(finished.project, work, sections)
    assert pdf is None and len(errors) == 1 and "too long" in errors[0] and "shorten" in errors[0]


def test_build_asks_to_shorten_when_every_split_still_spills(finished, monkeypatch):
    from reportlib import build

    _write_content(finished)
    calls = _fake_renderer(monkeypatch, lambda s: "<h1>Next steps" in s)
    work, sections, _ = build.prepare(finished.project)
    pdf, errors, _ = build.render_pdf(finished.project, work, sections)
    assert pdf is None and len(calls) == 1  # one action and one decision: nothing to split them into
    assert len(errors) == 1 and "shorten" in errors[0]


def test_overflow_detection():
    from reportlib.build import overflowing

    sections = [("page-01", False), ("page-02", False), ("page-03", True)]
    sheets = [{"anchors": ["page-01"]}, {"anchors": ["page-02"]}, {"anchors": []},
              {"anchors": ["page-03"]}, {"anchors": []}]
    assert overflowing(sheets, sections) == ["page-02"]


# --- CLI ---

def test_cli_refuses_an_unfinished_audit(tmp_path, capsys):
    import report

    assert report.main(["status", "--project", str(tmp_path)]) == 1
    assert report.main(["build", "--project", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "not finished" in out and "Finish it with the audit skill" in out
    assert not (tmp_path / "audit").exists()


def test_cli_reports_content_errors_without_rendering(finished, capsys):
    import report

    work = finished.raw / "report"
    work.mkdir()
    (work / "content.json").write_text(json.dumps({"cover": {}}), encoding="utf-8")
    assert report.main(["build", "--project", str(finished.project)]) == 1
    assert "content:" in capsys.readouterr().out
    assert not (finished.audit / "AUDIT_REPORT.pdf").exists()


def _write_content(finished):
    work = finished.raw / "report"
    work.mkdir(exist_ok=True)
    (work / "content.json").write_text(CONTENT.read_text(encoding="utf-8"), encoding="utf-8")
    return work


def test_failed_build_removes_the_previous_pdf(finished, capsys):
    import report

    pdf = finished.audit / "AUDIT_REPORT.pdf"
    pdf.write_bytes(b"%PDF-1.7 stale")
    work = _write_content(finished)
    (work / "content.json").write_text(json.dumps({"cover": {}}), encoding="utf-8")
    assert report.main(["build", "--project", str(finished.project)]) == 1
    assert not pdf.exists()


def test_build_without_docker_removes_the_previous_pdf(finished, capsys, monkeypatch):
    import report
    from reportlib import docker

    pdf = finished.audit / "AUDIT_REPORT.pdf"
    pdf.write_bytes(b"%PDF-1.7 stale")
    _write_content(finished)
    monkeypatch.setattr(docker, "docker_available", lambda: False)
    assert report.main(["build", "--project", str(finished.project)]) == 2
    assert not pdf.exists()


@pytest.mark.parametrize("linked", ["raw/report", "raw/report/assets", "raw/report/pages",
                                    "raw/report/report.html", "raw/report/facts.json"])
@pytest.mark.parametrize("command", ["build", "facts"])
def test_symlinks_out_of_audit_are_refused(finished, tmp_path_factory, capsys, linked, command):
    import report

    outside = tmp_path_factory.mktemp("outside")
    work = _write_content(finished)
    target = finished.audit / linked
    if target.exists():
        shutil.rmtree(target) if target.is_dir() else target.unlink()
    if target.suffix:
        (outside / target.name).write_text("keep\n", encoding="utf-8")
        target.symlink_to(outside / target.name)
    else:
        if target == work:
            (outside / "content.json").write_text(CONTENT.read_text(encoding="utf-8"), encoding="utf-8")
        target.symlink_to(outside, target_is_directory=True)
    before = tree_hash(outside)
    mode = outside.stat().st_mode
    assert report.main([command, "--project", str(finished.project)]) == 1
    assert "symbolic link" in capsys.readouterr().out
    assert tree_hash(outside) == before and outside.stat().st_mode == mode


def test_a_linked_pdf_is_replaced_not_followed(finished, tmp_path_factory, monkeypatch):
    from reportlib import build

    outside = tmp_path_factory.mktemp("outside") / "victim.pdf"
    outside.write_bytes(b"keep")
    (finished.audit / "AUDIT_REPORT.pdf").symlink_to(outside)
    build.remove_pdf(finished.project)
    assert outside.read_bytes() == b"keep"
    assert not os.path.lexists(finished.audit / "AUDIT_REPORT.pdf")


@pytest.mark.docker
def test_build_writes_the_pdf_and_nothing_outside_audit(finished, capsys):
    import report

    before = tree_hash(finished.project)
    work = finished.raw / "report"
    work.mkdir()
    (work / "content.json").write_text(CONTENT.read_text(encoding="utf-8"), encoding="utf-8")
    assert report.main(["build", "--project", str(finished.project)]) == 0, capsys.readouterr().out
    pdf = finished.audit / "AUDIT_REPORT.pdf"
    assert pdf.read_bytes()[:5] == b"%PDF-"
    assert len(list((work / "pages").glob("page-*.png"))) == 16
    assert tree_hash(finished.project) == before
    # The audit is still complete afterwards: report outputs never make it stale.
    assert report.main(["status", "--project", str(finished.project)]) == 0


def test_report_facts_accept_dotnet_ledger(finished, capsys):
    from auditlib.ledger import append_run
    from auditlib.models import RunRecord
    import report

    for tool, status in (("dotnet-analyzers:.", "completed"), ("dotnet-vulnerable:.", "partial")):
        append_run(finished.raw, RunRecord(tool, ".NET SDK 11.0.101", ["dotnet"], "2026-12-24T00:00:00Z", 1.0, 0,
                                           status, reason="no SARIF for: A" if status == "partial" else None,
                                           counts={"leads": 1}))
    assert report.main(["facts", "--project", str(finished.project)]) == 0
    capsys.readouterr()
    from reportlib.facts import load_facts
    tools = {t["tool"]: t["status"] for t in load_facts(finished.project)["tools"]}
    assert tools["dotnet-analyzers:."] == "completed" and tools["dotnet-vulnerable:."] == "partial"


def test_report_tests_ignore_packages_whose_tests_were_not_planned():
    from reportlib.facts import _tests
    got = _tests({"test_run_consent": True},
                 {"results": [{"package_path": "tools/X", "status": "completed", "tests_planned": False}],
                  "skipped": [{"package_path": "tools/X", "reason": "no tests"}]})
    assert got["ran"] is False and got["packages"] == []


def test_report_facts_accept_jvm_ledger(finished, capsys):
    from auditlib.ledger import append_run
    from auditlib.models import RunRecord
    import report

    for tool, status in (("jvm-analyzers:.", "partial"), ("jvm-vulnerable:.", "unavailable")):
        append_run(finished.raw, RunRecord(tool, "Java 21 · maven 3.9.16", ["java"], "2026-12-24T00:00:00Z", 1.0, 0,
                                           status, reason="x", counts={"leads": 0}))
    assert report.main(["facts", "--project", str(finished.project)]) == 0
    capsys.readouterr()
    from reportlib.facts import load_facts
    tools = {t["tool"]: t["status"] for t in load_facts(finished.project)["tools"]}
    assert tools["jvm-analyzers:."] == "partial" and tools["jvm-vulnerable:."] == "unavailable"
