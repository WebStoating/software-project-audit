import json
import os
from pathlib import Path

from helpers import SKILL_DIR

import pytest

from auditlib import discover, testplan
from helpers import make_fixture_repo

VERSIONS = json.loads((SKILL_DIR
                       / "assets" / "tool-versions.json").read_text(encoding="utf-8"))
PINS = VERSIONS["coverage_tools"]


def _pkg(path=".", **kw):
    p = {"path": path, "ecosystem": "python", "manager": "pip", "manifest": "requirements.txt",
         "lockfile": None, "runtime_version": None, "runtime_version_source": None,
         "test_runner": "pytest", "has_tests": True}
    p.update(kw)
    return p


def _js(path=".", runner="vitest", manager="npm"):
    return _pkg(path, ecosystem="javascript", manager=manager, manifest="package.json", test_runner=runner)


def _venv(d: Path, pytest_cov=True, python=True) -> Path:
    v = d / ".venv"
    (v / "bin").mkdir(parents=True)
    (v / "pyvenv.cfg").write_text("home = /usr/bin\n")
    if python:
        exe = v / "bin" / "python"
        exe.write_text("#!/bin/sh\n")
        exe.chmod(0o755)
    site = v / "lib" / "python3.12" / "site-packages"
    site.mkdir(parents=True)
    if pytest_cov:
        (site / "pytest_cov").mkdir()
    return v


def _node_modules(d: Path, runner="vitest", provider=True, version="2.1.9") -> Path:
    nm = d / "node_modules"
    (nm / ".bin").mkdir(parents=True)
    exe = nm / ".bin" / runner
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    (nm / runner).mkdir()
    (nm / runner / "package.json").write_text(json.dumps({"version": version}))
    if provider:
        (nm / "@vitest" / "coverage-v8").mkdir(parents=True)
    return nm


def _plan(project, *pkgs, environ=None, **kw):
    inv = {"project": str(project), "packages": list(pkgs)}
    return testplan.plan_tests(inv, project, VERSIONS, environ or {}, project / "audit" / "raw" / "tests", **kw)


def test_root_venv_found_and_pytest_cov_present(tmp_path):
    v = _venv(tmp_path)
    plans, skipped = _plan(tmp_path, _pkg())
    assert skipped == []
    (p,) = plans
    out = tmp_path / "audit" / "raw" / "tests" / "root" / "out"
    assert p.argv[:3] == [str(v / "bin" / "python"), "-m", "pytest"]
    assert p.argv[3:5] == ["-p", "no:cacheprovider"]
    assert "--cov-report=json:%s" % (out / "coverage.json") in p.argv
    assert "--junitxml=%s" % (out / "junit.xml") in p.argv
    assert p.cwd == str(tmp_path)
    assert p.temp_tools == []
    assert p.environment == {"kind": "venv", "path": str(v)}
    assert p.bin_dirs == [str(v / "bin")]
    assert p.extra_env["VIRTUAL_ENV"] == str(v)
    assert p.artifacts == {"junit": str(out / "junit.xml"), "coveragepy": str(out / "coverage.json")}


def test_missing_pytest_cov_adds_python_target_tool(tmp_path):
    _venv(tmp_path, pytest_cov=False)
    (p,), _ = _plan(tmp_path, _pkg())
    target = tmp_path / "audit" / "raw" / ".tools" / "python" / "root"
    assert p.temp_tools == [{"kind": "python-target", "target": str(target), "link": None,
                             "packages": {"pytest-cov": PINS["pytest-cov"], "coverage": PINS["coverage"]}}]
    assert p.extra_env["PYTHONPATH"] == str(target)
    assert any(a.startswith("--cov-report=json:") for a in p.argv)


def test_package_venv_wins_over_root_venv(tmp_path):
    _venv(tmp_path)
    (tmp_path / "svc").mkdir()
    sv = _venv(tmp_path / "svc")
    (p,), _ = _plan(tmp_path, _pkg("svc"))
    assert p.environment["path"] == str(sv) and p.cwd == str(tmp_path / "svc")


def test_virtual_env_used_as_external(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "elsewhere").mkdir()
    ext = _venv(tmp_path / "elsewhere")
    (p,), _ = _plan(project, _pkg(), environ={"VIRTUAL_ENV": str(ext)})
    assert p.environment == {"kind": "external", "path": str(ext)}
    assert p.argv[0] == str(ext / "bin" / "python")


