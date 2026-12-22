# C4 diagrams skill: design

Date: 2026-12-22. Status: revised and awaiting approval.

Revision: the first version put C4 inside the audit skill. The user has since decided:
- C4 gets one dedicated skill, `c4`, covering all four levels;
- that skill is fully separate from the audit;
- its diagrams stay in `audit/diagrams/`.

## Intent

Draw C4 diagrams (System Context, Container, Component, Code) of the project in the current working directory, so the user can do three things:
- review its architecture;
- learn an unfamiliar system;
- later plan refactoring.

Every element must point back to the code it came from.

## Goals

- **A third skill in the plugin:** `software-project-audit/skills/c4/`, invoked as `software-project-audit:c4`.
- **Areas the user chooses:**
  - System Context needs no input; it always covers the whole system.
  - Container, Component and Code each draw one area the user chooses. The agent asks before drawing:
    - Container: which system;
    - Component: which container;
    - Code: where to look (a folder, module or file).
  - The agent never chooses an area for the user.
- **Mermaid output:**
  - C4Context, C4Container and C4Component for the first three levels;
  - a Mermaid `classDiagram` for the Code level, because Mermaid has no C4 code diagram.
- **Evidence:** every element and relationship carries evidence (project-relative paths, optionally with `:LINE` or `:START-END`) or is marked `inferred`.
- **A lifecycle of their own:** the diagrams live in `audit/diagrams/` but outside the audit's lifecycle:
  - a new audit leaves them in place;
  - the PDF report skill ignores them.

## Non-goals

- The audit does not draw, require, validate or embed diagrams. The audit skill goes back to what it was before this work.
- The script does not infer the architecture: the agent maps it, and the script validates and renders.
- No PlantUML or Structurizr, no images, no Docker, and no diagrams in the PDF.

## Anti-goals

- A diagram that looks confident but cannot be traced to code.
- Treating documentation as fact.
- Writing outside `<project>/audit/`.
- Mermaid output that the parser rejects.

## Approaches considered

- **A: a `c4` subcommand in `audit.py`.** Built first, then replaced at the user's request.
- **B: a dedicated skill (chosen).** One skill for all four levels, separate from the audit.
- **B': four skills, one per level.** Rejected by the user: it means four packages for one shared model and script.
- **C: the agent writes Mermaid directly, with no script.** Rejected: nothing checks the output, and the evidence trail is lost.

## Design

### The c4 skill

```
skills/c4/
├── SKILL.md                     # name: c4; metadata.version equals the plugin version
├── scripts/c4.py                # CLI: draw | list | check
├── scripts/c4lib/               # model (validate + render), files, jsonschema_lite copy
├── references/c4-diagrams.md    # levels, what to ask, mapping code to C4, model format, evidence rules
└── assets/c4-model.schema.json
```

- The code comes from the audit skill's `auditlib/c4.py`, including the fixes from the final review: no relationships to boundaries, cleaned-up titles and labels, and prefixed code-level ids.
- Skills are self-contained. The c4 skill therefore carries its own copy of `jsonschema_lite` and a small `md_table`, the same way the report skill has its own copy today.
- CLI (exit code 2 for a usage error, 1 for a model error, 0 on success):
  - `c4.py draw --project P --level context`
  - `c4.py draw --project P --level container|component|code --scope "<area>"`
  - `c4.py list --project P`: each model, and whether it is drawn.
  - `c4.py check --project P`: every model is valid, and every `c4-*.md` matches its model. It reports stale, orphaned or missing diagrams, and replaces the checks that were in the audit's `validate`.
- File layout is unchanged:
  - models in `audit/diagrams/model/<name>.json`;
  - diagrams in `audit/diagrams/c4-<name>.md`;
  - `<name>` is `context` or `<level>-<slug>`.
- **SKILL.md workflow:**
  1. Ask which level, unless the request says it.
  2. For levels below context, ask which area.
  3. Read the code.
  4. Write the model.
  5. Run `draw` and fix the model until it exits 0.
  6. Run `check`.
  7. Tell the user where the file is.

### Changes outside the new skill

- **Audit skill:** remove the following, so it returns to the 1.1.2 behaviour:
  - the `c4` subcommand;
  - the diagram checks in `validate`;
  - `{{c4_diagrams}}` and the render block;
  - the `skill_version` field in the inventory;
  - the SKILL.md Step 2 items and the reference index lines;
  - the methodology wording.

  Then add one change: `AuditPaths.rotate` leaves `audit/diagrams/` in place, just as it leaves `history/`.
- **Report skill:** `status.py` ignores `audit/diagrams/` when it looks for files that changed after the report, and when it decides whether an audit exists at all.
- **AGENTS.md:** the plugin now has three skills, and the layout shows `skills/c4/`. The version rule covers all three `SKILL.md` files, a `skills-ref validate` line is added for c4, and `c4` becomes a commit scope. The safety boundary rule stays as it is: c4 writes only `audit/diagrams/`.
- **README:** a short section on the c4 skill.
- **Plugin tests:** the expected skills list becomes `audit`, `c4`, `report`.
- **Version:** 1.2.0 for both manifests and all three `SKILL.md` files.

### Tests

- Move `tests/test_c4.py` to the new skill's modules and CLI. Turn the `validate` stale and orphan tests into `check` tests.
- Remove the audit-side tests for the c4 subcommand, `validate`, `render` and `skill_version`, and revert the e2e change.
- New tests:
  - `rotate` keeps `audit/diagrams/`;
  - the report status ignores a newer diagram, and a project with only `audit/diagrams/` counts as "no audit";
  - the c4 SKILL.md is agent-neutral, under 500 lines, and its links resolve;
  - `skills-ref validate` passes for c4.

## Calls I made (check these)

- **CLI shape:** `c4.py` has `draw`, `list` and `check` subcommands. `check` replaces the stale-diagram detection that used to run in the audit's `validate`.
- **Skill independence:** the c4 skill copies `jsonschema_lite` instead of importing from the audit skill.
- **What stays:** the Mermaid fixes and evidence rules are kept exactly as reviewed.
