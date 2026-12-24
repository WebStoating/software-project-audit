""".NET project files: solutions, project facts and data-access libraries (pure file reading).

Project and solution files come from the audited repository, so they are untrusted: sizes are
capped and XML with DTD or entity declarations is rejected. Nothing here evaluates MSBuild.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

PROJECT_EXTS = (".csproj", ".fsproj", ".vbproj")
SOLUTION_EXTS = (".sln", ".slnx")
MAX_BYTES = 5_000_000
_SLN_PROJECT = re.compile(r'^Project\("\{[^}]*\}"\)\s*=\s*"[^"]*"\s*,\s*"([^"]+)"', re.M)
_TEST_PREFIXES = ("xunit", "nunit", "mstest", "tunit")
_ADO_NET = ("microsoft.data.sqlclient", "system.data.sqlclient", "mysqlconnector", "mysql.data")
_ADO_NET_PREFIXES = ("npgsql", "microsoft.data.sqlite", "oracle.manageddataaccess")


def _read(path: Path) -> bytes:
    p = Path(path)
    if p.stat().st_size > MAX_BYTES:
        raise ValueError("%s is larger than %d bytes" % (p.name, MAX_BYTES))
    return p.read_bytes()


def _xml(path: Path) -> ET.Element:
    raw = _read(path)
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise ValueError("%s: DTD/entity declarations are not accepted" % Path(path).name)
    root = ET.fromstring(raw)
    for el in root.iter():  # old-style projects use the MSBuild namespace
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _norm(rel: str) -> str:
    rel = rel.strip().replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    return rel


def solution_projects(path: Path) -> list:
    """Project files a .sln or .slnx lists, relative to the solution's folder, '/'-separated."""
    path = Path(path)
    if path.suffix.lower() == ".slnx":
        rels = [el.get("Path") or "" for el in _xml(path).iter("Project")]
    else:
        rels = _SLN_PROJECT.findall(_read(path).decode("utf-8-sig", errors="replace"))
    out = [_norm(r) for r in rels if r.lower().endswith(PROJECT_EXTS)]
    return sorted(set(out))


_TEST_NAME = re.compile(r"(^|[.])(Unit|Integration|Functional)?Tests?$", re.I)


def _props_file(path: Path, root) -> "Path | None":
    """The nearest Directory.Build.props above a project, as MSBuild imports it, within root (if given)."""
    d = Path(path).parent
    while True:
        cand = d / "Directory.Build.props"
        if cand.is_file():
            return cand
        if root is None or d == Path(root) or d.parent == d:
            return None
        d = d.parent


def _props_test_facts(props: Path, name: str) -> tuple:
    """(package refs, is_test) a Directory.Build.props adds; a conditional test setting falls back to the name."""
    root = _xml(props)
    refs, is_test = set(), False

    def walk(el, conditional):
        nonlocal is_test
        conditional = conditional or bool(el.get("Condition"))
        tag = el.tag
        if tag == "PackageReference" and el.get("Include"):
            ref = el.get("Include")
            if not conditional:
                refs.add(ref)
            if ref == "Microsoft.NET.Test.Sdk" or ref.lower().startswith(_TEST_PREFIXES):
                is_test = is_test or not conditional or bool(_TEST_NAME.search(name))
        if tag == "IsTestProject" and (el.text or "").strip().lower() == "true":
            is_test = is_test or not conditional or bool(_TEST_NAME.search(name))
        for child in el:
            walk(child, conditional)
    walk(root, False)
    return refs, is_test


def project_facts(path: Path, root=None) -> dict:
    """Facts from a project file plus the Directory.Build.props MSBuild imports for it (searched up to root)."""
    proj_root = _xml(path)
    root_dir, root = root, proj_root
    tfms = []
    for tag in ("TargetFramework", "TargetFrameworks"):
        for el in root.iter(tag):
            tfms += [t.strip() for t in (el.text or "").split(";") if t.strip()]
    refs = {el.get("Include") for el in root.iter("PackageReference") if el.get("Include")}
    is_test = any((el.text or "").strip().lower() == "true" for el in root.iter("IsTestProject"))
    is_test = is_test or (root.get("Sdk") or "").lower().startswith("mstest.sdk")
    props = _props_file(path, root_dir) if root_dir is not None else None
    if props is not None:
        try:
            extra, props_test = _props_test_facts(props, Path(path).stem)
        except Exception:  # untrusted XML: an unreadable props file adds nothing
            extra, props_test = set(), False
        refs |= extra
        is_test = is_test or props_test
    refs = sorted(refs)
    is_test = is_test or any(r == "Microsoft.NET.Test.Sdk" or r.lower().startswith(_TEST_PREFIXES) for r in refs)
    return {"target_frameworks": list(dict.fromkeys(tfms)), "package_refs": refs, "is_test": is_test,
            "sdk": root.get("Sdk")}


def data_access(package_refs: list, source_texts: list) -> list:
    found = set()
    for ref in package_refs:
        low = ref.lower()
        if "entityframeworkcore" in low:
            found.add("ef-core")
        if low == "entityframework":
            found.add("ef6")
        if low.startswith("dapper"):
            found.add("dapper")
        if low.startswith("linq2db"):
            found.add("linq2db")
        if low in _ADO_NET or low.startswith(_ADO_NET_PREFIXES):
            found.add("ado-net")
    if any(re.search(r"\busing\s+System\.Data\.Linq\s*;", t) for t in source_texts):
        found.add("linq-to-sql")
    return sorted(found)


def migration_tools(package_refs: list, dirs: list) -> list:
    found = set()
    for ref in package_refs:
        low = ref.lower()
        if low.startswith("fluentmigrator"):
            found.add("fluentmigrator")
        if low.startswith("dbup"):
            found.add("dbup")
        if low.startswith("linq2db.migrations"):
            found.add("linq2db-migrations")
    if any(d.rstrip("/").rsplit("/", 1)[-1] == "Migrations" for d in dirs):
        found.add("ef-migrations")
    return sorted(found)
