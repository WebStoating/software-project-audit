#!/usr/bin/env python3
"""architecture-diagrams skill CLI: draw, list and check C4 and data diagrams under <project>/audit/diagrams/."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

SUBCOMMANDS = ["draw", "list", "check"]
LEVELS = ["context", "container", "component", "code", "data"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="diagrams.py", description="Draw C4 and data diagrams from models in audit/diagrams/model/.")
    sub = parser.add_subparsers(dest="command", required=True)
    helps = {"draw": "validate one model and write its Mermaid diagram",
             "list": "list the diagram models and whether each is drawn",
             "check": "check every model and that each diagram matches its model"}
    for name in SUBCOMMANDS:
        p = sub.add_parser(name, help=helps[name])
        p.add_argument("--project", type=Path, default=Path.cwd(), help="project folder (default: cwd)")
        if name == "draw":
            p.add_argument("--level", choices=LEVELS, default=None, help="C4 level, or data for ER diagrams and the data dictionary")
            p.add_argument("--scope", default=None,
                           help="area the user chose (system, container, code path, or one data store); not for --level context")
    return parser


def cmd_draw(args) -> int:
    from diagramslib import files
    from diagramslib.model import diagram_name

    if args.level is None:
        print("draw: give --level (%s)" % ", ".join(LEVELS), file=sys.stderr)
        return 2
    if args.level == "context" and args.scope is not None:
        print("draw: --level context covers the whole system and takes no --scope", file=sys.stderr)
        return 2
    if args.level not in ("context", "data") and args.scope is None:
        print("draw: --level %s needs --scope: ask the user which area to draw" % args.level, file=sys.stderr)
        return 2
    try:
        errors = files.draw(args.project, args.level, args.scope)
    except files.DiagramError as e:
        print("draw: %s" % e, file=sys.stderr)
        return 2
    if errors:
        print("\n".join(errors))
        return 1
    print("Wrote %s" % files.diagram_path(args.project, diagram_name(args.level, args.scope)))
    return 0


def cmd_list(project: Path) -> int:
    from diagramslib import files

    lines = files.list_diagrams(project)
    print("\n".join(lines) if lines else "No diagram models in audit/diagrams/model/.")
    return 0


def cmd_check(project: Path) -> int:
    from diagramslib import files

    errors = files.check_diagrams(project)
    if errors:
        print("\n".join(errors))
        return 1
    print("OK")
    return 0


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if not args.project.is_dir():
        print("%s: not a directory: %s" % (args.command, args.project), file=sys.stderr)
        return 2
    if args.command == "draw":
        return cmd_draw(args)
    if args.command == "list":
        return cmd_list(args.project)
    return cmd_check(args.project)


if __name__ == "__main__":
    sys.exit(main())
