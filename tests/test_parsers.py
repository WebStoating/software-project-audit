import json
import re
import sys
from pathlib import Path

import pytest

from helpers import SKILL_DIR

sys.path.insert(0, str(SKILL_DIR / "scripts"))

from auditlib import parsers  # noqa: E402

DATA = Path(__file__).resolve().parent / "data" / "scanner-output"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _fake_key():
    text = (FIXTURES / "py-app" / "app" / "config.py").read_text(encoding="utf-8")
    return re.search(r'"([^"]+)"', text).group(1)


def _by_path(leads):
    out = {}
    for lead in leads:
        out.setdefault(lead.path, []).append(lead)
    return out


def test_parse_semgrep():
    leads = parsers.parse_semgrep(DATA / "semgrep.json")
    assert len(leads) == 5
    by = _by_path(leads)
    assert set(by) == {".github/workflows/ci.yml", "Dockerfile", "src/View.tsx", "app/db.py", "src/calc.ts"}
    (sqli,) = by["app/db.py"]
    assert sqli.start_line == 12 and sqli.cwe == ["CWE-89"]
    (ev,) = by["src/calc.ts"]
    assert ev.start_line == 3 and ev.cwe == ["CWE-95"]
    xss = by["src/View.tsx"][0]
    assert xss.tool == "semgrep" and xss.start_line == 3
    assert xss.cwe == ["CWE-79"]
    assert xss.owasp == ["A05:2025"]
    assert xss.extra["owasp_2021"] == ["A03:2021"]
    assert xss.severity_hint == "Medium"
    docker = by["Dockerfile"][0]
    assert docker.cwe == ["CWE-250"] and docker.severity_hint == "High"
    assert all(re.fullmatch(r"A\d\d:2025", o) for lead in leads for o in lead.owasp)


def test_semgrep_owasp_2021_tags_never_enter_owasp(tmp_path):
    doc = {"results": [{
        "check_id": "r", "path": "/src/a.py", "start": {"line": 2}, "end": {"line": 2},
        "extra": {"message": "m", "severity": "INFO", "metadata": {
            "cwe": ["CWE-89: SQL Injection", "CWE-89: SQL Injection"],
            "owasp": ["A03:2021 - Injection", "A07:2017 - XSS"]}}}]}
    p = tmp_path / "s.json"
    p.write_text(json.dumps(doc))
    (lead,) = parsers.parse_semgrep(p)
    assert lead.owasp == []
    assert lead.extra["owasp_2021"] == ["A03:2021"]
    assert lead.cwe == ["CWE-89"]
    assert lead.severity_hint == "Low"


def test_parse_bandit():
    leads = parsers.parse_bandit(DATA / "bandit.json")
    assert len(leads) == 3
    sqli = [lead for lead in leads if lead.path == "app/db.py"]
    assert len(sqli) == 1
    assert sqli[0].start_line == 12 and sqli[0].rule_id == "B608"
    assert sqli[0].cwe == ["CWE-89"] and sqli[0].severity_hint == "Medium"
    assert "code" not in sqli[0].extra


def test_parse_osv():
    leads = parsers.parse_osv(DATA / "osv.json")
    packages = {lead.extra["package"] for lead in leads}
    assert packages == {"requests", "lodash"}
    by = _by_path(leads)
    assert set(by) == {"requirements.txt", "package-lock.json"}
    req = [lead for lead in leads if lead.extra["package"] == "requests"][0]
    assert req.extra["version"] == "2.19.1" and req.extra["ecosystem"] == "PyPI"
    assert req.start_line is None and req.severity_hint in ("Critical", "High", "Medium", "Low")
    assert len({(lead.extra["package"], lead.rule_id) for lead in leads}) == len(leads)


def test_parse_gitleaks():
    leads = parsers.parse_gitleaks(DATA / "gitleaks.json")
    assert len(leads) == 1
    lead = leads[0]
    assert lead.path == "app/config.py" and lead.start_line == 1
    assert lead.rule_id == "generic-api-key" and lead.severity_hint == "High"
    blob = json.dumps(lead.to_dict())
    assert "Secret" not in blob and "Match" not in blob


