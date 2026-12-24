from auditlib import hostleads
from auditlib.models import Lead, RunRecord
from auditlib.paths import AuditPaths


def test_write_and_load_round_trip(tmp_path):
    paths = AuditPaths.for_project(tmp_path)
    leads = [Lead("dotnet-analyzers", "CA2100", "sql", "src/A.cs", 3, 3, "Medium", ["CWE-89"])]
    hostleads.write(paths, leads)
    assert hostleads.load(paths) == leads
    hostleads.write(paths, [])
    assert hostleads.load(paths) == []


def test_load_without_file_is_empty(tmp_path):
    assert hostleads.load(AuditPaths.for_project(tmp_path)) == []


def test_missing_records_for_dotnet_packages(tmp_path):
    inv = {"packages": [{"path": ".", "ecosystem": "dotnet"}, {"path": "web", "ecosystem": "javascript"},
                        {"path": "tools/X", "ecosystem": "dotnet"}]}
    runs = [RunRecord("dotnet-analyzers:.", None, [], "2026-12-24T00:00:00Z", 1.0, 0, "completed")]
    missing = hostleads.missing_records(inv, runs)
    assert [r.tool for r in missing] == ["dotnet-vulnerable:.", "dotnet-analyzers:tools/X", "dotnet-vulnerable:tools/X"]
    assert {r.status for r in missing} == {"not_requested"}
    assert all(r.reason.startswith("host step not run") for r in missing)
    assert hostleads.missing_records({"packages": [{"path": "web", "ecosystem": "javascript"}]}, []) == []


def test_missing_records_for_jvm_packages():
    inv = {"packages": [{"path": ".", "ecosystem": "jvm"}, {"path": "svc", "ecosystem": "dotnet"}]}
    missing = hostleads.missing_records(inv, [])
    assert [r.tool for r in missing] == ["jvm-analyzers:.", "jvm-vulnerable:.", "dotnet-analyzers:svc",
                                         "dotnet-vulnerable:svc"]
    assert hostleads.HOST_TOOLS == {"dotnet": ("dotnet-analyzers", "dotnet-vulnerable"),
                                    "jvm": ("jvm-analyzers", "jvm-vulnerable")}
