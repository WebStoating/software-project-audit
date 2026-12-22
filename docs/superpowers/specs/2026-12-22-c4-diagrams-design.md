# C4 diagrams in the audit skill — design

Date: 2026-12-22. Status: draft for approval.

## Intent

Add C4 diagrams (System Context, Container, Component, Code) to the audit skill so that:

1. the architecture review in an audit is backed by a real diagram, not only prose in `architecture.md`;
2. a developer can use them to learn an unfamiliar system;
3. the diagrams later guide refactoring, so every element must point back to the code it came from.

## Goals

- One new subcommand in `audit.py`: `c4`.
- System Context needs no input: it always covers the whole system, its people and its external systems.
- Container, Component and Code each draw one area the user picks. The agent asks the user which area before drawing:
  - Container: which system (or the whole system, if there is only one).
  - Component: which container.
  - Code: the user gives where to look (a module, package, folder or file path).
- Output is Mermaid C4 (`C4Context`, `C4Container`, `C4Component`; the code level uses a Mermaid `classDiagram`, because Mermaid has no C4 code-level diagram type).
- Every element and relationship carries evidence (file paths, optionally with a line) and an `inferred` flag. Inferred elements are visibly marked in the diagram.
- Works inside an audit and on its own, with no audit run needed first.

## Non-goals

- No automatic inference of architecture by the script. Architecture mapping stays the agent's job (methodology §6 excludes dependency-cruiser deliberately); the script validates and renders.
- No PlantUML, Structurizr or image rendering. No new Docker image or tool pin.
- No diagrams in the report skill's PDF in this change (possible later, separately).
- No styling or theming of the Mermaid output beyond what C4 notation needs.

## Anti-goals

- A diagram that looks confident but cannot be traced to code. An element with no evidence that is not flagged `inferred` is a validation error.
- Drawing documentation (README diagrams) as fact. Documented-but-not-found elements are `inferred` with the doc path as evidence.
- Writing anywhere outside `<project>/audit/`.

## Constraints (from AGENTS.md)

- Python ≥3.9, stdlib only, no `match`, no `shell=True`.
- Writes only under `<project>/audit/`.
- `SKILL.md` and references stay agent-neutral ("ask the user"), body under 500 lines.
- No hard-coded check IDs.
- TDD; conventional commits; version bump of all four manifests/SKILL.md files in the release commit.

## Approaches considered

- **A — `c4` subcommand in `audit.py` (chosen).** The agent writes a JSON model per diagram, and the script validates it and emits Mermaid. It is testable, adds no tooling and keeps evidence links. The cost is one new schema.
- **B — separate third skill.** This is easier to find outside an audit, but it means a third skill to package and version, and duplicated path and boundary code.
- **C — agent writes Mermaid directly.** This is the cheapest, but nothing is checked, the output differs between runs and there are no evidence links. That undermines the refactoring use.

The user picked A.

## Design

### CLI

```
audit.py c4 --project <p> --level context
audit.py c4 --project <p> --level container|component|code --scope <name>
```

- `--level context` rejects `--scope` (exit 2).
- The other levels require `--scope` (exit 2 without it). `--scope` is a free-text label the user chose (system name, container name, or a code path); the script slugifies it for file names.
- The command reads the model at `audit/diagrams/model/<level>[-<slug>].json`, validates it, and writes `audit/diagrams/c4-<level>[-<slug>].md` (a heading, a short legend line about inferred elements, the Mermaid block, then an evidence table: element → paths).
- Exit 0 means written. Exit 1 means the model is invalid: one error per line, and nothing written. Exit 2 means usage error or missing model file.
- `c4 --list` prints the existing models and diagrams (helps the agent offer the user choices of area).

### Model (new `assets/c4-model.schema.json`, checked with existing `jsonschema_lite`)

```json
{
  "level": "component",
  "scope": "api",
  "title": "API service — components",
  "elements": [
    {"id": "auth", "kind": "component", "name": "Auth module", "technology": "FastAPI router",
     "description": "Login, sessions", "evidence": ["src/api/auth.py:12"], "inferred": false,
     "external": false, "parent": "api"}
  ],
  "relationships": [
    {"from": "auth", "to": "db", "label": "reads users", "technology": "SQLAlchemy",
     "evidence": ["src/api/auth.py:40"], "inferred": false}
  ]
}
```