def test_parse_checkov():
    leads = parsers.parse_checkov(DATA / "checkov.json")
    assert len(leads) == 3
    assert {lead.rule_id for lead in leads} >= {"CKV_DOCKER_2", "CKV2_GHA_1"}
    assert {lead.path for lead in leads} == {"Dockerfile", ".github/workflows/ci.yml"}


def test_parse_checkov_single_framework_dict(tmp_path):
    doc = {"check_type": "dockerfile", "results": {"failed_checks": [{
        "check_id": "CKV_DOCKER_3", "check_name": "n", "file_abs_path": "/src/Dockerfile",
        "file_line_range": [2, 4]}]}}
    p = tmp_path / "c.json"
    p.write_text(json.dumps(doc))
    (lead,) = parsers.parse_checkov(p)
    assert (lead.start_line, lead.end_line) == (2, 4)


def test_parse_checkov_relative_fallback_path(tmp_path):
    doc = {"check_type": "dockerfile", "results": {"failed_checks": [{
        "check_id": "CKV_DOCKER_3", "check_name": "n", "file_path": "/docker/Dockerfile",
        "file_line_range": [1, 2]}]}}
    p = tmp_path / "c.json"
    p.write_text(json.dumps(doc))
    assert parsers.parse_checkov(p)[0].path == "docker/Dockerfile"


def test_parse_hadolint():
    leads = parsers.parse_hadolint(DATA / "hadolint.json")
    assert len(leads) == 1
    assert leads[0].rule_id == "DL3042" and leads[0].path == "Dockerfile" and leads[0].start_line == 4
    assert leads[0].severity_hint == "Medium"


def test_parse_zizmor():
    leads = parsers.parse_zizmor(DATA / "zizmor.json")
    assert {lead.rule_id for lead in leads} == {"artipacked", "excessive-permissions", "unpinned-uses"}
    assert {lead.path for lead in leads} == {".github/workflows/ci.yml"}
    artipacked = [lead for lead in leads if lead.rule_id == "artipacked"][0]
    assert artipacked.start_line == 7  # zizmor rows are 0-based
    unpinned = [lead for lead in leads if lead.rule_id == "unpinned-uses"][0]
    assert unpinned.severity_hint == "High"


def test_parse_actionlint():
    leads = parsers.parse_actionlint(DATA / "actionlint.json")
    assert len(leads) == 1
    assert leads[0].path == ".github/workflows/bad.yml" and leads[0].start_line == 7
    assert "snippet" not in leads[0].extra


def test_parse_actionlint_null(tmp_path):
    p = tmp_path / "a.json"
    p.write_text("null")
    assert parsers.parse_actionlint(p) == []


def test_parse_lizard_thresholds():
    leads = parsers.parse_lizard(DATA / "lizard.csv")
    assert len(leads) == 1  # only classify (CCN 17); total_a/b are CCN 3
    assert leads[0].path == "app/util.py" and leads[0].start_line == 4 and leads[0].end_line == 37
    assert leads[0].extra["ccn"] == 17 and leads[0].extra["function"] == "classify"


def test_parse_lizard_long_function(tmp_path):
    p = tmp_path / "l.csv"
    p.write_text('101,5,900,1,110,"f@1-110@/src/a.py","/src/a.py","f","f( )",1,110\n'
                 '100,15,10,1,10,"g@1-10@/src/b.py","/src/b.py","g","g( )",1,10\n')
    leads = parsers.parse_lizard(p)
    assert [lead.path for lead in leads] == ["a.py"]


def test_parse_jscpd():
    leads = parsers.parse_jscpd(DATA / "jscpd.json")
    assert len(leads) == 1
    lead = leads[0]
    assert lead.path == "app/util.py" and (lead.start_line, lead.end_line) == (40, 46)
    assert lead.extra["other_path"] == "app/util.py" and lead.extra["other_start_line"] == 49
    assert "fragment" not in lead.extra and "fragment" not in json.dumps(lead.to_dict())


def test_parse_ruff():
    leads = parsers.parse_ruff(DATA / "ruff.json")
    assert len(leads) == 1
    assert leads[0].rule_id == "F401" and leads[0].path == "app/util.py" and leads[0].start_line == 1


