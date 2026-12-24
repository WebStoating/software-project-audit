"""One parser per scanner: raw tool output -> normalized Leads. A lead is not a finding.

Parsers never copy source text or secret values into a Lead, make paths project-relative
(the scanner container mounts the project at /src) and raise ValueError on malformed output.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .models import Lead

LIZARD_CCN_MAX = 15
LIZARD_NLOC_MAX = 100

_CWE_RE = re.compile(r"CWE-(\d+)", re.I)
_OWASP_RE = re.compile(r"^A(\d{2}):(\d{4})")
_SEMGREP_SEVERITY = {"ERROR": "High", "WARNING": "Medium", "INFO": "Low"}
_BANDIT_SEVERITY = {"HIGH": "High", "MEDIUM": "Medium", "LOW": "Low"}
_HADOLINT_SEVERITY = {"error": "High", "warning": "Medium", "info": "Low", "style": "Info"}
_ZIZMOR_SEVERITY = {"High": "High", "Medium": "Medium", "Low": "Low", "Informational": "Info"}
# Trivy uses the same five levels for vulnerabilities, misconfigurations and license categories
# (forbidden=CRITICAL, restricted=HIGH, reciprocal=MEDIUM, notice=LOW); UNKNOWN maps to no hint.
_TRIVY_SEVERITY = {"CRITICAL": "Critical", "HIGH": "High", "MEDIUM": "Medium", "LOW": "Low"}


def _load(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("invalid JSON in %s: %s" % (Path(path).name, exc)) from exc


def _rel(path):
    """Project-relative path: strip the container's /src/ mount prefix."""
    if not path:
        return None
    p = str(path).replace("\\", "/")
    if p.startswith("/src/"):
        return p[len("/src/"):]
    if p == "/src":
        return "."
    return p


def _cwes(values) -> list:
    out = []
    for v in values or []:
        m = _CWE_RE.search(str(v))
        if m:
            tag = "CWE-%d" % int(m.group(1))
            if tag not in out:
                out.append(tag)
    return out


def _owasp(values):
    """(OWASP 2025 tags, OWASP 2021 tags). Other editions are dropped."""
    y2025, y2021 = [], []
    for v in values or []:
        m = _OWASP_RE.match(str(v).strip())
        if not m:
            continue
        tag = "A%s:%s" % (m.group(1), m.group(2))
        if m.group(2) == "2025" and tag not in y2025:
            y2025.append(tag)
        elif m.group(2) == "2021" and tag not in y2021:
            y2021.append(tag)
    return y2025, y2021


def _cvss_band(score) -> "str | None":
    try:
        s = float(score)
    except (TypeError, ValueError):
        return None
    if s >= 9.0:
        return "Critical"
    if s >= 7.0:
        return "High"
    if s >= 4.0:
        return "Medium"
    return "Low" if s > 0 else None


def parse_semgrep(path: Path) -> list:
    leads = []
    for r in _load(path).get("results", []):
        extra = r.get("extra", {})
        meta = extra.get("metadata", {})
        owasp, owasp_2021 = _owasp(meta.get("owasp"))
        lead_extra = {}
        if owasp_2021:
            lead_extra["owasp_2021"] = owasp_2021
        if meta.get("confidence"):
            lead_extra["confidence"] = meta["confidence"]
        leads.append(Lead(
            tool="semgrep", rule_id=r.get("check_id", ""), message=extra.get("message", ""),
            path=_rel(r.get("path")), start_line=r.get("start", {}).get("line"),
            end_line=r.get("end", {}).get("line"),
            severity_hint=_SEMGREP_SEVERITY.get(extra.get("severity")),
            cwe=_cwes(meta.get("cwe")), owasp=owasp, extra=lead_extra))
    return leads


def parse_bandit(path: Path) -> list:
    leads = []
    for r in _load(path).get("results", []):
        cwe = r.get("issue_cwe") or {}
        lines = r.get("line_range") or []
        leads.append(Lead(
            tool="bandit", rule_id=r.get("test_id", ""), message=r.get("issue_text", ""),
            path=_rel(r.get("filename")), start_line=r.get("line_number"),
            end_line=max(lines) if lines else r.get("line_number"),
            severity_hint=_BANDIT_SEVERITY.get(r.get("issue_severity")),
            cwe=_cwes(["CWE-%s" % cwe["id"]] if cwe.get("id") else []),
            extra={"test_name": r.get("test_name"), "confidence": r.get("issue_confidence")}))
    return leads


