import json
import os
import signal
import sys
import time
from dataclasses import asdict
from pathlib import Path

import pytest

from auditlib import covtools, testrun
from auditlib.paths import AuditPaths
from auditlib.testplan import TestPlan

DATA = Path(__file__).resolve().parent / "data" / "test-output"


@pytest.fixture
def paths(tmp_path):
    p = AuditPaths.for_project(tmp_path / "proj")
    p.raw.mkdir(parents=True)
    return p


def _out(paths):
    return paths.raw / "tests" / "root" / "out"


def _plan(paths, script="", **kw):
    """A plan whose 'test command' is a small Python script; OUT is the absolute artifact directory."""
    out = _out(paths)
    bin_dir = paths.project / "fakebin"
    base = dict(package_path=".", ecosystem="python", manager="pip", runner="pytest", cwd=str(paths.project),
                argv=[sys.executable, "-c", "OUT = %r\n" % str(out) + script],
                environment={"kind": "venv", "path": str(paths.project / ".venv")}, bin_dirs=[str(bin_dir)],
                extra_env={"CI": "true", "PYTHONDONTWRITEBYTECODE": "1", "COVERAGE_FILE": str(out / ".coverage")},
                artifacts={"junit": str(out / "junit.xml"), "coveragepy": str(out / "coverage.json")})
    base.update(kw)
    return TestPlan(**base)


COPY = ("import shutil, sys\n"
        "for name in %r: shutil.copy(%r + '/' + name, OUT + '/' + name.replace('pytest-junit', 'junit')"
        ".replace('coveragepy', 'coverage'))\n")


def _copy(*names, exit_code=0):
    return COPY % (list(names), str(DATA)) + "sys.exit(%d)\n" % exit_code


def _run(plan, paths, base_env=None, **kw):
    return testrun.run_test_plan(plan, paths, base_env if base_env is not None else {"PATH": os.environ["PATH"]}, **kw)


def test_runs_in_cwd_with_built_env(paths):
    script = ("import json, os\njson.dump({'cwd': os.getcwd(), 'ci': os.environ.get('CI'), "
              "'path': os.environ['PATH']}, open(OUT + '/probe.json', 'w'))\n")
    _run(_plan(paths, script), paths)
    probe = json.loads((_out(paths) / "probe.json").read_text())
    assert os.path.realpath(probe["cwd"]) == os.path.realpath(str(paths.project))
    assert probe["ci"] == "true"
    assert probe["path"].split(os.pathsep)[0] == str(paths.project / "fakebin")


def test_credentials_not_visible_to_tests(paths):
    script = "import json, os\njson.dump({'gh': 'GH_TOKEN' in os.environ}, open(OUT + '/probe.json', 'w'))\n"
    res = _run(_plan(paths, script), paths, {"PATH": os.environ["PATH"], "GH_TOKEN": "fake"})
    assert json.loads((_out(paths) / "probe.json").read_text()) == {"gh": False}
    assert res.stripped_env == ["GH_TOKEN"]


def test_timeout_kills_process_group(paths):
    script = ("import subprocess, time\np = subprocess.Popen(['sleep', '60'])\n"
              "open(OUT + '/child.pid', 'w').write(str(p.pid))\ntime.sleep(60)\n")
    res = _run(_plan(paths, script), paths, timeout=2)
    assert res.status == "failed" and res.failed_phase == "test"
    assert "test timed out after 2 s" in res.notes
    pid = int((_out(paths) / "child.pid").read_text())
    deadline = time.time() + 5
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        os.kill(pid, signal.SIGKILL)
        pytest.fail("child process survived the timeout")


def test_working_tree_changes_reported(paths):
    script = "import os\nopen(os.path.join(os.getcwd(), 'created.db'), 'w').write('x')\n"
    res = _run(_plan(paths, script), paths)
    assert "tests modified the working tree: created.db" in res.notes


def test_no_working_tree_note_when_clean(paths):
    res = _run(_plan(paths, _copy("pytest-junit.xml", "coveragepy.json")), paths)
    assert not any(n.startswith("tests modified the working tree") for n in res.notes)


def test_completed_parses_counts_and_coverage(paths):
    res = _run(_plan(paths, _copy("pytest-junit.xml", "coveragepy.json", exit_code=1)), paths)
    assert res.status == "completed" and res.failed_phase is None
    assert res.counts == {"passed": 2, "failed": 1, "skipped": 1, "errors": 1}
    assert res.coverage["branch_pct"] == 100.0
    assert res.exit_codes == {"setup": 0, "test": 1}
    assert res.raw_dir == "audit/raw/tests/root"