def test_parse_trivy():
    leads = parsers.parse_trivy(DATA / "trivy.json")
    assert len(leads) == 9 and {lead.tool for lead in leads} == {"trivy"}
    vulns = [lead for lead in leads if lead.path == "requirements.txt"]
    assert len(vulns) == 6
    assert {lead.extra["package"] for lead in vulns} == {"requests", "pytest"}
    (cve,) = [lead for lead in vulns if lead.rule_id == "CVE-2018-18074"]
    assert cve.extra["package"] == "requests" and cve.extra["installed_version"] == "2.19.1"
    assert cve.extra["fixed_version"] == "2.20.0" and cve.extra["vuln_id"] == "CVE-2018-18074"
    assert cve.extra["aliases"] == ["GHSA-x84v-xcm2-53pg"]
    assert cve.cwe == ["CWE-522"] and cve.severity_hint == "High"
    assert cve.start_line is None and cve.owasp == []
    misconf = [lead for lead in leads if lead.path == "Dockerfile"]
    assert sorted(lead.rule_id for lead in misconf) == ["DS-0002", "DS-0026"]
    root = next(lead for lead in misconf if lead.rule_id == "DS-0002")
    assert root.severity_hint == "High" and "root" in root.message
    (lic,) = [lead for lead in leads if lead.rule_id.startswith("license:")]
    assert lic.rule_id == "license:MIT" and lic.path == "package-lock.json"
    assert lic.severity_hint == "Low" and lic.extra["package"] == "lodash"
    assert lic.extra["category"] == "notice"


def test_parse_trivy_maps_unknown_severity_and_skips_passes(tmp_path):
    doc = {"SchemaVersion": 2, "Results": [
        {"Target": "requirements.txt", "Class": "lang-pkgs", "Vulnerabilities": [
            {"VulnerabilityID": "CVE-1", "PkgName": "a", "InstalledVersion": "1", "Severity": "UNKNOWN"}]},
        {"Target": "Dockerfile", "Class": "config", "Misconfigurations": [
            {"ID": "DS-0001", "Title": "t", "Message": "m", "Severity": "CRITICAL", "Status": "PASS"},
            {"ID": "DS-0005", "AVDID": "AVD-DS-0005", "Title": "t", "Message": "m", "Severity": "MEDIUM",
             "Status": "FAIL", "CauseMetadata": {"StartLine": 4, "EndLine": 5}}]}]}
    p = tmp_path / "t.json"
    p.write_text(json.dumps(doc))
    vuln, mis = parsers.parse_trivy(p)
    assert vuln.severity_hint is None and vuln.cwe == [] and vuln.extra["fixed_version"] is None
    assert mis.rule_id == "DS-0005" and (mis.start_line, mis.end_line) == (4, 5)
    assert mis.severity_hint == "Medium" and mis.extra["avd_id"] == "AVD-DS-0005"


def test_parse_empty_outputs(tmp_path):
    p = tmp_path / "e.json"
    p.write_text("[]")
    for fn in (parsers.parse_hadolint, parsers.parse_zizmor, parsers.parse_ruff,
               parsers.parse_gitleaks, parsers.parse_checkov, parsers.parse_actionlint):
        assert fn(p) == []
    p.write_text('{"results": []}')
    assert parsers.parse_semgrep(p) == [] and parsers.parse_bandit(p) == [] and parsers.parse_osv(p) == []
    assert parsers.parse_trivy(p) == []
    p.write_text('{"SchemaVersion": 2, "ArtifactName": "/src"}')
    assert parsers.parse_trivy(p) == []


def test_no_secret_in_leads():
    key = _fake_key()
    blob = ""
    for name, fn in (("semgrep.json", parsers.parse_semgrep), ("bandit.json", parsers.parse_bandit),
                     ("osv.json", parsers.parse_osv), ("gitleaks.json", parsers.parse_gitleaks),
                     ("checkov.json", parsers.parse_checkov), ("hadolint.json", parsers.parse_hadolint),
                     ("zizmor.json", parsers.parse_zizmor), ("actionlint.json", parsers.parse_actionlint),
                     ("lizard.csv", parsers.parse_lizard), ("jscpd.json", parsers.parse_jscpd),
                     ("ruff.json", parsers.parse_ruff), ("trivy.json", parsers.parse_trivy)):
        blob += json.dumps([lead.to_dict() for lead in fn(DATA / name)])
    assert key not in blob


