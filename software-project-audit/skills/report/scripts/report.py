#!/usr/bin/env python3
"""software-project-audit report CLI: status | facts | build."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

SUBCOMMANDS = ["status", "facts", "build"]
NOT_FINISHED = ("The audit is not finished (%s). Finish it with the audit skill, then create the report.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="report.py", description="Branded PDF summary of a finished audit.")
    sub = parser.add_subparsers(dest="command", required=True)
    helps = {"status": "check that the audit in <project>/audit/ is finished and valid",
             "facts": "write audit/raw/report/facts.json: the numbers the report shows",
             "build": "validate audit/raw/report/content.json and write audit/AUDIT_REPORT.pdf"}
    for name in SUBCOMMANDS:
        p = sub.add_parser(name, help=helps[name])
        p.add_argument("--project", type=Path, default=Path.cwd(), help="audited project (default: cwd)")
    return parser


def _require_complete(project: Path, quiet: bool = False) -> bool:
    from reportlib.status import audit_status

    st = audit_status(project)
    if st.complete:
        if not quiet:
            print("Audit complete: %s" % (project / "audit"))
        return True
    print(NOT_FINISHED % st.state.replace("_", " "))
    for reason in st.reasons:
        print("  - %s" % reason)
    return False


def cmd_status(project: Path) -> int:
    return 0 if _require_complete(project) else 1


def _no_links(project: Path) -> bool:
    from reportlib.build import linked_paths

    errors = linked_paths(project)
    for error in errors:
        print(error)
    return not errors


def cmd_facts(project: Path) -> int:
    from reportlib.build import write_facts

    if not _require_complete(project, quiet=True) or not _no_links(project):
        return 1
    print("Wrote %s" % write_facts(project))
    return 0


def cmd_build(project: Path) -> int:
    from reportlib import docker
    from reportlib.build import prepare, remove_pdf, render_pdf

    if not _require_complete(project, quiet=True) or not _no_links(project):
        return 1
    # From here on, every failure leaves no AUDIT_REPORT.pdf rather than one from an earlier build.
    remove_pdf(project)
    work, sections, errors = prepare(project)
    if errors:
        print("\n".join("content: %s" % e for e in errors))
        return 1
    print("Wrote %s" % (work / "report.html"))
    if not docker.docker_available():
        print("build: Docker is not running or not reachable. fix: start Docker Desktop (or the docker "
              "daemon), or grant this agent permission to use Docker, then rerun build.", file=sys.stderr)
        return 2
    pdf, errors, sheets = render_pdf(project, work, sections)
    if errors:
        print("\n".join(errors))
        return 1 if sheets else 2
    print("Previews: %s" % (work / "pages"))
    print("Wrote %s (%d pages)" % (pdf, len(sheets)))
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    project = args.project.resolve()
    if not project.is_dir():
        print("%s: not a directory: %s" % (args.command, project), file=sys.stderr)
        return 2
    return {"status": cmd_status, "facts": cmd_facts, "build": cmd_build}[args.command](project)


if __name__ == "__main__":
    sys.exit(main())
