"""Build the report HTML: one 16:9 page per message, following the audit-summary structure.

Structure (no closing "thank you" page: this is a report):
  cover · scope · contents · verdict · at a glance · main blockers · issues and strengths ·
  coverage by domain · security standards · critical workflows · testing confidence ·
  recommendation · remediation by priority · next steps · about this audit · findings register.
Every number and vocabulary value comes from facts; content supplies only the words.
"""
from __future__ import annotations

import html
import re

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


class Pages:
    def __init__(self):
        self.items = []  # (anchor, html)
        self.group_anchor = {}

    def add(self, body: str, eyebrow: str = "", title: str = "", source: str = "", cls: str = "",
            group: str = "", flowing: bool = False) -> None:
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
        self.items.append((anchor, flowing, '<section class="page %s">%s%s%s</section>' % (cls, src, head, body)))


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
    return p.items[-1][0]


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
    points = "".join("<li>%s</li>" % rich(x) for x in v["points"])
    body = ('<div class="verdict"><span class="decision">%s</span><h1>%s</h1><ul>%s</ul></div>'
            % (esc(r.get("decision", "Readiness not recorded")), rich(v["headline"]), points))
    p.add(body, "Verdict · readiness for %s" % goal, "", "Readiness decision from AUDIT_COVERAGE.json",
          cls="dark", group="verdict")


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
    body = "<table>%s</table>" % "".join('<tr><td class="k">%s</td><td>%s</td></tr>' % (esc(k), rich(v))
                                         for k, v in rows)
    p.add(body, "Overview", "The project at a glance", "Sources: audit context, inventory, FINDINGS.json, test results",
          group="verdict")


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
    pages = [cards[i:i + 4] for i in range(0, len(cards), 4)]
    for n, chunk in enumerate(pages, 1):
        items = "".join('<div class="card">%s<h2>%s</h2><p>%s</p></div>'
                        % (_finding_label(findings[c["finding"]]), rich(c["headline"]), rich(c["text"]))
                        for c in chunk)
        title = "The main blockers" + (" (%d of %d)" % (n, len(pages)) if len(pages) > 1 else "")
        p.add('<div class="grid2">%s</div>' % items, "Key risks", title, "Source: FINDINGS.json", group="risks")


def _chips(ids) -> str:
    return "".join('<span class="chip">%s</span>' % esc(i) for i in ids or [])


def _assessment(p: Pages, facts: dict, content: dict) -> None:
    a = content["assessment"]
    issues = "".join('<div class="card"><h2>%s</h2><p>%s</p><div style="margin-top:0.05in">%s</div></div>'
                     % (rich(i["headline"]), rich(i["text"]), _chips(i.get("findings"))) for i in a["issues"])
    strengths = "".join("<li><span>%s</span></li>" % rich(s) for s in a["strengths"])
    body = ('<div class="row assess"><div class="col"><h3>Structural issues</h3>%s</div>'
            '<div class="col"><h3>Worth keeping</h3><ul class="checks">%s</ul>'
            '<div class="band">Takeaway: %s</div></div></div>' % (issues, strengths, rich(a["takeaway"])))
    p.add(body, "Key risks", "Structural issues and strengths", "Sources: FINDINGS.json, AUDIT_REPORT.md",
          group="risks")


def _maturity(value) -> str:
    if isinstance(value, int):
        return "".join('<i class="%s"></i>' % ("on" if i < value else "") for i in range(4))
    return '<span class="muted">%s</span>' % ("n/a" if value == "Not applicable" else "not verified")


def _domains(p: Pages, facts: dict, content: dict) -> None:
    comments = content.get("domains", {})
    rows = ['<div class="dom head"><div class="name">Domain</div><div class="mat">Maturity</div>'
            '<div class="bar" style="height:auto">Check outcomes</div><div class="cnt">Findings</div>'
            '<div class="com">Comment</div></div>']
    for d in facts["domains"]:
        total = d["total"] or 1
        bar = "".join('<span class="o-%s" style="width:%.2f%%"></span>' % (o, 100.0 * d["counts"].get(o, 0) / total)
                      for o in BAR_ORDER if d["counts"].get(o))
        rows.append('<div class="dom%s"><div class="name">%s</div><div class="mat">%s</div><div class="bar">%s</div>'
                    '<div class="cnt">%s</div><div class="com">%s</div></div>'
                    % ("" if d["applicable"] else " na", esc(d["name"]), _maturity(d["maturity"]), bar,
                       d["findings"] or "–", rich(comments.get(d["id"], "" if d["applicable"] else "Not applicable"))))
    legend = "".join('<span><span class="sw o-%s"></span>%s</span>' % (o, OUTCOME_LABELS[o]) for o in BAR_ORDER)
    body = "%s<div class=\"legend\">%s</div>" % ("".join(rows), legend)
    p.add(body, "Coverage", "Coverage by domain",
          "Source: AUDIT_COVERAGE.json · maturity 0–4 per methodology §8.2, no overall score", group="coverage")