def parse_osv(path: Path) -> list:
    leads = []
    for res in _load(path).get("results", []):
        source = _rel((res.get("source") or {}).get("path"))
        for pkg in res.get("packages", []):
            info = pkg.get("package", {})
            vulns = {v.get("id"): v for v in pkg.get("vulnerabilities", [])}
            groups = pkg.get("groups") or [{"ids": [i]} for i in vulns]
            for g in groups:
                members = [vulns[i] for i in g.get("ids", []) if i in vulns]
                if not members:
                    continue
                first = members[0]
                cwes = []
                fixed = set()
                for v in members:
                    cwes += (v.get("database_specific") or {}).get("cwe_ids", [])
                    for a in v.get("affected", []):
                        for rng in a.get("ranges", []):
                            fixed.update(e["fixed"] for e in rng.get("events", []) if "fixed" in e)
                leads.append(Lead(
                    tool="osv-scanner", rule_id=g["ids"][0],
                    message="%s %s: %s" % (info.get("name"), info.get("version"),
                                           first.get("summary") or first.get("id")),
                    path=source, severity_hint=_cvss_band(g.get("max_severity")), cwe=_cwes(cwes),
                    extra={"package": info.get("name"), "version": info.get("version"),
                           "ecosystem": info.get("ecosystem"), "ids": g.get("ids", []),
                           "aliases": g.get("aliases", []), "fixed_versions": sorted(fixed)}))
    return leads


def parse_gitleaks(path: Path) -> list:
    """Secret and Match are never read: only where a secret is, never what it is."""
    leads = []
    for f in _load(path) or []:
        extra = {"entropy": f.get("Entropy")}
        if f.get("Commit"):
            extra["commit"] = f["Commit"][:12]
        leads.append(Lead(
            tool="gitleaks", rule_id=f.get("RuleID", ""), message=f.get("Description", ""),
            path=_rel(f.get("File")), start_line=f.get("StartLine"), end_line=f.get("EndLine"),
            severity_hint="High", extra=extra))
    return leads


def parse_checkov(path: Path) -> list:
    doc = _load(path)
    reports = doc if isinstance(doc, list) else [doc]
    leads = []
    for rep in reports:
        for c in (rep.get("results") or {}).get("failed_checks", []):
            rng = c.get("file_line_range") or [None, None]
            start, end = (rng + [None, None])[:2]
            leads.append(Lead(
                tool="checkov", rule_id=c.get("check_id", ""), message=c.get("check_name", ""),
                path=_rel(c.get("file_abs_path")) or (c.get("file_path") or "").lstrip("/") or None,
                start_line=start or None, end_line=end or None,
                extra={"framework": rep.get("check_type"), "resource": c.get("resource"),
                       "guideline": c.get("guideline")}))
    return leads


def parse_hadolint(path: Path) -> list:
    return [Lead(
        tool="hadolint", rule_id=f.get("code", ""), message=f.get("message", ""),
        path=_rel(f.get("file")), start_line=f.get("line"), end_line=f.get("line"),
        severity_hint=_HADOLINT_SEVERITY.get(f.get("level"))) for f in _load(path) or []]


def parse_zizmor(path: Path) -> list:
    leads = []
    for f in _load(path) or []:
        if f.get("ignored"):
            continue
        locs = f.get("locations") or []
        loc = next((x for x in locs if x.get("symbolic", {}).get("kind") == "Primary"),
                   locs[0] if locs else {})
        sym = loc.get("symbolic", {})
        key = sym.get("key", {})
        fpath = (key.get("Local") or {}).get("verbatim_path") or (key.get("Local") or {}).get("given_path")
        pts = loc.get("concrete", {}).get("location", {})
        start = (pts.get("start_point") or {}).get("row")
        end = (pts.get("end_point") or {}).get("row")
        det = f.get("determinations", {})
        leads.append(Lead(
            tool="zizmor", rule_id=f.get("ident", ""), message=f.get("desc", ""),
            path=_rel(fpath), start_line=start + 1 if start is not None else None,
            end_line=end + 1 if end is not None else None,
            severity_hint=_ZIZMOR_SEVERITY.get(det.get("severity")),
            extra={"url": f.get("url"), "confidence": det.get("confidence"),
                   "persona": det.get("persona"), "annotation": sym.get("annotation")}))
    return leads


