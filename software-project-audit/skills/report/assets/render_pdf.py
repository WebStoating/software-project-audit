"""Runs inside the pinned report image (not on the host): /work/report.html -> /work/report.pdf + page previews.

Prints one JSON object on stdout: {"pages": [{"page": 1, "anchors": ["page-01"]}, ...]}. The host uses the
anchors to detect a page whose content spilled onto an extra sheet (a sheet with no page-NN anchor).
"""
import json
import sys
from pathlib import Path

import pypdfium2
from weasyprint import HTML

WORK = Path("/work")


def main() -> int:
    doc = HTML(filename=str(WORK / "report.html"), base_url=str(WORK)).render()
    pages = []
    for i, page in enumerate(doc.pages, 1):
        pages.append({"page": i, "anchors": sorted(a for a in page.anchors if a.startswith("page-"))})
    doc.write_pdf(str(WORK / "report.pdf"))
    previews = WORK / "pages"
    previews.mkdir(exist_ok=True)
    for old in previews.glob("*.png"):
        old.unlink()
    pdf = pypdfium2.PdfDocument(str(WORK / "report.pdf"))
    for i in range(len(pdf)):
        pdf[i].render(scale=1.5).to_pil().save(str(previews / ("page-%02d.png" % (i + 1))))
    json.dump({"pages": pages}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
