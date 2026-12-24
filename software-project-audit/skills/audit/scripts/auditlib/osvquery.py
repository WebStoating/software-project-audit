"""Look up resolved Maven coordinates in OSV (https://osv.dev): advisory leads for the JVM host step.

Only package names (group:artifact) and versions leave the machine: no path, file content, host
name or project identifier. Callers drop the build's own modules before calling.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from .models import Lead

QUERYBATCH = "https://api.osv.dev/v1/querybatch"
VULN = "https://api.osv.dev/v1/vulns/"
BATCH = 1000          # OSV's querybatch limit
MAX_PAGES = 50        # next_page_token rounds per batch
MAX_DETAILS = 500     # advisory detail lookups per run
MAX_BYTES = 32_000_000
USER_AGENT = "software-project-audit"
_SEVERITY = {"CRITICAL": "Critical", "HIGH": "High", "MODERATE": "Medium", "MEDIUM": "Medium", "LOW": "Low"}


class LookupFailed(Exception):
    """The OSV lookup could not finish: the result must not read as clean."""


def _call(urlopen, url: str, body, timeout: float) -> dict:
    headers = {"User-Agent": USER_AGENT}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        resp = urlopen(req, timeout=timeout)
        try:
            raw = resp.read(MAX_BYTES + 1)
        finally:
            close = getattr(resp, "close", None)
            if close:
                close()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise LookupFailed("OSV request failed: %s" % exc) from exc
    if len(raw) > MAX_BYTES:
        raise LookupFailed("OSV answer larger than %d bytes" % MAX_BYTES)
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise LookupFailed("OSV answered with invalid JSON") from exc
    if not isinstance(doc, dict):
        raise LookupFailed("OSV answered with an unexpected document")
    return doc


def _query(name: str, version: str, token=None) -> dict:
    q = {"package": {"ecosystem": "Maven", "name": name}, "version": version}
    if token:
        q["page_token"] = token
    return q


def _batch(urlopen, keys: list, timeout: float) -> dict:
    """{(name, version): [advisory ids]} for one batch, following next_page_token."""
    found = {}
    pending = [(k, None) for k in keys]
    for _ in range(MAX_PAGES):
        if not pending:
            return found
        doc = _call(urlopen, QUERYBATCH, {"queries": [_query(n, v, t) for (n, v), t in pending]}, timeout)
        results = doc.get("results")
        if not isinstance(results, list) or len(results) != len(pending):
            raise LookupFailed("OSV answered %s results for %d queries"
                               % (len(results) if isinstance(results, list) else "no", len(pending)))
        nxt = []
        for (key, _), res in zip(pending, results):
            res = res if isinstance(res, dict) else {}
            ids = [v.get("id") for v in res.get("vulns") or [] if isinstance(v, dict) and v.get("id")]
            if ids:
                found.setdefault(key, []).extend(i for i in ids if i not in found.get(key, []))
            if res.get("next_page_token"):
                nxt.append((key, res["next_page_token"]))
        pending = nxt
    if pending:
        raise LookupFailed("OSV kept paging after %d rounds" % MAX_PAGES)
    return found


def _detail(doc: dict) -> dict:
    db = doc.get("database_specific") if isinstance(doc.get("database_specific"), dict) else {}
    cwe = [c for c in db.get("cwe_ids") or [] if isinstance(c, str) and c.startswith("CWE-")]
    return {"summary": doc.get("summary") or None, "severity": db.get("severity") or None, "cwe": cwe,
            "aliases": [a for a in doc.get("aliases") or [] if isinstance(a, str)]}


def query(coords, timeout: float = 30, urlopen=None) -> dict:
    """{(group:artifact, version): [{"id", "summary", "severity", "cwe", "aliases"}]} for coordinates with advisories."""
    urlopen = urlopen or urllib.request.urlopen
    keys = list(dict.fromkeys(("%s:%s" % (g, a), v) for g, a, v in coords if g and a and v))
    ids_by_key = {}
    for start in range(0, len(keys), BATCH):
        ids_by_key.update(_batch(urlopen, keys[start:start + BATCH], timeout))
    details = {}
    for vid in sorted({i for ids in ids_by_key.values() for i in ids})[:MAX_DETAILS]:
        details[vid] = _detail(_call(urlopen, VULN + urllib.request.quote(vid, safe=""), None, timeout))
    empty = {"summary": None, "severity": None, "cwe": [], "aliases": []}
    return {key: [dict(details.get(i, empty), id=i) for i in ids] for key, ids in ids_by_key.items()}


def to_leads(hits: dict, declared_in: dict, root_manifest: str) -> list:
    """One `jvm-vulnerable` lead per advisory and resolved coordinate, on the build file that brings it in."""
    leads = []
    for (name, version), advisories in sorted(hits.items()):
        files = list(declared_in.get((name, version)) or [])
        for adv in advisories:
            leads.append(Lead(
                tool="jvm-vulnerable", rule_id=adv["id"],
                message="%s %s: %s" % (name, version, adv.get("summary") or "known advisory %s" % adv["id"]),
                path=files[0] if files else root_manifest,
                severity_hint=_SEVERITY.get((adv.get("severity") or "").upper()), cwe=list(adv.get("cwe") or []),
                extra={"package": name, "version": version, "ecosystem": "Maven", "ids": [adv["id"]],
                       "aliases": list(adv.get("aliases") or []), "declared_in": files}))
    return leads
