import io
import json
import urllib.error
from pathlib import Path

import pytest

from auditlib import osvquery

DATA = Path(__file__).resolve().parent / "data" / "test-output"


class FakeOSV:
    """Stands in for urllib.request.urlopen: records every request and answers from a table."""

    def __init__(self, pages, vulns):
        self.pages, self.vulns, self.requests = list(pages), vulns, []

    def __call__(self, req, timeout=None):
        body = json.loads(req.data.decode("utf-8")) if req.data else None
        self.requests.append((req.get_method(), req.full_url, body, dict(req.header_items())))
        if req.full_url.endswith("/v1/querybatch"):
            return io.BytesIO(json.dumps(self.pages.pop(0)).encode())
        vid = req.full_url.rsplit("/", 1)[-1]
        return io.BytesIO(json.dumps(self.vulns[vid]).encode())


def test_osv_query_batches_and_pages():
    detail = json.loads((DATA / "jvm-osv-vuln.json").read_text())
    batch = json.loads((DATA / "jvm-osv-querybatch.json").read_text())
    first = {"results": [{"vulns": batch["results"][0]["vulns"][:2], "next_page_token": "tok"}, {}]}
    second = {"results": [{"vulns": batch["results"][0]["vulns"][2:]}]}
    ids = [v["id"] for v in batch["results"][0]["vulns"]]
    fake = FakeOSV([first, second], {i: dict(detail, id=i) for i in ids})
    hits = osvquery.query([("com.fasterxml.jackson.core", "jackson-databind", "2.9.8"),
                           ("org.mybatis", "mybatis", "3.6.0")], urlopen=fake)
    found = hits[("com.fasterxml.jackson.core:jackson-databind", "2.9.8")]
    assert [v["id"] for v in found] == ids
    assert found[0]["severity"] == "HIGH" and found[0]["cwe"] == ["CWE-502"] and found[0]["summary"]
    assert ("org.mybatis:mybatis", "3.6.0") not in hits
    batches = [r for r in fake.requests if r[1].endswith("querybatch")]
    assert batches[1][2] == {"queries": [{"package": {"ecosystem": "Maven", "name":
                                         "com.fasterxml.jackson.core:jackson-databind"},
                                         "version": "2.9.8", "page_token": "tok"}]}
    assert len([r for r in fake.requests if "/v1/vulns/" in r[1]]) == len(ids)


def test_osv_splits_large_batches(monkeypatch):
    monkeypatch.setattr(osvquery, "BATCH", 2)
    coords = [("g", "a%d" % i, "1") for i in range(5)]
    fake = FakeOSV([{"results": [{}, {}]}, {"results": [{}, {}]}, {"results": [{}]}], {})
    assert osvquery.query(coords, urlopen=fake) == {}
    assert [len(r[2]["queries"]) for r in fake.requests] == [2, 2, 1]


def test_osv_sends_only_names_and_versions():
    fake = FakeOSV([{"results": [{}]}], {})
    osvquery.query([("org.mybatis", "mybatis", "3.6.0")], urlopen=fake)
    (method, url, body, headers) = fake.requests[0]
    assert method == "POST" and url == "https://api.osv.dev/v1/querybatch"
    assert body == {"queries": [{"package": {"ecosystem": "Maven", "name": "org.mybatis:mybatis"}, "version": "3.6.0"}]}
    assert set(k.lower() for k in headers) <= {"content-type", "user-agent"}
    assert headers.get("User-agent", headers.get("User-Agent")) == osvquery.USER_AGENT
    assert "@" not in osvquery.USER_AGENT


def test_osv_failure_raises_lookup_failed():
    def down(req, timeout=None):
        raise urllib.error.URLError("no route")
    with pytest.raises(osvquery.LookupFailed):
        osvquery.query([("g", "a", "1")], urlopen=down)

    def garbage(req, timeout=None):
        return io.BytesIO(b"<html>")
    with pytest.raises(osvquery.LookupFailed):
        osvquery.query([("g", "a", "1")], urlopen=garbage)

    def short(req, timeout=None):
        return io.BytesIO(json.dumps({"results": []}).encode())
    with pytest.raises(osvquery.LookupFailed):
        osvquery.query([("g", "a", "1")], urlopen=short)
    assert osvquery.query([], urlopen=down) == {}


def test_osv_detail_lookups_are_bounded(monkeypatch):
    monkeypatch.setattr(osvquery, "MAX_DETAILS", 1)
    fake = FakeOSV([{"results": [{"vulns": [{"id": "A"}, {"id": "B"}]}]}], {"A": {"id": "A", "summary": "s"}})
    hits = osvquery.query([("g", "a", "1")], urlopen=fake)
    assert [v["id"] for v in hits[("g:a", "1")]] == ["A", "B"] and hits[("g:a", "1")][1]["summary"] is None


def test_osv_leads_point_at_declaring_build_file():
    hits = {("com.fasterxml.jackson.core:jackson-databind", "2.9.8"): [
        {"id": "GHSA-27xj-rqx5-2255", "summary": "Deserialization", "severity": "HIGH", "cwe": ["CWE-502"],
         "aliases": ["CVE-2020-1"]}],
        ("org.example:lib", "1.0"): [{"id": "GHSA-x", "summary": None, "severity": None, "cwe": [], "aliases": []}]}
    declared = {("com.fasterxml.jackson.core:jackson-databind", "2.9.8"): ["data/pom.xml", "api/pom.xml"]}
    leads = osvquery.to_leads(hits, declared, "pom.xml")
    first = next(lead for lead in leads if lead.rule_id == "GHSA-27xj-rqx5-2255")
    assert first.tool == "jvm-vulnerable" and first.path == "data/pom.xml" and first.severity_hint == "High"
    assert first.cwe == ["CWE-502"]
    assert first.extra == {"package": "com.fasterxml.jackson.core:jackson-databind", "version": "2.9.8",
                           "ecosystem": "Maven", "ids": ["GHSA-27xj-rqx5-2255"], "aliases": ["CVE-2020-1"],
                           "declared_in": ["data/pom.xml", "api/pom.xml"]}
    other = next(lead for lead in leads if lead.rule_id == "GHSA-x")
    assert other.path == "pom.xml" and other.severity_hint is None