def test_missing_coverage_is_partial(paths):
    res = _run(_plan(paths, _copy("pytest-junit.xml")), paths)
    assert res.status == "partial" and res.counts["passed"] == 2 and res.coverage is None
    assert "coverage missing" in res.notes


def test_no_results_and_nonzero_exit_is_failed(paths):
    res = _run(_plan(paths, "import sys\nsys.exit(2)\n"), paths)
    assert res.status == "failed" and res.failed_phase == "test"


def test_command_that_cannot_start_is_failed(paths):
    res = _run(_plan(paths, argv=["definitely-not-a-command-xyz"]), paths)
    assert res.status == "failed" and res.failed_phase == "test"
    assert any(n.startswith("could not start test command") for n in res.notes)


def test_symlinked_artifact_is_not_parsed(paths, tmp_path):
    host_file = tmp_path / "host.xml"
    host_file.write_text((DATA / "pytest-junit.xml").read_text())
    script = "import os\nos.symlink(%r, OUT + '/junit.xml')\n" % str(host_file)
    res = _run(_plan(paths, script), paths)
    assert res.counts is None and res.status != "completed"
    assert "removed symlink from test output: junit.xml" in res.notes
    assert host_file.exists()


def test_test_log_is_capped(paths):
    res = _run(_plan(paths, "import sys\nsys.stdout.write('x' * (6 * 1024 * 1024))\n"), paths)
    text = (paths.project / res.raw_dir / "test.log").read_text()
    assert len(text) <= 5 * 1024 * 1024 + 100 and text.endswith("\n[truncated]\n")


def test_existing_out_dir_fails_package_instead_of_merging(paths):
    (paths.raw / "tests" / "root").mkdir(parents=True)
    res = _run(_plan(paths, "open(OUT + '/ran', 'w')\n"), paths)
    assert res.status == "failed" and res.failed_phase == "setup"
    assert any("already exists" in n for n in res.notes)
    assert not (_out(paths) / "ran").exists()


def test_temp_tools_removed_even_when_test_raises(paths, monkeypatch):
    calls = []
    monkeypatch.setattr(covtools, "install", lambda plan, p, env: calls.append("install") or [])
    monkeypatch.setattr(covtools, "remove", lambda p: calls.append("remove") or [])

    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(testrun.subprocess, "Popen", boom)
    tool = {"kind": "python-target", "target": str(paths.raw / ".tools" / "python" / "root"), "link": None,
            "packages": {"pytest-cov": "7.1.0", "coverage": "7.10.7"}}
    res = _run(_plan(paths, "", temp_tools=[tool]), paths)
    assert res.status == "failed" and calls == ["install", "remove"]


def test_removal_warnings_reach_notes(paths, monkeypatch):
    monkeypatch.setattr(covtools, "remove", lambda p: ["WARNING: x left in place"])
    res = _run(_plan(paths, ""), paths)
    assert "WARNING: x left in place" in res.notes


def test_coverage_tool_suggestion_set_when_temp_tool_used(paths, monkeypatch):
    monkeypatch.setattr(covtools, "install", lambda plan, p, env: [])
    plan = _plan(paths, _copy("pytest-junit.xml", "coveragepy.json"), manager="uv",
                 temp_tools=[{"kind": "python-target", "target": str(paths.raw / ".tools" / "python" / "root"),
                              "link": None, "packages": {"pytest-cov": "7.1.0", "coverage": "7.10.7"}}])
    res = _run(plan, paths)
    assert res.coverage_tool_suggestion == covtools.suggestion("uv", "pytest-cov", "7.1.0")


def test_no_suggestion_without_temp_tools(paths):
    assert _run(_plan(paths, ""), paths).coverage_tool_suggestion is None


def test_runtime_version_recorded(paths):
    bin_dir = paths.project / "fakebin"
    bin_dir.mkdir(parents=True)
    os.symlink(sys.executable, str(bin_dir / "python"))
    res = _run(_plan(paths, ""), paths)
    assert res.runtime_version == "Python %d.%d.%d" % sys.version_info[:3]


def test_result_json_has_no_host_paths(paths):
    res = _run(_plan(paths, _copy("pytest-junit.xml", "coveragepy.json")), paths)
    assert str(paths.project) not in json.dumps(asdict(res))


def test_failed_coverage_install_runs_without_coverage_flags(paths, monkeypatch):
    monkeypatch.setattr(covtools, "install", lambda plan, p, env: ["coverage not measured: no pip in venv"])
    script = "import json, sys\njson.dump(sys.argv[1:], open(OUT + '/argv.json', 'w'))\n" + _copy("pytest-junit.xml")
    tool = {"kind": "python-target", "target": str(paths.raw / ".tools" / "python" / "root"), "link": None,
            "packages": {"pytest-cov": "7.1.0", "coverage": "7.10.7"}}
    plan = _plan(paths, script, temp_tools=[tool])
    plan.argv += ["--cov=.", "--cov-branch", "--cov-report=json:x", "-q"]
    res = _run(plan, paths)
    assert json.loads((_out(paths) / "argv.json").read_text()) == ["-q"]
    assert res.status == "partial" and res.counts["passed"] == 2


