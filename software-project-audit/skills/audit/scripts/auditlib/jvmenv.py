"""Host probes for JVM builds: the JDK's major version and the build tool to run.

Nothing here runs project code. The JDK probe runs `java -version` from the skill's own folder. The
build tool is the distribution the project's wrapper already downloaded (its own bin/mvn or bin/gradle),
or mvn/gradle on PATH when there is no wrapper. The wrapper scripts (mvnw, gradlew, gradle-wrapper.jar)
are project files and are never run.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from . import jvm

PROBE_DIR = Path(__file__).resolve().parent
OFFICIAL_HOSTS = {"maven": ("repo.maven.apache.org", "repo1.maven.org", "archive.apache.org", "dlcdn.apache.org"),
                  "gradle": ("services.gradle.org", "downloads.gradle.org", "downloads.gradle-dn.com")}
_VERSION = re.compile(r'version "(\d+)(?:\.(\d+))?[^"]*"')


def parse_java_version(text: str) -> "int | None":
    m = _VERSION.search(text or "")
    if not m:
        return None
    major = int(m.group(1))
    return int(m.group(2) or 0) if major == 1 else major


def java_exe(env: dict) -> "str | None":
    home = env.get("JAVA_HOME")
    if home:
        exe = Path(home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if exe.is_file():
            return str(exe)
    return shutil.which("java", path=env.get("PATH") or "")


def java_major(env: dict) -> "int | None":
    """Major version of the JDK the build would use; env is already stripped of credentials by the caller."""
    exe = java_exe(env)
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-version"], cwd=str(PROBE_DIR), capture_output=True, text=True, env=dict(env),
                           timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_java_version((r.stderr or "") + (r.stdout or ""))


def _dist_exe(dirs: list, tool: str) -> "str | None":
    name = ("mvn" if tool == "maven" else "gradle") + (".cmd" if os.name == "nt" and tool == "maven" else
                                                       ".bat" if os.name == "nt" else "")
    for d in dirs:
        if not d.is_dir():
            continue
        for child in sorted(d.iterdir()):
            exe = child / "bin" / name
            if exe.is_file() and os.access(str(exe), os.X_OK):
                return str(exe)
    return None


def build_tool(pkg: dict, project: Path, env: dict, home: str) -> tuple:
    """(argv0 or None, preview label, reason when it cannot run) for one JVM package."""
    tool = pkg["manager"]
    manifest = pkg.get("manifest") or ""
    root = Path(project) / (manifest.rsplit("/", 1)[0] if "/" in manifest else "")
    wrapper = jvm.wrapper(root)
    if wrapper and wrapper["tool"] == tool:
        url = wrapper["distribution_url"]
        if tool == "gradle":
            dirs = [jvm.gradle_dist_dir(url, Path(env.get("GRADLE_USER_HOME") or Path(home) / ".gradle"))]
        else:
            dirs = jvm.maven_dist_dirs(url, Path(env.get("MAVEN_USER_HOME") or Path(home) / ".m2"))
        exe = _dist_exe(dirs, tool)
        version = wrapper.get("version") or "?"
        if not exe:
            return None, "%s %s (the wrapper's distribution)" % (tool, version), \
                "project not set up locally: the wrapper's %s %s is not downloaded" % (tool, version)
        label = "%s %s (downloaded by the wrapper from %s)" % (tool, version, url)
        host = (urlparse(url).hostname or "").lower()
        if host not in OFFICIAL_HOSTS[tool]:
            label += "; warning: unofficial distribution host %s" % host
        return exe, label, None
    exe = shutil.which("mvn" if tool == "maven" else "gradle", path=env.get("PATH") or "")
    if exe and Path(exe).resolve().is_relative_to(Path(project).resolve()):
        exe = None  # a tool inside the audited project is project code
    if not exe:
        return None, tool, "project not set up locally: no %s found" % tool
    return exe, "%s from PATH (%s)" % (tool, exe), None


_MVN_SKIP = re.compile(r"-D(skipTests|maven\.test\.skip)(?:=true)?(?=\s|$)")


def config_skip_flags(project: Path, pkg: dict) -> list:
    """Notes for settings in the project that skip or disable its tests (they explain a zero-test run)."""
    project = Path(project)
    manifest = pkg.get("manifest") or ""
    root = manifest.rsplit("/", 1)[0] if "/" in manifest else ""
    notes = []
    base = project / root if root else project
    if pkg["manager"] == "maven":
        cfg = base / ".mvn" / "maven.config"
        if cfg.is_file():
            for m in _MVN_SKIP.finditer(cfg.read_text(encoding="utf-8", errors="replace")):
                notes.append("%s sets -D%s" % (cfg.relative_to(project).as_posix(), m.group(1)))
        for module in ["."] + [m for m in pkg.get("modules") or [] if m != "."]:
            pom = base / module / "pom.xml" if module != "." else base / "pom.xml"
            try:
                if pom.is_file() and jvm.read_pom(pom)["skip_tests"]:
                    notes.append("%s skips tests" % pom.relative_to(project).as_posix())
            except Exception:  # noqa: BLE001 - unreadable POMs are reported by discovery
                continue
    else:
        for module in ["."] + [m for m in pkg.get("modules") or [] if m != "."]:
            for name in jvm.GRADLE_BUILD_FILES:
                build = (base / module / name) if module != "." else base / name
                try:
                    if build.is_file() and jvm.read_gradle_build(build)["tests_disabled"]:
                        notes.append("%s disables the test task" % build.relative_to(project).as_posix())
                except (OSError, ValueError):
                    continue
    return notes
