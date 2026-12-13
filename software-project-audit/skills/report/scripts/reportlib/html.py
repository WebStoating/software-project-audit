"""Build the report HTML: one 16:9 page per message, following the audit-summary structure.

Structure (no closing "thank you" page: this is a report):
  cover · scope · contents · verdict · at a glance · main blockers · issues and strengths ·
  coverage by domain · security standards · critical workflows · testing confidence ·
  recommendation · remediation by priority · next steps · about this audit · findings register.
Every number and vocabulary value comes from facts; content supplies only the words.

A page built from a list (blocker cards, domain rows, roadmap steps, ...) can be split: `splits` maps its key to
a page count, and the build raises it when the rendered page spills onto a second sheet. The items are shared
out over the pages in order, and each page's title is numbered "(1 of 2)".
"""
from __future__ import annotations

import html
import re
from typing import NamedTuple

from . import ASSETS_DIR
from .facts import DOMAIN_SHORT

AUD = re.compile(r"\bAUD-\d{3}\b")
OUTCOME_LABELS = {
    "verified_fail": "Fails", "needs_verification": "Needs verification", "not_reviewed": "Not reviewed",
    "verified_pass": "Passes", "reviewed_no_issue": "No issue found", "not_applicable": "Not applicable",
}
BAR_ORDER = ("verified_fail", "needs_verification", "not_reviewed", "verified_pass", "reviewed_no_issue",
             "not_applicable")
GROUPS = [
    ("verdict", "Scope and verdict"),
    ("risks", "Key risks"),
    ("coverage", "Coverage and confidence"),
    ("plan", "Recommendation and next steps"),
    ("appendix", "About this audit and findings register"),
]
REGISTER_ROWS = 11
PLAN_ROWS = 6


def esc(text) -> str:
    return html.escape("" if text is None else str(text))


def rich(text) -> str:
    """Escape text and highlight finding ids."""
    return AUD.sub(lambda m: '<span class="ref">%s</span>' % m.group(0), esc(text))