# ---- .NET steps -----------------------------------------------------------------------------------
SAMPLE_ROOT = "/home/dev/shop"


def _py(script):
    return [sys.executable, "-c", script]


def _dn_build(paths, exit_code=0, projects=("Shop.Api", "Shop.Data")):
    """Fake `dotnet build`: writes the recorded SARIF (re-rooted at the project) for the given projects."""
    sarif = (DATA / "dotnet-analyzers.sarif").read_text().replace(SAMPLE_ROOT, str(paths.project))
    out = _out(paths)
    return _py("import sys, pathlib\nd = pathlib.Path(%r)\nfor p in %r: (d / (p + '-net11.0.sarif')).write_text(%r)\n"
               "sys.exit(%d)\n" % (str(out / "analyzers"), list(projects), sarif, exit_code))


def _dn_test(paths, marker=None, exit_code=0):
    """Fake `dotnet test`: TRX in results/, Cobertura in results/<guid>/ and the copy dotnet makes under In/."""
    res = _out(paths) / "results"
    cob = (DATA / "dotnet-coverage.cobertura.xml").read_text()
    trx = (DATA / "dotnet.trx").read_text()
    script = ("import sys, pathlib\nr = pathlib.Path(%r)\n(r / 'g1').mkdir(parents=True)\n"
              "(r / 'g1' / 'coverage.cobertura.xml').write_text(%r)\n"
              "(r / 'run' / 'In' / 'box').mkdir(parents=True)\n(r / 'run' / 'In' / 'box' / 'coverage.cobertura.xml')"
              ".write_text(%r)\n(r / 'run.trx').write_text(%r)\n" % (str(res), cob, cob, trx))
    if marker:
        script += "pathlib.Path(%r).write_text('ran')\n" % str(marker)
    return _py(script + "sys.exit(%d)\n" % exit_code)


def _dn_vuln(paths, exit_code=0):
    doc = (DATA / "dotnet-vulnerable.json").read_text().replace(SAMPLE_ROOT, str(paths.project))
    return _py("import sys\nsys.stdout.write(%r)\nsys.exit(%d)\n" % (doc, exit_code))


def _dn_plan(paths, build=None, test=None, vuln=None, tests=True, **kw):
    out = _out(paths)
    steps = [{"phase": "build", "argv": build or _dn_build(paths), "stdout": None}]
    if tests:
        steps.append({"phase": "test", "argv": test or _dn_test(paths), "stdout": None})
    steps.append({"phase": "vulnerable", "argv": vuln or _dn_vuln(paths), "stdout": str(out / "vulnerable.json")})
    artifacts = {"sarif_dir": str(out / "analyzers"), "vulnerable": str(out / "vulnerable.json"),
                 "sarif_projects": ["Shop.Api", "Shop.Data"]}
    if tests:
        artifacts.update(trx_dir=str(out / "results"), cobertura_dir=str(out / "results"))
    base = dict(package_path=".", ecosystem="dotnet", manager="dotnet", runner="dotnet-test", cwd=str(paths.project),
                environment={"kind": "dotnet-sdk", "path": "11.0.101"}, extra_env={"CI": "true"},
                artifacts=artifacts, steps=steps, tests=tests)
    base.update(kw)
    return TestPlan(**base)


def _logs(paths):
    d = paths.raw / "tests" / "root"
    return sorted(p.name for p in d.glob("*.log"))


def test_dotnet_steps_run_in_order_and_collect(paths):
    paths.project.mkdir(parents=True, exist_ok=True)
    res = _run(_dn_plan(paths), paths)
    assert _logs(paths) == ["build.log", "test.log", "vulnerable.log"]
    assert res.status == "completed" and res.tests_run is True
    assert res.counts == {"passed": 2, "failed": 0, "skipped": 0, "errors": 0}
    assert res.coverage == {"line_pct": round(3 / 44 * 100, 2), "branch_pct": None, "files": 4}  # In/ copy not counted
    assert res.exit_codes == {"setup": 0, "build": 0, "test": 0, "vulnerable": 0}
    assert res.host_tools["dotnet-analyzers"]["status"] == "completed"
    assert res.host_tools["dotnet-vulnerable"]["status"] == "completed"
    assert res.host_tools["dotnet-vulnerable"]["leads"] == 4  # Newtonsoft.Json and three transitive
    targets = (_out(paths) / "audit.targets").read_text()
    assert "ErrorLog" in targets
    tools = {lead["tool"] for lead in res.host_leads}
    assert tools == {"dotnet-analyzers", "dotnet-vulnerable"}
    assert any(lead["rule_id"] == "CA2100" and lead["path"] == "src/Shop.Data/OrderRepository.cs"
               for lead in res.host_leads)


