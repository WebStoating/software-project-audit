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
