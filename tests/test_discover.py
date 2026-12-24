import pytest
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from helpers import SKILL_DIR

from auditlib import discover
from helpers import make_fixture_repo

AUDIT_PY = SKILL_DIR / "scripts" / "audit.py"


def test_discover_python_fixture(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path)
    inv = discover.discover(repo)
    assert inv["stacks"] == ["python"]
    assert len(inv["packages"]) == 1
    pkg = inv["packages"][0]
    assert pkg["manager"] == "pip"
    assert pkg["runtime_version"] == "3.12"
    assert pkg["runtime_version_source"] == ".python-version"
    assert pkg["test_runner"] == "pytest"
    assert pkg["has_tests"] is True
    assert inv["github_workflows"] is True
    assert inv["ci_files"] == [".github/workflows/ci.yml"]
    assert inv["dockerfiles"] == ["Dockerfile"]
    assert inv["git"]["is_repo"] and inv["git"]["has_commits"] and not inv["git"]["dirty"]
    assert set(inv) == {
        "project", "git", "stacks", "packages", "ci_files", "github_workflows", "dockerfiles",
        "compose_files", "iac_files", "k8s_files", "env_templates", "migrations_dirs", "docs",
        "ai_sdks", "unsupported_stacks", "file_counts"}


def test_discover_ts_fixture(tmp_path):
    repo = make_fixture_repo("ts-app", tmp_path)
    inv = discover.discover(repo)
    assert inv["stacks"] == ["javascript"]
    pkg = inv["packages"][0]
    assert pkg["manager"] == "npm"
    assert pkg["lockfile"] == "package-lock.json"
    assert pkg["runtime_version"] == "22"
    assert pkg["runtime_version_source"] == ".nvmrc"
    assert pkg["test_runner"] == "vitest"
    assert pkg["has_tests"] is True


def test_discover_excludes_node_modules(tmp_path):
    repo = make_fixture_repo("ts-app", tmp_path, git=False)
    (repo / "node_modules" / "x").mkdir(parents=True)
    (repo / "node_modules" / "x" / "package.json").write_text("{}")
    (repo / ".venv" / "lib").mkdir(parents=True)
    (repo / ".venv" / "lib" / "x.py").write_text("x = 1\n")
    inv = discover.discover(repo)
    assert [p["path"] for p in inv["packages"]] == ["."]
    assert ".py" not in inv["file_counts"]
    assert ".json" in inv["file_counts"]
    assert inv["file_counts"][".json"] == 3  # package.json, package-lock.json, tsconfig.json


def test_discover_does_not_follow_symlinks(tmp_path):
    repo = make_fixture_repo("ts-app", tmp_path, git=False)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "evil.py").write_text("x = 1\n")
    os.symlink(outside, repo / "link")
    inv = discover.discover(repo)
    assert ".py" not in inv["file_counts"]


def test_discover_non_git_folder(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path, git=False)
    inv = discover.discover(repo)
    assert inv["git"] == {"is_repo": False, "commit": None, "branch": None,
                          "dirty": False, "has_commits": False}


def test_discover_git_without_commits(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path, git=False)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    git = discover.discover(repo)["git"]
    assert git["is_repo"] and not git["has_commits"] and git["commit"] is None


def test_discover_monorepo_two_packages(tmp_path):
    mono = tmp_path / "mono"
    (mono / "apps").mkdir(parents=True)
    shutil.copytree(make_fixture_repo("py-app", tmp_path / "a", git=False), mono / "apps" / "py-app")
    shutil.copytree(make_fixture_repo("ts-app", tmp_path / "b", git=False), mono / "apps" / "ts-app")
    inv = discover.discover(mono)
    assert [p["path"] for p in inv["packages"]] == ["apps/py-app", "apps/ts-app"]
    assert inv["stacks"] == ["javascript", "python"]
    assert inv["packages"][0]["test_runner"] == "pytest"
    assert inv["packages"][1]["test_runner"] == "vitest"
    assert inv["dockerfiles"] == ["apps/py-app/Dockerfile"]
    assert inv["github_workflows"] is True


def test_discover_reports_unsupported_stack(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path, git=False)
    (repo / "go.mod").write_text("module x\n")
    assert "go" in discover.discover(repo)["unsupported_stacks"]