def test_build_failure_marks_analyzers_failed_and_skips_tests(paths):
    paths.project.mkdir(parents=True, exist_ok=True)
    marker = paths.project / "test-ran"
    res = _run(_dn_plan(paths, build=_dn_build(paths, exit_code=1), test=_dn_test(paths, marker=marker)), paths)
    assert not marker.exists()
    assert res.status == "failed" and res.failed_phase == "build" and res.tests_run is False
    assert res.host_tools["dotnet-analyzers"]["status"] == "failed"
    assert res.host_tools["dotnet-analyzers"]["reason"] == "build failed (exit 1); see build.log"
    assert res.host_tools["dotnet-vulnerable"]["status"] == "completed"
    assert res.exit_codes["test"] is None


def test_build_only_plan_completes(paths):
    paths.project.mkdir(parents=True, exist_ok=True)
    res = _run(_dn_plan(paths, tests=False), paths)
    assert res.status == "completed" and res.tests_run is False and res.counts is None
    assert _logs(paths) == ["build.log", "vulnerable.log"]


def test_missing_sarif_is_partial(paths):
    paths.project.mkdir(parents=True, exist_ok=True)
    res = _run(_dn_plan(paths, build=_dn_build(paths, projects=["Shop.Api"])), paths)
    assert res.host_tools["dotnet-analyzers"] == {"status": "partial", "reason": "no SARIF for: Shop.Data",
                                                  "leads": res.host_tools["dotnet-analyzers"]["leads"]}


def test_vulnerable_failure_is_failed(paths):
    paths.project.mkdir(parents=True, exist_ok=True)
    res = _run(_dn_plan(paths, vuln=_dn_vuln(paths, exit_code=1)), paths)
    assert res.host_tools["dotnet-vulnerable"]["status"] == "failed"
    assert res.status == "completed"  # the test run itself is fine


def test_bin_obj_writes_reported(paths):
    paths.project.mkdir(parents=True, exist_ok=True)
    dll = paths.project / "src" / "X" / "bin" / "a.dll"
    build = _py("import pathlib\np = pathlib.Path(%r)\np.parent.mkdir(parents=True)\np.write_bytes(b'x')\n" % str(dll))
    res = _run(_dn_plan(paths, build=build), paths)
    assert any(n.startswith("tests modified the working tree") and "src/X/bin/a.dll" in n for n in res.notes)


def test_dotnet_coverage_install_failure_keeps_tests(paths, monkeypatch):
    paths.project.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(covtools, "install", lambda plan, p, env: ["coverage not measured: coverage tool install failed"])
    seen = _out(paths) / "argv.json"
    test = ["/nonexistent/dotnet-coverage", "collect", "-f", "cobertura", "-o", "x.xml", "--"] + _dn_test(paths)[:2] + [
        "import json, sys\njson.dump(sys.argv, open(%r, 'w'))\n" % str(seen)]
    tool = {"kind": "dotnet-tool", "target": str(paths.raw / ".tools" / "dotnet" / "root"), "link": None,
            "packages": {"dotnet-coverage": "18.12.0"}}
    res = _run(_dn_plan(paths, test=test, temp_tools=[tool]), paths)
    assert seen.is_file()  # ran without the collect wrapper
    assert "coverage not measured: coverage tool install failed" in res.notes
    assert res.coverage_tool_suggestion.startswith("Add coverlet.collector")


def test_dotnet_build_output_is_not_reported_as_tests_writing(paths):
    paths.project.mkdir(parents=True, exist_ok=True)
    (paths.project / "App.csproj").write_text("<Project />")
    writes = _py("import pathlib\np = pathlib.Path(%r)\n(p / 'bin' / 'Debug').mkdir(parents=True)\n"
                 "(p / 'bin' / 'Debug' / 'App.dll').write_text('x')\n(p / 'obj').mkdir()\n"
                 "(p / 'obj' / 'x.cache').write_text('x')\n(p / 'stray.txt').write_text('x')\n" % str(paths.project))
    res = _run(_dn_plan(paths, test=writes, tests=True, artifacts={"sarif_dir": str(_out(paths) / "analyzers"),
                                                                  "sarif_projects": []}), paths)
    warn = [n for n in res.notes if n.startswith("tests modified the working tree")]
    assert warn == ["tests modified the working tree: stray.txt"]
    assert any(n.startswith("build output: 2 files under bin/ and obj/") for n in res.notes)