def _security(p: Pages, facts: dict, content: dict) -> None:
    if not facts["owasp"]:
        return
    tiles = "".join('<div class="tile"><div class="id">%s</div><div class="nm">%s</div>'
                    '<span class="oc o-%s">%s</span><div class="fx">%s</div></div>'
                    % (esc(o["id"].split(":")[0]), esc(o["name"]), esc(o["outcome"]), esc(OUTCOME_LABELS[o["outcome"]]),
                       esc(", ".join(o["findings"]))) for o in facts["owasp"])
    cwe = facts["cwe"]
    parts = ", ".join("%d %s" % (n, "failing" if o == "verified_fail" else OUTCOME_LABELS[o].lower())
                      for o, n in cwe["by_outcome"].items() if n)
    failing = "; ".join("%s %s (%s)" % (c["id"], c["name"], ", ".join(c["findings"])) for c in cwe["failing"][:4])
    cwe_line = "<p class=\"small\" style=\"margin-top:0.14in\"><b>CWE Top 25:</b> %s.%s</p>" % (
        esc(parts), (" Failing: " + rich(failing) + ".") if failing else "")
    band = '<div class="band">%s</div>' % rich(content["security_takeaway"]) if content.get("security_takeaway") else ""
    p.add(tiles and '<div class="tiles">%s</div>%s%s' % (tiles, cwe_line, band), "Coverage · security standards",
          "OWASP Top 10:2025 and CWE Top 25", "Source: AUDIT_COVERAGE.json standards outcomes", group="coverage")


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
    p.add('<div class="flow">%s</div>%s' % ("".join(steps), band), "Coverage · critical workflows",
          "How the critical workflows hold up", "Source: AUDIT_COVERAGE.json workflows", group="coverage")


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
    steps = "".join('<div class="step"><div class="dot">%02d</div><div class="t">%s</div><div class="d">%s</div>'
                    '<div style="margin-top:0.05in">%s</div></div>'
                    % (i, rich(s["title"]), rich(s["text"]), _chips(s.get("findings", [])[:3]))
                    for i, s in enumerate(r["steps"], 1))
    band = '<div class="band">%s</div>' % rich(r["note"]) if r.get("note") else ""
    p.add('<div class="flow">%s</div>%s' % (steps, band), "Recommendation", r["headline"],
          "Sources: FINDINGS.json, REMEDIATION_PLAN.md", group="plan")


def _plan(p: Pages, facts: dict) -> None:
    cols = [("Now", "P0: blocks the goal", ("P0",)), ("Next", "P1: fix in the next cycle", ("P1",)),
            ("Later", "P2–P3: planned improvements", ("P2", "P3"))]
    order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, "Info": 4}
    html_cols = []
    for title, sub, prios in cols:
        group = sorted([f for f in facts["findings"] if f.get("priority") in prios],
                       key=lambda f: (f.get("priority"), order.get(f["severity"], 9), f["id"]))
        items = "".join('<li><span class="sev sev-%s"></span><span class="ref">%s</span> %s <span class="muted">· %s</span></li>'
                        % (esc(f["severity"]), esc(f["id"]), esc(f["title"]), esc(f.get("effort", "Unknown")))
                        for f in group[:PLAN_ROWS])
        more = ('<p class="more">+%d more in REMEDIATION_PLAN.md</p>' % (len(group) - PLAN_ROWS)
                if len(group) > PLAN_ROWS else "")
        empty = "" if group else '<p class="muted small">None.</p>'
        html_cols.append('<div class="col card"><h2>%s</h2><p class="small" style="margin-bottom:0.1in">%s</p><ul>%s</ul>%s%s</div>'
                         % (title, esc(sub), items, more, empty))
    p.add('<div class="row prio">%s</div>' % "".join(html_cols), "Recommendation", "Remediation by priority",
          "Source: FINDINGS.json priorities and effort · full plan in REMEDIATION_PLAN.md", group="plan")


def _next_steps(p: Pages, content: dict) -> None:
    n = content["next_steps"]
    actions = '<h3>Next steps</h3><ul class="numbered">%s</ul>' % "".join("<li><span>%s</span></li>" % rich(a)
                                                                         for a in n["actions"])
    if n.get("decisions"):
        left = '<h3>Open decisions</h3><ul class="questions">%s</ul>' % "".join("<li><span>%s</span></li>" % rich(d)
                                                                                for d in n["decisions"])
        body = '<div class="row"><div class="col">%s</div><div class="col">%s</div></div>' % (left, actions)
    else:
        body = actions
    if n.get("closing"):
        body += '<div class="band">%s</div>' % rich(n["closing"])
    p.add(body, "Recommendation", "Next steps", "Sources: AUDIT_REPORT.md open questions, REMEDIATION_PLAN.md",
          group="plan")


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


def build_pages(facts: dict, content: dict) -> Pages:
    name = content.get("project_name") or facts["project_name"]
    p = Pages()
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
    p.items = [(a, fl, h.replace("{{TOC}}", _toc_html(p)) if a == toc_anchor else h) for a, fl, h in p.items]
    return p


def build_html(facts: dict, content: dict) -> tuple:
    """(html text, list of (anchor, flowing))."""
    p = build_pages(facts, content)
    name = content.get("project_name") or facts["project_name"]
    css = (ASSETS_DIR / "report.css").read_text(encoding="utf-8")
    doc = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>%s</title>'
           '<meta name="author" content="WebStoating"><meta name="description" content="%s">'
           '<meta name="generator" content="software-project-audit report skill">'
           '<style>%s</style></head><body>%s</body></html>'
           % (esc(content["cover"]["title"]), esc("Software project audit summary: " + name), css,
              "".join(h for _, _, h in p.items)))
    return doc, [(a, fl) for a, fl, _ in p.items]