def test_discover_manager_and_runtime_rules(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nrequires-python = ">=3.10,<3.13"\ndependencies = ["openai>=1", "langchain-core"]\n')
    (tmp_path / "poetry.lock").write_text("")
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "package.json").write_text(json.dumps({
        "engines": {"node": ">=18.2"}, "scripts": {"test": "mocha"},
        "dependencies": {"@ai-sdk/openai": "1", "ai": "3"}}))
    (tmp_path / "web" / "pnpm-lock.yaml").write_text("")
    inv = discover.discover(tmp_path)
    py, js = inv["packages"][0], inv["packages"][1]
    assert (py["manager"], py["runtime_version"], py["runtime_version_source"]) == ("poetry", "3.10", "pyproject.toml")
    assert py["test_runner"] is None and py["has_tests"] is False
    assert (js["manager"], js["runtime_version"], js["test_runner"]) == ("pnpm", "18", "script")
    assert inv["ai_sdks"] == ["@ai-sdk/openai", "ai", "langchain-core", "openai"]


def test_discover_package_json_only_and_default_test_script(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps(
        {"scripts": {"test": 'echo "Error: no test specified" && exit 1'}}))
    pkg = discover.discover(tmp_path)["packages"][0]
    assert (pkg["manager"], pkg["lockfile"], pkg["test_runner"], pkg["runtime_version"]) == ("npm", None, None, None)