def test_samples_contain_no_secret_and_gitleaks_is_redacted():
    key = _fake_key()
    for p in (Path(__file__).resolve().parent / "data").rglob("*"):
        if p.is_file():
            assert key not in p.read_text(encoding="utf-8", errors="replace"), p
    assert "REDACTED" in (DATA / "gitleaks.json").read_text(encoding="utf-8")


def test_gitleaks_parser_drops_secret_even_if_unredacted(tmp_path):
    doc = [{"RuleID": "r", "Description": "d", "StartLine": 3, "EndLine": 3, "File": "x.py",
            "Secret": "TOPSECRETVALUE", "Match": "k = TOPSECRETVALUE", "Commit": "abc"}]
    p = tmp_path / "g.json"
    p.write_text(json.dumps(doc))
    assert "TOPSECRETVALUE" not in json.dumps([lead.to_dict() for lead in parsers.parse_gitleaks(p)])


TEST_OUT = Path(__file__).resolve().parent / "data" / "test-output"


def test_parse_sarif_maps_cwe_and_drops_build_output(tmp_path):
    doc = json.loads((TEST_OUT / "dotnet-analyzers.sarif").read_text())
    doc["runs"][0]["results"].append({
        "ruleId": "CA2100", "level": "warning", "message": {"text": "generated"},
        "locations": [{"physicalLocation": {"artifactLocation": {"uri": "file:///home/dev/shop/src/Shop.Data/obj/Debug/G.cs"},
                                            "region": {"startLine": 3}}}]})
    doc["runs"][0]["results"].append({
        "ruleId": "CA2100", "level": "warning", "message": {"text": "outside"},
        "locations": [{"physicalLocation": {"artifactLocation": {"uri": "file:///elsewhere/X.cs"}, "region": {"startLine": 1}}}]})
    sarif = tmp_path / "a.sarif"
    sarif.write_text(json.dumps(doc))
    leads = parsers.parse_sarif(sarif, "/home/dev/shop")
    assert all(lead.tool == "dotnet-analyzers" for lead in leads)
    ca2100 = [lead for lead in leads if lead.rule_id == "CA2100"]
    assert len(ca2100) == 1
    assert ca2100[0].path == "src/Shop.Data/OrderRepository.cs" and ca2100[0].cwe == ["CWE-89"]
    assert ca2100[0].severity_hint == "Medium" and ca2100[0].start_line
    ef = next(lead for lead in leads if lead.rule_id == "EF1003")
    assert ef.path == "src/Shop.Data/ShopContext.cs" and ef.start_line == 12
    assert {lead.severity_hint for lead in leads if lead.rule_id in ("CA1822", "ASP0027")} == {"Low"}


def test_parse_dotnet_vulnerable_transitive():
    leads = parsers.parse_dotnet_vulnerable(TEST_OUT / "dotnet-vulnerable.json", "/home/dev/shop")
    nj = next(lead for lead in leads if lead.extra["package"] == "Newtonsoft.Json")
    assert nj.tool == "dotnet-vulnerable" and nj.rule_id == "GHSA-5crp-9r3c-p9vr"
    assert nj.path == "src/Shop.Api/Shop.Api.csproj" and nj.severity_hint == "High"
    assert nj.extra == {"package": "Newtonsoft.Json", "version": "12.0.3", "ecosystem": "NuGet",
                        "ids": ["GHSA-5crp-9r3c-p9vr"], "aliases": [], "transitive": False}
    assert any(lead.extra["transitive"] and lead.extra["package"] == "Microsoft.Bcl.Cryptography" for lead in leads)


def test_parse_dotnet_vulnerable_severity_bands(tmp_path):
    doc = {"version": 1, "projects": [{"path": "/p/A.csproj", "frameworks": [{"framework": "net11.0", "topLevelPackages": [
        {"id": "X", "resolvedVersion": "1.0.0", "vulnerabilities": [
            {"severity": s, "advisoryurl": "https://github.com/advisories/GHSA-%d" % i}]}
        for i, s in enumerate(["Critical", "High", "Moderate", "Low"])]}]}]}
    f = tmp_path / "v.json"
    f.write_text(json.dumps(doc))
    assert [lead.severity_hint for lead in parsers.parse_dotnet_vulnerable(f, "/p")] == ["Critical", "High", "Medium", "Low"]


