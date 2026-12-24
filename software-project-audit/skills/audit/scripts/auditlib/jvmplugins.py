"""Build plugins that install tools or reach the network during a test build, and how to switch them off.

The host step runs the build offline, so these plugins would fail it or, worse, fetch and run code. Each
is switched off with its own documented skip property (Maven) or, for Gradle, by disabling its task
types from the audit's init script; the run is then partial. A known plugin without a switch blocks
the package.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import jvm

DISABLE_PROPERTY = "softwareProjectAudit.disableTaskTypes"

# skip: Maven -D arguments, or for Gradle the task class-name prefixes the init script disables.
KNOWN = (
    {"id": "com.github.eirslett:frontend-maven-plugin", "manager": "maven",
     "what": "downloads Node and runs npm install",
     "skip": ["-Dskip.installnodenpm", "-Dskip.installnodeyarn", "-Dskip.installnodepnpm",
              "-Dskip.installnodecorepack", "-Dskip.installbun", "-Dskip.npm", "-Dskip.npx", "-Dskip.yarn",
              "-Dskip.pnpm", "-Dskip.corepack", "-Dskip.bun", "-Dskip.bower", "-Dskip.grunt", "-Dskip.gulp",
              "-Dskip.jspm", "-Dskip.karma", "-Dskip.webpack", "-Dskip.ember"]},
    {"id": "com.github.node-gradle.node", "manager": "gradle", "what": "downloads Node and runs npm install",
     "skip": ["com.github.gradle.node."]},
    {"id": "com.moowork.node", "manager": "gradle", "what": "downloads Node and runs npm install",
     "skip": ["com.moowork.gradle.node."]},
    {"id": "org.jooq:jooq-codegen-maven", "manager": "maven",
     "what": "connects to a database to generate code", "skip": ["-Djooq.codegen.skip=true"]},
    {"id": "nu.studer.jooq", "manager": "gradle", "what": "connects to a database to generate code",
     "skip": ["nu.studer.gradle.jooq."]},
    {"id": "org.jooq.jooq-codegen-gradle", "manager": "gradle", "what": "connects to a database to generate code",
     "skip": ["org.jooq.codegen.gradle."]},
    {"id": "org.flywaydb:flyway-maven-plugin", "manager": "maven", "what": "migrates a database",
     "skip": ["-Dflyway.skip=true"]},
    {"id": "org.flywaydb.flyway", "manager": "gradle", "what": "migrates a database",
     "skip": ["org.flywaydb.gradle."]},
    {"id": "org.openapitools:openapi-generator-maven-plugin", "manager": "maven",
     "what": "fetches its input spec over the network", "skip": ["-Dcodegen.skip=true"], "remote_spec": True},
    {"id": "com.google.cloud.tools:jib-maven-plugin", "manager": "maven",
     "what": "builds and pushes a container image", "skip": ["-Djib.skip=true"]},
    {"id": "io.fabric8:docker-maven-plugin", "manager": "maven", "what": "builds and runs Docker containers",
     "skip": ["-Ddocker.skip=true"]},
)
_REMOTE_SPEC = re.compile(r"<inputSpec>\s*https?://", re.I)


def _short(plugin_id: str) -> str:
    return plugin_id.split(":")[-1]


def _remote_spec(pkg: dict, project) -> bool:
    if project is None:
        return True  # unknown: assume the network
    manifest = pkg.get("manifest") or ""
    base = Path(project) / (manifest.rsplit("/", 1)[0] if "/" in manifest else "")
    for module in ["."] + [m for m in pkg.get("modules") or [] if m != "."]:
        pom = base / "pom.xml" if module == "." else base / module / "pom.xml"
        try:
            if pom.is_file() and _REMOTE_SPEC.search(pom.read_text(encoding="utf-8", errors="replace")[:jvm.MAX_BYTES]):
                return True
        except OSError:
            continue
    return False


def switches(pkg: dict, project=None) -> tuple:
    """(extra build args, partial notes, blockers) for the package's known installer and network plugins."""
    present = set(pkg.get("build_plugins") or [])
    args, notes, blockers, task_types = [], [], [], []
    for entry in KNOWN:
        if entry["manager"] != pkg.get("manager") or entry["id"] not in present:
            continue
        if entry.get("remote_spec") and not _remote_spec(pkg, project):
            continue
        if not entry["skip"]:
            blockers.append("%s %s and has no switch to turn it off" % (_short(entry["id"]), entry["what"]))
            continue
        if entry["manager"] == "maven":
            args += [a for a in entry["skip"] if a not in args]
        else:
            task_types += entry["skip"]
        notes.append("%s switched off: %s" % (_short(entry["id"]), entry["what"]))
    if task_types:
        args.append("-P%s=%s" % (DISABLE_PROPERTY, ",".join(task_types)))
    return args, notes, blockers
