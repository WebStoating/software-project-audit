import hashlib
import json
import sys
from pathlib import Path

from helpers import SKILL_DIR

import pytest

sys.path.insert(0, str(SKILL_DIR / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import audit  # noqa: E402
from auditlib import dockerutil  # noqa: E402
from auditlib.ledger import load_runs  # noqa: E402
from auditlib.paths import AuditPaths  # noqa: E402
from helpers import make_fixture_repo  # noqa: E402

pytestmark = pytest.mark.docker


def _tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if rel.parts[0] == "audit":
            continue
        h.update(str(rel).encode())
        if p.is_file() and not p.is_symlink():
            h.update(p.read_bytes())
    return h.hexdigest()


@pytest.fixture(scope="module")
def image():
    r = dockerutil.build_scanner_image()
    assert r.exit_code == 0, r.stderr
    return dockerutil.SCANNER_IMAGE


def test_scan_end_to_end_py_fixture(tmp_path, image, capsys):
    project = make_fixture_repo("py-app", tmp_path)
    before = _tree_hash(project)
    assert audit.main(["discover", "--project", str(project)]) == 0
    assert audit.main(["scan", "--project", str(project)]) == 0
    out = capsys.readouterr().out
    assert "semgrep" in out and "completed" in out
    paths = AuditPaths.for_project(project)
    runs = load_runs(paths.raw)
    assert len(runs) == 12
    states = {r.tool: r.status for r in runs}
    assert states["bandit"] == "completed" and states["gitleaks"] == "completed"
    assert states["osv-scanner"] == "completed" and states["ruff"] == "completed"
    assert states["trivy"] == "completed"
    assert all(s in ("completed", "partial") for t, s in states.items()), states
    assert {r.tool: r for r in runs}["gitleaks"].counts["mode"] == "git"
    leads = json.loads((paths.raw / "leads.json").read_text())
    by_path = {}
    for lead in leads:
        by_path.setdefault(lead["path"], []).append(lead)
    sqli = [lead for lead in by_path["app/db.py"] if "CWE-89" in lead["cwe"]]
    assert sqli and any("semgrep" in lead["tools"] for lead in sqli)
    assert any("gitleaks" in lead["tools"] for lead in by_path["app/config.py"])
    assert any("osv-scanner" in lead["tools"] and lead["extra"].get("package") == "requests"
               for lead in by_path["requirements.txt"])
    # Trivy and OSV-Scanner report the same requests advisory: one lead, both tools
    assert any({"osv-scanner", "trivy"} <= set(lead["tools"]) and lead["extra"].get("package") == "requests"
               for lead in by_path["requirements.txt"])
    assert any("trivy" in lead["tools"] and "DS-0002" in lead["rule_ids"] for lead in by_path["Dockerfile"])
    # the clean parametrized query (find_user, line 16) must not be a lead
    assert all(not (lead["start_line"] and 15 <= lead["start_line"] <= 16) for lead in by_path["app/db.py"])
    blob = "".join(p.read_text(errors="replace") for p in paths.audit.rglob("*") if p.is_file())
    assert "q7Zk2mXv9RtB4nLp8Wd3Fj6Hc1YsGa5Ue0TxNoVi" not in blob
    assert _tree_hash(project) == before


def test_scan_non_git_folder_uses_dir_mode(tmp_path, image):
    project = make_fixture_repo("ts-app", tmp_path, git=False)
    # a host-installed dependency tree must never be scanned
    leak = project / ".venv"
    leak.mkdir()
    (leak / "config.py").write_text('api_key = "q7Zk2mXv9RtB4nLp8Wd3Fj6Hc1YsGa5Ue0TxNoVi"\n')
    assert audit.main(["discover", "--project", str(project)]) == 0
    assert audit.main(["scan", "--project", str(project)]) == 0
    runs = {r.tool: r for r in load_runs(AuditPaths.for_project(project).raw)}
    assert runs["gitleaks"].counts["mode"] == "dir" and runs["gitleaks"].status == "completed"
    assert runs["bandit"].status == "not_applicable" and runs["hadolint"].status == "not_applicable"
    leads = json.loads((AuditPaths.for_project(project).raw / "leads.json").read_text())
    assert any(lead["extra"].get("package") == "lodash" for lead in leads)
    assert any(lead["path"] == "src/View.tsx" for lead in leads)
    assert any(lead["path"] == "src/calc.ts" and "CWE-95" in lead["cwe"] and "semgrep" in lead["tools"]
               for lead in leads)
    assert not any(".venv" in (lead["path"] or "") for lead in leads)
    assert runs["trivy"].status == "completed"
    assert any(lead["rule_id"] == "license:MIT" and "trivy" in lead["tools"] for lead in leads)
    assert not [lead for lead in leads if "gitleaks" in lead["tools"]]


def test_scan_end_to_end_dotnet_fixture(tmp_path, image):
    project = make_fixture_repo("dotnet-app", tmp_path)
    before = _tree_hash(project)
    assert audit.main(["discover", "--project", str(project)]) == 0
    assert audit.main(["scan", "--project", str(project)]) == 0
    paths = AuditPaths.for_project(project)
    runs = {r.tool: r for r in load_runs(paths.raw)}
    for tool in ("semgrep", "lizard", "jscpd", "gitleaks"):
        assert runs[tool].status == "completed", (tool, runs[tool].reason)
    for tool in ("bandit", "ruff"):
        assert runs[tool].status == "not_applicable"
    # OSV-Scanner 2.7.0 reads no .NET file but packages.lock.json; the fixture has none: incomplete, not clean
    assert runs["osv-scanner"].status == "partial"
    assert "NuGet" in runs["osv-scanner"].reason
    # Trivy 0.76.1 reads Directory.Packages.props (direct pins) and, after a build, bin/**/*.deps.json
    assert runs["trivy"].status == "partial" and "no NuGet lock data in: ." in runs["trivy"].reason
    leads = json.loads((paths.raw / "leads.json").read_text())
    rules = {(lead["path"], rid.rsplit(".", 1)[-1]) for lead in leads for rid in lead["rule_ids"]}
    data = "src/Shop.Data/"
    for path, rule in [("OrderRepository.cs", "csharp-sqli-dapper"), ("OrderRepository.cs", "csharp-sqli-linq2db"),
                       ("OrderRepository.cs", "csharp-sqli-adonet"), ("ShopContext.cs", "csharp-sqli-efcore-raw"),
                       ("LegacyOrders.cs", "csharp-sqli-linq-to-sql")]:
        assert (data + path, rule) in rules, (path, rule)
    local = [lead for lead in leads if any(r.rsplit(".", 1)[-1].startswith("csharp-sqli-") for r in lead["rule_ids"])]
    assert len(local) == 5, [(lead["path"], lead["start_line"]) for lead in local]  # safe twins give no lead
    assert all("CWE-89" in lead["cwe"] for lead in local)
    assert any("trivy" in lead["tools"] and lead["extra"].get("package") == "Newtonsoft.Json" for lead in leads)
    assert any("gitleaks" in lead["tools"] for lead in leads if lead["path"] == "src/Shop.Api/appsettings.Development.json")
    blob = "".join(p.read_text(errors="replace") for p in paths.audit.rglob("*") if p.is_file())
    assert "q8Zt3vWm9XpLr2KdF7hYc4NbJ6sQe1Ug" not in blob
    assert _tree_hash(project) == before


def test_scan_skips_dotnet_build_output(tmp_path, image):
    project = make_fixture_repo("dotnet-app", tmp_path, git=False)  # no git: .gitignore does not hide obj/
    gen = project / "src" / "Shop.Data" / "obj" / "Debug" / "Generated.cs"
    gen.parent.mkdir(parents=True)
    gen.write_text('class G { void M(System.Data.IDbConnection conn, string id) { '
                   'Dapper.SqlMapper.Execute(conn, "x"); conn.Execute("DELETE FROM T WHERE Id = " + id); } }\n')
    assert audit.main(["discover", "--project", str(project)]) == 0
    assert audit.main(["scan", "--project", str(project), "--only", "semgrep,lizard,jscpd"]) == 0
    leads = json.loads((AuditPaths.for_project(project).raw / "leads.json").read_text())
    assert not [lead for lead in leads if "/obj/" in (lead["path"] or "")]


def _rules(leads):
    return {(lead["path"], rid.rsplit(".", 1)[-1]) for lead in leads for rid in lead["rule_ids"]}


def test_scan_end_to_end_java_and_kotlin_fixtures(tmp_path, image):
    # --- Maven multi-module Spring Boot (Java) ---
    project = make_fixture_repo("java-app", tmp_path / "j")
    before = _tree_hash(project)
    assert audit.main(["discover", "--project", str(project)]) == 0
    assert audit.main(["scan", "--project", str(project)]) == 0
    paths = AuditPaths.for_project(project)
    runs = {r.tool: r for r in load_runs(paths.raw)}
    for tool in ("semgrep", "lizard", "jscpd", "gitleaks"):
        assert runs[tool].status == "completed", (tool, runs[tool].reason)
    for tool in ("bandit", "ruff"):
        assert runs[tool].status == "not_applicable"
    # OSV-Scanner 2.7.0 and Trivy 0.76.1 skip dependencies whose version the Spring Boot parent manages
    for tool in ("osv-scanner", "trivy"):
        assert runs[tool].status == "partial" and "Maven POMs read without resolving" in runs[tool].reason
    leads = json.loads((paths.raw / "leads.json").read_text())
    rules = _rules(leads)
    data = "data/src/main/java/com/example/shop/data/"
    assert (data + "OrderRepository.java", "jvm-sqli-jooq") in rules
    assert (data + "OrderRepository.java", "formatted-sql-string") in rules  # p/java: JDBC and JPA
    assert (data + "OrderRepository.java", "spring-sqli") in rules  # p/java: JdbcTemplate
    assert ("data/src/main/resources/mapper/OrderMapper.xml", "jvm-sqli-mybatis-xml") in rules
    api = "api/src/main/java/com/example/shop/api/"
    assert (api + "SecurityConfig.java", "jvm-spring-permit-all") in rules
    assert ("api/src/main/resources/application.properties", "jvm-spring-actuator-exposed-all") in rules
    sqli = [lead for lead in leads if lead["path"] == data + "OrderRepository.java"]
    lines = sorted({lead["start_line"] for lead in sqli})
    text = (project / data / "OrderRepository.java").read_text().splitlines()
    assert all("Unsafe" in text[_method_line(text, n)] for n in lines), lines  # safe twins give no lead
    mapper = [lead for lead in leads if lead["path"].endswith("OrderMapper.xml")]
    assert len(mapper) == 1
    assert any(lead["extra"].get("package") == "com.fasterxml.jackson.core:jackson-databind"
               for lead in leads if "osv-scanner" in lead["tools"] or "trivy" in lead["tools"])
    assert any("gitleaks" in lead["tools"] for lead in leads if lead["path"].endswith("application-dev.yml"))
    blob = "".join(p.read_text(errors="replace") for p in paths.audit.rglob("*") if p.is_file())
    assert "w7Kp2Rt9Xm4Lq8Zv3Nb6Hc1Fy5Gd0Js" not in blob
    assert _tree_hash(project) == before

    # --- Gradle Kotlin DSL Spring Boot (Kotlin) ---
    project = make_fixture_repo("kotlin-app", tmp_path / "k")
    before = _tree_hash(project)
    assert audit.main(["discover", "--project", str(project)]) == 0
    assert audit.main(["scan", "--project", str(project)]) == 0
    paths = AuditPaths.for_project(project)
    runs = {r.tool: r for r in load_runs(paths.raw)}
    assert runs["osv-scanner"].status == "partial" and "no Gradle lock data in: ." in runs["osv-scanner"].reason
    assert runs["trivy"].status == "partial" and "no Gradle lock data in: ." in runs["trivy"].reason
    leads = json.loads((paths.raw / "leads.json").read_text())
    rules = _rules(leads)
    kt = "app/src/main/kotlin/com/example/shop/"
    for rule in ("jvm-sqli-jdbc", "jvm-sqli-r2dbc-kotlin", "jvm-sqli-exposed"):
        assert (kt + "OrderRepository.kt", rule) in rules, rule
    assert (kt + "SecurityConfig.kt", "jvm-spring-csrf-disabled-kotlin") in rules
    local = [lead for lead in leads if lead["path"] == kt + "OrderRepository.kt"]
    assert len(local) == 3, [(lead["start_line"], lead["rule_ids"]) for lead in local]  # safe twins give no lead
    assert all("CWE-89" in lead["cwe"] for lead in local)
    assert _tree_hash(project) == before


def _method_line(text, n):
    """Index of the nearest method declaration at or above 1-based line n."""
    i = n - 1
    while i > 0 and "public " not in text[i]:
        i -= 1
    return i