# ---- JVM host output ------------------------------------------------------------------------------
JVM = Path(__file__).resolve().parent / "data" / "test-output"
JAVA_APP = Path(__file__).resolve().parent / "fixtures" / "java-app"
SOURCES = ["api/src/main/java", "data/src/main/java", "tools/src/main/java"]


def test_spotbugs_sarif_security_only():
    leads = parsers.parse_spotbugs_sarif(JVM / "jvm-spotbugs.sarif", str(JAVA_APP), SOURCES)
    rules = sorted((lead.rule_id, lead.start_line) for lead in leads)
    # the recorded run also reported CORRECTNESS (UWF_UNWRITTEN_FIELD) and EXPERIMENTAL results: dropped
    assert rules == [("EI_EXPOSE_REP2", 20), ("EI_EXPOSE_REP2", 21), ("EI_EXPOSE_REP2", 22),
                     ("SQL_INJECTION_JDBC", 28), ("SQL_INJECTION_SPRING_JDBC", 54),
                     ("SQL_NONCONSTANT_STRING_PASSED_TO_EXECUTE", 28)]
    jdbc = next(lead for lead in leads if lead.rule_id == "SQL_INJECTION_JDBC")
    assert jdbc.tool == "jvm-analyzers" and jdbc.cwe == ["CWE-89"] and jdbc.severity_hint == "Medium"
    assert jdbc.path == "data/src/main/java/com/example/shop/data/OrderRepository.java"
    assert jdbc.extra == {"category": "SECURITY"}
    assert next(lead for lead in leads if lead.rule_id == "EI_EXPOSE_REP2").cwe == ["CWE-374"]


def test_spotbugs_cwe_falls_back_to_the_findsecbugs_table(tmp_path):
    sarif = json.loads((JVM / "jvm-spotbugs.sarif").read_text())
    for rule in sarif["runs"][0]["tool"]["driver"]["rules"]:
        rule.pop("relationships", None)
    path = tmp_path / "s.sarif"
    path.write_text(json.dumps(sarif))
    leads = parsers.parse_spotbugs_sarif(path, str(JAVA_APP), SOURCES)
    assert next(lead for lead in leads if lead.rule_id == "SQL_INJECTION_JDBC").cwe == ["CWE-89"]
    assert parsers.FINDSECBUGS_CWE["SQL_INJECTION"] == "CWE-89"
    assert parsers.SPOTBUGS_CATEGORIES == ("SECURITY", "MALICIOUS_CODE", "MT_CORRECTNESS")


def test_spotbugs_drops_missing_and_build_paths(tmp_path):
    project = tmp_path / "p"
    (project / "src/main/java/a").mkdir(parents=True)
    (project / "src/main/java/a/Real.java").write_text("class Real {}\n")
    (project / "build/generated/a").mkdir(parents=True)
    (project / "build/generated/a/Gen.java").write_text("class Gen {}\n")
    (project / "target/gen/a").mkdir(parents=True)
    (project / "target/gen/a/Gen2.java").write_text("class Gen2 {}\n")

    def result(uri, base=None):
        loc = {"uri": uri}
        if base:
            loc["uriBaseId"] = base
        return {"ruleId": "SQL_INJECTION_JDBC", "level": "warning", "message": {"text": "x"},
                "locations": [{"physicalLocation": {"artifactLocation": loc, "region": {"startLine": 1}}}]}
    sarif = {"runs": [{"tool": {"driver": {"rules": [{"id": "SQL_INJECTION_JDBC", "properties": {"tags": ["SECURITY"]}}]}},
                       "originalUriBaseIds": {"b": {"uri": "file:%s/build/generated/" % project},
                                              "t": {"uri": "file:%s/target/gen/" % project}},
                       "results": [result("a/Real.java"), result("a/Missing.java"), result("a/Gen.java", "b"),
                                   result("a/Gen2.java", "t"), result("/etc/passwd"),
                                   result("file:%s/src/main/java/a/Real.java" % project)]}]}
    path = tmp_path / "s.sarif"
    path.write_text(json.dumps(sarif))
    leads = parsers.parse_spotbugs_sarif(path, str(project), ["src/main/java", "build/generated"])
    assert [lead.path for lead in leads] == ["src/main/java/a/Real.java", "src/main/java/a/Real.java"]