def _plural(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def _sev_summary(facts: dict, top: int = 3) -> str:
    parts = ["%d %s" % (n, s) for s, n in facts["severity_counts"].items() if n]
    return ", ".join(parts[:top]) if parts else "none"


class Section(NamedTuple):
    anchor: str
    flowing: bool  # may span sheets (the findings register)
    key: str = ""  # splittable page: its key in `splits`; "" if it can't be split
    max_parts: int = 1  # most pages it can be split into (one item per page)


def _split(items: list, parts: int) -> list:
    """items shared out in order over `parts` pages (at most one page per item, at least one page)."""
    parts = max(1, min(parts, len(items)))
    size, extra = divmod(len(items), parts)
    out, start = [], 0
    for i in range(parts):
        end = start + size + (1 if i < extra else 0)
        out.append(items[start:end])
        start = end
    return out


def _split_columns(columns: list, parts: int) -> list:
    """Side-by-side lists split together: page i shows the i-th share of every column."""
    parts = max(1, min(parts, max(len(c) for c in columns)))
    shares = [_split(c, parts) for c in columns]
    return [[s[i] if i < len(s) else [] for s in shares] for i in range(parts)]


def _numbered(title: str, n: int, total: int) -> str:
    return title + (" (%d of %d)" % (n, total) if total > 1 else "")


class Pages:
    def __init__(self, splits: dict = None):
        self.items = []  # (Section, html)
        self.group_anchor = {}
        self.splits = splits or {}

    def parts(self, key: str, default: int = 1) -> int:
        return self.splits.get(key, default)

    def add(self, body: str, eyebrow: str = "", title: str = "", source: str = "", cls: str = "",
            group: str = "", flowing: bool = False, key: str = "", max_parts: int = 1) -> None:
        anchor = "page-%02d" % (len(self.items) + 1)
        if group and group not in self.group_anchor:
            self.group_anchor[group] = anchor
        head = ""
        if eyebrow:
            head += '<p class="eyebrow">%s</p>' % esc(eyebrow)
        if title:
            head += "<h1>%s</h1>" % rich(title)
        # The anchor sits on the first child, not on the section: a section that spills over repeats its
        # id on the next sheet, while this marker appears only on the section's first sheet.
        src = '<p class="source" id="%s">%s</p>' % (anchor, esc(source or "\u00a0"))
        self.items.append((Section(anchor, flowing, key, max(1, max_parts)),
                           '<section class="page %s">%s%s%s</section>' % (cls, src, head, body)))


def _cover(p: Pages, facts: dict, content: dict, name: str) -> None:
    c = content["cover"]
    deco = "".join('<div class="deco" style="left:%sin;top:%sin;width:%sin;height:%sin;opacity:%s"></div>' % d
                   for d in (("5.92", "0.86", "3.23", "3.45", "0.14"), ("8.4", "0.41", "1.16", "1.01", "0.18"),
                             ("5.44", "4.01", "0.9", "0.86", "0.16")))
    by = " · ".join(x for x in ["WebStoating", content.get("client"), facts["date_label"]] if x)
    body = ('%s<img class="logo" src="assets/logo-white.png" alt="WebStoating logo">'
            '<div class="text"><p class="eyebrow">Software project audit · %s</p><h1>%s</h1>'
            '<p class="subtitle">%s</p></div><p class="byline">%s</p>'
            % (deco, esc(name), rich(c["title"]), rich(c["subtitle"]), esc(by)))
    p.add(body, cls="cover")


def _scope(p: Pages, facts: dict, content: dict) -> None:
    f = facts
    traced = [w for w in f["workflows"] if w.get("traced")]
    attempted = [t for t in f["tools"] if t["status"] not in ("not_applicable", "not_requested")]
    stats = [
        (str(len(f["findings"])), "findings", "validated, each with evidence: %s" % _sev_summary(f)),
        ("%d / %d" % (f["checks"]["assessed"], f["checks"]["total"]), "checks assessed",
         "methodology checks across 11 domains with an outcome"),
        (str(len(traced)), "critical workflows traced", "followed from entry point to data store"),
        ("%d / %d" % (f["tools_usable"], len(attempted)), "scanners with results",
         "pinned scanners that completed and gave usable results"),
    ]
    cells = "".join('<div class="stat"><div class="num">%s</div><div class="what">%s</div><div class="cap">%s</div></div>'
                    % (esc(n), esc(w), esc(cap)) for n, w, cap in stats)
    body = ('<div class="stats">%s</div><p class="lead">%s</p><div class="band limits">'
            'Limits: %s</div>' % (cells, rich(content["scope"]["summary"]), esc(" ".join(f["limits"]))))
    p.add(body, "Scope of the review", "What we did", "Sources: FINDINGS.json, AUDIT_COVERAGE.json, run ledger",
          group="verdict")


def _contents(p: Pages) -> str:
    """Placeholder: filled once all group anchors are known."""
    p.add("{{TOC}}", "Contents", "What this report covers")
    return p.items[-1][0].anchor


def _toc_html(p: Pages) -> str:
    links = []
    for i, (key, label) in enumerate(GROUPS, 1):
        anchor = p.group_anchor.get(key)
        if anchor:
            links.append('<a href="#%s"><span class="n">%d</span><span class="tl">%s</span>'
                         '<span class="pg" data-href="#%s"></span></a>' % (anchor, i, esc(label), anchor))
    return '<div class="toc">%s</div>' % "".join(links)


def _verdict(p: Pages, facts: dict, content: dict) -> None:
    v = content["verdict"]
    r = facts["readiness"]
    goal = r.get("goal") or facts["context"].get("goal") or "the stated goal"
    chunks = _split(v["points"], p.parts("verdict"))
    for n, chunk in enumerate(chunks, 1):
        points = "".join("<li>%s</li>" % rich(x) for x in chunk)
        body = ('<div class="verdict"><span class="decision">%s</span><h1>%s</h1><ul>%s</ul></div>'
                % (esc(r.get("decision", "Readiness not recorded")), rich(v["headline"]), points))
        p.add(body, _numbered("Verdict · readiness for %s" % goal, n, len(chunks)), "",
              "Readiness decision from AUDIT_COVERAGE.json", cls="dark", group="verdict", key="verdict",
              max_parts=len(v["points"]))


def _glance(p: Pages, facts: dict, content: dict) -> None:
    f, ctx, t = facts, facts["context"], facts["tests"]
    if t["ran"]:
        tests = "%d passed, %d failed" % (t["totals"]["passed"], t["totals"]["failed"] + t["totals"]["errors"])
        if t["line_pct"] is not None:
            tests += ", %s%% line coverage" % t["line_pct"]
    else:
        tests = "Not run (developer declined)" if t["declined"] else "Not run"
    prio = " · ".join("%d %s" % (n, k) for k, n in f["priority_counts"].items() if n) or "none"
    rows = [
        ("Audit goal", ctx.get("goal") or "Not stated"),
        ("Lifecycle stage", ctx.get("stage") or "Not stated"),
        ("Stack", ", ".join(f["stacks"]) or "Not detected"),
        ("Readiness", f["readiness"].get("decision", "Not recorded")),
        ("Findings", "%d · %s" % (len(f["findings"]), _sev_summary(f, 5))),
        ("Priorities", prio),
        ("Unit tests", tests),
    ] + [(g["label"], g["value"]) for g in content.get("glance", [])]
    chunks = _split(rows, p.parts("glance"))
    for n, chunk in enumerate(chunks, 1):
        body = "<table>%s</table>" % "".join('<tr><td class="k">%s</td><td>%s</td></tr>' % (esc(k), rich(v))
                                             for k, v in chunk)
        p.add(body, "Overview", _numbered("The project at a glance", n, len(chunks)),
              "Sources: audit context, inventory, FINDINGS.json, test results", group="verdict", key="glance",
              max_parts=len(rows))


def _finding_label(f: dict) -> str:
    return '<p class="label"><span class="sev sev-%s"></span>%s · %s · %s</p>' % (
        esc(f["severity"]), esc(f["id"]), esc(f["severity"]), esc(f.get("priority", "")))


def _blockers(p: Pages, facts: dict, content: dict) -> None:
    findings = {f["id"]: f for f in facts["findings"]}
    cards = content.get("blockers", [])
    if not cards:
        body = ('<div class="card teal" style="width:60%%"><h2>No P0 or P1 findings</h2><p>%s</p></div>'
                % esc("The audit found nothing that blocks the stated goal or needs fixing in the next cycle. "
                      "Lower-priority findings are listed in the register."))
        p.add(body, "Key risks", "The main blockers", "Source: FINDINGS.json", group="risks")
        return
    pages = _split(cards, p.parts("blockers", (len(cards) + 3) // 4))  # 4 cards per page unless they don't fit
    for n, chunk in enumerate(pages, 1):
        items = "".join('<div class="card">%s<h2>%s</h2><p>%s</p></div>'
                        % (_finding_label(findings[c["finding"]]), rich(c["headline"]), rich(c["text"]))
                        for c in chunk)
        p.add('<div class="grid2">%s</div>' % items, "Key risks", _numbered("The main blockers", n, len(pages)),
              "Source: FINDINGS.json", group="risks", key="blockers", max_parts=len(cards))


def _chips(ids) -> str:
    return "".join('<span class="chip">%s</span>' % esc(i) for i in ids or [])


def _assessment(p: Pages, facts: dict, content: dict) -> None:
    a = content["assessment"]
    pages = _split_columns([a["issues"], a["strengths"]], p.parts("assessment"))
    for n, (issue_part, strength_part) in enumerate(pages, 1):
        issues = "".join('<div class="card"><h2>%s</h2><p>%s</p><div style="margin-top:0.05in">%s</div></div>'
                         % (rich(i["headline"]), rich(i["text"]), _chips(i.get("findings"))) for i in issue_part)
        strengths = "".join("<li><span>%s</span></li>" % rich(s) for s in strength_part)
        left = '<h3>Structural issues</h3>%s' % issues if issues else ""
        right = '<h3>Worth keeping</h3><ul class="checks">%s</ul>' % strengths if strengths else ""
        if n == len(pages):
            right += '<div class="band">Takeaway: %s</div>' % rich(a["takeaway"])
        body = '<div class="row assess"><div class="col">%s</div><div class="col">%s</div></div>' % (left, right)
        p.add(body, "Key risks", _numbered("Structural issues and strengths", n, len(pages)),
              "Sources: FINDINGS.json, AUDIT_REPORT.md", group="risks", key="assessment",
              max_parts=max(len(a["issues"]), len(a["strengths"])))


def _maturity(value) -> str:
    if isinstance(value, int):
        return "".join('<i class="%s"></i>' % ("on" if i < value else "") for i in range(4))
    return '<span class="muted">%s</span>' % ("n/a" if value == "Not applicable" else "not verified")


def _domains(p: Pages, facts: dict, content: dict) -> None:
    comments = content.get("domains", {})
    head = ('<div class="dom head"><div class="name">Domain</div><div class="mat">Maturity</div>'
            '<div class="bar" style="height:auto">Check outcomes</div><div class="cnt">Findings</div>'
            '<div class="com">Comment</div></div>')
    rows = []
    for d in facts["domains"]:
        total = d["total"] or 1
        bar = "".join('<span class="o-%s" style="width:%.2f%%"></span>' % (o, 100.0 * d["counts"].get(o, 0) / total)
                      for o in BAR_ORDER if d["counts"].get(o))
        rows.append('<div class="dom%s"><div class="name">%s</div><div class="mat">%s</div><div class="bar">%s</div>'
                    '<div class="cnt">%s</div><div class="com">%s</div></div>'
                    % ("" if d["applicable"] else " na", esc(d["name"]), _maturity(d["maturity"]), bar,
                       d["findings"] or "–", rich(comments.get(d["id"], "" if d["applicable"] else "Not applicable"))))
    legend = "".join('<span><span class="sw o-%s"></span>%s</span>' % (o, OUTCOME_LABELS[o]) for o in BAR_ORDER)
    pages = _split(rows, p.parts("domains"))
    for n, chunk in enumerate(pages, 1):
        body = "%s%s<div class=\"legend\">%s</div>" % (head, "".join(chunk), legend)
        p.add(body, "Coverage", _numbered("Coverage by domain", n, len(pages)),
              "Source: AUDIT_COVERAGE.json · maturity 0–4 per methodology §8.2, no overall score", group="coverage",
              key="domains", max_parts=len(rows))


def _security(p: Pages, facts: dict, content: dict) -> None:
    if not facts["owasp"]:
        return
    tiles = ['<div class="tile"><div class="id">%s</div><div class="nm">%s</div>'
             '<span class="oc o-%s">%s</span><div class="fx">%s</div></div>'
             % (esc(o["id"].split(":")[0]), esc(o["name"]), esc(o["outcome"]), esc(OUTCOME_LABELS[o["outcome"]]),
                esc(", ".join(o["findings"]))) for o in facts["owasp"]]
    cwe = facts["cwe"]
    parts = ", ".join("%d %s" % (n, "failing" if o == "verified_fail" else OUTCOME_LABELS[o].lower())
                      for o, n in cwe["by_outcome"].items() if n)
    failing = "; ".join("%s %s (%s)" % (c["id"], c["name"], ", ".join(c["findings"])) for c in cwe["failing"][:4])
    cwe_line = "<p class=\"small\" style=\"margin-top:0.14in\"><b>CWE Top 25:</b> %s.%s</p>" % (
        esc(parts), (" Failing: " + rich(failing) + ".") if failing else "")
    band = '<div class="band">%s</div>' % rich(content["security_takeaway"]) if content.get("security_takeaway") else ""
    pages = _split(tiles, p.parts("security"))
    for n, chunk in enumerate(pages, 1):
        tail = cwe_line + band if n == len(pages) else ""
        p.add('<div class="tiles">%s</div>%s' % ("".join(chunk), tail), "Coverage · security standards",
              _numbered("OWASP Top 10:2025 and CWE Top 25", n, len(pages)),
              "Source: AUDIT_COVERAGE.json standards outcomes", group="coverage", key="security",
              max_parts=len(tiles))


def _workflows(p: Pages, facts: dict, content: dict) -> None:
    flows = facts["workflows"][:6]
    if not flows:
        return
    notes = {w["name"]: w for w in content.get("workflows", [])}
    steps = []
    for i, w in enumerate(flows, 1):
        note = notes.get(w["name"], {})
        ids = w.get("findings", [])
        status = ("Traced" if w.get("traced") else "Not traced") + (" · " + _plural(len(ids), "finding") if ids else "")
        steps.append('<div class="step"><div class="dot%s">%02d</div><div class="t">%s</div><div class="st">%s</div>'
                     '<div class="d">%s</div><div style="margin-top:0.05in">%s</div></div>'
                     % (" bad" if ids else "", i, esc(note.get("label") or w["name"]), esc(status),
                        rich(note.get("comment", w.get("entry_point", ""))), _chips(ids[:3])))
    band = '<div class="band">%s</div>' % rich(content["workflow_takeaway"]) if content.get("workflow_takeaway") else ""
    pages = _split(steps, p.parts("workflows"))
    for n, chunk in enumerate(pages, 1):
        p.add('<div class="flow">%s</div>%s' % ("".join(chunk), band if n == len(pages) else ""),
              "Coverage · critical workflows", _numbered("How the critical workflows hold up", n, len(pages)),
              "Source: AUDIT_COVERAGE.json workflows", group="coverage", key="workflows", max_parts=len(steps))


def _testing(p: Pages, facts: dict, content: dict) -> None:
    t = facts["tests"]
    if t["ran"]:
        stats = [(str(t["totals"]["passed"]), "tests passed"),
                 (str(t["totals"]["failed"] + t["totals"]["errors"]), "failed or errored"),
                 ("%s%%" % t["line_pct"] if t["line_pct"] is not None else "–", "line coverage")]
    else:
        stats = [("–", "tests not run"), ("Source", "testing assessed from code"),
                 ("No", "measured coverage")]
    cells = "".join('<div class="stat"><div class="num">%s</div><div class="what">%s</div></div>' % (esc(n), esc(w))
                    for n, w in stats)
    rows = ""
    if t["packages"] or t["skipped"]:
        trs = "".join("<tr><td>%s</td><td>%s</td><td>%d / %d</td><td>%s</td></tr>"
                      % (esc("(root)" if pk["path"] == "." else pk["path"]), esc(pk["status"]), pk["passed"],
                         pk["failed"] + pk["errors"],
                         "%s%%" % pk["line_pct"] if pk["line_pct"] is not None else "–") for pk in t["packages"][:4])
        trs += "".join('<tr><td>%s</td><td colspan="3">skipped: %s</td></tr>' % (esc(s["path"]), esc(s["reason"]))
                       for s in t["skipped"][:max(0, 4 - len(t["packages"]))])
        rows = ('<table style="margin-top:0.12in"><thead><tr><th>Package</th><th>Run</th><th>Passed / failed</th>'
                '<th>Lines</th></tr></thead>%s</table>' % trs)
    why = "Not run at the developer's request." if t["declined"] else ""
    body = ('<div class="row"><div class="col"><div class="stats" style="margin:0">%s</div>%s</div>'
            '<div class="col"><h2>%s</h2><p class="muted">%s</p><p class="small muted" style="margin-top:0.08in">%s</p></div></div>'
            % (cells, rows, rich(content["testing"]["headline"]), rich(content["testing"]["text"]), esc(why)))
    p.add(body, "Coverage · testing", "Testing confidence", "Sources: test-results.json, AUDIT_COVERAGE.json (D06, D07)",
          group="coverage")


def _roadmap(p: Pages, facts: dict, content: dict) -> None:
    r = content["roadmap"]
    steps = ['<div class="step"><div class="dot">%02d</div><div class="t">%s</div><div class="d">%s</div>'
             '<div style="margin-top:0.05in">%s</div></div>'
             % (i, rich(s["title"]), rich(s["text"]), _chips(s.get("findings", [])[:3]))
             for i, s in enumerate(r["steps"], 1)]
    band = '<div class="band">%s</div>' % rich(r["note"]) if r.get("note") else ""
    pages = _split(steps, p.parts("roadmap"))
    for n, chunk in enumerate(pages, 1):
        p.add('<div class="flow">%s</div>%s' % ("".join(chunk), band if n == len(pages) else ""), "Recommendation",
              _numbered(r["headline"], n, len(pages)), "Sources: FINDINGS.json, REMEDIATION_PLAN.md", group="plan",
              key="roadmap", max_parts=len(steps))


def _plan(p: Pages, facts: dict) -> None:
    cols = [("Now", "P0: blocks the goal", ("P0",)), ("Next", "P1: fix in the next cycle", ("P1",)),
            ("Later", "P2–P3: planned improvements", ("P2", "P3"))]
    order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, "Info": 4}
    groups = [sorted([f for f in facts["findings"] if f.get("priority") in prios],
                     key=lambda f: (f.get("priority"), order.get(f["severity"], 9), f["id"]))
              for _, _, prios in cols]
    pages = _split_columns([g[:PLAN_ROWS] for g in groups], p.parts("plan"))
    for n, shares in enumerate(pages, 1):
        html_cols = []
        for (title, sub, _), group, share in zip(cols, groups, shares):
            items = "".join('<li><span class="sev sev-%s"></span><span class="ref">%s</span> %s <span class="muted">· %s</span></li>'
                            % (esc(f["severity"]), esc(f["id"]), esc(f["title"]), esc(f.get("effort", "Unknown")))
                            for f in share)
            last = n == len(pages)
            more = ('<p class="more">+%d more in REMEDIATION_PLAN.md</p>' % (len(group) - PLAN_ROWS)
                    if last and len(group) > PLAN_ROWS else "")
            empty = "" if group else '<p class="muted small">None.</p>'
            html_cols.append('<div class="col card"><h2>%s</h2><p class="small" style="margin-bottom:0.1in">%s</p><ul>%s</ul>%s%s</div>'
                             % (title, esc(sub), items, more, empty))
        p.add('<div class="row prio">%s</div>' % "".join(html_cols), "Recommendation",
              _numbered("Remediation by priority", n, len(pages)),
              "Source: FINDINGS.json priorities and effort · full plan in REMEDIATION_PLAN.md", group="plan",
              key="plan", max_parts=max(1, max(min(len(g), PLAN_ROWS) for g in groups)))


def _next_steps(p: Pages, content: dict) -> None:
    n = content["next_steps"]
    decisions = n.get("decisions") or []
    pages = _split_columns([decisions, n["actions"]], p.parts("next_steps"))
    done = 0  # actions are numbered across pages
    for i, (decision_part, action_part) in enumerate(pages, 1):
        actions = ('<h3>Next steps</h3><ul class="numbered"%s>%s</ul>'
                   % (' style="counter-reset: n %d"' % done if done else "", "".join("<li><span>%s</span></li>" % rich(a) for a in action_part))
                   if action_part else "")
        done += len(action_part)
        if decisions:
            left = ('<h3>Open decisions</h3><ul class="questions">%s</ul>'
                    % "".join("<li><span>%s</span></li>" % rich(d) for d in decision_part) if decision_part else "")
            body = '<div class="row"><div class="col">%s</div><div class="col">%s</div></div>' % (left, actions)
        else:
            body = actions
        if n.get("closing") and i == len(pages):
            body += '<div class="band">%s</div>' % rich(n["closing"])
        p.add(body, "Recommendation", _numbered("Next steps", i, len(pages)),
              "Sources: AUDIT_REPORT.md open questions, REMEDIATION_PLAN.md", group="plan", key="next_steps",
              max_parts=max(len(decisions), len(n["actions"])))


def _about(p: Pages, facts: dict) -> None:
    ctx = facts["context"]
    tools = "".join('<span class="chip%s">%s · %s</span>' % (" bad" if t["status"] in ("failed", "partial", "unavailable",
                                                                                       "blocked_by_permissions") else "",
                                                             esc(t["tool"]), esc(t["status"].replace("_", " ")))
                    for t in facts["tools"])
    who = "%s (model provider: %s)" % (ctx.get("agent") or "not recorded", ctx.get("model_provider") or "not recorded")
    left = ('<h3>How the audit was done</h3><p class="small">A risk-based Standard Audit of the repository against the '
            'software-project-audit methodology: 11 domains, OWASP Top 10:2025 and CWE Top 25. Pinned scanners ran in '
            'Docker with the code mounted read-only; every scanner hit was checked by hand before it became a finding.'
            '</p><h3 style="margin-top:0.16in">Done by</h3><p class="small">%s, on %s. The source code was read by the '
            'agent and processed by its model provider.</p><h3 style="margin-top:0.16in">Limits</h3><p class="small">%s</p>'
            % (esc(who), esc(facts["date"]), esc(" ".join(facts["limits"]))))
    right = ('<h3>Scanners</h3><div class="tools">%s</div><h3 style="margin-top:0.16in">Full detail</h3>'
             '<p class="small">This report summarises the validated audit. Evidence for every finding (file, line and '
             'explanation), the complete check coverage and the remediation plan are in audit/AUDIT_REPORT.md, '
             'audit/FINDINGS.json, audit/AUDIT_COVERAGE.json and audit/REMEDIATION_PLAN.md.</p>' % (tools or "None recorded."))
    p.add('<div class="row"><div class="col">%s</div><div class="col">%s</div></div>' % (left, right),
          "Appendix", "About this audit", "Sources: audit context and run ledger", group="appendix")


def _register(p: Pages, facts: dict) -> None:
    rows = "".join('<tr><td class="ref">%s</td><td>%s</td><td><span class="sev sev-%s"></span>%s</td><td>%s</td>'
                   '<td>%s</td><td>%s</td></tr>'
                   % (esc(f["id"]), esc(f["title"]), esc(f["severity"]), esc(f["severity"]), esc(f.get("priority", "")),
                      esc(DOMAIN_SHORT.get(f["domain"], f["domain"])), esc(f["confidence"])) for f in facts["findings"])
    if not rows:
        rows = '<tr><td colspan="6">No findings.</td></tr>'
    table = ('<table class="register"><thead><tr><th style="width:0.75in">ID</th><th>Finding</th>'
             '<th style="width:0.85in">Severity</th><th style="width:0.65in">Priority</th>'
             '<th style="width:2.2in">Domain</th><th style="width:1.25in">Confidence</th></tr></thead>'
             '<tbody>%s</tbody></table>' % rows)
    p.add(table, "Appendix", "Findings register", "Source: FINDINGS.json", group="appendix", flowing=True)


def build_pages(facts: dict, content: dict, splits: dict = None) -> Pages:
    name = content.get("project_name") or facts["project_name"]
    p = Pages(splits)
    _cover(p, facts, content, name)
    _scope(p, facts, content)
    toc_anchor = _contents(p)
    _verdict(p, facts, content)
    _glance(p, facts, content)
    _blockers(p, facts, content)
    _assessment(p, facts, content)
    _domains(p, facts, content)
    _security(p, facts, content)
    _workflows(p, facts, content)
    _testing(p, facts, content)
    _roadmap(p, facts, content)
    _plan(p, facts)
    _next_steps(p, content)
    _about(p, facts)
    _register(p, facts)
    p.items = [(s, h.replace("{{TOC}}", _toc_html(p)) if s.anchor == toc_anchor else h) for s, h in p.items]
    return p


def build_html(facts: dict, content: dict, splits: dict = None) -> tuple:
    """(html text, list of Section). `splits` maps a splittable page's key to its page count."""
    p = build_pages(facts, content, splits)
    name = content.get("project_name") or facts["project_name"]
    css = (ASSETS_DIR / "report.css").read_text(encoding="utf-8")
    doc = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>%s</title>'
           '<meta name="author" content="WebStoating"><meta name="description" content="%s">'
           '<meta name="generator" content="software-project-audit report skill">'
           '<style>%s</style></head><body>%s</body></html>'
           % (esc(content["cover"]["title"]), esc("Software project audit summary: " + name), css,
              "".join(h for _, h in p.items)))
    return doc, [s for s, _ in p.items]