def parse_actionlint(path: Path) -> list:
    return [Lead(
        tool="actionlint", rule_id=f.get("kind", "") or "syntax", message=f.get("message", ""),
        path=_rel(f.get("filepath")), start_line=f.get("line"), end_line=f.get("line"),
        extra={"column": f.get("column")}) for f in _load(path) or []]


def parse_lizard(path: Path) -> list:
    """Lizard lists every function; only complexity or size outliers become leads."""
    leads = []
    with Path(path).open(encoding="utf-8", newline="") as fh:
        for row in csv.reader(fh):
            if len(row) < 11:
                continue
            nloc, ccn = int(row[0]), int(row[1])
            if ccn <= LIZARD_CCN_MAX and nloc <= LIZARD_NLOC_MAX:
                continue
            rule = "lizard.ccn" if ccn > LIZARD_CCN_MAX else "lizard.nloc"
            leads.append(Lead(
                tool="lizard", rule_id=rule,
                message="%s: cyclomatic complexity %d, %d lines of code" % (row[7], ccn, nloc),
                path=_rel(row[6]), start_line=int(row[9]), end_line=int(row[10]),
                extra={"function": row[7], "ccn": ccn, "nloc": nloc, "params": int(row[3])}))
    return leads


def parse_jscpd(path: Path) -> list:
    leads = []
    for d in _load(path).get("duplicates", []):
        a, b = d.get("firstFile", {}), d.get("secondFile", {})
        leads.append(Lead(
            tool="jscpd", rule_id="duplication",
            message="%d duplicated lines (%d tokens) also at %s:%s-%s" % (
                d.get("lines", 0), d.get("tokens", 0), b.get("name"), b.get("start"), b.get("end")),
            path=_rel(a.get("name")), start_line=a.get("start"), end_line=a.get("end"),
            extra={"other_path": _rel(b.get("name")), "other_start_line": b.get("start"),
                   "other_end_line": b.get("end"), "lines": d.get("lines"), "tokens": d.get("tokens"),
                   "format": d.get("format")}))
    return leads


def parse_ruff(path: Path) -> list:
    leads = []
    for f in _load(path) or []:
        loc, end = f.get("location") or {}, f.get("end_location") or {}
        leads.append(Lead(
            tool="ruff", rule_id=f.get("code") or "", message=f.get("message", ""),
            path=_rel(f.get("filename")), start_line=loc.get("row"), end_line=end.get("row"),
            extra={"name": f.get("name"), "url": f.get("url")}))
    return leads


def parse_trivy(path: Path) -> list:
    """`trivy fs` JSON: vulnerabilities, failed misconfiguration checks and package licenses.

    Secret scanning is off (Gitleaks is the single secrets source) and misconfiguration code lines
    are scrubbed from the stored report, so no source text is read here.
    """
    leads = []
    for res in _load(path).get("Results") or []:
        target = _rel(res.get("Target"))
        for v in res.get("Vulnerabilities") or []:
            vid = v.get("VulnerabilityID", "")
            leads.append(Lead(
                tool="trivy", rule_id=vid,
                message="%s %s: %s" % (v.get("PkgName"), v.get("InstalledVersion"), v.get("Title") or vid),
                path=target, severity_hint=_TRIVY_SEVERITY.get(v.get("Severity")),
                cwe=_cwes(v.get("CweIDs")),
                extra={"package": v.get("PkgName"), "installed_version": v.get("InstalledVersion"),
                       "fixed_version": v.get("FixedVersion"), "vuln_id": vid,
                       "aliases": list(v.get("VendorIDs") or []), "url": v.get("PrimaryURL")}))
        for m in res.get("Misconfigurations") or []:
            if m.get("Status", "FAIL") != "FAIL":
                continue
            cause = m.get("CauseMetadata") or {}
            extra = {"type": m.get("Type"), "url": m.get("PrimaryURL"), "resolution": m.get("Resolution")}
            if m.get("AVDID"):
                extra["avd_id"] = m["AVDID"]
            leads.append(Lead(
                tool="trivy", rule_id=m.get("ID") or m.get("AVDID") or "",
                message="%s: %s" % (m.get("Title", ""), m.get("Message", "")),
                path=target, start_line=cause.get("StartLine") or None, end_line=cause.get("EndLine") or None,
                severity_hint=_TRIVY_SEVERITY.get(m.get("Severity")), extra=extra))
        for lic in res.get("Licenses") or []:
            leads.append(Lead(
                tool="trivy", rule_id="license:%s" % lic.get("Name", ""),
                message="%s license (%s) for %s" % (lic.get("Name"), lic.get("Category"),
                                                    lic.get("PkgName") or lic.get("FilePath")),
                path=_rel(lic.get("FilePath")) or target,
                severity_hint=_TRIVY_SEVERITY.get(lic.get("Severity")),
                extra={"package": lic.get("PkgName") or None, "category": lic.get("Category"),
                       "license": lic.get("Name")}))
    return leads