def test_maven_dep_list():
    deps = parsers.parse_maven_dep_list([(JVM / "jvm-maven-deps-api.txt", "api/pom.xml"),
                                         (JVM / "jvm-maven-deps-data.txt", "data/pom.xml"),
                                         (JVM / "jvm-maven-deps-root.txt", "pom.xml")],
                                        exclude={"com.example.shop:shop-data"})
    # data declares 2.9.8 directly; in api the Spring Boot BOM manages the transitive copy to 2.21.9
    assert ("com.fasterxml.jackson.core", "jackson-databind", "2.9.8", ["data/pom.xml"]) in deps
    assert ("com.fasterxml.jackson.core", "jackson-databind", "2.21.9", ["api/pom.xml"]) in deps
    by = {(g, a, v): files for g, a, v, files in deps}
    assert by[("org.springframework.boot", "spring-boot-starter-jackson", "4.2.1")] == ["api/pom.xml"]
    assert not [d for d in deps if d[1] == "shop-data"]
    assert by[("org.springframework.boot", "spring-boot-starter-data-jpa", "4.2.1")] == ["data/pom.xml"]
    assert all(v and not v.startswith(("compile", "test")) for _, _, v, _ in deps)


def test_maven_dep_list_classifier_and_noise(tmp_path):
    f = tmp_path / "d.txt"
    f.write_text("\nThe following files have been resolved:\n"
                 "   io.netty:netty-transport-native-epoll:jar:linux-x86_64:4.2.9.Final:runtime -- module x\n"
                 "   none\n[WARNING] something\n   bad line\n")
    assert parsers.parse_maven_dep_list([(f, "pom.xml")]) == [
        ("io.netty", "netty-transport-native-epoll", "4.2.9.Final", ["pom.xml"])]


def test_gradle_deps_json(tmp_path):
    root = tmp_path / "proj"
    doc = {"format": 1, "projects": [
        {"path": ":app", "buildFile": str(root / "app/build.gradle.kts"),
         "dependencies": [{"group": "org.jetbrains.exposed", "name": "exposed-jdbc", "version": "1.6.2"},
                          {"group": "com.fasterxml.jackson.core", "name": "jackson-databind", "version": "2.9.8"}],
         "unresolved": ["com.example:missing:1.0"]},
        {"path": ":", "buildFile": str(root / "build.gradle.kts"),
         "dependencies": [{"group": "com.fasterxml.jackson.core", "name": "jackson-databind", "version": "2.9.8"},
                          {"group": "g", "name": "no-version", "version": None}]}]}
    path = tmp_path / "dependencies.json"
    path.write_text(json.dumps(doc))
    deps = parsers.parse_gradle_deps(path, str(root))
    assert deps == [("com.fasterxml.jackson.core", "jackson-databind", "2.9.8", ["app/build.gradle.kts", "build.gradle.kts"]),
                    ("org.jetbrains.exposed", "exposed-jdbc", "1.6.2", ["app/build.gradle.kts"])]
    assert parsers.gradle_unresolved(path) == ["com.example:missing:1.0"]
    path.write_text("[]")
    with pytest.raises(ValueError):
        parsers.parse_gradle_deps(path, str(root))


def test_gradle_deps_recorded(tmp_path):
    """Real auditDependencies output from Gradle 9.9.4 on tests/fixtures/kotlin-app (trimmed)."""
    path = tmp_path / "dependencies.json"
    path.write_text((DATA.parent / "test-output" / "jvm-gradle-dependencies.json").read_text())
    deps = parsers.parse_gradle_deps(path, "/work/kotlin-app")
    assert ("commons-collections", "commons-collections", "3.2.1", ["app/build.gradle.kts"]) in deps
    assert ("tools.jackson.core", "jackson-databind", "3.1.9", ["app/build.gradle.kts"]) in deps
    assert len(deps) == 6 and parsers.gradle_unresolved(path) == []


def test_maven_dep_list_keeps_optional_dependencies(tmp_path):
    f = tmp_path / "deps.txt"
    f.write_text("The following files have been resolved:\n"
                 "   com.example:opt:jar:1.0:compile (optional)\n"
                 "   com.example:opt2:jar:2.0:compile (optional) -- module opt2\n")
    assert parsers.parse_maven_dep_list([(f, "pom.xml")]) == [
        ("com.example", "opt", "1.0", ["pom.xml"]), ("com.example", "opt2", "2.0", ["pom.xml"])]