def test_dotnet_result_records_whether_tests_were_planned(paths):
    paths.project.mkdir(parents=True, exist_ok=True)
    assert _run(_dn_plan(paths, tests=False), paths).tests_planned is False
    assert _run(_dn_plan(paths, build=_dn_build(paths, exit_code=1)), paths).tests_planned is True


# ---- JVM ------------------------------------------------------------------------------------------
import io  # noqa: E402
import shutil  # noqa: E402

from auditlib import osvquery  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
OWN = ["com.example.shop:shop-api", "com.example.shop:shop-data", "com.example.shop:shop-parent",
       "com.example.shop:shop-tools"]


@pytest.fixture
def jpaths(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    shutil.copytree(FIXTURES / "java-app", project)
    p = AuditPaths.for_project(project)
    p.raw.mkdir(parents=True)
    monkeypatch.setattr(covtools, "install", lambda plan, paths, env, **kw: [])
    detail = (DATA / "jvm-osv-vuln.json").read_text()

    def urlopen(req, timeout=None):
        if req.full_url.endswith("/querybatch"):
            queries = json.loads(req.data)["queries"]
            return io.BytesIO(json.dumps({"results": [
                {"vulns": [{"id": "GHSA-27xj-rqx5-2255"}]} if q["package"]["name"].endswith("jackson-databind")
                and q["version"] == "2.9.8" else {} for q in queries]}).encode())
        return io.BytesIO(detail.encode())
    monkeypatch.setattr(osvquery.urllib.request, "urlopen", urlopen)
    return p


def _write(files: dict) -> str:
    """Python source that writes {path: text} (creating parents)."""
    return "import pathlib\nfor k, v in %r.items():\n    p = pathlib.Path(k)\n    p.parent.mkdir(parents=True, " \
           "exist_ok=True)\n    p.write_text(v)\n" % {str(k): v for k, v in files.items()}


def _jv_build(paths, exit_code=0, log="", modules=("api", "data", "tools")):
    files = {paths.project / m / "target" / "classes" / "x.class": "c" for m in modules}
    return _py(_write(files) + "import sys\nprint(%r)\nsys.exit(%d)\n" % (log, exit_code))


def _jv_test(paths, exit_code=0, log=""):
    out = _out(paths)
    files = {paths.project / "api" / "target" / "surefire-reports" / "TEST-com.example.shop.api.PriceCalculatorTest.xml":
             (DATA / "jvm-surefire-TEST-PriceCalculatorTest.xml").read_text(),
             out / "jacoco" / "jacoco.exec": "exec"}
    return _py(_write(files) + "import sys\nprint(%r)\nsys.exit(%d)\n" % (log, exit_code))


def _jv_cov(paths):
    out = _out(paths)
    return _py(_write({out / "jacoco.xml": (DATA / "jvm-jacoco.xml").read_text()}) +
               "import json, sys\njson.dump(sys.argv[1:], open(%r, 'w'))\n" % str(out / "cov-argv.json")) + \
        ["@EXEC@", "@CLASSFILES@"]


def _jv_deps(paths, exit_code=0, log=""):
    files = {paths.project / "api" / "target" / "audit-deps.txt": (DATA / "jvm-maven-deps-api.txt").read_text(),
             paths.project / "data" / "target" / "audit-deps.txt": (DATA / "jvm-maven-deps-data.txt").read_text(),
             paths.project / "target" / "audit-deps.txt": (DATA / "jvm-maven-deps-root.txt").read_text(),
             paths.project / "tools" / "target" / "audit-deps.txt": "The following files have been resolved:\n   none\n",
             paths.project / "data" / "target" / "audit-classpath.txt": "/m2/a.jar" + os.pathsep + "/m2/b.jar"}
    return _py(_write(files) + "import sys\nprint(%r)\nsys.exit(%d)\n" % (log, exit_code))


def _jv_analyze(paths):
    out = _out(paths)
    sarif = (DATA / "jvm-spotbugs.sarif").read_text().replace(
        "file:/work/java-app/data/src/main/java/", "file:%s/data/src/main/java/" % paths.project)
    return _py(_write({out / "spotbugs.sarif": sarif}) +
               "import json, sys\njson.dump(sys.argv[1:], open(%r, 'w'))\n" % str(out / "sb-argv.json")) + \
        ["@SOURCEPATH@", "@CLASSES@"]


def _jv_plan(paths, build=None, test=None, cov=None, deps=None, analyze=None, tests=True, notes=None, temp_tools=None):
    out, project = _out(paths), paths.project
    class_dirs = [str(project / m / "target" / "classes") for m in ("api", "data", "tools")]
    sources = ["api/src/main/java", "data/src/main/java", "tools/src/main/java"]
    steps = [{"phase": "build", "argv": build or _jv_build(paths), "stdout": None}]
    if tests:
        steps.append({"phase": "test", "argv": test or _jv_test(paths), "stdout": None})
        steps.append({"phase": "coverage", "argv": cov or _jv_cov(paths), "stdout": None, "expand": {
            "@EXEC@": {"glob": str(out / "jacoco" / "*.exec")},
            "@CLASSFILES@": {"paths": class_dirs, "flag": "--classfiles"}}})
    steps.append({"phase": "deps", "argv": deps or _jv_deps(paths), "stdout": None})
    steps.append({"phase": "analyze", "argv": analyze or _jv_analyze(paths), "stdout": None, "expand": {
        "@SOURCEPATH@": {"paths": [str(project / s) for s in sources], "join": os.pathsep},
        "@CLASSES@": {"paths": class_dirs}}})
    steps.append({"phase": "vulnerable", "argv": [], "stdout": None, "internal": "osv"})
    artifacts = {"class_dirs": class_dirs, "source_dirs": sources,
                 "junit_dirs": [str(project / m / "target" / "surefire-reports") for m in ("api", "data", "tools")],
                 "deps": [[str(project / "target" / "audit-deps.txt"), "pom.xml"]] +
                         [[str(project / m / "target" / "audit-deps.txt"), m + "/pom.xml"] for m in ("api", "data", "tools")],
                 "classpath_files": [str(project / m / "target" / "audit-classpath.txt") for m in (".", "api", "data")],
                 "own_modules": OWN, "jacoco_xml": str(out / "jacoco.xml"), "spotbugs_sarif": str(out / "spotbugs.sarif"),
                 "auxclasspath": str(out / "auxclasspath.txt"),
                 "files": {str(out / "spotbugs-include.xml"): "<FindBugsFilter/>"}}
    return TestPlan(package_path=".", ecosystem="jvm", manager="maven", runner="maven-surefire", cwd=str(project),
                    environment={"kind": "jvm-build", "path": "/x/mvn", "label": "maven 3.9.16 (wrapper)", "java": 21},
                    extra_env={"CI": "true"}, artifacts=artifacts, steps=steps, tests=tests,
                    notes=list(notes or []), temp_tools=list(temp_tools or []))


def test_jvm_steps_run_in_order_and_collect(jpaths):
    res = _run(_jv_plan(jpaths), jpaths)
    assert _logs(jpaths) == ["analyze.log", "build.log", "coverage.log", "deps.log", "test.log"]
    assert res.status == "completed" and res.tests_run is True and res.tests_planned is True
    assert res.counts == {"passed": 2, "failed": 0, "skipped": 0, "errors": 0}
    assert res.coverage["line_pct"] == round(4 / 36 * 100, 2) and res.coverage["files"] == 6
    assert res.runtime_version == "Java 21 · maven 3.9.16 (wrapper)"
    out = _out(jpaths)
    cov_argv = json.loads((out / "cov-argv.json").read_text())
    assert cov_argv[0] == str(out / "jacoco" / "jacoco.exec") and cov_argv.count("--classfiles") == 3
    sb_argv = json.loads((out / "sb-argv.json").read_text())
    assert sb_argv[0].split(os.pathsep) == [str(jpaths.project / s) for s in
                                            ("api/src/main/java", "data/src/main/java", "tools/src/main/java")]
    assert (out / "auxclasspath.txt").read_text().splitlines() == ["/m2/a.jar", "/m2/b.jar"]
    assert (out / "spotbugs-include.xml").read_text() == "<FindBugsFilter/>"
    assert res.host_tools["jvm-analyzers"] == {"status": "completed", "reason": None, "leads": 6}
    assert res.host_tools["jvm-vulnerable"] == {"status": "completed", "reason": None, "leads": 1}
    vuln = next(lead for lead in res.host_leads if lead["tool"] == "jvm-vulnerable")
    assert vuln["path"] == "data/pom.xml" and vuln["extra"]["package"] == "com.fasterxml.jackson.core:jackson-databind"
    assert res.exit_codes["vulnerable"] == 0


def test_offline_cache_miss_is_not_set_up(jpaths):
    miss = (DATA / "jvm-maven-offline-miss.txt").read_text()
    marker = jpaths.project / "test-ran"
    test = _py("import pathlib\npathlib.Path(%r).write_text('x')\n" % str(marker))
    res = _run(_jv_plan(jpaths, build=_jv_build(jpaths, exit_code=1, log=miss, modules=()), test=test), jpaths)
    assert not marker.exists()
    assert res.status == "unavailable" and res.failed_phase is None
    note = "project not set up locally: dependencies are not in the local Maven cache"
    assert note in res.notes
    for tool in ("jvm-analyzers", "jvm-vulnerable"):
        assert res.host_tools[tool]["status"] == "unavailable" and res.host_tools[tool]["reason"] == note


def test_reactor_module_message_is_not_a_cache_miss(jpaths):
    reactor = (DATA / "jvm-maven-reactor-unresolved.txt").read_text()
    res = _run(_jv_plan(jpaths, build=_jv_build(jpaths, exit_code=1, log=reactor)), jpaths)
    assert res.status == "failed" and res.failed_phase == "build"


def test_test_step_cache_miss_keeps_analyzers(jpaths):
    miss = (DATA / "jvm-maven-offline-miss.txt").read_text()
    res = _run(_jv_plan(jpaths, test=_py("import sys\nprint(%r)\nsys.exit(1)\n" % miss)), jpaths)
    assert res.status == "unavailable" and res.tests_run is False
    assert "project not set up locally: dependencies are not in the local Maven cache" in res.notes
    assert res.host_tools["jvm-analyzers"]["status"] == "completed"


def test_compile_error_stays_failed(jpaths):
    marker = jpaths.project / "test-ran"
    test = _py("import pathlib\npathlib.Path(%r).write_text('x')\n" % str(marker))
    res = _run(_jv_plan(jpaths, build=_jv_build(jpaths, exit_code=1, log="[ERROR] COMPILATION ERROR", modules=()),
                        test=test), jpaths)
    assert not marker.exists()
    assert res.status == "failed" and res.failed_phase == "build" and res.tests_run is False
    assert res.host_tools["jvm-analyzers"]["status"] == "failed"
    assert res.host_tools["jvm-analyzers"]["reason"] == "build failed (exit 1) and no compiled classes exist"
    assert res.host_tools["jvm-vulnerable"]["status"] == "completed"  # the dependency graph still resolved


def test_stale_surefire_reports_ignored(jpaths):
    stale = jpaths.project / "data" / "target" / "surefire-reports" / "TEST-Old.xml"
    stale.parent.mkdir(parents=True)
    stale.write_text('<testsuite><testcase name="a"><failure/></testcase></testsuite>')
    old = time.time() - 3600
    os.utime(str(stale), (old, old))
    res = _run(_jv_plan(jpaths), jpaths)
    assert res.counts == {"passed": 2, "failed": 0, "skipped": 0, "errors": 0}
    assert (_out(jpaths) / "junit" / "api" / "TEST-com.example.shop.api.PriceCalculatorTest.xml").is_file()
    assert not list((_out(jpaths) / "junit").rglob("TEST-Old.xml"))


def test_spotbugs_without_classes_is_partial(jpaths):
    res = _run(_jv_plan(jpaths, build=_jv_build(jpaths, modules=("api", "data"))), jpaths)
    assert res.host_tools["jvm-analyzers"]["status"] == "partial"
    assert res.host_tools["jvm-analyzers"]["reason"] == "no compiled classes for: tools"


def test_no_dependency_graph_is_partial(jpaths):
    res = _run(_jv_plan(jpaths, deps=_py("import sys\nsys.exit(1)\n")), jpaths)
    assert res.host_tools["jvm-vulnerable"]["status"] == "partial"
    assert res.host_tools["jvm-vulnerable"]["reason"] == (
        "no resolved dependency graph (deps step exit 1); OSV-Scanner's pom.xml reading is the only source")
    assert res.host_tools["jvm-analyzers"]["status"] == "partial"
    assert "no dependency classpath" in res.host_tools["jvm-analyzers"]["reason"]


def test_osv_failure_marks_vulnerable_failed(jpaths, monkeypatch):
    def down(req, timeout=None):
        raise OSError("no network")
    monkeypatch.setattr(osvquery.urllib.request, "urlopen", down)
    res = _run(_jv_plan(jpaths), jpaths)
    assert res.host_tools["jvm-vulnerable"]["status"] == "failed"
    assert res.host_tools["jvm-vulnerable"]["reason"].startswith("OSV lookup failed: OSV request failed")
    assert res.status == "completed"


def test_installer_switch_marks_partial(jpaths):
    note = "frontend-maven-plugin switched off: downloads Node and runs npm install"
    res = _run(_jv_plan(jpaths, notes=[note]), jpaths)
    for tool in ("jvm-analyzers", "jvm-vulnerable"):
        assert res.host_tools[tool]["status"] == "partial" and note in res.host_tools[tool]["reason"]
    assert res.status == "partial"


def test_missing_jacoco_skips_coverage_and_agent(jpaths, monkeypatch):
    monkeypatch.setattr(covtools, "install", lambda plan, p, env, **kw: [
        "coverage not measured: jacoco-agent checksum mismatch"])
    seen = _out(jpaths) / "test-argv.json"
    test = _py("import json, sys\njson.dump(sys.argv, open(%r, 'w'))\n" % str(seen)) + [
        "-DargLine=-javaagent:/x/agent.jar=destfile=/o/jacoco.exec,append=true", "test"]
    tool = {"kind": "jvm-jars", "target": str(jpaths.raw / ".tools" / "jvm" / "root"), "link": None,
            "packages": {"jacoco-agent": "0.8.16"}}
    res = _run(_jv_plan(jpaths, test=test, temp_tools=[tool]), jpaths)
    assert not [a for a in json.loads(seen.read_text()) if a.startswith("-DargLine")]
    assert res.coverage_tool_suggestion.startswith("Add the JaCoCo plugin")
    assert res.exit_codes["coverage"] is None and res.coverage is None and "coverage missing" in res.notes


def test_jvm_build_output_is_not_reported_as_tests_writing(jpaths):
    build = _py(_write({jpaths.project / "api" / "target" / "classes" / "A.class": "x",
                        jpaths.project / ".kotlin" / "sessions" / "s": "x",
                        jpaths.project / "stray.txt": "x",
                        jpaths.project / "docs" / "target" / "x.txt": "x"}))
    res = _run(_jv_plan(jpaths, build=build), jpaths)
    warn = [n for n in res.notes if n.startswith("tests modified the working tree")]
    assert len(warn) == 1 and "stray.txt" in warn[0] and "docs/target/x.txt" in warn[0]
    assert "api/target" not in warn[0] and ".kotlin" not in warn[0]
    assert any(n.startswith("build output:") and "target/, build/, .gradle/ and .kotlin/" in n for n in res.notes)


def test_is_build_output_rules(tmp_path):
    (tmp_path / "svc").mkdir()
    (tmp_path / "svc" / "build.gradle.kts").write_text("")
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "pom.xml").write_text("<project/>")
    (tmp_path / "App.csproj").write_text("<Project/>")
    assert testrun._is_build_output(tmp_path, "svc/build/classes/A.class")
    assert testrun._is_build_output(tmp_path, "svc/.gradle/8.0/x")
    assert testrun._is_build_output(tmp_path, "m/target/classes/A.class")
    assert testrun._is_build_output(tmp_path, "a/b/.kotlin/x")
    assert testrun._is_build_output(tmp_path, "bin/Debug/App.dll")
    assert not testrun._is_build_output(tmp_path, "m/build/x")
    assert not testrun._is_build_output(tmp_path, "svc/target/x")


