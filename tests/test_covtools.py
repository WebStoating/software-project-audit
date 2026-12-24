import json
import subprocess
from pathlib import Path

from helpers import SKILL_DIR

from auditlib import covtools
from auditlib.paths import AuditPaths
from auditlib.testplan import TestPlan

VERSIONS = json.loads((SKILL_DIR
                       / "assets" / "tool-versions.json").read_text(encoding="utf-8"))
PINS = VERSIONS["coverage_tools"]


def _paths(tmp_path):
    p = AuditPaths.for_project(tmp_path)
    p.raw.mkdir(parents=True)
    return p


def _py_plan(paths):
    target = paths.raw / ".tools" / "python" / "root"
    return TestPlan(".", "python", "pip", "pytest", str(paths.project), argv=["/v/bin/python", "-m", "pytest"],
                    temp_tools=[{"kind": "python-target", "target": str(target), "link": None,
                                 "packages": {"pytest-cov": PINS["pytest-cov"], "coverage": PINS["coverage"]}}])


def _node_plan(paths, link):
    target = paths.raw / ".tools" / "node" / "root"
    return TestPlan(".", "javascript", "npm", "vitest", str(paths.project), argv=["vitest", "run"],
                    temp_tools=[{"kind": "vitest-provider", "target": str(target), "link": str(link),
                                 "packages": {"@vitest/coverage-v8": "2.1.9"}}])


def _state(paths):
    return json.loads((paths.raw / covtools.STATE_NAME).read_text())["tools"]


