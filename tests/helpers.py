import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The plugin folder is the only thing that ships; the skill lives inside it.
PLUGIN_DIR = ROOT / "software-project-audit"
SKILL_DIR = PLUGIN_DIR / "skills" / "audit"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
# Tool names specific to one agent; SKILL.md and references/ must not contain them.
FORBIDDEN_TOOL_NAMES = ["AskUserQuestion", "TodoWrite", "Task tool", "Agent tool", "spawn_agent", "apply_patch"]
_DATE = "2026-01-01T00:00:00+00:00"


def make_fixture_repo(name: str, tmp_path: Path, git: bool = True) -> Path:
    """Copy tests/fixtures/<name> into tmp_path/<name>; optionally commit it deterministically."""
    dest = Path(tmp_path) / name
    shutil.copytree(FIXTURES / name, dest, ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
    if git:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_AUTHOR_DATE=_DATE, GIT_COMMITTER_DATE=_DATE,
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
        base = ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
                "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
        subprocess.run(base + ["init", "-q", "-b", "main"], cwd=dest, env=env, check=True)
        subprocess.run(base + ["add", "-A"], cwd=dest, env=env, check=True)
        subprocess.run(base + ["commit", "-q", "-m", "fixture"], cwd=dest, env=env, check=True)
    return dest


VALID_AUDIT = Path(__file__).resolve().parent / "data" / "valid-audit"


def build_coverage() -> dict:
    """AUDIT_COVERAGE.json for the valid-audit baseline.

    Generated rather than hand-listed so the 150+ check IDs follow the running methodology document.
    Every check is reviewed_no_issue except SEC-03 (verified_fail, AUD-001) and TEST-08 (verified_pass).
    """
    from auditlib.methodology import load_check_ids
    from auditlib.models import DOMAINS
    from auditlib.standards import cwe_ids, owasp_ids

    special = {
        "SEC-03": {"outcome": "verified_fail", "evidence": ["AUD-001"]},
        "TEST-08": {"outcome": "verified_pass", "evidence": ["raw/test-results.json"]},
    }
    domains = []
    for n, (did, ids) in enumerate(load_check_ids().items()):
        domains.append({
            "id": did, "applicable": True, "maturity": "Not verified" if did == "D11" else 1 + n % 4,
            "rationale": DOMAINS[did], "confidence": "Strongly supported",
            "checks": [dict({"id": c, "outcome": "reviewed_no_issue", "evidence": ["src/app.py"]}, **special.get(c, {}))
                       for c in ids],
        })
    owasp = [{"id": i, "outcome": "reviewed_no_issue", "method": "manual review"} for i in owasp_ids()]
    for o in owasp:
        if o["id"] == "A05:2025":
            o.update(outcome="verified_fail", findings=["AUD-001"])
    cwe = [{"id": i, "outcome": "reviewed_no_issue", "method": "manual review"} for i in cwe_ids()]
    for c in cwe:
        if c["id"] == "CWE-89":
            c.update(outcome="verified_fail", findings=["AUD-001"])
    return {
        "scope": "src/", "domains": domains,
        "workflows": [{"name": "lookup", "entry_point": "src/app.py", "traced": True, "findings": ["AUD-001"]}],
        "standards": {"owasp": owasp, "cwe": cwe},
        "readiness": {"decision": "Ready with conditions", "goal": "pre-release review", "conditions": ["Fix AUD-001"]},
    }


def make_valid_audit(tmp_path: Path):
    """Copy the valid-audit baseline into tmp_path and write its generated coverage; returns AuditPaths."""
    import json
    from auditlib.paths import AuditPaths

    dest = Path(tmp_path) / "project"
    shutil.copytree(VALID_AUDIT / "project", dest)
    paths = AuditPaths.for_project(dest)
    (paths.audit / "AUDIT_COVERAGE.json").write_text(json.dumps(build_coverage(), indent=2) + "\n", encoding="utf-8")
    return paths


def write_context(project: Path, test_run_consent: bool = True) -> Path:
    """The context.json the agent writes after discover, with the developer's answer to the test-run question."""
    import json

    raw = Path(project) / "audit" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    ctx = {"goal": "review", "agent": "test-agent", "model_provider": "test-provider",
           "test_run_consent": test_run_consent}
    (raw / "context.json").write_text(json.dumps(ctx) + "\n", encoding="utf-8")
    return raw / "context.json"


def make_stub_venv(d: Path, pytest_cov: bool = True) -> Path:
    """A virtual environment the planner accepts (pyvenv.cfg + executable bin/python); nothing runs it."""
    v = Path(d) / ".venv"
    (v / "bin").mkdir(parents=True)
    (v / "pyvenv.cfg").write_text("home = /usr/bin\n")
    exe = v / "bin" / "python"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    site = v / "lib" / "python3.12" / "site-packages"
    site.mkdir(parents=True)
    if pytest_cov:
        (site / "pytest_cov").mkdir()
    return v


def make_real_venv(project: Path, *packages: str) -> Path:
    """A working .venv in the project with the given packages installed (needs network)."""
    import sys

    v = Path(project) / ".venv"
    subprocess.run([sys.executable, "-m", "venv", str(v)], check=True, capture_output=True)
    if packages:
        subprocess.run([str(v / "bin" / "python"), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        *packages], check=True, capture_output=True)
    return v


def tree_hash(root: Path, skip=("audit",)) -> str:
    """Hash of every path and file under root, ignoring top-level entries named in skip and __pycache__."""
    import hashlib

    h = hashlib.sha256()
    for p in sorted(Path(root).rglob("*")):
        rel = p.relative_to(root)
        if rel.parts[0] in skip or "__pycache__" in rel.parts:
            continue
        h.update(str(rel).encode())
        if p.is_file() and not p.is_symlink():
            h.update(p.read_bytes())
    return h.hexdigest()


def restore_dotnet(project: Path) -> None:
    """`dotnet restore` in a temp copy, done by the test harness (the skill never restores)."""
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    for sln in sorted(Path(project).glob("*.sln")):
        subprocess.run(["dotnet", "restore", str(sln)], cwd=project, env=env, check=True, capture_output=True)
    for proj in sorted(Path(project).rglob("*.csproj")):
        if not (proj.parent / "obj" / "project.assets.json").is_file():
            subprocess.run(["dotnet", "restore", str(proj)], cwd=project, env=env, check=True, capture_output=True)


# ---- JVM: the test harness fills a build cache; the skill only ever builds offline ---------------
JVM_CACHE = Path(os.environ.get("AUDIT_TEST_JVM_CACHE") or ROOT / ".jvm-test-cache")


def jvm_env(cache: Path = JVM_CACHE, repo: "Path | None" = None) -> dict:
    """Env vars that point Maven and Gradle at a test cache instead of the developer's ~/.m2 and ~/.gradle."""
    repo = repo or cache / "m2" / "repository"
    return {"MAVEN_USER_HOME": str(cache / "m2"), "GRADLE_USER_HOME": str(cache / "gradle"),
            "MAVEN_OPTS": "-Dmaven.repo.local=%s" % repo}


def _jvm_distribution(project: Path, cache: Path) -> Path:
    """Download and unpack the wrapper's distribution where the wrapper itself would; the build tool's argv0."""
    import sys
    import urllib.error
    import urllib.request
    import zipfile

    import pytest
    sys.path.insert(0, str(SKILL_DIR / "scripts"))
    from auditlib import jvm

    w = jvm.wrapper(project)
    url, tool = w["distribution_url"], w["tool"]
    if tool == "maven":
        dest, name = jvm.maven_dist_dirs(url, cache / "m2")[0], "mvn"
    else:
        dest, name = jvm.gradle_dist_dir(url, cache / "gradle"), "gradle"
    found = sorted(dest.glob("*/bin/%s" % name))
    if found:
        return found[0]
    dest.mkdir(parents=True, exist_ok=True)
    archive = dest / url.rsplit("/", 1)[-1]
    try:
        with urllib.request.urlopen(url, timeout=120) as resp, open(str(archive), "wb") as fh:
            shutil.copyfileobj(resp, fh)
    except (OSError, urllib.error.URLError) as exc:
        pytest.skip("no network to download %s: %s" % (url, exc))
    with zipfile.ZipFile(str(archive)) as z:
        z.extractall(str(dest))
    archive.unlink()
    for exe in dest.glob("*/bin/*"):
        exe.chmod(0o755)
    return sorted(dest.glob("*/bin/%s" % name))[0]


def prepare_jvm(project: Path, cache: Path = JVM_CACHE) -> dict:
    """Online build of a temp copy that fills the test cache (the developer's "project is set up" state).
    Returns the env vars the offline audit run must see. Skips the test without network."""
    import pytest
    exe = _jvm_distribution(project, cache)
    env = dict(os.environ, **jvm_env(cache), CI="true")
    work = Path(project).parent / ("%s-prime" % Path(project).name)
    shutil.copytree(str(project), str(work))
    if exe.name == "mvn":
        argv = [str(exe), "-B", "-ntp", "test", "dependency:list", "dependency:build-classpath",
                "-Dmdep.outputFile=target/cp.txt"]
    else:
        init = work / "audit-prime.gradle"
        from auditlib import testplan  # importable: _jvm_distribution put the skill's scripts on sys.path
        init.write_text(testplan.render_gradle_init(str(work / "out"), ""), encoding="utf-8")
        argv = [str(exe), "--no-daemon", "--console=plain", "-p", str(work), "--init-script", str(init),
                "testClasses", "test", "auditDependencies"]
    r = subprocess.run(argv, cwd=str(work), env=env, capture_output=True, text=True, timeout=1800)
    shutil.rmtree(str(work), ignore_errors=True)
    if r.returncode != 0:
        text = r.stdout + r.stderr
        if any(s in text for s in ("UnknownHost", "Could not resolve host", "Network is unreachable",
                                   "Could not transfer artifact")):
            pytest.skip("no network to fill the JVM cache")
        raise AssertionError("priming build failed:\n%s" % text[-4000:])
    return jvm_env(cache)