def test_dotnet_runner_unchanged(paths):
    paths.project.mkdir(parents=True, exist_ok=True)
    res = _run(_dn_plan(paths), paths)
    assert set(res.host_tools) == {"dotnet-analyzers", "dotnet-vulnerable"}


def test_gradle_offline_plugin_miss_is_not_set_up(tmp_path):
    log = tmp_path / "build.log"
    log.write_text((DATA / "jvm-gradle-offline-plugin-miss.txt").read_text())
    assert testrun._offline_miss(log, set()) is True


def test_partial_maven_dependency_graph_is_partial(jpaths):
    deps = _py(_write({jpaths.project / "api" / "target" / "audit-deps.txt":
                       (DATA / "jvm-maven-deps-api.txt").read_text()}) + "import sys\nsys.exit(1)\n")
    res = _run(_jv_plan(jpaths, deps=deps), jpaths)
    rec = res.host_tools["jvm-vulnerable"]
    assert rec["status"] == "partial"
    assert rec["reason"].startswith("deps step exit 1; no dependency list for: pom.xml, data/pom.xml, tools/pom.xml")


def test_build_without_class_dirs_is_failed_not_not_applicable(jpaths):
    res = _run(_jv_plan(jpaths, build=_jv_build(jpaths, modules=())), jpaths)
    rec = res.host_tools["jvm-analyzers"]
    assert rec["status"] == "failed" and rec["reason"].startswith("no compiled classes found in: api/target/classes")


def test_no_main_sources_is_not_applicable(jpaths):
    plan = _jv_plan(jpaths, build=_jv_build(jpaths, modules=()))
    plan.artifacts["source_dirs"] = []
    plan.artifacts["class_dirs"] = []
    res = _run(plan, jpaths)
    assert res.host_tools["jvm-analyzers"] == {"status": "not_applicable", "reason": "no main sources to analyze",
                                               "leads": 0}
