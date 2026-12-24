import os
import stat
from pathlib import Path

import pytest

from auditlib import hostenv, jvm, jvmenv
from helpers import FIXTURES, make_fixture_repo

GRADLE_URL = "https://services.gradle.org/distributions/gradle-9.9.4-bin.zip"
MAVEN_URL = "https://repo.maven.apache.org/maven2/org/apache/maven/apache-maven/3.9.16/apache-maven-3.9.16-bin.zip"


def _script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.mark.parametrize("text,major", [
    ('openjdk version "21.0.5" 2024-10-15', 21), ('java version "1.8.0_402"', 8),
    ('openjdk version "27.0.1.1" 2026-10-20', 27), ('openjdk version "17" 2021-09-14', 17), ("garbage", None)])
def test_java_major_parses_versions(text, major):
    assert jvmenv.parse_java_version(text) == major


@pytest.mark.skipif(os.name == "nt", reason="sh script")
def test_java_probe_runs_outside_project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    log = tmp_path / "probe.log"
    jhome = tmp_path / "jdk"
    _script(jhome / "bin" / "java", 'pwd > "%s"; env >> "%s"; echo \'openjdk version "21.0.5"\' >&2\n' % (log, log))
    base = {"PATH": os.environ["PATH"], "JAVA_HOME": str(jhome), "GITHUB_TOKEN": "x", "ORG_GRADLE_PROJECT_pw": "x"}
    env, _ = hostenv.build_env(base, [], {})
    assert jvmenv.java_major(env) == 21
    text = log.read_text()
    cwd = text.splitlines()[0]
    assert not cwd.startswith(str(project)) and Path(cwd).resolve() == jvmenv.PROBE_DIR.resolve()
    assert "GITHUB_TOKEN" not in text and "ORG_GRADLE_PROJECT_pw" not in text
    assert jvmenv.java_major({"PATH": str(tmp_path / "nothing")}) is None


def _pkg(project, manager="gradle"):
    from auditlib import discover
    return next(p for p in discover.discover(project)["packages"] if p["ecosystem"] == "jvm" and p["manager"] == manager)


def test_wrapper_distribution_found_runs_dist_bin(tmp_path):
    project = make_fixture_repo("kotlin-app", tmp_path, git=False)
    home = tmp_path / "home"
    dist = jvm.gradle_dist_dir(GRADLE_URL, home / ".gradle")
    exe = _script(dist / "gradle-9.9.4" / "bin" / "gradle", "exit 0\n")
    argv0, label, reason = jvmenv.build_tool(_pkg(project), project, {"PATH": ""}, str(home))
    assert argv0 == str(exe) and reason is None
    assert label == "gradle 9.9.4 (downloaded by the wrapper from %s)" % GRADLE_URL
    # GRADLE_USER_HOME moves the wrapper's cache
    other = tmp_path / "gh"
    exe2 = _script(jvm.gradle_dist_dir(GRADLE_URL, other) / "gradle-9.9.4" / "bin" / "gradle", "exit 0\n")
    assert jvmenv.build_tool(_pkg(project), project, {"GRADLE_USER_HOME": str(other)}, str(home))[0] == str(exe2)


def test_maven_wrapper_distribution_found(tmp_path):
    project = make_fixture_repo("java-app", tmp_path, git=False)
    home = tmp_path / "home"
    dist = jvm.maven_dist_dirs(MAVEN_URL, home / ".m2")[0]
    exe = _script(dist / "apache-maven-3.9.16" / "bin" / "mvn", "exit 0\n")
    argv0, label, reason = jvmenv.build_tool(_pkg(project, "maven"), project, {"PATH": ""}, str(home))
    assert (argv0, reason) == (str(exe), None) and label.startswith("maven 3.9.16 (downloaded by the wrapper")


def test_wrapper_not_downloaded_reason(tmp_path):
    project = make_fixture_repo("kotlin-app", tmp_path, git=False)
    gradle = _script(tmp_path / "bin" / "gradle", "exit 0\n")  # a gradle on PATH is not the wrapper's version
    argv0, _, reason = jvmenv.build_tool(_pkg(project), project, {"PATH": str(gradle.parent)}, str(tmp_path / "home"))
    assert argv0 is None
    assert reason == "project not set up locally: the wrapper's gradle 9.9.4 is not downloaded"


def test_no_wrapper_uses_path_tool(tmp_path):
    project = make_fixture_repo("java-app", tmp_path, git=False)
    (project / ".mvn" / "wrapper" / "maven-wrapper.properties").unlink()
    assert jvmenv.build_tool(_pkg(project, "maven"), project, {"PATH": ""}, str(tmp_path))[2] == \
        "project not set up locally: no maven found"
    mvn = _script(tmp_path / "bin" / "mvn", "exit 0\n")
    argv0, label, reason = jvmenv.build_tool(_pkg(project, "maven"), project, {"PATH": str(mvn.parent)}, str(tmp_path))
    assert (argv0, reason) == (str(mvn), None) and label == "maven from PATH (%s)" % mvn


def test_wrapper_scripts_are_never_used(tmp_path):
    project = make_fixture_repo("kotlin-app", tmp_path, git=False)
    _script(project / "gradlew", "exit 0\n")
    argv0, _, _ = jvmenv.build_tool(_pkg(project), project, {"PATH": str(project)}, str(tmp_path / "home"))
    assert argv0 is None


def test_unofficial_wrapper_host_warned(tmp_path):
    project = make_fixture_repo("kotlin-app", tmp_path, git=False)
    url = "https://mirror.example.com/gradle-9.9.4-bin.zip"
    props = project / "gradle" / "wrapper" / "gradle-wrapper.properties"
    props.write_text("distributionUrl=%s\n" % url.replace(":", "\\:"))
    home = tmp_path / "home"
    _script(jvm.gradle_dist_dir(url, home / ".gradle") / "gradle-9.9.4" / "bin" / "gradle", "exit 0\n")
    argv0, label, reason = jvmenv.build_tool(_pkg(project), project, {}, str(home))
    assert argv0 and reason is None
    assert "unofficial distribution host mirror.example.com" in label


def test_config_skip_flags_detected(tmp_path):
    project = make_fixture_repo("java-app", tmp_path, git=False)
    assert jvmenv.config_skip_flags(project, _pkg(project, "maven")) == []
    (project / ".mvn" / "maven.config").write_text("-B\n-DskipTests\n")
    pom = project / "api" / "pom.xml"
    pom.write_text(pom.read_text().replace("</dependencies>", "</dependencies><properties><maven.test.skip>true"
                                                               "</maven.test.skip></properties>"))
    notes = jvmenv.config_skip_flags(project, _pkg(project, "maven"))
    assert notes == [".mvn/maven.config sets -DskipTests", "api/pom.xml skips tests"]
    k = make_fixture_repo("kotlin-app", tmp_path / "k", git=False)
    build = k / "app" / "build.gradle.kts"
    build.write_text(build.read_text() + "\ntasks.test { enabled = false }\n")
    assert jvmenv.config_skip_flags(k, _pkg(k)) == ["app/build.gradle.kts disables the test task"]