# CWE for the .NET SDK analyzer rules that map to one (CA security rules and EF's raw-SQL warning).
DOTNET_RULE_CWE = {
    "CA2100": "CWE-89", "CA3001": "CWE-89", "EF1003": "CWE-89", "CA3002": "CWE-79", "CA3003": "CWE-22",
    "CA3006": "CWE-78", "CA3075": "CWE-611", "CA3147": "CWE-352", "CA5350": "CWE-327", "CA5351": "CWE-327",
    "CA5359": "CWE-295", "CA5386": "CWE-295", "CA5397": "CWE-295",
}
DOTNET_RULE_CWE.update({"CA%d" % n: "CWE-502" for n in range(2300, 2331)})  # insecure deserializers
_SARIF_LEVEL = {"error": "High", "warning": "Medium", "note": "Low"}
_BUILD_DIRS = {"bin", "obj"}


def _host_rel(path: str, project_root: str):
    """Project-relative posix path of an absolute host path or file:// URI; None outside the project."""
    p = re.sub(r"^file://", "", str(path or "")).replace("\\", "/")
    p = re.sub(r"%20", " ", p)
    root = str(project_root).replace("\\", "/").rstrip("/")
    for prefix in (root, "/private" + root, root[len("/private"):] if root.startswith("/private/") else None):
        if prefix and p.startswith(prefix + "/"):
            return p[len(prefix) + 1:]
    return None


def parse_sarif(path: Path, project_root: str, tool: str = "dotnet-analyzers") -> list:
    """Leads from one SARIF 2.1 log of the .NET SDK analyzers; build output and outside paths are dropped."""
    leads = []
    for run in _load(path).get("runs") or []:
        for r in run.get("results") or []:
            locs = r.get("locations") or [{}]
            phys = locs[0].get("physicalLocation") or {}
            rel = _host_rel((phys.get("artifactLocation") or {}).get("uri"), project_root)
            if rel is None or _BUILD_DIRS & set(rel.split("/")[:-1]):
                continue
            region = phys.get("region") or {}
            rule = r.get("ruleId") or ""
            leads.append(Lead(
                tool=tool, rule_id=rule, message=(r.get("message") or {}).get("text", ""), path=rel,
                start_line=region.get("startLine"), end_line=region.get("endLine"),
                severity_hint=_SARIF_LEVEL.get(r.get("level") or "warning"),
                cwe=[DOTNET_RULE_CWE[rule]] if rule in DOTNET_RULE_CWE else []))
    return leads


_NUGET_SEVERITY = {"critical": "Critical", "high": "High", "moderate": "Medium", "low": "Low"}


