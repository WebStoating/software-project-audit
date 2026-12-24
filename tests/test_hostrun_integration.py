"""Real test runs on fixture copies: a real venv / node_modules, temporary coverage tools, full cleanup."""
import json
import shutil
import subprocess

import pytest

import audit
from auditlib.paths import AuditPaths
from helpers import make_fixture_repo, make_real_venv, tree_hash, write_context

pytestmark = pytest.mark.hostrun


@pytest.fixture(autouse=True)
def _no_active_venv(monkeypatch):
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)  # uv run exports this repo's own venv


def _preview_and_run(project):
    p = str(project)
    assert audit.main(["discover", "--project", p]) == 0
    write_context(project)
    assert audit.main(["test", "--project", p]) == 0
    assert audit.main(["test", "--project", p, "--run"]) == 0
    return json.loads((AuditPaths.for_project(project).raw / "test-results.json").read_text(encoding="utf-8"))


def test_py_fixture_host_run_with_temp_coverage(tmp_path):
    project = make_fixture_repo("py-app", tmp_path).resolve()
    venv = make_real_venv(project, "pytest==8.3.3")
    before = tree_hash(project, skip=("audit", ".venv"))
    venv_before = tree_hash(venv)
    (res,) = _preview_and_run(project)["results"]
    assert res["status"] == "completed", res
    assert res["coverage"] is not None and res["counts"]["failed"] == 1  # the planted DB test
    assert "pytest-cov" in res["coverage_tool_suggestion"]
    assert not list(venv.glob("lib/python*/site-packages/pytest_cov"))
    assert tree_hash(venv) == venv_before
    assert not (AuditPaths.for_project(project).raw / ".tools").exists()
    assert tree_hash(project, skip=("audit", ".venv")) == before


@pytest.mark.skipif(shutil.which("npm") is None, reason="npm not installed")
def test_ts_fixture_host_run_with_temp_vitest_provider(tmp_path):
    project = make_fixture_repo("ts-app", tmp_path).resolve()
    subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=project, check=True, capture_output=True)
    manifests = {n: (project / n).read_bytes() for n in ("package.json", "package-lock.json")}
    (res,) = _preview_and_run(project)["results"]
    assert res["coverage"] is not None, res
    assert "@vitest/coverage-v8" in res["coverage_tool_suggestion"]
    provider = project / "node_modules" / "@vitest" / "coverage-v8"
    assert not provider.exists() and not provider.is_symlink()
    assert {n: (project / n).read_bytes() for n in manifests} == manifests
    assert not (AuditPaths.for_project(project).raw / ".tools").exists()


def test_py_fixture_not_set_up_is_skipped(tmp_path):
    project = make_fixture_repo("py-app", tmp_path).resolve()
    data = _preview_and_run(project)
    assert data["results"] == []
    assert data["skipped"][0]["reason"].startswith("project not set up locally")


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not installed")
def test_py_fixture_uv_venv_without_pip_gets_coverage(tmp_path):
    project = make_fixture_repo("py-app", tmp_path).resolve()
    subprocess.run(["uv", "venv", "-q", str(project / ".venv")], check=True, capture_output=True)
    subprocess.run(["uv", "pip", "install", "-q", "--python", str(project / ".venv" / "bin" / "python"),
                    "pytest==8.3.3"], check=True, capture_output=True)
    (res,) = _preview_and_run(project)["results"]
    assert res["status"] == "completed" and res["coverage"] is not None, res


def _source_files(project):
    """Every file outside audit/, bin/ and obj/ with its content: what the host step must never change."""
    out = {}
    for p in sorted(project.rglob("*")):
        rel = p.relative_to(project)
        if rel.parts[0] == "audit" or {"bin", "obj"} & set(rel.parts) or not p.is_file():
            continue
        out[str(rel)] = p.read_bytes()
    return out