- `kind` per level:
  - context: `person`, `system`;
  - container: `person`, `system`, `container`, `container_db`, `container_queue`;
  - component: `person`, `system`, `container`, `container_db`, `container_queue`, `component`, `component_db` (elements outside the scoped container are drawn so the component's outside dependencies show);
  - code: `class`, `function`, `module`, plus `external` for a referenced type outside the scope.
- `external: true` renders as the `_Ext` variant.
- `parent` groups elements into a `System_Boundary` / `Container_Boundary`.
- Script-side checks beyond the schema:
  - ids are unique and relationships reference existing ids;
  - `kind` is allowed for the level;
  - every evidence path exists in the project (the line number is not checked);
  - non-inferred items have at least one evidence entry;
  - the model's `level` and `scope` match the CLI flags;
  - no path escapes the project.

### Rendering (new `auditlib/c4.py`)

- Pure functions: `load_model`, `validate_model(model, project) -> list[str]`, `to_mermaid(model) -> str`, `render_file(model) -> str`.
- Inferred elements get `(inferred)` appended to their label. Mermaid C4 offers no reliable per-element dashed style across renderers, so the label is the marker.
- Escaping: quotes and newlines in names/descriptions are sanitised so the Mermaid parses.

### Where it fits in the audit

- **SKILL.md Step 2 (Discover):** after building the architecture map, the agent writes the context model and runs `c4 --level context`. This is a required part of every audit.
- **After Step 2, optional:** the agent offers the deeper levels. It asks the user which area, offering the containers and components it found as choices; for Code it asks the user where to look. With no answer, it skips them.
- **Diagrams are part of the audit (user's decision).** They belong to one audit run and are archived with it:
  - A new audit's `discover` moves all of `audit/`, including `diagrams/`, into `audit/history/` as it does today. Nothing carries over.
  - Drawing a diagram after the report was rendered reopens the audit. The report skill's status check already treats a newer file under `audit/` as "in progress"; this is intended, and `status.py` is not changed. SKILL.md tells the agent to re-run `render` after drawing any diagram, so the report links stay current and the PDF can be built again.
  - Diagram-only use (the user wants a diagram and no full audit): a short SKILL.md section. The agent maps only what that level needs, writes the model and runs `c4`. It does not run `discover`. The agent tells the user these diagrams are archived when the next audit starts.
- **Report:** `render` embeds `audit/diagrams/c4-context.md`'s Mermaid block in section 3 Architecture Overview via a new template placeholder, and lists any other diagrams as links.
- **Validate (my calls):**
  - `discover` records `skill_version` in `audit/raw/inventory.json`.
  - The context diagram is required only when inventory has `skill_version` (audits from this release on). Older audits keep passing, so this is not a breaking change.
  - It is not required when D01 Architecture is out of scope or `not_reviewed` in coverage.
  - When present, every diagram's model is re-validated with `c4.validate_model`, and the `.md` must equal a fresh render of its model, so hand-edited or stale diagrams fail.
- **Methodology:**
  - Phase 2 step 7 becomes "Build a C4 System Context diagram (and, on request, deeper levels). Mark inferred components as inferred."
  - Add the diagrams to the deliverables list in §10.
  - No new check IDs.
- **Reference:** a new `references/c4-diagrams.md` (one level deep from SKILL.md) that explains:
  - what belongs at each level, with examples for Python and JS/TS (deployables to containers, packages to components, classes to code);
  - the model format;
  - how to ask the user for the area.

### Tests

- `tests/test_c4.py`:
  - schema and validation errors (bad kind for the level, dangling relationship, missing evidence, evidence path missing, path escape, scope mismatch);
  - Mermaid output snapshots per level;
  - escaping.
- CLI tests: `--scope` rules, exit codes, write location, and that nothing is written outside `audit/`.
- `test_render.py`: the context diagram is embedded; missing context → validate error.
- `test_skill_md.py` already enforces agent neutrality and line limits.

## Calls I made (check these)

- Code level uses `classDiagram` (Mermaid has no C4 code diagram).
- The context diagram is mandatory in new audits and enforced by `validate`, except when D01 is out of scope or not reviewed; older audits are exempt (detected by `skill_version` missing from inventory). The deeper levels are optional.
- `validate` re-checks every diagram's model and that the `.md` matches it.
- Component and code levels may show outside elements (people, systems, other containers, external types).
- Evidence existence is checked for paths, not line numbers.
- The PDF report is untouched in this change.

## Left to the builder

- Exact slug rules and Markdown layout of the evidence table.
- Internal function boundaries within `auditlib/c4.py`.