def test_discover_cli_writes_inventory_and_rotates(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path)
    (repo / "audit" / "raw").mkdir(parents=True)
    (repo / "audit" / "report.md").write_text("old draft\n")
    r = subprocess.run([sys.executable, str(AUDIT_PY), "discover", "--project", str(repo)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    inv = json.loads((repo / "audit" / "raw" / "inventory.json").read_text())
    assert inv["packages"][0]["manager"] == "pip"
    assert inv["git"]["dirty"] is False  # audit/ itself does not make the tree dirty
    moved = list((repo / "audit" / "history").glob("*/report.md"))
    assert len(moved) == 1 and moved[0].read_text() == "old draft\n"
    assert "python" in r.stdout


def _git_cfg(repo, key, value):
    subprocess.run(["git", "config", key, value], cwd=repo, check=True)


def test_git_fsmonitor_not_executed(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path)
    marker = tmp_path / "fsmonitor-ran"
    _git_cfg(repo, "core.fsmonitor", "touch %s; true" % marker)
    discover.discover(repo)
    assert not marker.exists()


def test_git_filter_driver_not_executed(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path)
    marker = tmp_path / "filter-ran"
    (repo / ".gitattributes").write_text("* filter=evil\n")
    subprocess.run(["git", "add", ".gitattributes"], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=f", "-c", "user.email=f@example.invalid",
                    "-c", "core.hooksPath=/dev/null", "commit", "-q", "-m", "attrs"], cwd=repo, check=True)
    cmd = "touch %s; cat" % marker
    _git_cfg(repo, "filter.evil.clean", cmd)
    _git_cfg(repo, "filter.evil.process", cmd)
    os.utime(repo / "requirements.txt", (1, 1))  # stat-dirty tracked file
    inv = discover.discover(repo)
    assert not marker.exists()
    assert isinstance(inv["git"]["dirty"], bool)


def test_dirty_detects_modified_tracked_file(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path)
    (repo / "requirements.txt").write_text("requests==2.19.1\n")
    assert discover.discover(repo)["git"]["dirty"] is True


def test_dirty_detects_deleted_untracked_and_staged(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path)
    (repo / "Dockerfile").unlink()
    assert discover.discover(repo)["git"]["dirty"] is True
    repo = make_fixture_repo("py-app", tmp_path / "u")
    (repo / "new.txt").write_text("x")
    assert discover.discover(repo)["git"]["dirty"] is True
    repo = make_fixture_repo("py-app", tmp_path / "s")
    (repo / "new.txt").write_text("x")
    subprocess.run(["git", "add", "new.txt"], cwd=repo, check=True)
    assert discover.discover(repo)["git"]["dirty"] is True


def test_clean_repo_not_dirty(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path)
    os.utime(repo / "requirements.txt", (1, 1))
    assert discover.discover(repo)["git"]["dirty"] is False


def test_discover_prunes_nested_excluded_dirs(tmp_path):
    repo = make_fixture_repo("py-app", tmp_path, git=False)
    baseline = discover.discover(repo)["file_counts"]
    for d in ("packages/x/node_modules/y", "apps/a/.venv/lib"):
        (repo / d).mkdir(parents=True)
    (repo / "packages/x/node_modules/y/package.json").write_text("{}")
    (repo / "apps/a/.venv/lib/mod.py").write_text("x = 1\n")
    inv = discover.discover(repo)
    assert [p["path"] for p in inv["packages"]] == ["."]
    assert inv["file_counts"] == baseline


DOTNET_KEYS = {"path", "ecosystem", "manager", "manifest", "lockfile", "runtime_version", "runtime_version_source",
               "test_runner", "has_tests", "projects", "test_projects", "data_access", "migration_tools",
               "central_packages"}


def test_discover_dotnet_fixture(tmp_path):
    repo = make_fixture_repo("dotnet-app", tmp_path)
    inv = discover.discover(repo)
    assert inv["stacks"] == ["dotnet"]
    assert "dotnet" not in inv["unsupported_stacks"]
    by_path = {p["path"]: p for p in inv["packages"]}
    assert sorted(by_path) == [".", "tools/Standalone"]
    sln = by_path["."]
    assert set(sln) == DOTNET_KEYS
    assert sln["ecosystem"] == "dotnet" and sln["manager"] == "dotnet"
    assert sln["manifest"] == "DotnetApp.sln"
    assert sln["lockfile"] is None
    assert sln["projects"] == ["src/Shop.Api/Shop.Api.csproj", "src/Shop.Data/Shop.Data.csproj",
                               "tests/Shop.Tests/Shop.Tests.csproj"]
    assert sln["test_projects"] == ["tests/Shop.Tests/Shop.Tests.csproj"]
    assert sln["has_tests"] is True and sln["test_runner"] == "dotnet-test"
    assert sln["runtime_version"] == "11.0.100" and sln["runtime_version_source"] == "global.json"
    assert sln["data_access"] == ["ado-net", "dapper", "ef-core", "linq-to-sql", "linq2db"]
    assert "ef-migrations" in sln["migration_tools"]
    assert sln["central_packages"] is True
    tool = by_path["tools/Standalone"]
    assert tool["manifest"] == "tools/Standalone/Standalone.csproj"
    assert tool["projects"] == ["tools/Standalone/Standalone.csproj"]
    assert tool["has_tests"] is False and tool["test_runner"] is None
    assert tool["runtime_version"] == "11.0.100"  # global.json applies to the whole repo
    assert "src/Shop.Data/Migrations" in inv["migrations_dirs"]
    assert set(inv) == {
        "project", "git", "stacks", "packages", "ci_files", "github_workflows", "dockerfiles",
        "compose_files", "iac_files", "k8s_files", "env_templates", "migrations_dirs", "docs",
        "ai_sdks", "unsupported_stacks", "file_counts"}


def test_discover_dotnet_runtime_from_target_framework(tmp_path):
    (tmp_path / "Lib.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
                                         '<TargetFrameworks>net8.0;net10.0</TargetFrameworks>'
                                         '</PropertyGroup></Project>')
    pkg = discover.discover(tmp_path)["packages"][0]
    assert pkg["path"] == "." and pkg["manifest"] == "Lib.csproj"
    assert pkg["runtime_version"] == "net10.0" and pkg["runtime_version_source"] == "Lib.csproj"


def test_discover_dotnet_lockfile(tmp_path):
    (tmp_path / "Lib.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk" />')
    (tmp_path / "packages.lock.json").write_text("{}")
    assert discover.discover(tmp_path)["packages"][0]["lockfile"] == "packages.lock.json"


def test_discover_two_solutions_one_dir(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "App.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk" />')
    for name in ("A.sln", "B.sln"):
        (tmp_path / name).write_text('Project("{FAE04EC0-301F-11D3-BF4B-00C04F79EFBC}") = "App", '
                                     '"src\\App.csproj", "{1}"\nEndProject\n')
    pkgs = discover.discover(tmp_path)["packages"]
    assert [p["path"] for p in pkgs] == ["A.sln", "B.sln"]
    assert [p["manifest"] for p in pkgs] == ["A.sln", "B.sln"]


def test_discover_skips_bin_obj_next_to_projects(tmp_path):
    repo = make_fixture_repo("dotnet-app", tmp_path, git=False)
    (repo / "src" / "Shop.Api" / "bin" / "Debug").mkdir(parents=True)
    (repo / "src" / "Shop.Api" / "bin" / "Debug" / "Copy.cs").write_text("class C {}")
    (repo / "src" / "Shop.Api" / "obj").mkdir()
    (repo / "src" / "Shop.Api" / "obj" / "Gen.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk" />')
    (repo / "scripts" / "bin").mkdir(parents=True)  # not next to a project file: still scanned
    (repo / "scripts" / "bin" / "tool.py").write_text("print(1)\n")
    inv = discover.discover(repo)
    assert sorted(p["path"] for p in inv["packages"]) == [".", "tools/Standalone"]
    assert inv["file_counts"][".cs"] == len([p for p in repo.rglob("*.cs") if "bin" not in p.parts])
    assert inv["file_counts"][".py"] == 1


def test_discover_dotnet_ai_sdk(tmp_path):
    (tmp_path / "Bot.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk"><ItemGroup>'
                                         '<PackageReference Include="Microsoft.SemanticKernel" Version="1.0.0" />'
                                         '<PackageReference Include="OpenAI" Version="2.0.0" />'
                                         '</ItemGroup></Project>')
    assert discover.discover(tmp_path)["ai_sdks"] == ["Microsoft.SemanticKernel", "OpenAI"]


def test_discover_mixed_dotnet_and_ts(tmp_path):
    repo = make_fixture_repo("dotnet-app", tmp_path, git=False)
    (repo / "web").mkdir()
    (repo / "web" / "package.json").write_text('{"devDependencies": {"vitest": "3.0.0"}}')
    inv = discover.discover(repo)
    assert inv["stacks"] == ["dotnet", "javascript"]
    assert {(p["path"], p["ecosystem"]) for p in inv["packages"]} >= {(".", "dotnet"), ("web", "javascript")}
    js = next(p for p in inv["packages"] if p["ecosystem"] == "javascript")
    assert "projects" not in js


def test_discover_fsproj_counts_as_dotnet(tmp_path):
    (tmp_path / "Lib.fsproj").write_text('<Project Sdk="Microsoft.NET.Sdk" />')
    inv = discover.discover(tmp_path)
    assert inv["stacks"] == ["dotnet"] and inv["packages"][0]["ecosystem"] == "dotnet"


# ---- JVM -------------------------------------------------------------------------------------------
def _jvm(inv, path="."):
    return next(p for p in inv["packages"] if p["ecosystem"] == "jvm" and p["path"] == path)


def test_discover_maven_multimodule_is_one_package(tmp_path):
    inv = discover.discover(make_fixture_repo("java-app", tmp_path))
    assert [p["path"] for p in inv["packages"] if p["ecosystem"] == "jvm"] == ["."]
    p = _jvm(inv)
    assert p["manager"] == "maven" and p["manifest"] == "pom.xml"
    assert p["modules"] == ["api", "data", "tools"] and p["test_modules"] == ["api"]
    assert p["runtime_version"] == "21" and p["runtime_version_source"] == "pom.xml"
    assert p["test_runner"] == "maven-surefire" and p["has_tests"] is True
    assert p["wrapper"]["tool"] == "maven" and p["spring_boot"] is True and p["android"] is False
    assert p["data_access"] == ["jdbc", "jdbc-template", "jooq", "jpa-hibernate", "mybatis", "spring-data-jpa"]
    assert p["migration_tools"] == ["flyway"] and p["lockfile"] is None
    assert "java" in inv["stacks"] and "jvm" not in inv["stacks"]
    assert "java" not in inv["unsupported_stacks"]


def test_discover_gradle_kotlin_package(tmp_path):
    inv = discover.discover(make_fixture_repo("kotlin-app", tmp_path))
    p = _jvm(inv)
    assert p["manager"] == "gradle" and p["manifest"] == "settings.gradle.kts"
    assert p["modules"] == ["app"] and p["test_modules"] == ["app"] and p["test_runner"] == "gradle-test"
    assert p["spring_boot"] is True and p["lockfile"] is None
    assert p["data_access"] == ["exposed", "jdbc", "jdbc-template", "r2dbc"]
    assert p["runtime_version"] == "21" and p["runtime_version_source"] == "app/build.gradle.kts"
    assert "org.springframework.boot" in p["build_plugins"]
    assert inv["stacks"] == ["kotlin"]


def test_pom_not_in_modules_is_own_package(tmp_path):
    repo = make_fixture_repo("java-app", tmp_path)
    (repo / "extra").mkdir()
    (repo / "extra" / "pom.xml").write_text("<project><artifactId>extra</artifactId></project>")
    inv = discover.discover(repo)
    assert sorted(p["path"] for p in inv["packages"] if p["ecosystem"] == "jvm") == [".", "extra"]


def test_gradle_build_without_settings_is_own_package(tmp_path):
    (tmp_path / "svc").mkdir()
    (tmp_path / "svc" / "build.gradle").write_text("plugins { id 'java' }\n")
    (tmp_path / "svc" / "Main.java").write_text("class Main {}\n")
    p = _jvm(discover.discover(tmp_path), "svc")
    assert p["manager"] == "gradle" and p["manifest"] == "svc/build.gradle" and p["modules"] == ["."]


def test_maven_and_gradle_in_one_dir_get_unique_paths(tmp_path):
    (tmp_path / "pom.xml").write_text("<project><artifactId>x</artifactId></project>")
    (tmp_path / "build.gradle").write_text("plugins { id 'java' }\n")
    paths = sorted(p["path"] for p in discover.discover(tmp_path)["packages"])
    assert paths == ["build.gradle", "pom.xml"]


def test_android_module_marks_build_android(tmp_path):
    repo = make_fixture_repo("kotlin-app", tmp_path)
    (repo / "settings.gradle.kts").write_text('include("app")\ninclude("mobile")\n')
    (repo / "mobile").mkdir()
    (repo / "mobile" / "build.gradle.kts").write_text('plugins { id("com.android.application") }\n')
    inv = discover.discover(repo)
    assert _jvm(inv)["android"] is True and "android" in inv["unsupported_stacks"]


def test_target_and_build_pruned_only_next_to_build_files(tmp_path):
    repo = make_fixture_repo("java-app", tmp_path)
    (repo / "api" / "target" / "classes").mkdir(parents=True)
    (repo / "api" / "target" / "classes" / "Leftover.java").write_text("class Leftover {}\n")
    (repo / "scripts" / "target").mkdir(parents=True)
    (repo / "scripts" / "target" / "make.py").write_text("print('x')\n")  # no pom.xml here: still walked
    inv = discover.discover(repo)
    assert inv["file_counts"].get(".py") == 1
    assert ".java" in inv["file_counts"] and inv["file_counts"][".java"] == 8


def test_java_no_longer_unsupported(tmp_path):
    inv = discover.discover(make_fixture_repo("java-app", tmp_path))
    assert inv["unsupported_stacks"] == []


def test_jvm_ai_sdks(tmp_path):
    (tmp_path / "pom.xml").write_text(
        "<project><dependencies><dependency><groupId>dev.langchain4j</groupId><artifactId>langchain4j</artifactId>"
        "</dependency><dependency><groupId>org.springframework.ai</groupId><artifactId>spring-ai-openai</artifactId>"
        "</dependency></dependencies></project>")
    assert discover.discover(tmp_path)["ai_sdks"] == ["dev.langchain4j:langchain4j", "org.springframework.ai:spring-ai-openai"]


def test_java_sources_without_build_count_as_stack(tmp_path):
    (tmp_path / "A.java").write_text("class A {}\n")
    assert discover.discover(tmp_path)["stacks"] == ["java"]


@pytest.mark.parametrize("build", [
    "plugins { id 'java' }\ntesting { suites { test { useJUnitJupiter() } } }\n",
    "plugins { id 'java' }\ndependencies { testImplementation(kotlin(\"test\")) }\n",
    "plugins { id 'java' }\n",  # test dependencies from a convention plugin or the root project
])
def test_gradle_test_sources_count_as_tests(tmp_path, build):
    (tmp_path / "settings.gradle").write_text("rootProject.name = 'x'\n")
    (tmp_path / "build.gradle").write_text(build)
    (tmp_path / "src" / "main" / "java").mkdir(parents=True)
    (tmp_path / "src" / "main" / "java" / "A.java").write_text("class A {}\n")
    (tmp_path / "src" / "test" / "java").mkdir(parents=True)
    (tmp_path / "src" / "test" / "java" / "ATest.java").write_text("class ATest {}\n")
    p = _jvm(discover.discover(tmp_path))
    assert p["has_tests"] is True and p["test_modules"] == ["."]


def test_gradle_root_project_with_sources_is_a_module(tmp_path):
    (tmp_path / "settings.gradle").write_text("include 'app'\n")
    (tmp_path / "build.gradle").write_text("plugins { id 'java' }\n")
    (tmp_path / "src" / "main" / "java").mkdir(parents=True)
    (tmp_path / "src" / "main" / "java" / "A.java").write_text("class A {}\n")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "build.gradle").write_text("plugins { id 'java' }\n")
    assert _jvm(discover.discover(tmp_path))["modules"] == [".", "app"]