def parse_dotnet_vulnerable(path: Path, project_root: str) -> list:
    """Leads from `dotnet list package --vulnerable --include-transitive --format json`."""
    leads = []
    for proj in _load(path).get("projects") or []:
        rel = _host_rel(proj.get("path"), project_root)
        for fw in proj.get("frameworks") or []:
            for key, transitive in (("topLevelPackages", False), ("transitivePackages", True)):
                for pkg in fw.get(key) or []:
                    for v in pkg.get("vulnerabilities") or []:
                        ghsa = (v.get("advisoryurl") or "").rstrip("/").rsplit("/", 1)[-1]
                        leads.append(Lead(
                            tool="dotnet-vulnerable", rule_id=ghsa,
                            message="%s %s: %s severity advisory%s" % (
                                pkg.get("id"), pkg.get("resolvedVersion"), v.get("severity"),
                                " (transitive)" if transitive else ""),
                            path=rel, severity_hint=_NUGET_SEVERITY.get((v.get("severity") or "").lower()),
                            extra={"package": pkg.get("id"), "version": pkg.get("resolvedVersion"),
                                   "ecosystem": "NuGet", "ids": [ghsa], "aliases": [], "transitive": transitive}))
    return leads


# ---- JVM host output: SpotBugs + FindSecBugs SARIF, resolved dependency lists --------------------------
SPOTBUGS_CATEGORIES = ("SECURITY", "MALICIOUS_CODE", "MT_CORRECTNESS")
# Fallback when a SARIF rule carries no CWE relationship: FindSecBugs pattern prefix -> CWE.
FINDSECBUGS_CWE = {
    "SQL_INJECTION": "CWE-89", "SQL_NONCONSTANT_STRING": "CWE-89", "HQL_INJECTION": "CWE-89",
    "CUSTOM_INJECTION": "CWE-89", "COMMAND_INJECTION": "CWE-78", "PATH_TRAVERSAL": "CWE-22",
    "XSS": "CWE-79", "XXE": "CWE-611", "LDAP_INJECTION": "CWE-90", "XPATH_INJECTION": "CWE-643",
    "SPEL_INJECTION": "CWE-917", "EL_INJECTION": "CWE-917", "OGNL_INJECTION": "CWE-917",
    "SCRIPT_ENGINE_INJECTION": "CWE-94", "OBJECT_DESERIALIZATION": "CWE-502", "JACKSON_UNSAFE": "CWE-502",
    "UNSAFE_JSON_DESERIALIZATION": "CWE-502", "SSRF": "CWE-918", "URLCONNECTION_SSRF": "CWE-918",
    "UNVALIDATED_REDIRECT": "CWE-601", "SPRING_UNVALIDATED_REDIRECT": "CWE-601", "WEAK_TRUST_MANAGER": "CWE-295",
    "WEAK_HOSTNAME_VERIFIER": "CWE-295", "HARD_CODE_PASSWORD": "CWE-259", "HARD_CODE_KEY": "CWE-321",
    "PREDICTABLE_RANDOM": "CWE-330", "WEAK_MESSAGE_DIGEST": "CWE-328", "CIPHER_INTEGRITY": "CWE-353",
    "ECB_MODE": "CWE-327", "DES_USAGE": "CWE-327", "STATIC_IV": "CWE-329", "SPRING_CSRF": "CWE-352",
    "CRLF_INJECTION": "CWE-117", "HTTP_RESPONSE_SPLITTING": "CWE-113", "COOKIE_INSECURE": "CWE-614",
    "INSECURE_COOKIE": "CWE-614", "TRUST_BOUNDARY_VIOLATION": "CWE-501", "EI_EXPOSE_REP": "CWE-374",
}
_JVM_BUILD_DIRS = ("target", "build", ".gradle", ".kotlin")


def _sarif_cwe(rule: dict, rule_id: str) -> list:
    for rel in rule.get("relationships") or []:
        target = rel.get("target") or {}
        if ((target.get("toolComponent") or {}).get("name") or "").upper() == "CWE" and str(target.get("id", "")).isdigit():
            return ["CWE-%d" % int(target["id"])]
    for prefix in sorted(FINDSECBUGS_CWE, key=len, reverse=True):
        if rule_id.startswith(prefix):
            return [FINDSECBUGS_CWE[prefix]]
    return []


