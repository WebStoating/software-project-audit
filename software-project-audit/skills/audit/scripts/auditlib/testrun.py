"""Run a TestPlan on the developer's machine, in their prepared environment, in its own process group."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import covtools, coverage_parse, parsers
from .hostenv import build_env, changed_paths, snapshot
from .paths import AuditPaths
from .testplan import AUDIT_TARGETS, TestPlan, out_dir_of, strip_coverage, strip_coverage_dotnet

LOG_CAP = 5 * 1024 * 1024
TRUNCATED = "\n[truncated]\n"
PHASES = ("setup", "test")  # .NET plans: setup plus one key per step
MAX_CHANGED_LISTED = 20


@dataclass
class TestResult:
    __test__ = False  # not a pytest class

    package_path: str
    status: str
    failed_phase: "str | None" = None
    exit_codes: dict = field(default_factory=dict)
    counts: "dict | None" = None
    coverage: "dict | None" = None
    raw_dir: str = ""
    notes: list = field(default_factory=list)
    runtime_version: "str | None" = None
    stripped_env: list = field(default_factory=list)
    coverage_tool_suggestion: "str | None" = None
    tests_run: bool = True
    tests_planned: bool = True  # False for a .NET build-only plan: no test row, the package is in `skipped`
    host_tools: dict = field(default_factory=dict)  # .NET: dotnet-analyzers / dotnet-vulnerable state
    host_leads: list = field(default_factory=list)  # Lead dicts from the host step (SARIF, vulnerable lookup)


class _Failed(Exception):
    def __init__(self, phase: str):
        super().__init__(phase)
        self.phase = phase


def _remove_symlinks(out: Path, res: TestResult) -> None:
    """Delete every symlink under out/ (project code controls what it writes there) and note each one."""
    for dirpath, dirnames, filenames in os.walk(str(out), followlinks=False):
        for name in sorted(dirnames + filenames):
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                os.unlink(full)
                res.notes.append("removed symlink from test output: %s"
                                 % Path(os.path.relpath(full, str(out))).as_posix())


def _parse_artifact(path: Path, out: Path, parser):
    """Parse one artifact; None when absent, outside out/, or unparsable."""
    try:
        inside = path.resolve().is_relative_to(out.resolve())
    except OSError:
        return None
    if not inside or path.is_symlink() or not path.is_file():
        return None
    try:
        return parser(path)
    except Exception as exc:  # untrusted input: ParseError, KeyError, ValueError, ...
        return exc  # the caller records only the exception type name


def _cap_log(log: Path) -> None:
    if log.stat().st_size <= LOG_CAP:
        return
    with open(str(log), "rb+") as fh:
        data = fh.read(LOG_CAP).decode("utf-8", errors="ignore").encode("utf-8")
        fh.seek(0)
        fh.write(data + TRUNCATED.encode("utf-8"))
        fh.truncate()


def _runtime_version(plan: TestPlan, env: dict) -> "str | None":
    if plan.ecosystem == "dotnet":
        return ".NET SDK %s" % plan.environment.get("path") if plan.environment.get("path") else None
    exe = shutil.which("python" if plan.ecosystem == "python" else "node", path=env.get("PATH"))
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, text=True, env=env, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (r.stdout or r.stderr or "").strip()
    if not text or r.returncode != 0:
        return None
    return text if plan.ecosystem == "python" else "Node %s" % text.lstrip("v")


def _kill_group(proc) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def run_test_plan(plan: TestPlan, paths: AuditPaths, base_env, timeout: int = 1200) -> TestResult:
    slug = out_dir_of(plan)
    out_dir = paths.raw / "tests" / slug
    out = out_dir / "out"
    phases = ("setup",) + tuple(s["phase"] for s in plan.steps) if plan.steps else PHASES
    res = TestResult(package_path=plan.package_path, status="failed", exit_codes={p: None for p in phases},
                     raw_dir=(Path("audit") / "raw" / "tests" / slug).as_posix(), notes=list(plan.notes))
    if out_dir.exists():  # never merge into another run's logs or artifacts
        res.notes.append("%s already exists; refusing to merge runs" % res.raw_dir)
        res.failed_phase = "setup"
        return res
    out.mkdir(parents=True)
    before = snapshot(paths.project)
    phase = "setup"
    try:
        if plan.temp_tools:
            tool = plan.temp_tools[0]
            name = "pytest-cov" if tool["kind"] == "python-target" else next(iter(tool["packages"]))
            res.coverage_tool_suggestion = covtools.suggestion(plan.manager, name, tool["packages"][name])
            res.notes += covtools.install(plan, paths, base_env)
        argv, artifacts = plan.argv, plan.artifacts
        if any(n.startswith("coverage not measured") for n in res.notes):
            # the tool is missing: run the confirmed command minus its coverage flags, so coverage is lost, not the run
            argv = strip_coverage(argv)
            artifacts = {k: v for k, v in artifacts.items() if k not in ("coveragepy", "istanbul")}
        env, res.stripped_env = build_env(base_env, plan.bin_dirs, plan.extra_env)
        res.runtime_version = _runtime_version(plan, env)
        res.exit_codes["setup"] = 0

        if plan.steps:
            phase = "build"
            _run_dotnet(plan, paths, env, out_dir, out, res, timeout)
            return res
        phase = "test"
        if not argv:
            res.notes.append("no test command")
            raise _Failed("test")
        code = _run_step(argv, plan.cwd, env, out_dir / "test.log", None, timeout, res, "test")
        if code is None:
            raise _Failed("test")
        res.exit_codes["test"] = code

        _remove_symlinks(out, res)
        _collect(artifacts, out, res)
        if res.counts is None and code != 0 and ("junit" in artifacts or "jest_json" in artifacts):
            res.notes.append("test command exited %s and produced no readable test results" % code)
            raise _Failed("test")
        res.status = "completed" if (res.counts is not None and res.coverage is not None) else "partial"
        if res.counts is None:
            res.notes.append("no test counts: no readable result file")
        if res.coverage is None:
            res.notes.append("coverage missing")
    except _Failed as exc:
        res.status, res.failed_phase = "failed", exc.phase
    except Exception as exc:  # one broken package must not abort the whole audit
        res.status, res.failed_phase = "failed", phase
        res.notes.append("internal error: %s" % type(exc).__name__)
    finally:
        res.notes += covtools.remove(paths)
        changed = changed_paths(before, snapshot(paths.project))
        if plan.steps:
            build = [c for c in changed if _is_build_output(paths.project, c)]
            changed = [c for c in changed if c not in set(build)]
            if build:
                res.notes.append("build output: %d files under bin/ and obj/ (the normal dotnet build output)"
                                 % len(build))
        if changed:
            more = len(changed) - MAX_CHANGED_LISTED
            res.notes.append("tests modified the working tree: %s%s" % (
                ", ".join(changed[:MAX_CHANGED_LISTED]), " and %d more" % more if more > 0 else ""))
    return res


def _is_build_output(project: Path, rel: str) -> bool:
    """A path under a bin/ or obj/ folder that sits next to a .NET project file."""
    parts = rel.split("/")
    for i, part in enumerate(parts[:-1]):
        if part in ("bin", "obj"):
            folder = project.joinpath(*parts[:i]) if i else project
            try:
                if any(p.suffix.lower() in (".csproj", ".fsproj", ".vbproj") for p in folder.iterdir()):
                    return True
            except OSError:
                return False
    return False


def _run_step(argv: list, cwd: str, env: dict, log: Path, stdout_path, timeout: int, res: TestResult,
              label: str) -> "int | None":
    """Run one command in its own process group; the exit code, or None when it could not start or timed out."""
    with open(str(log), "wb") as fh:
        fh.write(("$ %s\n" % " ".join(argv)).encode("utf-8"))
        fh.flush()
        sink = open(str(stdout_path), "wb") if stdout_path else None
        try:
            try:
                proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=sink or fh,
                                        stderr=fh if sink else subprocess.STDOUT, start_new_session=True)
            except OSError as exc:
                res.notes.append("could not start %s command: %s" % (label, type(exc).__name__))
                return None
            try:
                code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                _kill_group(proc)
                proc.wait()
                res.notes.append("%s timed out after %d s" % (label, timeout))
                return None
            finally:
                _kill_group(proc)  # test servers and workers must not outlive the run
        finally:
            if sink:
                sink.close()
    _cap_log(log)
    return code


def _parse_many(paths: list, out: Path, parser):
    """Parse several artifacts with one parser; None when none is usable, the exception when parsing fails."""
    usable = []
    for p in sorted(paths):
        try:
            inside = p.resolve().is_relative_to(out.resolve())
        except OSError:
            continue
        if inside and not p.is_symlink() and p.is_file():
            usable.append(p)
    if not usable:
        return None
    try:
        return parser(usable)
    except Exception as exc:  # untrusted input
        return exc


def _host(res: TestResult, tool: str, status: str, reason=None, leads=None) -> None:
    res.host_tools[tool] = {"status": status, "reason": reason, "leads": len(leads or [])}
    res.host_leads += [lead.to_dict() for lead in leads or []]


def _run_dotnet(plan: TestPlan, paths: AuditPaths, env: dict, out_dir: Path, out: Path, res: TestResult,
                timeout: int) -> None:
    """Build with analyzers, test (if the plan has tests), then look up vulnerable packages."""
    (out / "audit.targets").write_text(AUDIT_TARGETS, encoding="utf-8")
    (out / "analyzers").mkdir(parents=True, exist_ok=True)
    art = plan.artifacts
    root = str(paths.project)
    res.tests_run = False
    res.tests_planned = plan.tests
    built = False
    for step in plan.steps:
        phase = step["phase"]
        argv = step["argv"]
        if phase == "test":
            if not built:
                continue
            if any(n.startswith("coverage not measured") for n in res.notes):
                argv = strip_coverage_dotnet(argv)
        code = _run_step(argv, plan.cwd, env, out_dir / ("%s.log" % phase), step.get("stdout"), timeout, res, phase)
        res.exit_codes[phase] = code
        if phase == "build":
            built = code == 0
            if not built:
                _host(res, "dotnet-analyzers", "failed",
                      "build failed (exit %s); see build.log" % code if code is not None else "build did not finish")
                res.status, res.failed_phase = "failed", "build"
                continue
            _remove_symlinks(out, res)
            sarifs = sorted((out / "analyzers").glob("*.sarif"))
            got = _parse_many(sarifs, out, lambda ps: [l for p in ps for l in parsers.parse_sarif(p, root)])
            if isinstance(got, Exception):
                _host(res, "dotnet-analyzers", "failed", "unparseable SARIF: %s" % type(got).__name__)
                continue
            names = {p.name for p in sarifs}
            missing = [n for n in art.get("sarif_projects") or [] if not any(f.startswith(n + "-") for f in names)]
            _host(res, "dotnet-analyzers", "partial" if missing else "completed",
                  "no SARIF for: %s" % ", ".join(missing) if missing else None, got or [])
            if not plan.tests:
                res.status = "completed"
        elif phase == "test":
            res.tests_run = True
            _remove_symlinks(out, res)
            results = Path(art.get("trx_dir", out / "results"))
            counts = _parse_many(list(results.glob("*.trx")), out, coverage_parse.parse_trx)
            cob = [Path(art["cobertura"])] if "cobertura" in art else list(results.glob("*/coverage.cobertura.xml"))
            cov = _parse_many(cob, out, coverage_parse.parse_cobertura) if ("cobertura" in art or "cobertura_dir" in art) \
                else None
            for key, got in (("trx", counts), ("cobertura", cov)):
                if isinstance(got, Exception):
                    res.notes.append("could not parse %s: %s" % (key, type(got).__name__))
            res.counts = counts if isinstance(counts, dict) else None
            res.coverage = cov if isinstance(cov, dict) else None
            if res.counts is None and code != 0:
                res.notes.append("test command exited %s and produced no readable test results" % code)
                res.status, res.failed_phase = "failed", "test"
                continue
            res.status = "completed" if (res.counts is not None and res.coverage is not None) else "partial"
            if res.counts is None:
                res.notes.append("no test counts: no readable result file")
            if res.coverage is None:
                res.notes.append("coverage missing")
        elif phase == "vulnerable":
            if code != 0:
                _host(res, "dotnet-vulnerable", "failed",
                      "exit code %s; see vulnerable.log" % code if code is not None else "lookup did not finish")
                continue
            got = _parse_many([Path(step["stdout"])], out, lambda ps: parsers.parse_dotnet_vulnerable(ps[0], root))
            if isinstance(got, list):
                _host(res, "dotnet-vulnerable", "completed", None, got)
            else:
                _host(res, "dotnet-vulnerable", "failed",
                      "unparseable output: %s" % type(got).__name__ if got is not None else "no output")


def _collect(artifacts: dict, out: Path, res: TestResult) -> None:
    """Fill res.counts / res.coverage from the declared artifacts."""
    for key, parser in (("jest_json", coverage_parse.parse_jest_json), ("junit", coverage_parse.parse_junit)):
        if key in artifacts and res.counts is None:
            got = _parse_artifact(Path(artifacts[key]), out, parser)
            if isinstance(got, dict):
                res.counts = got
            elif got is not None:
                res.notes.append("could not parse %s: %s" % (key, type(got).__name__))
    for key, parser in (("coveragepy", coverage_parse.parse_coveragepy),
                        ("istanbul", coverage_parse.parse_istanbul_summary)):
        if key in artifacts:
            got = _parse_artifact(Path(artifacts[key]), out, parser)
            if isinstance(got, dict):
                res.coverage = got
            elif got is not None:
                res.notes.append("could not parse %s: %s" % (key, type(got).__name__))