def test_install_python_records_state_before_running_pip(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    plan = _py_plan(paths)
    calls = []

    def fake_run(argv, **kw):
        assert _state(paths)[0]["target"] == plan.temp_tools[0]["target"]
        assert "GH_TOKEN" not in kw["env"]
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(covtools.subprocess, "run", fake_run)
    notes = covtools.install(plan, paths, {"GH_TOKEN": "x", "PATH": "/usr/bin"})
    assert notes == []
    assert calls == [["/v/bin/python", "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                      "--no-deps", "--target", plan.temp_tools[0]["target"],
                      "pytest-cov==" + PINS["pytest-cov"], "coverage==" + PINS["coverage"]]]


def test_install_python_without_pip_notes_and_skips(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    monkeypatch.setattr(covtools.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(
        argv, 1, "", "/v/bin/python: No module named pip"))
    assert covtools.install(_py_plan(paths), paths, {}) == ["coverage not measured: no pip in venv"]


def test_install_failure_is_noted(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    monkeypatch.setattr(covtools.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(
        argv, 1, "", "network down"))
    assert covtools.install(_py_plan(paths), paths, {}) == ["coverage not measured: coverage tool install failed"]


def test_install_vitest_provider_links_into_node_modules(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    nm = tmp_path / "node_modules"
    nm.mkdir()
    link = nm / "@vitest" / "coverage-v8"
    plan = _node_plan(paths, link)
    target = Path(plan.temp_tools[0]["target"])
    calls = []

    def fake_run(argv, **kw):
        calls.append(argv)
        (target / "node_modules" / "@vitest" / "coverage-v8").mkdir(parents=True)
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(covtools.subprocess, "run", fake_run)
    assert covtools.install(plan, paths, {}) == []
    assert calls == [["npm", "install", "--prefix", str(target), "--no-audit", "--no-fund", "--ignore-scripts",
                      "@vitest/coverage-v8@2.1.9"]]
    assert link.is_symlink() and link.resolve() == (target / "node_modules" / "@vitest" / "coverage-v8").resolve()
    assert _state(paths)[0]["created_dirs"] == [str(nm / "@vitest")]


def test_install_never_replaces_existing_provider(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    link = tmp_path / "node_modules" / "@vitest" / "coverage-v8"
    link.mkdir(parents=True)
    monkeypatch.setattr(covtools.subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "", ""))
    covtools.install(_node_plan(paths, link), paths, {})
    assert link.is_dir() and not link.is_symlink()


def _linked(tmp_path, paths):
    target = paths.raw / ".tools" / "node" / "root" / "node_modules" / "@vitest" / "coverage-v8"
    target.mkdir(parents=True)
    link = tmp_path / "node_modules" / "@vitest" / "coverage-v8"
    link.parent.mkdir(parents=True)
    link.symlink_to(target)
    return link


def _write_state(raw: Path, link, created=()):
    raw.mkdir(parents=True, exist_ok=True)
    (raw / covtools.STATE_NAME).write_text(json.dumps({"tools": [
        {"kind": "vitest-provider", "target": str(raw / ".tools" / "node" / "root"), "link": str(link),
         "packages": {"@vitest/coverage-v8": "2.1.9"}, "created_dirs": [str(c) for c in created]}]}))


def test_remove_unlinks_symlink_into_tools_and_deletes_tools_dir(tmp_path):
    paths = _paths(tmp_path)
    link = _linked(tmp_path, paths)
    _write_state(paths.raw, link, created=[link.parent])
    assert covtools.remove(paths) == []
    assert not link.exists() and not link.is_symlink() and not link.parent.exists()
    assert (tmp_path / "node_modules").is_dir()
    assert not (paths.raw / ".tools").exists() and not (paths.raw / covtools.STATE_NAME).exists()


def test_remove_refuses_symlink_pointing_elsewhere(tmp_path):
    paths = _paths(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = tmp_path / "node_modules" / "@vitest" / "coverage-v8"
    link.parent.mkdir(parents=True)
    link.symlink_to(elsewhere)
    _write_state(paths.raw, link)
    warnings = covtools.remove(paths)
    assert link.is_symlink()
    assert len(warnings) == 1 and warnings[0].startswith("WARNING")


def test_remove_leaves_real_directory_untouched(tmp_path):
    paths = _paths(tmp_path)
    link = tmp_path / "node_modules" / "@vitest" / "coverage-v8"
    link.mkdir(parents=True)
    _write_state(paths.raw, link)
    warnings = covtools.remove(paths)
    assert link.is_dir() and len(warnings) == 1 and warnings[0].startswith("WARNING")


def test_remove_without_state_is_noop(tmp_path):
    assert covtools.remove(_paths(tmp_path)) == []


def test_cleanup_leftovers_reads_history(tmp_path):
    paths = _paths(tmp_path)
    link = _linked(tmp_path, paths)
    old_raw = paths.audit / "history" / "20261027T000000Z" / "raw"
    _write_state(old_raw, link)
    lines = covtools.cleanup_leftovers(tmp_path)
    assert not link.is_symlink()
    assert lines == ["WARNING: removed leftover temporary coverage tool %s" % link]
    assert not (old_raw / covtools.STATE_NAME).exists()


def test_cleanup_leftovers_current_raw(tmp_path):
    paths = _paths(tmp_path)
    link = _linked(tmp_path, paths)
    _write_state(paths.raw, link)
    assert len(covtools.cleanup_leftovers(tmp_path)) == 1 and not link.is_symlink()
    assert covtools.cleanup_leftovers(tmp_path) == []


def test_suggestion_text_per_manager():
    assert covtools.suggestion("uv", "pytest-cov", "7.1.0") == (
        "Add pytest-cov to your dev dependencies so coverage can be measured locally and in CI: "
        "`uv add --dev pytest-cov`")
    assert covtools.suggestion("pip", "pytest-cov", "7.1.0") == (
        "Add pytest-cov to your dev dependencies so coverage can be measured locally and in CI: "
        "add `pytest-cov` to your dev requirements file")
    assert covtools.suggestion("pnpm", "@vitest/coverage-v8", "2.1.9") == (
        "Add @vitest/coverage-v8 to your dev dependencies so coverage can be measured locally and in CI: "
        "`pnpm add -D @vitest/coverage-v8@2.1.9`")


def test_install_python_without_pip_falls_back_to_uv(tmp_path, monkeypatch):
    paths = _paths(tmp_path)
    plan = _py_plan(paths)
    calls = []

    def fake_run(argv, **kw):
        calls.append(argv)
        if argv[1:3] == ["-m", "pip"]:
            return subprocess.CompletedProcess(argv, 1, "", "/v/bin/python: No module named pip")
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(covtools.subprocess, "run", fake_run)
    monkeypatch.setattr(covtools.shutil, "which", lambda name, path=None: "/usr/bin/uv" if name == "uv" else None)
    assert covtools.install(plan, paths, {"PATH": "/usr/bin"}) == []
    assert calls[1] == ["/usr/bin/uv", "pip", "install", "--no-deps", "--target", plan.temp_tools[0]["target"],
                        "--python", "/v/bin/python", "pytest-cov==" + PINS["pytest-cov"], "coverage==" + PINS["coverage"]]


def test_install_dotnet_tool(tmp_path, monkeypatch):
    from auditlib.testplan import TestPlan
    paths = _paths(tmp_path)
    target = str(paths.raw / ".tools" / "dotnet" / "root")
    plan = TestPlan(".", "dotnet", "dotnet", "dotnet-test", str(tmp_path), steps=[{"phase": "build", "argv": ["dotnet"]}],
                    temp_tools=[{"kind": "dotnet-tool", "target": target, "link": None,
                                 "packages": {"dotnet-coverage": "18.12.0"}}])
    calls = []

    def fake_run(argv, **kw):
        assert "NUGET_API_KEY" not in kw["env"] and kw["env"]["DOTNET_CLI_TELEMETRY_OPTOUT"] == "1"
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")
    monkeypatch.setattr(covtools.subprocess, "run", fake_run)
    assert covtools.install(plan, paths, {"NUGET_API_KEY": "x", "PATH": "/usr/bin"}) == []
    assert calls == [["dotnet", "tool", "install", "dotnet-coverage", "--tool-path", target, "--version", "18.12.0"]]


def test_dotnet_suggestion():
    assert covtools.suggestion("dotnet", "dotnet-coverage", "18.12.0") == (
        "Add coverlet.collector to your test projects so coverage can be measured locally and in CI: "
        "`dotnet add <test project> package coverlet.collector`")


# ---- JVM jars ---------------------------------------------------------------------------------------
import hashlib  # noqa: E402
import io  # noqa: E402
import tarfile  # noqa: E402

import pytest  # noqa: E402


def _tgz(members) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data, kind in members:
            info = tarfile.TarInfo(name)
            if kind == "link":
                info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _jvm_setup(tmp_path, spotbugs_members=None, corrupt=None):
    blobs = {"spotbugs": _tgz(spotbugs_members or [("spotbugs-4.10.5/lib/spotbugs.jar", b"sb", "file"),
                                                   ("spotbugs-4.10.5/lib/dep.jar", b"dep", "file")]),
             "findsecbugs": b"fsb", "jacoco-agent": b"agent", "jacoco-cli": b"cli"}
    names = {"spotbugs": "spotbugs-4.10.5.tgz", "findsecbugs": "findsecbugs-plugin-1.14.0.jar",
             "jacoco-agent": "org.jacoco.agent-0.8.16-runtime.jar", "jacoco-cli": "org.jacoco.cli-0.8.16-nodeps.jar"}
    pins = {k: {"version": VERSIONS["jvm_tools"][k]["version"], "url": "https://example.invalid/" + names[k],
                "sha256": hashlib.sha256(v).hexdigest()} for k, v in blobs.items()}
    if corrupt:
        pins[corrupt]["sha256"] = "0" * 64
    served = []

    def urlopen(req, timeout=None):
        url = getattr(req, "full_url", req)
        served.append(url)
        return io.BytesIO(blobs[next(k for k, n in names.items() if url.endswith(n))])
    paths = _paths(tmp_path)
    target = paths.raw / ".tools" / "jvm" / "root"
    plan = TestPlan(".", "jvm", "maven", "maven-surefire", str(paths.project),
                    temp_tools=[{"kind": "jvm-jars", "target": str(target), "link": None,
                                 "packages": {k: v["version"] for k, v in pins.items()}}])
    return paths, plan, target, {"jvm_tools": pins}, urlopen, served


def test_jvm_jars_download_and_verify(tmp_path):
    paths, plan, target, versions, urlopen, served = _jvm_setup(tmp_path)
    notes = covtools.install(plan, paths, {"PATH": "/usr/bin"}, versions=versions, urlopen=urlopen)
    assert notes == []
    assert (target / "spotbugs-4.10.5" / "lib" / "spotbugs.jar").read_bytes() == b"sb"
    assert (target / "findsecbugs-plugin-1.14.0.jar").read_bytes() == b"fsb"
    assert (target / "org.jacoco.agent-0.8.16-runtime.jar").is_file()
    assert (target / "org.jacoco.cli-0.8.16-nodeps.jar").is_file()
    assert not (target / "spotbugs-4.10.5.tgz").exists()  # the archive itself is removed after extraction
    assert len(served) == 4 and _state(paths)[0]["target"] == str(target)


def test_jvm_jars_state_recorded_before_download(tmp_path):
    paths, plan, target, versions, _, _ = _jvm_setup(tmp_path)

    def urlopen(req, timeout=None):
        assert _state(paths)[0]["kind"] == "jvm-jars"
        raise OSError("offline")
    notes = covtools.install(plan, paths, {}, versions=versions, urlopen=urlopen)
    assert "coverage not measured: jacoco-agent download failed" in notes
    assert "analyzer not available: spotbugs download failed" in notes


def test_jvm_jars_checksum_mismatch_notes_and_cleans(tmp_path):
    paths, plan, target, versions, urlopen, _ = _jvm_setup(tmp_path, corrupt="jacoco-agent")
    notes = covtools.install(plan, paths, {}, versions=versions, urlopen=urlopen)
    assert notes == ["coverage not measured: jacoco-agent checksum mismatch"]
    assert not (target / "org.jacoco.agent-0.8.16-runtime.jar").exists()
    paths2, plan2, target2, versions2, urlopen2, _ = _jvm_setup(tmp_path / "b", corrupt="spotbugs")
    notes = covtools.install(plan2, paths2, {}, versions=versions2, urlopen=urlopen2)
    assert notes == ["analyzer not available: spotbugs checksum mismatch"]
    assert not (target2 / "spotbugs-4.10.5").exists() and not list(target2.glob("*.tgz"))


@pytest.mark.parametrize("member", [("../evil.jar", b"x", "file"), ("/abs/evil.jar", b"x", "file"),
                                    ("spotbugs-4.10.5/lib/link.jar", b"", "link"),
                                    ("spotbugs-4.10.5/../../x.jar", b"x", "file")])
def test_spotbugs_archive_rejects_traversal(tmp_path, member):
    paths, plan, target, versions, urlopen, _ = _jvm_setup(
        tmp_path, spotbugs_members=[("spotbugs-4.10.5/lib/spotbugs.jar", b"sb", "file"), member])
    notes = covtools.install(plan, paths, {}, versions=versions, urlopen=urlopen)
    assert notes == ["analyzer not available: spotbugs archive has an unsafe entry"]
    assert not (target / "spotbugs-4.10.5").exists()
    assert not (tmp_path / "evil.jar").exists() and not (paths.raw / ".tools" / "evil.jar").exists()


def test_jvm_jars_removed_after_run_and_on_leftovers(tmp_path):
    paths, plan, target, versions, urlopen, _ = _jvm_setup(tmp_path)
    covtools.install(plan, paths, {}, versions=versions, urlopen=urlopen)
    assert target.is_dir()
    assert covtools.remove(paths) == [] and not target.exists() and not (paths.raw / covtools.STATE_NAME).exists()
    covtools.install(plan, paths, {}, versions=versions, urlopen=urlopen)  # interrupted run: state left behind
    assert covtools.cleanup_leftovers(tmp_path) == [] and not target.exists()


def test_jvm_suggestion():
    text = "Add the JaCoCo plugin (org.jacoco:jacoco-maven-plugin / the Gradle `jacoco` plugin) so coverage is " \
           "measured in your own build and CI."
    assert covtools.suggestion("maven", "jacoco", "0.8.16") == text
    assert covtools.suggestion("gradle", "jacoco", "0.8.16") == text