def test_pythons_override_used_as_external_and_wins(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    _venv(project)
    (tmp_path / "other").mkdir()
    ext = _venv(tmp_path / "other")
    (p,), _ = _plan(project, _pkg(), pythons={".": str(ext / "bin" / "python")})
    assert p.environment == {"kind": "external", "path": str(ext)}
    assert p.argv[0] == str(ext / "bin" / "python")


def test_venv_without_python_is_not_set_up(tmp_path):
    _venv(tmp_path, python=False)
    plans, skipped = _plan(tmp_path, _pkg())
    assert plans == []
    assert skipped == [{"package_path": ".", "reason": "project not set up locally: .venv has no Python interpreter"}]


def test_no_venv_is_not_set_up(tmp_path):
    plans, skipped = _plan(tmp_path, _pkg())
    assert plans == [] and skipped[0]["reason"] == "project not set up locally: no virtual environment found"


def test_node_vitest_with_provider(tmp_path):
    nm = _node_modules(tmp_path)
    (p,), _ = _plan(tmp_path, _js())
    out = tmp_path / "audit" / "raw" / "tests" / "root" / "out"
    assert p.argv[:2] == [str(nm / ".bin" / "vitest"), "run"]
    assert "--coverage.reportsDirectory=%s" % (out / "coverage") in p.argv
    assert "--outputFile.junit=%s" % (out / "junit.xml") in p.argv
    assert p.temp_tools == []
    assert p.environment == {"kind": "node_modules", "path": str(nm)}
    assert p.bin_dirs == [str(nm / ".bin")]
    assert p.artifacts == {"junit": str(out / "junit.xml"), "istanbul": str(out / "coverage" / "coverage-summary.json")}


def test_node_vitest_without_provider_adds_vitest_tool(tmp_path):
    nm = _node_modules(tmp_path, provider=False)
    (p,), _ = _plan(tmp_path, _js())
    assert p.temp_tools == [{"kind": "vitest-provider", "packages": {"@vitest/coverage-v8": "2.1.9"},
                             "target": str(tmp_path / "audit" / "raw" / ".tools" / "node" / "root"),
                             "link": str(nm / "@vitest" / "coverage-v8")}]


def test_workspace_root_node_modules_used_for_subpackage(tmp_path):
    nm = _node_modules(tmp_path)
    (tmp_path / "web").mkdir()
    (p,), _ = _plan(tmp_path, _js("web"))
    assert p.argv[0] == str(nm / ".bin" / "vitest") and p.cwd == str(tmp_path / "web")


def test_subpackage_bin_dirs_include_package_and_root(tmp_path):
    root_nm = _node_modules(tmp_path)
    (tmp_path / "web").mkdir()
    pkg_nm = _node_modules(tmp_path / "web")
    (p,), _ = _plan(tmp_path, _js("web"))
    assert p.bin_dirs == [str(pkg_nm / ".bin"), str(root_nm / ".bin")]
    assert p.argv[0] == str(pkg_nm / ".bin" / "vitest")


def test_node_without_node_modules_is_not_set_up(tmp_path):
    plans, skipped = _plan(tmp_path, _js())
    assert plans == []
    assert skipped == [{"package_path": ".", "reason": "project not set up locally: node_modules not found"}]


def test_jest_gets_cache_directory_under_out(tmp_path):
    _node_modules(tmp_path, runner="jest", provider=False)
    (p,), _ = _plan(tmp_path, _js(runner="jest"))
    out = tmp_path / "audit" / "raw" / "tests" / "root" / "out"
    assert "--cacheDirectory=%s" % (out / "jest-cache") in p.argv
    assert p.temp_tools == []
    assert p.artifacts == {"jest_json": str(out / "jest.json"),
                           "istanbul": str(out / "coverage" / "coverage-summary.json")}


def test_script_runner_runs_manager_test(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (p,), _ = _plan(tmp_path, _js(runner="script", manager="pnpm"))
    assert p.argv == ["pnpm", "test"]
    assert "coverage not collected: unknown runner" in p.notes


def test_override_is_split_without_shell(tmp_path):
    _venv(tmp_path)
    (p,), _ = _plan(tmp_path, _pkg(), overrides={".": "pytest -q -k 'a b'"})
    assert p.argv == ["pytest", "-q", "-k", "a b"]
    assert p.artifacts == {} and p.temp_tools == []
    assert testplan.OVERRIDE_NOTE in p.notes


@pytest.mark.parametrize("cmd", ["env A=1 pytest", "A=1 pytest", "A=1 B=2 pytest"])
def test_override_with_env_assignment_rejected(cmd):
    with pytest.raises(ValueError, match="settings must come from the developer's setup"):
        testplan.parse_override(cmd)


def test_override_python_still_needs_venv(tmp_path):
    plans, skipped = _plan(tmp_path, _pkg(), overrides={".": "pytest"})
    assert plans == [] and skipped[0]["reason"].startswith("project not set up locally")


def test_override_for_package_without_runner(tmp_path):
    _venv(tmp_path)
    (p,), _ = _plan(tmp_path, _pkg(test_runner=None), overrides={".": "tox"})
    assert p.argv == ["tox"]


def test_extra_env_has_ci_bytecode_and_coverage_file(tmp_path):
    _venv(tmp_path)
    (p,), _ = _plan(tmp_path, _pkg())
    out = tmp_path / "audit" / "raw" / "tests" / "root" / "out"
    assert p.extra_env["CI"] == "true"
    assert p.extra_env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert p.extra_env["COVERAGE_FILE"] == str(out / ".coverage")


def test_plan_digest_changes_with_argv_or_environment(tmp_path):
    _venv(tmp_path)
    plans, skipped = _plan(tmp_path, _pkg())
    d1 = testplan.plan_digest(plans, skipped)
    assert d1 == testplan.plan_digest(*_plan(tmp_path, _pkg()))
    assert d1 != testplan.plan_digest(*_plan(tmp_path, _pkg(), overrides={".": "pytest"}))
    plans[0].environment = {"kind": "external", "path": "/x"}
    assert d1 != testplan.plan_digest(plans, skipped)


def test_to_json_has_no_host_paths(tmp_path):
    project = tmp_path / "my prø ject"
    project.mkdir()
    _venv(project, pytest_cov=False)
    (p,), _ = _plan(project, _pkg())
    text = json.dumps(p.to_json(project, str(tmp_path)))
    assert str(project) not in text and str(tmp_path) not in text
    assert "<project>/.venv/bin/python" in text


def test_no_package_cap(tmp_path):
    _venv(tmp_path)
    pkgs = [_pkg("p%02d" % i) for i in range(11, -1, -1)]
    pkgs.append(_pkg("zz", has_tests=False, test_runner=None))
    plans, skipped = _plan(tmp_path, *pkgs)
    assert [p.package_path for p in plans] == ["p%02d" % i for i in range(12)]
    assert skipped == [{"package_path": "zz", "reason": "no tests"}]
    assert not hasattr(testplan, "MAX_RUNS")


def test_no_runner_and_unknown_manager_skipped(tmp_path):
    plans, skipped = _plan(tmp_path, _pkg("a", test_runner=None), _js("b", runner="script", manager="bun"))
    assert plans == []
    assert skipped == [{"package_path": "a", "reason": "no test runner determined"},
                       {"package_path": "b", "reason": "no test runner determined"}]


def test_plan_py_fixture_with_venv(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path)
    _venv(repo)
    plans, skipped = _plan(repo, *discover.discover(repo)["packages"])
    assert skipped == [] and len(plans) == 1 and plans[0].runner == "pytest"


def test_pkg_slug_unchanged():
    assert testplan.pkg_slug(".") == "root" and testplan.pkg_slug("web") == "web"
    assert testplan.pkg_slug("a/b").startswith("a__b-") and os.sep not in testplan.pkg_slug("../x")


def test_strip_coverage_removes_only_coverage_flags():
    argv = ["vitest", "run", "--coverage", "--coverage.reporter=json-summary", "--reporter=junit",
            "py", "--cov=.", "--cov-branch", "--cov-report=json:x", "-q"]
    assert testplan.strip_coverage(argv) == ["vitest", "run", "--reporter=junit", "py", "-q"]


def test_vitest_unknown_version_drops_coverage_flags(tmp_path):
    nm = _node_modules(tmp_path, provider=False)
    (nm / "vitest" / "package.json").write_text("not json")
    (p,), _ = _plan(tmp_path, _js())
    assert not any(a.startswith("--cov") for a in p.argv)
    assert "coverage not measured: vitest version unknown" in p.notes and p.temp_tools == []


def test_broken_project_venv_does_not_fall_through_to_active_venv(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    _venv(project, python=False)
    (tmp_path / "other").mkdir()
    ext = _venv(tmp_path / "other")
    plans, skipped = _plan(project, _pkg(), environ={"VIRTUAL_ENV": str(ext)})
    assert plans == []
    assert skipped == [{"package_path": ".", "reason": "project not set up locally: .venv has no Python interpreter"}]


# ---- .NET -----------------------------------------------------------------------------------------
SDK = lambda cwd, env: "11.0.101"  # noqa: E731


def _dotnet_repo(tmp_path, restored=True):
    repo = make_fixture_repo("dotnet-app", tmp_path, git=False)
    if restored:
        for proj in repo.rglob("*.csproj"):
            (proj.parent / "obj").mkdir(exist_ok=True)
            (proj.parent / "obj" / "project.assets.json").write_text("{}")
    return repo


def _dotnet_plan(repo, path=".", sdk_probe=SDK):
    inv = discover.discover(repo)
    plans, skipped = testplan.plan_tests(inv, repo, VERSIONS, {"PATH": "/usr/bin"}, repo / "audit" / "raw" / "tests",
                                         sdk_probe=sdk_probe)
    return next((p for p in plans if p.package_path == path), None), skipped


def test_dotnet_plan_steps_and_flags(tmp_path):
    repo = _dotnet_repo(tmp_path)
    plan, _ = _dotnet_plan(repo)
    assert plan.ecosystem == "dotnet" and plan.manager == "dotnet" and plan.tests is True
    assert plan.argv == []
    assert [s["phase"] for s in plan.steps] == ["build", "test", "vulnerable"]
    build, test, vuln = (s["argv"] for s in plan.steps)
    out = repo / "audit" / "raw" / "tests" / "root" / "out"
    assert build[:4] == ["dotnet", "build", str(repo / "DotnetApp.sln"), "--no-restore"]
    assert "-p:CustomBeforeMicrosoftCommonTargets=%s" % (out / "audit.targets") in build
    assert "-p:AuditSarifDir=%s/" % (out / "analyzers") in build
    assert test[:3] == ["dotnet", "test", str(repo / "DotnetApp.sln")]
    assert "--no-build" in test and "--no-restore" in test and "XPlat Code Coverage" in test
    assert test[test.index("--results-directory") + 1] == str(out / "results")
    assert vuln == ["dotnet", "list", str(repo / "DotnetApp.sln"), "package", "--vulnerable", "--include-transitive",
                    "--no-restore", "--format", "json"]
    assert plan.steps[2]["stdout"] == str(out / "vulnerable.json")
    assert all(a != "restore" for s in plan.steps for a in s["argv"][1:2])
    assert plan.extra_env["DOTNET_CLI_TELEMETRY_OPTOUT"] == "1" and plan.extra_env["DOTNET_NOLOGO"] == "1"
    assert plan.extra_env["DOTNET_SKIP_FIRST_TIME_EXPERIENCE"] == "1" and plan.extra_env["CI"] == "true"
    assert plan.environment == {"kind": "dotnet-sdk", "path": "11.0.101"}
    assert plan.artifacts == {"trx_dir": str(out / "results"), "cobertura_dir": str(out / "results"),
                              "sarif_dir": str(out / "analyzers"), "vulnerable": str(out / "vulnerable.json"),
                              "sarif_projects": ["Shop.Api", "Shop.Data", "Shop.Tests"]}
    assert plan.temp_tools == []
    assert "<Project>" in testplan.AUDIT_TARGETS and "$(AuditSarifDir)$(MSBuildProjectName)" in testplan.AUDIT_TARGETS
    assert "<AnalysisModeSecurity>All</AnalysisModeSecurity>" in testplan.AUDIT_TARGETS


def test_dotnet_package_without_tests_gets_build_only_plan(tmp_path):
    repo = _dotnet_repo(tmp_path)
    plan, skipped = _dotnet_plan(repo, "tools/Standalone")
    assert plan.tests is False
    assert [s["phase"] for s in plan.steps] == ["build", "vulnerable"]
    assert {"package_path": "tools/Standalone", "reason": "no tests"} in skipped
    assert "trx_dir" not in plan.artifacts and "sarif_dir" in plan.artifacts


def test_dotnet_unrestored_project_skips_package(tmp_path):
    repo = _dotnet_repo(tmp_path)
    (repo / "src" / "Shop.Data" / "obj" / "project.assets.json").unlink()
    plan, skipped = _dotnet_plan(repo)
    assert plan is None
    reason = next(s["reason"] for s in skipped if s["package_path"] == ".")
    assert reason == "project not set up locally: src/Shop.Data/Shop.Data.csproj is not restored"


def test_dotnet_no_sdk_skips(tmp_path):
    repo = _dotnet_repo(tmp_path)
    plan, skipped = _dotnet_plan(repo, sdk_probe=lambda cwd, env: None)
    assert plan is None
    assert {"package_path": ".", "reason": "project not set up locally: dotnet SDK not found"} in skipped


def test_dotnet_without_coverlet_uses_dotnet_coverage(tmp_path):
    repo = _dotnet_repo(tmp_path)
    proj = repo / "tests" / "Shop.Tests" / "Shop.Tests.csproj"
    proj.write_text(proj.read_text().replace('<PackageReference Include="coverlet.collector" />', ""))
    plan, _ = _dotnet_plan(repo)
    out = repo / "audit" / "raw" / "tests" / "root" / "out"
    tool = plan.temp_tools[0]
    assert tool["kind"] == "dotnet-tool" and tool["packages"] == {"dotnet-coverage": PINS["dotnet-coverage"]}
    assert tool["target"] == str(repo / "audit" / "raw" / ".tools" / "dotnet" / "root")
    test = plan.steps[1]["argv"]
    assert test[0] == str(Path(tool["target"]) / "dotnet-coverage") and test[1] == "collect"
    assert test[test.index("-o") + 1] == str(out / "coverage.cobertura.xml")
    assert test[test.index("--") + 1:test.index("--") + 3] == ["dotnet", "test"]
    assert "XPlat Code Coverage" not in test
    assert plan.artifacts["cobertura"] == str(out / "coverage.cobertura.xml") and "cobertura_dir" not in plan.artifacts


def test_dotnet_mtp_skips_test_step(tmp_path):
    repo = _dotnet_repo(tmp_path)
    gj = repo / "global.json"
    gj.write_text(json.dumps({"sdk": {"version": "11.0.100"}, "test": {"runner": "Microsoft.Testing.Platform"}}))
    plan, _ = _dotnet_plan(repo)
    assert [s["phase"] for s in plan.steps] == ["build", "vulnerable"]
    assert "tests not run: Microsoft.Testing.Platform runner not supported yet" in plan.notes
    assert plan.tests is False


def test_plan_digest_changes_with_steps(tmp_path):
    repo = _dotnet_repo(tmp_path)
    inv = discover.discover(repo)
    args = (inv, repo, VERSIONS, {}, repo / "audit" / "raw" / "tests")
    plans, skipped = testplan.plan_tests(*args, sdk_probe=SDK)
    digest = testplan.plan_digest(plans, skipped)
    plans[0].steps[0]["argv"].append("-p:Extra=1")
    assert testplan.plan_digest(plans, skipped) != digest


def test_dotnet_command_override_rejected(tmp_path):
    repo = _dotnet_repo(tmp_path)
    inv = discover.discover(repo)
    with pytest.raises(ValueError, match="not supported for .NET"):
        testplan.plan_tests(inv, repo, VERSIONS, {}, repo / "audit" / "raw" / "tests", {".": "dotnet test"},
                            sdk_probe=SDK)


def test_dotnet_two_solutions_cwd_is_solution_folder(tmp_path):
    repo = _dotnet_repo(tmp_path)
    shutil_copy = (repo / "DotnetApp.sln").read_text()
    (repo / "Other.sln").write_text(shutil_copy)
    plan, _ = _dotnet_plan(repo, "Other.sln")
    assert plan.cwd == str(repo) and plan.steps[0]["argv"][2] == str(repo / "Other.sln")


# ---- final review fixes ----------------------------------------------------------------------------
def test_dotnet_vulnerable_lookup_never_restores(tmp_path):
    plan, _ = _dotnet_plan(_dotnet_repo(tmp_path))
    assert "--no-restore" in plan.steps[-1]["argv"]


def test_dotnet_sdk_probe_gets_no_credentials(tmp_path):
    seen = {}

    def probe(cwd, env):
        seen.update(env)
        return "11.0.101"
    repo = _dotnet_repo(tmp_path)
    inv = discover.discover(repo)
    testplan.plan_tests(inv, repo, VERSIONS, {"PATH": "/usr/bin", "ANTHROPIC_API_KEY": "x", "GH_TOKEN": "y"},
                        repo / "audit" / "raw" / "tests", sdk_probe=probe)
    assert seen and "ANTHROPIC_API_KEY" not in seen and "GH_TOKEN" not in seen and seen["PATH"] == "/usr/bin"


@pytest.mark.parametrize("paths_value, planned", [([".dotnet"], False), (["$host$"], True)])
def test_dotnet_project_local_sdk_is_never_probed(tmp_path, paths_value, planned):
    import json as _json
    repo = _dotnet_repo(tmp_path)
    (repo / "global.json").write_text(_json.dumps({"sdk": {"version": "11.0.100", "paths": paths_value}}))
    calls = []
    plan, skipped = _dotnet_plan(repo, sdk_probe=lambda cwd, env: calls.append(cwd) or "11.0.101")
    if planned:
        assert plan is not None
    else:
        assert plan is None and not calls
        reason = next(s["reason"] for s in skipped if s["package_path"] == ".")
        assert "sdk.paths" in reason and ".dotnet" in reason


def test_dotnet_analyzers_forced_with_global_properties(tmp_path):
    plan, _ = _dotnet_plan(_dotnet_repo(tmp_path))
    build = plan.steps[0]["argv"]
    for prop in ("RunAnalyzers=true", "RunAnalyzersDuringBuild=true", "EnableNETAnalyzers=true",
                 "AnalysisModeSecurity=All", "TreatWarningsAsErrors=false"):
        assert "-p:" + prop in build, prop


def test_dotnet_mtp_package_listed_as_skipped(tmp_path):
    repo = _dotnet_repo(tmp_path)
    (repo / "global.json").write_text('{"sdk": {"version": "11.0.100"}, "test": {"runner": "Microsoft.Testing.Platform"}}')
    plan, skipped = _dotnet_plan(repo)
    assert plan.tests is False
    assert {"package_path": ".", "reason": testplan.MTP_NOTE} in skipped


def test_dotnet_and_node_package_at_same_path_get_separate_dirs(tmp_path):
    import json as _json
    repo = _dotnet_repo(tmp_path)
    (repo / "package.json").write_text(_json.dumps({"name": "tooling", "scripts": {"test": "jest"},
                                                    "devDependencies": {"jest": "29.7.0"}}))
    (repo / "package-lock.json").write_text("{}")
    _node_modules(repo, runner="jest", provider=False, version="29.7.0")
    (repo / "x.test.js").write_text("test('a', () => {})\n")
    inv = discover.discover(repo)
    assert sorted(p["ecosystem"] for p in inv["packages"] if p["path"] == ".") == ["dotnet", "javascript"]
    plans, skipped = testplan.plan_tests(inv, repo, VERSIONS, {"PATH": "/usr/bin"}, repo / "audit" / "raw" / "tests",
                                         sdk_probe=SDK)
    roots = [(p.ecosystem, p.artifacts) for p in plans if p.package_path == "."]
    dirs = [testplan.out_dir_of(p) for p in plans if p.package_path == "."]
    assert len(dirs) == 2 and len(set(dirs)) == 2, (roots, skipped)


# ---- JVM --------------------------------------------------------------------------------------------
from auditlib import jvm  # noqa: E402

JAVA21 = lambda env: 21  # noqa: E731
GRADLE_URL = "https://services.gradle.org/distributions/gradle-9.9.4-bin.zip"
MAVEN_URL = "https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/3.9.16/apache-maven-3.9.16-bin.zip"
MAVEN_FLAGS = ["-o", "-B", "-ntp", "-Dstyle.color=never", "-Dmaven.test.failure.ignore=true",
               "-Ddevelocity.scan.disabled=true", "-Dgradle.scan.disabled=true"]
GRADLE_FLAGS = ["--offline", "--no-daemon", "--console=plain", "--no-build-cache", "--no-scan",
                "-Porg.gradle.java.installations.auto-download=false"]
FORBIDDEN = {"clean", "package", "verify", "install", "deploy", "build", "assemble", "publish", "bootRun",
             "spring-boot:run"}


def _exe(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)
    return path


def _jvm_repo(tmp_path, name, downloaded=True):
    repo = make_fixture_repo(name, tmp_path, git=False)
    home = tmp_path / "home"
    if downloaded and name == "kotlin-app":
        _exe(jvm.gradle_dist_dir(GRADLE_URL, home / ".gradle") / "gradle-9.9.4" / "bin" / "gradle")
    elif downloaded:
        _exe(jvm.maven_dist_dirs(MAVEN_URL, home / ".m2")[0] / "apache-maven-3.9.16" / "bin" / "mvn")
    return repo, home


def _jvm_plan(repo, home, java_probe=JAVA21, environ=None, inv=None):
    inv = inv or discover.discover(repo)
    env = dict({"PATH": "/usr/bin", "HOME": str(home)}, **(environ or {}))
    plans, skipped = testplan.plan_tests(inv, repo, VERSIONS, env, repo / "audit" / "raw" / "tests",
                                         java_probe=java_probe)
    return next((p for p in plans if p.ecosystem == "jvm"), None), skipped


def test_jvm_maven_plan_steps_and_flags(tmp_path):
    repo, home = _jvm_repo(tmp_path, "java-app")
    plan, skipped = _jvm_plan(repo, home)
    assert skipped == [] and plan.manager == "maven" and plan.runner == "maven-surefire" and plan.tests is True
    assert [s["phase"] for s in plan.steps] == ["build", "test", "coverage", "deps", "analyze", "vulnerable"]
    build, test, cov, deps, analyze, vuln = plan.steps
    mvn = str(jvm.maven_dist_dirs(MAVEN_URL, home / ".m2")[0] / "apache-maven-3.9.16" / "bin" / "mvn")
    out = repo / "audit" / "raw" / "tests" / "root" / "out"
    for step in (build, test, deps):
        assert step["argv"][0] == mvn and step["argv"][1:3] == ["-f", str(repo / "pom.xml")]
        assert step["argv"][3:3 + len(MAVEN_FLAGS)] == MAVEN_FLAGS
    assert build["argv"][-1] == "test-compile"
    assert "test" in test["argv"]
    (argline,) = [a for a in test["argv"] if a.startswith("-DargLine=")]
    assert argline.startswith("-DargLine=-javaagent:") and str(out / "jacoco" / "jacoco.exec") in argline
    # dependency:list cannot resolve sibling modules on its own: it shares the run with test-compile
    assert deps["argv"][-5:] == ["test-compile", "dependency:list", "-DoutputFile=target/audit-deps.txt",
                                 "dependency:build-classpath", "-Dmdep.outputFile=target/audit-classpath.txt"]
    assert cov["argv"][1:4] == ["-jar", str(Path(plan.temp_tools[0]["target"]) / "org.jacoco.cli-0.8.16-nodeps.jar"),
                                "report"]
    assert cov["expand"]["@EXEC@"] == {"glob": str(out / "jacoco" / "*.exec")}
    assert "-sarif=%s" % (out / "spotbugs.sarif") in analyze["argv"] and "-textui" in analyze["argv"]
    assert analyze["argv"][analyze["argv"].index("-auxclasspathFromFile") + 1] == str(out / "auxclasspath.txt")
    assert vuln == {"phase": "vulnerable", "argv": [], "stdout": None, "internal": "osv"}
    every = [a for s in plan.steps for a in s["argv"]]
    assert not FORBIDDEN & set(every)
    assert plan.artifacts["class_dirs"] == [str(repo / m / "target" / "classes") for m in ("api", "data", "tools")]
    assert plan.artifacts["source_dirs"] == ["api/src/main/java", "data/src/main/java", "tools/src/main/java"]
    assert plan.artifacts["junit_dirs"] == [str(repo / m / "target" / "surefire-reports") for m in ("api", "data", "tools")]
    assert plan.artifacts["deps"] == [[str(repo / "target" / "audit-deps.txt"), "pom.xml"]] + [
        [str(repo / m / "target" / "audit-deps.txt"), m + "/pom.xml"] for m in ("api", "data", "tools")]
    assert plan.artifacts["classpath_files"] == [str(repo / m / "target" / "audit-classpath.txt")
                                                 for m in (".", "api", "data", "tools")]
    assert plan.artifacts["own_modules"] == ["com.example.shop:shop-api", "com.example.shop:shop-data",
                                             "com.example.shop:shop-parent", "com.example.shop:shop-tools"]
    assert plan.temp_tools == [{"kind": "jvm-jars", "target": str(repo / "audit" / "raw" / ".tools" / "jvm" / "root"),
                                "link": None, "packages": {k: v["version"] for k, v in VERSIONS["jvm_tools"].items()}}]
    assert plan.extra_env == {"CI": "true"}
    assert any(n.startswith("build tool: maven 3.9.16 (downloaded by the wrapper") for n in plan.notes)
    assert any("build scripts and plugins run" in n for n in plan.notes)


def test_jvm_gradle_plan_steps_and_flags(tmp_path):
    repo, home = _jvm_repo(tmp_path, "kotlin-app")
    plan, skipped = _jvm_plan(repo, home)
    assert skipped == [] and plan.manager == "gradle" and plan.runner == "gradle-test"
    assert [s["phase"] for s in plan.steps] == ["build", "test", "coverage", "deps", "analyze", "vulnerable"]
    out = repo / "audit" / "raw" / "tests" / "root" / "out"
    build, test, _, deps, _, _ = plan.steps
    for step in (build, test, deps):
        argv = step["argv"]
        assert argv[1:1 + len(GRADLE_FLAGS)] == GRADLE_FLAGS
        assert argv[argv.index("--init-script") + 1] == str(out / "audit.gradle")
        assert argv[argv.index("-p") + 1] == str(repo)
    assert build["argv"][-1] == "testClasses" and test["argv"][-2:] == ["test", "--continue"]
    assert deps["argv"][-1] == "auditDependencies"
    init = plan.artifacts["files"][str(out / "audit.gradle")]
    assert "@OUT@" not in init and str(out) in init and "org.jacoco.agent-0.8.16-runtime.jar" in init
    assert "auditDependencies" in init and "junitXml" in init and "softwareProjectAudit.disableTaskTypes" in init
    assert plan.artifacts["junit_dirs"] == [str(out / "test-results")]
    assert plan.artifacts["deps"] == str(out / "dependencies.json")
    assert str(repo / "app" / "build" / "classes" / "kotlin" / "main") in plan.artifacts["class_dirs"]
    assert plan.artifacts["source_dirs"] == ["app/src/main/kotlin"]
    assert not FORBIDDEN & {a for s in plan.steps for a in s["argv"]}


def test_jvm_plan_never_runs_wrapper(tmp_path):
    for name in ("java-app", "kotlin-app"):
        repo, home = _jvm_repo(tmp_path / name, name)
        (repo / "mvnw").write_text("#!/bin/sh\n")
        (repo / "gradlew").write_text("#!/bin/sh\n")
        plan, _ = _jvm_plan(repo, home, environ={"PATH": str(repo)})
        text = json.dumps([s["argv"] for s in plan.steps])
        assert "mvnw" not in text and "gradlew" not in text and "gradle-wrapper.jar" not in text


def test_jvm_wrapper_not_downloaded_skips(tmp_path):
    repo, home = _jvm_repo(tmp_path, "kotlin-app", downloaded=False)
    plan, skipped = _jvm_plan(repo, home)
    assert plan is None
    assert skipped == [{"package_path": ".",
                        "reason": "project not set up locally: the wrapper's gradle 9.9.4 is not downloaded"}]


def test_jvm_no_jdk_skips(tmp_path):
    repo, home = _jvm_repo(tmp_path, "java-app")
    plan, skipped = _jvm_plan(repo, home, java_probe=lambda env: None)
    assert plan is None and skipped[0]["reason"] == "project not set up locally: no JDK found (java)"


def test_jvm_jdk_too_old_skips(tmp_path):
    repo, home = _jvm_repo(tmp_path, "java-app")
    plan, skipped = _jvm_plan(repo, home, java_probe=lambda env: 17)
    assert plan is None
    assert skipped[0]["reason"] == "project not set up locally: needs JDK 21 (pom.xml), found JDK 17"


def test_jvm_toolchain_allows_older_host_jdk(tmp_path):
    repo, home = _jvm_repo(tmp_path, "kotlin-app")
    build = repo / "app" / "build.gradle.kts"
    build.write_text(build.read_text().replace("java {", "java {\n    toolchain { languageVersion = "
                                                         "JavaLanguageVersion.of(21) }"))
    plan, skipped = _jvm_plan(repo, home, java_probe=lambda env: 17)
    assert plan is not None and skipped == []
    assert any("Gradle toolchain asks for JDK 21" in n for n in plan.notes)


def test_jvm_android_build_not_run(tmp_path):
    repo, home = _jvm_repo(tmp_path, "kotlin-app")
    inv = discover.discover(repo)
    inv["packages"][0]["android"] = True
    plan, skipped = _jvm_plan(repo, home, inv=inv)
    assert plan is None and skipped == [{"package_path": ".", "reason": "not run: Android build"}]


def test_jvm_plan_adds_installer_switches(tmp_path):
    repo, home = _jvm_repo(tmp_path, "java-app")
    inv = discover.discover(repo)
    inv["packages"][0]["build_plugins"].append("com.github.eirslett:frontend-maven-plugin")
    plan, _ = _jvm_plan(repo, home, inv=inv)
    for step in plan.steps[:4]:
        if step["argv"] and step["argv"][0].endswith("mvn"):
            assert "-Dskip.npm" in step["argv"]
    assert "frontend-maven-plugin switched off: downloads Node and runs npm install" in plan.notes


def test_jvm_blocker_plugin_not_run(tmp_path, monkeypatch):
    from auditlib import jvmplugins
    monkeypatch.setattr(jvmplugins, "KNOWN", jvmplugins.KNOWN + (
        {"id": "com.example:fetch-maven-plugin", "manager": "maven", "what": "downloads tools", "skip": None},))
    repo, home = _jvm_repo(tmp_path, "java-app")
    inv = discover.discover(repo)
    inv["packages"][0]["build_plugins"].append("com.example:fetch-maven-plugin")
    plan, skipped = _jvm_plan(repo, home, inv=inv)
    assert plan is None
    assert skipped[0]["reason"] == ("not run: fetch-maven-plugin downloads tools and has no switch to turn it off "
                                    "(it would install or connect outside this machine)")


def test_jvm_package_without_tests_build_only(tmp_path):
    repo, home = _jvm_repo(tmp_path, "java-app")
    inv = discover.discover(repo)
    inv["packages"][0].update(has_tests=False, test_runner=None, test_modules=[])
    plan, skipped = _jvm_plan(repo, home, inv=inv)
    assert [s["phase"] for s in plan.steps] == ["build", "deps", "analyze", "vulnerable"]
    assert plan.tests is False and skipped == [{"package_path": ".", "reason": "no tests"}]


def test_jvm_literal_argline_notes_coverage(tmp_path):
    repo, home = _jvm_repo(tmp_path, "java-app")
    pom = repo / "api" / "pom.xml"
    pom.write_text(pom.read_text().replace("</dependencies>", "</dependencies><build><plugins><plugin><artifactId>"
                                           "maven-surefire-plugin</artifactId><configuration><argLine>-Xmx1g"
                                           "</argLine></configuration></plugin></plugins></build>"))
    plan, _ = _jvm_plan(repo, home)
    assert [s["phase"] for s in plan.steps] == ["build", "test", "deps", "analyze", "vulnerable"]
    assert not [a for a in plan.steps[1]["argv"] if a.startswith("-DargLine")]
    assert "coverage not measured: api/pom.xml sets a literal Surefire argLine" in plan.notes


def test_jvm_command_override_rejected(tmp_path):
    repo, home = _jvm_repo(tmp_path, "java-app")
    with pytest.raises(ValueError, match="not supported for JVM"):
        testplan.plan_tests(discover.discover(repo), repo, VERSIONS, {"HOME": str(home)},
                            repo / "audit" / "raw" / "tests", overrides={".": "mvn test"}, java_probe=JAVA21)


def test_jvm_probe_gets_no_credentials(tmp_path):
    seen = {}

    def probe(env):
        seen.update(env)
        return 21
    repo, home = _jvm_repo(tmp_path, "java-app")
    _jvm_plan(repo, home, java_probe=probe, environ={"ORG_GRADLE_PROJECT_key": "x", "GH_TOKEN": "y"})
    assert seen and "ORG_GRADLE_PROJECT_key" not in seen and "GH_TOKEN" not in seen


def test_jvm_java_tool_options_named_in_notes(tmp_path):
    repo, home = _jvm_repo(tmp_path, "java-app")
    plan, _ = _jvm_plan(repo, home, environ={"JAVA_TOOL_OPTIONS": "-Dx=1"})
    assert "JAVA_TOOL_OPTIONS is set in your environment and passed to the build" in plan.notes


def test_jvm_plan_digest_changes_with_steps(tmp_path):
    repo, home = _jvm_repo(tmp_path, "java-app")
    plan, skipped = _jvm_plan(repo, home)
    before = testplan.plan_digest([plan], skipped)
    plan.steps[0]["argv"].append("-DskipTests")
    assert testplan.plan_digest([plan], skipped) != before
    plan.steps[0]["argv"].pop()
    plan.artifacts["files"] = {"x": "y"}
    assert testplan.plan_digest([plan], skipped) != before


def test_gradle_init_script_has_no_string_split_across_lines():
    from auditlib import testplan
    script = testplan.render_gradle_init("/o", "/a.jar")
    for n, line in enumerate(script.splitlines(), 1):
        code = line.split("//", 1)[0] if not line.lstrip().startswith("def auditOut") else line
        assert code.count("'") % 2 == 0, "unterminated quote on line %d: %s" % (n, line)


def test_jvm_gradle_class_dirs_only_for_existing_sources(tmp_path):
    repo, home = _jvm_repo(tmp_path, "kotlin-app")
    (repo / "src" / "main" / "java").mkdir(parents=True)
    (repo / "build.gradle.kts").write_text("plugins { java }\n")
    (repo / "src" / "main" / "java" / "Root.java").write_text("class Root {}\n")
    plan, _ = _jvm_plan(repo, home)
    assert plan.artifacts["class_dirs"] == [str(repo / "build" / "classes" / "java" / "main"),
                                            str(repo / "app" / "build" / "classes" / "kotlin" / "main")]
    assert plan.artifacts["source_dirs"] == ["src/main/java", "app/src/main/kotlin"]