@pytest.mark.skipif(shutil.which("dotnet") is None, reason=".NET SDK not installed")
def test_dotnet_fixture_host_run(tmp_path):
    from helpers import restore_dotnet
    from auditlib.ledger import load_runs
    project = make_fixture_repo("dotnet-app", tmp_path).resolve()
    restore_dotnet(project)
    before = _source_files(project)
    data = _preview_and_run(project)
    by_pkg = {r["package_path"]: r for r in data["results"]}
    sln = by_pkg["."]
    assert sln["status"] == "completed", sln
    assert sln["counts"]["passed"] == 2 and sln["coverage"]["line_pct"] > 0
    assert sln["host_tools"]["dotnet-analyzers"]["status"] == "completed", sln["host_tools"]
    assert sln["host_tools"]["dotnet-vulnerable"]["status"] == "completed", sln["host_tools"]
    assert by_pkg["tools/Standalone"]["status"] == "completed" and by_pkg["tools/Standalone"]["tests_run"] is False
    raw = AuditPaths.for_project(project).raw
    sarifs = list((raw / "tests" / "root" / "out" / "analyzers").glob("*.sarif"))
    assert len(sarifs) >= 3, sarifs  # one per project and target framework
    leads = json.loads((raw / "leads.json").read_text())
    assert any("dotnet-analyzers" in lead["tools"] and "CA2100" in lead["rule_ids"]
               and lead["path"].startswith("src/Shop.Data/") for lead in leads)
    assert any("dotnet-vulnerable" in lead["tools"] and lead["extra"].get("package") == "Newtonsoft.Json"
               for lead in leads)
    tools = {r.tool: r.status for r in load_runs(raw)}
    assert tools["tests:."] == "completed" and tools["dotnet-analyzers:tools/Standalone"] == "completed"
    assert "tests:tools/Standalone" not in tools
    assert _source_files(project) == before  # only bin/, obj/ and audit/ were written
    assert not (raw / ".tools").exists()


@pytest.mark.skipif(shutil.which("dotnet") is None, reason=".NET SDK not installed")
def test_dotnet_fixture_not_restored_is_skipped(tmp_path):
    project = make_fixture_repo("dotnet-app", tmp_path).resolve()
    data = _preview_and_run(project)
    assert data["results"] == []
    reasons = {s["package_path"]: s["reason"] for s in data["skipped"]}
    assert reasons["."].startswith("project not set up locally:") and "is not restored" in reasons["."]
    assert not list(project.rglob("bin"))


@pytest.mark.skipif(shutil.which("dotnet") is None, reason=".NET SDK not installed")
def test_dotnet_analyzers_run_when_the_project_turns_them_off(tmp_path):
    from helpers import restore_dotnet
    project = make_fixture_repo("dotnet-app", tmp_path).resolve()
    csproj = project / "src" / "Shop.Data" / "Shop.Data.csproj"
    csproj.write_text(csproj.read_text().replace(
        "</Project>", "  <PropertyGroup><RunAnalyzersDuringBuild>false</RunAnalyzersDuringBuild>"
                      "<RunAnalyzers>false</RunAnalyzers></PropertyGroup>\n</Project>"))
    restore_dotnet(project)
    lock_files = sorted(project.rglob("packages.lock.json"))
    _preview_and_run(project)
    leads = json.loads((AuditPaths.for_project(project).raw / "leads.json").read_text())
    assert any("dotnet-analyzers" in lead["tools"] and "CA2100" in lead["rule_ids"] for lead in leads)
    assert sorted(project.rglob("packages.lock.json")) == lock_files  # the lookup never restores


# ---- JVM ------------------------------------------------------------------------------------------
JVM_OUTPUT = {"target", "build", ".gradle", ".kotlin"}


def _jvm_source_files(project):
    out = {}
    for p in sorted(project.rglob("*")):
        rel = p.relative_to(project)
        if rel.parts[0] == "audit" or JVM_OUTPUT & set(rel.parts) or not p.is_file():
            continue
        out[str(rel)] = p.read_bytes()
    return out


def _gradle_daemons(gradle_home):
    r = subprocess.run(["pgrep", "-f", "GradleDaemon"], capture_output=True, text=True)
    pids = r.stdout.split()
    mine = []
    for pid in pids:
        args = subprocess.run(["ps", "-o", "args=", "-p", pid], capture_output=True, text=True).stdout
        if str(gradle_home) in args:
            mine.append(pid)
    return mine


needs_java = pytest.mark.skipif(shutil.which("java") is None, reason="no JDK installed")


