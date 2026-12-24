import json
import sys
from pathlib import Path

from helpers import SKILL_DIR

import pytest

sys.path.insert(0, str(SKILL_DIR / "scripts"))

from auditlib import SKILL_ROOT, dockerutil  # noqa: E402

pytestmark = pytest.mark.docker


def _tool_checks(v):
    """(tool, argv, expected version) for all 12 scanners."""
    b = {k: x["version"] for k, x in v["binaries"].items()}
    p = v["pip"]
    return [
        ("osv-scanner", ["osv-scanner", "--version"], b["osv-scanner"]),
        ("gitleaks", ["gitleaks", "version"], b["gitleaks"]),
        ("hadolint", ["hadolint", "--version"], b["hadolint"]),
        ("actionlint", ["actionlint", "-version"], b["actionlint"]),
        ("trivy", ["trivy", "--version"], "Version: %s" % b["trivy"]),
        ("semgrep", ["semgrep", "--version"], p["semgrep"]),
        ("bandit", ["bandit", "--version"], p["bandit"]),
        ("checkov", ["checkov", "--version"], p["checkov"]),
        ("ruff", ["ruff", "--version"], p["ruff"]),
        ("lizard", ["lizard", "--version"], p["lizard"]),
        ("zizmor", ["zizmor", "--version"], p["zizmor"]),
        ("jscpd", ["jscpd", "--version"], v["npm"]["jscpd"]),
    ]


def test_scanner_image_builds_and_tools_report_versions(tmp_path):
    from auditlib.paths import AuditPaths
    built = dockerutil.build_scanner_image(force=True)
    assert built.exit_code == 0, built.stderr[-3000:]
    assert dockerutil.image_exists(dockerutil.SCANNER_IMAGE)
    assert dockerutil.image_digest(dockerutil.SCANNER_IMAGE)

    v = json.loads((SKILL_ROOT / "assets" / "tool-versions.json").read_text(encoding="utf-8"))
    paths = AuditPaths.for_project(tmp_path)
    dockerutil.ensure_scanner_out(paths)
    checks = _tool_checks(v)
    assert len(checks) == 12
    for tool, argv, expected in checks:
        r = dockerutil.run(dockerutil.scanner_run_argv(paths, argv), timeout=180)
        out = r.stdout + r.stderr
        assert r.exit_code == 0, (tool, out)
        assert expected in out, (tool, expected, out)

    r = dockerutil.run(dockerutil.scanner_run_argv(
        paths, ["sh", "-c", "ls /rules && cat /rules/SNAPSHOT && id -u && pwd && git config --system safe.directory"]),
        timeout=60)
    assert r.exit_code == 0, r.stderr
    for pack in v["semgrep_packs"]:
        assert pack.replace("/", "-") + ".yml" in r.stdout
    assert "10001" in r.stdout and "/src" in r.stdout and "*" in r.stdout


def test_csharp_rules_semgrep_test(tmp_path):
    """The skill's C# data-access rules match every ruleid: case and none of the ok: cases."""
    import shutil
    import subprocess
    assert dockerutil.build_scanner_image().exit_code == 0
    work = tmp_path / "work"
    work.mkdir()
    shutil.copy(dockerutil.RULES_DIR / "csharp-data-access.yml", work)
    shutil.copy(Path(__file__).resolve().parent / "data" / "semgrep-csharp" / "csharp-data-access.cs", work)
    work.chmod(0o755)
    r = subprocess.run(["docker", "run", "--rm", "--user", dockerutil.SCANNER_USER, "-v", "%s:/work:ro" % work,
                        "--tmpfs", "/tmp", dockerutil.SCANNER_IMAGE, "semgrep", "--test", "--metrics=off", "/work"],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "All tests passed" in r.stdout + r.stderr


def test_jvm_rules_semgrep_test(tmp_path):
    """The skill's Java/Kotlin data-access and Spring rules match every ruleid: case and none of the ok: cases."""
    import shutil
    import subprocess
    assert dockerutil.build_scanner_image().exit_code == 0
    work = tmp_path / "work"
    work.mkdir()
    for name in ("jvm-data-access.yml", "jvm-spring.yml"):
        shutil.copy(dockerutil.RULES_DIR / name, work)
    for case in (Path(__file__).resolve().parent / "data" / "semgrep-jvm").iterdir():
        shutil.copy(case, work)
    work.chmod(0o755)
    r = subprocess.run(["docker", "run", "--rm", "--user", dockerutil.SCANNER_USER, "-v", "%s:/work:ro" % work,
                        "--tmpfs", "/tmp", dockerutil.SCANNER_IMAGE, "semgrep", "--test", "--metrics=off", "/work"],
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert r.stdout.count("All tests passed") == 1 and "14/14" in r.stdout, r.stdout[-2000:]


def test_local_rules_are_in_the_image():
    import subprocess
    assert dockerutil.build_scanner_image().exit_code == 0
    r = subprocess.run(["docker", "run", "--rm", "--user", dockerutil.SCANNER_USER, dockerutil.SCANNER_IMAGE,
                        "ls", "/rules/local/csharp-data-access.yml", "/rules/p-csharp.yml",
                        "/rules/local/jvm-data-access.yml", "/rules/local/jvm-spring.yml", "/rules/p-java.yml",
                        "/rules/p-kotlin.yml"],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
