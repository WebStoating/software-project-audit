"""Build audit/AUDIT_REPORT.pdf from the finished audit and audit/raw/report/content.json."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import ASSETS_DIR, docker
from .content import check_content, load_content
from .facts import load_facts
from .html import build_html

PDF_NAME = "AUDIT_REPORT.pdf"


def work_dir(project: Path) -> Path:
    return Path(project) / "audit" / "raw" / "report"


def write_facts(project: Path) -> Path:
    out = work_dir(project)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "facts.json"
    path.write_text(json.dumps(load_facts(project), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def overflowing(sheets: list, sections: list) -> list:
    """Anchors of single-page sections whose content spilled onto another sheet."""
    flowing = dict(sections)
    spilled, current = [], None
    for sheet in sheets:
        if sheet["anchors"]:
            current = sheet["anchors"][-1]
        elif current is not None and not flowing.get(current, False) and current not in spilled:
            spilled.append(current)
    return spilled


def prepare(project: Path) -> tuple:
    """Validate content and write report.html + assets. Returns (work dir, sections, errors)."""
    project = Path(project).resolve()
    facts = load_facts(project)
    work = work_dir(project)
    content, errors = load_content(work / "content.json")
    if content is not None:
        errors = check_content(content, facts)
    if errors:
        return work, [], errors
    html_text, sections = build_html(facts, content)
    work.mkdir(parents=True, exist_ok=True)
    assets = work / "assets"
    assets.mkdir(exist_ok=True)
    for name in ("logo.png", "logo-white.png"):
        shutil.copyfile(ASSETS_DIR / "brand" / name, assets / name)
    (work / "report.html").write_text(html_text, encoding="utf-8")
    (work / "facts.json").write_text(json.dumps(facts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return work, sections, []


def make_writable(work: Path) -> None:
    """The renderer runs as uid 10001; it writes report.pdf and pages/ into the work folder."""
    for p in [work, work / "pages"]:
        p.mkdir(exist_ok=True)
        try:
            p.chmod(0o777)
        except OSError:
            pass


def render_pdf(project: Path, work: Path, sections: list) -> tuple:
    """(pdf path or None, errors, pages info)."""
    built = docker.build_image()
    if built.exit_code != 0:
        return None, ["report image could not be built: %s" % (built.stderr.strip()[-800:] or "timed out")], []
    make_writable(work)
    for stale in (work / "report.pdf",):
        if stale.exists():
            stale.unlink()
    r = docker.render(work)
    if r.exit_code != 0:
        return None, ["PDF rendering failed: %s" % (r.stderr.strip()[-800:] or "timed out")], []
    try:
        sheets = json.loads(r.stdout.strip().splitlines()[-1])["pages"]
    except (ValueError, IndexError, KeyError):
        return None, ["PDF renderer returned no page list: %s" % r.stdout[-300:]], []
    spilled = overflowing(sheets, sections)
    if spilled:
        return None, ["page %s is too long and spilled onto a second sheet: shorten the text on it "
                      "(see audit/raw/report/pages/)" % a.replace("page-", "") for a in spilled], sheets
    pdf = Path(project) / "audit" / PDF_NAME
    shutil.copyfile(work / "report.pdf", pdf)
    return pdf, [], sheets