@needs_java
def test_java_fixture_host_run(tmp_path, monkeypatch):
    from helpers import prepare_jvm
    from auditlib.ledger import load_runs
    project = make_fixture_repo("java-app", tmp_path).resolve()
    for k, v in prepare_jvm(project).items():
        monkeypatch.setenv(k, v)
    before = _jvm_source_files(project)
    data = _preview_and_run(project)
    root = {r["package_path"]: r for r in data["results"]}["."]
    assert root["status"] == "completed", root
    assert root["counts"]["passed"] > 0 and root["coverage"]["line_pct"] > 0, root
    assert root["host_tools"]["jvm-analyzers"]["status"] in ("completed", "partial"), root["host_tools"]
    assert root["host_tools"]["jvm-vulnerable"]["status"] == "completed", root["host_tools"]
    raw = AuditPaths.for_project(project).raw
    leads = json.loads((raw / "leads.json").read_text())
    assert any("jvm-analyzers" in lead["tools"] and "CWE-89" in lead["cwe"] and lead["path"].startswith("data/")
               for lead in leads), [lead for lead in leads if "jvm-analyzers" in lead["tools"]]
    assert any("jvm-vulnerable" in lead["tools"] and lead["extra"].get("package") ==
               "com.fasterxml.jackson.core:jackson-databind" and lead["path"] == "data/pom.xml" for lead in leads)
    tools = {r.tool: r.status for r in load_runs(raw)}
    assert tools["tests:."] == "completed"
    assert _jvm_source_files(project) == before  # only target/ and audit/ were written
    assert not (raw / ".tools").exists()


@needs_java
def test_kotlin_fixture_host_run(tmp_path, monkeypatch):
    from helpers import prepare_jvm
    project = make_fixture_repo("kotlin-app", tmp_path).resolve()
    env = prepare_jvm(project)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    daemons = set(_gradle_daemons(env["GRADLE_USER_HOME"]))
    before = _jvm_source_files(project)
    data = _preview_and_run(project)
    root = {r["package_path"]: r for r in data["results"]}["."]
    assert root["status"] == "completed", root
    assert root["counts"]["passed"] > 0 and root["coverage"]["line_pct"] > 0, root
    assert root["host_tools"]["jvm-analyzers"]["status"] in ("completed", "partial"), root["host_tools"]
    assert root["host_tools"]["jvm-vulnerable"]["status"] == "completed", root["host_tools"]
    raw = AuditPaths.for_project(project).raw
    assert (raw / "tests" / "root" / "out" / "dependencies.json").is_file()
    leads = json.loads((raw / "leads.json").read_text())
    assert any("jvm-vulnerable" in lead["tools"] and lead["extra"].get("package") ==
               "commons-collections:commons-collections" and lead["path"] == "app/build.gradle.kts" for lead in leads)
    assert any("jvm-analyzers" in lead["tools"] for lead in leads)
    assert _jvm_source_files(project) == before
    assert not (raw / ".tools").exists()
    assert set(_gradle_daemons(env["GRADLE_USER_HOME"])) <= daemons  # the run left no daemon behind


@needs_java
@pytest.mark.parametrize("fixture", ["java-app", "kotlin-app"])
def test_jvm_fixture_without_cache_is_skipped(tmp_path, monkeypatch, fixture):
    from helpers import JVM_CACHE, jvm_env, _jvm_distribution
    project = make_fixture_repo(fixture, tmp_path).resolve()
    _jvm_distribution(project, JVM_CACHE)  # the build tool is there; the dependencies are not
    empty = tmp_path / "empty"
    env = jvm_env(JVM_CACHE, repo=empty / "repository")
    env["GRADLE_USER_HOME"] = str(empty / "gradle")
    if fixture == "kotlin-app":  # the wrapper's distribution is looked up under the empty home too
        import shutil as sh
        src = JVM_CACHE / "gradle" / "wrapper"
        sh.copytree(str(src), str(empty / "gradle" / "wrapper"), symlinks=True)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    before = _jvm_source_files(project)
    data = _preview_and_run(project)
    root = {r["package_path"]: r for r in data["results"]}["."]
    assert root["status"] == "unavailable", root
    assert any(n.startswith("project not set up locally: dependencies are not in the local") for n in root["notes"])
    assert root["host_tools"]["jvm-analyzers"]["status"] == "unavailable"
    assert _jvm_source_files(project) == before