def _jvm_source(uri: str, base: "str | None", project: Path, source_dirs: list) -> "str | None":
    """Project-relative path of a SARIF location that exists in the project outside build output."""
    candidates = []
    uri = re.sub(r"^file:(?://)?(?=/)", "", str(uri or ""))
    base = re.sub(r"^file:(?://)?(?=/)", "", base) if base else base
    if base is not None or uri.startswith(("file:", "/")):
        candidates.append(_host_rel((base or "") + uri if base and not uri.startswith(("file:", "/")) else uri,
                                    str(project)))
    if not uri.startswith(("file:", "/")):
        candidates += [d.rstrip("/") + "/" + uri for d in source_dirs]
    for rel in candidates:
        if not rel or ".." in rel.split("/") or set(rel.split("/")[:-1]) & set(_JVM_BUILD_DIRS):
            continue
        if (project / rel).is_file():
            return rel
    return None


def parse_spotbugs_sarif(path: Path, project_root: str, source_dirs: list) -> list:
    """Leads from a SpotBugs + FindSecBugs SARIF log: the security categories only, sources inside the project."""
    project = Path(project_root)
    leads = []
    for run in _load(path).get("runs") or []:
        rules = {r.get("id"): r for r in ((run.get("tool") or {}).get("driver") or {}).get("rules") or []}
        bases = {k: (v or {}).get("uri") for k, v in (run.get("originalUriBaseIds") or {}).items()}
        for r in run.get("results") or []:
            rule_id = r.get("ruleId") or ""
            rule = rules.get(rule_id) or {}
            tags = (rule.get("properties") or {}).get("tags") or []
            category = next((t for t in tags if t in SPOTBUGS_CATEGORIES), None)
            if category is None:
                continue
            phys = ((r.get("locations") or [{}])[0]).get("physicalLocation") or {}
            art = phys.get("artifactLocation") or {}
            rel = _jvm_source(art.get("uri"), bases.get(art.get("uriBaseId")), project, source_dirs)
            if rel is None:
                continue
            region = phys.get("region") or {}
            leads.append(Lead(
                tool="jvm-analyzers", rule_id=rule_id, message=(r.get("message") or {}).get("text", ""), path=rel,
                start_line=region.get("startLine"), end_line=region.get("endLine"),
                severity_hint=_SARIF_LEVEL.get(r.get("level") or "warning"), cwe=_sarif_cwe(rule, rule_id),
                extra={"category": category}))
    return leads


def _merge_deps(found: dict) -> list:
    return [(g, a, v, files) for (g, a, v), files in sorted(found.items())]


def parse_maven_dep_list(lists: list, exclude=()) -> list:
    """(group, artifact, version, [declaring build files]) from `dependency:list -DoutputFile` files.

    `lists` holds (list file, project-relative build file) pairs; `exclude` holds `group:artifact` keys
    of the build's own modules, which are never looked up."""
    found = {}
    for path, build_file in lists:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            entry = line.split(" -- ", 1)[0].strip()
            if entry.endswith(" (optional)"):  # optional dependencies are on the classpath too
                entry = entry[:-len(" (optional)")].rstrip()
            parts = entry.split(":")
            if len(parts) not in (5, 6) or not all(parts) or " " in entry:
                continue
            group, artifact, version = parts[0], parts[1], parts[-2]
            if "%s:%s" % (group, artifact) in exclude:
                continue
            files = found.setdefault((group, artifact, version), [])
            if build_file not in files:
                files.append(build_file)
    return _merge_deps(found)


def _gradle_doc(path: Path) -> dict:
    doc = _load(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("projects"), list):
        raise ValueError("%s: not the audit's Gradle dependency report" % Path(path).name)
    return doc


def parse_gradle_deps(path: Path, project_root: str) -> list:
    """(group, artifact, version, [declaring build files]) from the audit init script's dependencies.json."""
    found = {}
    for proj in _gradle_doc(path)["projects"]:
        build_file = _host_rel(proj.get("buildFile"), project_root) if proj.get("buildFile") else None
        for dep in proj.get("dependencies") or []:
            if not (dep.get("group") and dep.get("name") and dep.get("version")):
                continue
            files = found.setdefault((dep["group"], dep["name"], dep["version"]), [])
            if build_file and build_file not in files:
                files.append(build_file)
    return _merge_deps(found)


def gradle_unresolved(path: Path) -> list:
    return sorted({u for proj in _gradle_doc(path)["projects"] for u in proj.get("unresolved") or []})
