# Architecture diagrams (C4 + data) and data checks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rename the `c4` skill to `architecture-diagrams`, add a `data` level that draws ER diagrams and a data dictionary for every data store found in code, and add DATA-16 to DATA-19 to the audit methodology.

**Architecture:** The rename is a `git mv` plus reference updates. The data level reuses the C4 pipeline: the agent writes `audit/diagrams/model/data*.json`, and `diagramslib/datamodel.py` validates it against `assets/data-model.schema.json` and the project, then renders `audit/diagrams/data*.md`. `diagramslib/files.py` dispatches on the level. The audit side is text: methodology rows and checklist sections.

**Tech Stack:** Python 3.9+ stdlib only, pytest via `uv`, Mermaid `erDiagram` and `flowchart`.

**Spec:** `docs/superpowers/specs/2026-12-26-architecture-diagrams-data-design.md`

## Global Constraints

- Python ≥3.9, stdlib only, no `match`, no `shell=True` (AGENTS.md hard rules); `tests/test_diagrams_skill.py::test_scripts_are_stdlib_only_without_shell_or_match` enforces it.
- Writes only under `<project>/audit/diagrams/`. Evidence may not point outside the project or into `audit/`.
- SKILL.md frontmatter `name` = folder name `architecture-diagrams`; description ≤1024 chars; compatibility ≤500; body <500 lines; no agent-specific tool names (`FORBIDDEN_TOOL_NAMES` in `tests/helpers.py`).
- Version `2.0.0` in `software-project-audit/plugin.json`, `software-project-audit/.claude-plugin/plugin.json` and the `metadata.version` of all three SKILL.md files.
- C4 output paths and content unchanged: `audit/diagrams/model/<name>.json`, `audit/diagrams/c4-<name>.md`.
- The audit skill's SKILL.md and references never mention `c4` or `architecture-diagrams`.
- Conventional Commits, no `Co-Authored-By` or AI-attribution lines; commit scope for this skill is `diagrams`.
- No secret values or sample row data in any model, diagram or test data.
- Leave `docs/superpowers/specs/*` and `docs/superpowers/plans/*` from earlier work untouched.

## Review Focus

1. Entity, field and type names Mermaid can't parse (spaces, `end`/`style`, `decimal(18,2)`, `Map<String, Object>`, `string[]`, leading digits): they must render as valid tokens while the dictionary shows the original text. Tested in Task 3.
2. A store found in code with no entities mapped yet: the section says so and emits no empty Mermaid block. Tested in Task 3.
3. Graph self-relationships and two relationship types between the same pair of labels: both edges are drawn. Tested in Task 3.
4. `|`, newlines and `"` in descriptions: escaped in tables, and flattened and single-quoted in Mermaid. Tested in Task 3.
5. Key-value key patterns with hash fields: listed in the key table and given their own field table. Tested in Task 3.

---

### Task 1: Rename `c4` to `architecture-diagrams`

**Files:**
- Move: `software-project-audit/skills/c4/` → `software-project-audit/skills/architecture-diagrams/`
- Move: `scripts/c4.py` → `scripts/diagrams.py`; `scripts/c4lib/` → `scripts/diagramslib/`
- Move: `tests/test_c4_scripts.py` → `tests/test_diagrams_scripts.py`; `tests/test_c4_skill.py` → `tests/test_diagrams_skill.py`
- Modify: `pyproject.toml` (`pythonpath`), `tests/test_plugin_package.py:42`, `tests/test_skill_md.py:159-164`, `AGENTS.md`, `README.md`, `software-project-audit/skills/report/scripts/reportlib/status.py:23` (comment), `software-project-audit/skills/audit/scripts/auditlib/paths.py:10` (comment), `assets/c4-model.schema.json` (`description` says "audit.py c4"; make it "diagrams.py")

**Interfaces:**
- Produces: package `diagramslib` (modules `model`, `files`, `jsonschema_lite`, `SKILL_ROOT`), CLI module `diagrams` with `main(argv) -> int`, `SUBCOMMANDS`, `LEVELS`; exception `files.DiagramError` (renamed from `C4Error`).

- [ ] **Step 1: Update the tests first.** Do the `git mv` of the two test files, then:
  - imports become `from diagramslib import model as c4`, `import diagrams as cli` and `from diagramslib import files as c4files`;
  - `C4_DIR = PLUGIN_DIR / "skills" / "architecture-diagrams"`, and assert `fm["name"] == "architecture-diagrams"`;
  - `test_skill_md_mentions_every_subcommand` asserts `"diagrams.py %s" % name`;
  - the stdlib test scans `diagrams.py` plus `diagramslib/*.py` and allows the top-level import `diagramslib`;
  - `test_plugin_package.py` expects `["architecture-diagrams", "audit", "report"]`;
  - `test_audit_skill_has_no_c4` also asserts `"architecture-diagrams"` does not appear.

  Add `test_messages_name_diagrams_py` to `tests/test_diagrams_scripts.py`. With a model but no diagram, `files.check_diagrams(project)` must return an error containing `"run diagrams.py draw"`, and `cli.build_parser().prog == "diagrams.py"`.

- [ ] **Step 2: Run** `uv run pytest tests/test_diagrams_scripts.py tests/test_diagrams_skill.py tests/test_plugin_package.py tests/test_skill_md.py -q`. Expected: collection or import errors (`No module named 'diagramslib'`).

- [ ] **Step 3: Implement.**
  - `git mv` the skill folder, the script and the library.
  - Update `pyproject.toml` `pythonpath` to `software-project-audit/skills/architecture-diagrams/scripts`.
  - In the code:
    - `diagrams.py`: `from diagramslib import …`, `prog="diagrams.py"`;
    - `diagramslib/__init__.py`: docstring "architecture-diagrams skill";
    - `files.py`: rename `C4Error` → `DiagramError`, and change the messages "run c4.py draw" → "run diagrams.py draw".
  - SKILL.md: `name: architecture-diagrams`, the heading "Architecture diagrams", every `c4.py` → `diagrams.py`, and the reference index updated. The description's first sentence becomes "Draw architecture diagrams of the current project … as Mermaid: the four C4 levels …". The data level arrives in Task 4.
  - AGENTS.md:
    - intro: three skills, `architecture-diagrams` draws C4 diagrams;
    - Read-first row, layout tree and commands use `skills/architecture-diagrams` and `diagrams.py`;
    - the hard rules list `architecture-diagrams` in the name rule and the safety boundary ("The architecture-diagrams skill writes only `audit/diagrams/`");
    - commit scope `c4` → `diagrams` ("the architecture-diagrams skill").
  - README.md: the usage paragraph (`/software-project-audit:architecture-diagrams`) and the layout row.

- [ ] **Step 4: Run** `uv run pytest -m "not docker and not hostrun" -q`. Expected: all pass. Also run `grep -rn "c4\.py\|c4lib\|skills/c4\b\|software-project-audit:c4" --exclude-dir=.git --exclude-dir=docs .`, which must return nothing outside `uv.lock`.

- [ ] **Step 5: Commit**

```bash
git add -A software-project-audit tests pyproject.toml AGENTS.md README.md
git commit -m "refactor(diagrams)!: rename the c4 skill to architecture-diagrams" -m "The skill now draws data diagrams too, so a C4-only name no longer fits." -m "BREAKING CHANGE: the c4 skill is now architecture-diagrams; call software-project-audit:architecture-diagrams and scripts/diagrams.py instead of software-project-audit:c4 and scripts/c4.py. Existing audit/diagrams/ files stay valid."
```

---

### Task 2: Data model schema and validation

**Files:**
- Create: `software-project-audit/skills/architecture-diagrams/scripts/diagramslib/common.py`
- Create: `software-project-audit/skills/architecture-diagrams/scripts/diagramslib/datamodel.py`
- Create: `software-project-audit/skills/architecture-diagrams/assets/data-model.schema.json`
- Modify: `diagramslib/model.py`, which imports the moved helpers from `common` and keeps the names `md_table` and `slugify` importable from `model`.
- Test: `tests/test_data_model.py`

**Interfaces:**
- Produces in `common.py`:
  - `check_evidence(project: Path, entries: list, who: str, errors: list) -> None`, moved from `model._check_evidence` with its messages unchanged;
  - `text(s) -> str`, moved from `model._text`;
  - `md_table(headers, rows) -> str`;
  - `evidence_cell(item: dict) -> str`;
  - `slugify(scope: str) -> str`.
- Produces in `datamodel.py`:
  - `STORE_KINDS = ("relational", "document", "key_value", "graph", "search", "wide_column")`;
  - `CARDINALITIES = ("exactly_one", "zero_or_one", "zero_or_many", "one_or_many")`;
  - `validate_data_model(model: object, project: Path, scope: Optional[str]) -> list`, which returns error strings.

- [ ] **Step 1: Write the failing tests** in `tests/test_data_model.py`.

  Fixture `data_model()`. Under `project`, create `src/app.py` with 10 lines. Then:
  - **Stores:**
    - `sql` named "Shop DB": relational, "SQL Server (EF Core)", evidence `["src/app.py:1"]`;
    - `cache` named "Cache": key_value, Redis, evidence `["src/app.py:2"]`;
    - `graph` named "Graph": graph, Neo4j, inferred, no evidence.
  - **Entities:**
    - `customers` in `sql`, "Customers": fields `Id int ["PK"] nullable False` and `Email nvarchar(256) ["UK"] nullable False description "Login email"`;
    - `orders` in `sql`, "Orders": `Id int PK`, `CustomerId int FK`, `Total decimal(18,2) description "Order total"`;
    - `cart` in `cache`, name `"cart:{userId}"`, `redis_type "hash"`, `ttl "7d"`, fields `[]`;
    - `person` in `graph`, "Person": field `name string`.
  - **Relationships:**
    - `customers→orders`, `exactly_one`/`zero_or_many`, "places";
    - `person→person`, `zero_or_many`/`zero_or_many`, "FOLLOWS", fields `[{"name": "since", "type": "date"}]`, inferred.

  All non-inferred items cite `src/app.py:N`. Helper `errs(m, project, scope=None) = datamodel.validate_data_model(m, project, scope)`.

  Tests, each asserting `errs(...) == []` or that the error list contains the given substring:
  - `test_valid_data_model_has_no_errors` → `[]`
  - `test_level_must_be_data`: `level="context"` → a schema error starting `"model: "`
  - `test_scope_must_be_null_without_scope`: `scope="sql"` in the model, scope None requested → `"scope must be null"`
  - `test_scope_mismatch`: model scope `"Shop DB"`, requested `"Cache"` → `"was requested"`
  - `test_scoped_model_needs_exactly_one_store`: scope `"Shop DB"` with 3 stores → `"exactly one store"`
  - `test_duplicate_id_across_stores_and_entities`: an entity with id `sql` → `"sql: duplicate id"`
  - `test_entity_store_must_exist`: `store="nope"` → `"orders: store nope is not a store"`
  - `test_relationship_end_must_be_entity`: `to="sql"` → `"rel customers->sql: sql is not an entity"`
  - `test_redis_type_only_for_key_value`: `redis_type` on `orders` → `"orders: redis_type and ttl are only for key_value stores"` (the same message for `ttl`)
  - `test_key_value_entity_takes_no_relationships`: a rel `cart→orders` → `"cart is in a key_value store"`
  - `test_relationship_fields_only_inside_graph`: fields on `customers→orders` → `"fields are only for relationships inside one graph store"`
  - `test_embedded_only_inside_document`: `embedded: true` on `customers→orders` → `"embedded is only for relationships inside one document store"`
  - `test_cross_store_relationship_is_valid`: add a document store `docs` named "Reviews DB" with an entity `reviews` named "Reviews" and a rel `reviews→customers` → `[]`
  - `test_duplicate_field_name`: two `Id` fields → `"orders: duplicate field Id"`
  - `test_non_inferred_needs_evidence` (store, entity and relationship each) → `"no evidence; cite a file or mark it inferred"`
  - `test_evidence_rules_shared`: evidence `"../x.py"`, `"audit/FINDINGS.json"` and `"src/missing.py"` give the same messages as C4 (`"points outside the project"`, `"points into audit/"`, `"does not exist"`)
  - `test_bad_cardinality`: `"many"` → a schema error
  - `test_bad_key`: `keys ["PRIMARY"]` → a schema error
  - `test_non_object_model`: `[]` → one error starting `"model: "`

- [ ] **Step 2: Run** `uv run pytest tests/test_data_model.py -q`. Expected: FAIL (`No module named 'diagramslib.datamodel'`).

- [ ] **Step 3: Implement.**
  - **Schema** (`data-model.schema.json`), in the style of `c4-model.schema.json`:
    - top-level `required ["level","scope","title","stores","entities","relationships"]`, `additionalProperties false`, `level {"enum":["data"]}`, `scope` a string or null, `stores minItems 1`;
    - `store` requires `id, name, kind, evidence, inferred`, with optional `technology` and `description`;
    - `entity` requires `id, store, name, fields, evidence, inferred`, with optional `description`, `redis_type` (enum `string, hash, list, set, zset, stream, json`) and `ttl` (string or null);
    - `field` requires `name, type`, with optional `keys` (array of enum `PK, FK, UK`), `nullable` (bool), `default`, `description` and `evidence`;
    - `relationship` requires `from, to, from_cardinality, to_cardinality, label, evidence, inferred`, with optional `fields` (array of field), `embedded` (bool) and `technology`.
  - **Validation:** `validate_data_model` runs the schema first and returns early on schema errors, then applies the rules in the order of the tests above.
    - Field evidence goes through `check_evidence` too.
    - Ids share one namespace across stores and entities.
    - A scoped model requires `len(stores) == 1`.
  - **Refactor:** move the helpers into `common.py`, and make `model.py` import them (`from .common import check_evidence, text as _text, md_table, evidence_cell as _evidence_cell, slugify`) so its behaviour doesn't change.

- [ ] **Step 4: Run** `uv run pytest tests/test_data_model.py tests/test_diagrams_scripts.py -q`. Expected: PASS.

- [ ] **Step 5: Commit** `feat(diagrams): add the data model schema and validation`

---

### Task 3: Render data diagrams and the data dictionary

**Files:**
- Modify: `diagramslib/datamodel.py`
- Test: `tests/test_data_render.py` (reuse the `data_model()` fixture by moving it to `tests/data_fixtures.py`)

**Interfaces:**
- Consumes: `common.text`, `common.md_table`, `common.evidence_cell`.
- Produces: `store_mermaid(model: dict, store_id: str) -> Optional[str]` and `render_data_file(model: dict) -> str`.

- [ ] **Step 1: Write the failing tests.**
  - `test_relational_store_er_diagram`:

    ```python
    assert datamodel.store_mermaid(data_model(), "sql") == "\n".join([
        "erDiagram",
        '  e_customers["Customers"] {',
        "    int Id PK",
        '    nvarchar(256) Email UK "Login email"',
        "  }",
        '  e_orders["Orders"] {',
        "    int Id PK",
        "    int CustomerId FK",
        '    decimal(18_2) Total "Order total"',
        "  }",
        '  e_customers ||--o{ e_orders : "places"',
    ])
    ```

  - `test_cardinality_markers`: every `from` value maps to `||`, `|o`, `}o`, `}|` and every `to` value to `||`, `o|`, `o{`, `|{` (in `CARDINALITIES` order).
  - `test_graph_store_flowchart`:

    ```python
    assert datamodel.store_mermaid(data_model(), "graph") == "\n".join([
        "flowchart LR",
        '  n_person["Person"]',
        '  n_person -->|"FOLLOWS (inferred)"| n_person',
    ])
    ```

    Add a second relationship `person→person "BLOCKS"`, and assert both edge lines are present (Review Focus 3).
  - `test_key_value_store_has_no_diagram`: `store_mermaid(m, "cache") is None`.
  - `test_store_without_entities_has_no_diagram`: a relational store with no entities → `None`, and `render_data_file` contains `"No entities found in code."` (Review Focus 2).
  - `test_awkward_names_and_types` (Review Focus 1):
    - entity id `end`, name `Order Line [v2]` → `e_end["Order Line v2"]`;
    - field name `2fa code` → `_2fa_code`;
    - type `Map<String, Object>` → `Map_String__Object_`;
    - type `string[]` stays `string[]`;
    - type `123abc` → `t123abc`;
    - the dictionary row shows the original `Map<String, Object>` and `2fa code`.
  - `test_text_in_mermaid_and_tables` (Review Focus 4): a description `'say "hi" | a\nb'` appears in Mermaid as `"say 'hi' | a b"` and in the table cell as `say "hi" \| a<br>b`.
  - `test_inferred_entity_marked`: an inferred entity's alias ends with ` (inferred)`.
  - `test_render_data_file_layout`: with `m = data_model()`, `out = render_data_file(m)`. These substrings appear in this order:
    - `"# Shop: data stores"`
    - `"Level: Data. Scope: all stores. Items marked (inferred) were not confirmed in code."`
    - `"## Stores"`
    - `"| Store | Kind | Technology | Evidence |"`
    - `"## Shop DB (relational, SQL Server (EF Core))"`
    - `` "```mermaid\nerDiagram" ``
    - `"### Customers"`
    - `"| Field | Type | Key | Nullable | Default | Description | Evidence |"`
    - `"| Email | nvarchar(256) | UK | no |  | Login email |  |"`
    - `"## Cache (key_value, Redis)"`
    - `"| Key pattern | Type | TTL | Description | Evidence |"`
    - `` "| cart:{userId} | hash | 7d |  | src/app.py:" ``
    - `"## Graph (inferred) (graph, Neo4j)"`
    - `"| Relationship | From | To | Properties | Evidence |"`
    - `"| FOLLOWS | Person | Person | since: date | inferred |"`
    - `"## Evidence"`

    With `scope="Shop DB"` and one store, the scope line reads `"Scope: Shop DB."`.
  - `test_ttl_none_shown`: `ttl: None` → the TTL cell is `none`.
  - `test_key_value_fields_table` (Review Focus 5): `cart` with fields `items string` → `"### cart:{userId}"` followed by a field table containing `| items | string |`.
  - `test_cross_store_references_table`: a rel `reviews→customers` across stores produces `"## Cross-store references"`, the header `"| From | To | Label | Evidence |"`, and a row starting `"| Reviews (Reviews DB) | Customers (Shop DB) | "`. No Mermaid edge is drawn for it.
  - `test_render_data_file_is_deterministic`: two renders are equal, and the output ends with `"\n"`.

- [ ] **Step 2: Run** `uv run pytest tests/test_data_render.py -q`. Expected: FAIL (`AttributeError: ... store_mermaid`).

- [ ] **Step 3: Implement `store_mermaid` and `render_data_file` in `datamodel.py`.**
  - **Token sanitizing:**
    - `_er_word(s)` replaces each run of characters outside `[A-Za-z0-9_\-()\[\]]` with `_`, and prefixes `_` when the result doesn't start with a letter or `_`;
    - `_er_type(s)` uses the same replacement but prefixes `t` when the result doesn't start with a letter.
    - These are the rules the tests pin. Check them against Mermaid's erDiagram grammar, and widen the tests if the grammar is stricter.
  - **Quoted labels:** use `common.text`, also dropping `[` and `]`.
  - **`erDiagram`:** relational, document, search and wide_column stores; relationships drawn only when both ends are in this store. Label `"<label> (embedded)"` when `embedded`.
  - **`flowchart LR`:** graph stores; relationships inside this store.
  - **`None`:** key_value stores, and stores with no entities.
  - **Markdown:** use `md_table`; Nullable is `yes`/`no`, or empty when absent; Key is `", ".join(keys)`; the field evidence cell is the joined evidence or empty.
  - **Section order:** title, scope line, Stores, one section per store (diagram, then the dictionary), Cross-store references (only if any), Evidence (an item table `| Item | Kind | Evidence |` for stores and entities, then `| Relationship | Evidence |`).

- [ ] **Step 4: Run** `uv run pytest tests/test_data_render.py tests/test_data_model.py -q`. Expected: PASS.

- [ ] **Step 5: Commit** `feat(diagrams): render er diagrams and the data dictionary`

---

### Task 4: Wire the data level into the CLI, files and skill text

**Files:**
- Modify: `scripts/diagrams.py`, `diagramslib/files.py`, `diagramslib/model.py` (`diagram_name`)
- Modify: `software-project-audit/skills/architecture-diagrams/SKILL.md`, `AGENTS.md`, `README.md`
- Create: `software-project-audit/skills/architecture-diagrams/references/data-diagrams.md`
- Test: `tests/test_diagrams_scripts.py`, `tests/test_diagrams_skill.py`

**Interfaces:**
- Consumes: `datamodel.validate_data_model` and `datamodel.render_data_file`.
- Produces:
  - `LEVELS = ["context", "container", "component", "code", "data"]` in `diagrams.py`;
  - `model.diagram_name("data", None) == "data"` and `model.diagram_name("data", "Shop DB") == "data-shop-db"`;
  - `files.diagram_path(project, name)` returns `audit/diagrams/<name>.md` when `name == "data"` or `name.startswith("data-")`, and `audit/diagrams/c4-<name>.md` otherwise.

- [ ] **Step 1: Write the failing tests.**
  - In `tests/test_diagrams_scripts.py`:
    - `test_data_draw_all_stores`: write `data_model()` to `model/data.json`; `cli.main(["draw", "--project", p, "--level", "data"]) == 0`; `audit/diagrams/data.md` equals `render_data_file(...)`; no file outside `audit/diagrams/` changed.
    - `test_data_draw_one_store`: `--scope "Shop DB"` with a one-store model in `model/data-shop-db.json` → 0, and writes `data-shop-db.md`.
    - `test_data_scope_without_alnum`: `--scope "!!!"` → 2, with `"letter or digit"` on stderr.
    - `test_data_missing_model_names_expected_path` → 2, stderr contains `"diagrams/model/data.json"`.
    - `test_data_invalid_model_writes_nothing` → 1, and `data.md` does not exist.
    - `test_check_data_diagram_ok_stale_missing_orphan`:
      - a valid drawn model → `[]`;
      - an edited `data.md` → `"stale or was edited"`;
      - a deleted `data.md` → `"is missing; run diagrams.py draw"`;
      - an orphan `data-x.md` → `"has no model"`.
    - `test_check_mixed_c4_and_data`: one context model and one data model, both drawn → `check` prints `OK`.
    - `test_list_shows_data_model`: the `list` output contains a line `"data\tdata\t-\tdrawn"`.
  - In `tests/test_diagrams_skill.py`:
    - `test_skill_md_offers_data_level`: SKILL.md contains `"--level data"` and `"references/data-diagrams.md"`, and its description contains `"ER diagram"` and `"data dictionary"`.
    - `test_data_reference_covers_every_stack_and_store_kind`: `references/data-diagrams.md` contains `"**Python:**"`, `"**JS/TS:**"`, `"**.NET:**"`, `"**Java/Kotlin:**"` and every name in `datamodel.STORE_KINDS`.
    - The existing link-resolution test now also covers `assets/data-model.schema.json` and the new reference (both must be listed in the SKILL.md reference index).

- [ ] **Step 2: Run** `uv run pytest tests/test_diagrams_scripts.py tests/test_diagrams_skill.py -q`. Expected: FAIL (`invalid choice: 'data'`).

- [ ] **Step 3: Implement.**
  - **CLI:** `cmd_draw` allows `--scope` to be absent or present for `data`; `context` still rejects a scope, and the other levels still require one.
  - **`files.draw`:** dispatches to `validate_data_model`/`render_data_file` when `level == "data"`, and rejects a data scope without a letter or digit, like the C4 scope rule.
  - **`files.check_diagrams`:** dispatches on the model's `level`. The orphan scan covers `c4-*.md`, `data.md` and `data-*.md`, and maps each file back to its model stem (`c4-` prefix stripped; data names unchanged).
  - **SKILL.md:**
    - Step 1 lists a fifth level, **Data**: "the data stores the code uses, with an ER diagram and a data dictionary per store".
    - Step 2: "**Data:** covers every data store; don't ask for an area. Use `--scope` only when the user names one store."
    - Step 3: "For the data level, read `references/data-diagrams.md`."
    - Step 4 adds the commands `--level data` and `--level data --scope "<store>"`.
    - Step 6 (Report) adds "which stores were found and which entities are inferred".
    - The description gains ER diagrams, data dictionaries, store types (SQL Server, PostgreSQL, MySQL, MongoDB, Redis, Neo4j, Elasticsearch, Cassandra) and the trigger phrases "ER diagram", "entity relationship diagram", "data dictionary", "database schema" and "data model". It must stay ≤1024 characters.
    - The reference index lists the new files.
  - **AGENTS.md and README.md:** the intro and the usage paragraph mention the data level (ER diagrams and data dictionary in `audit/diagrams/data*.md`); the layout lists `references/data-diagrams.md`, `assets/data-model.schema.json` and `diagramslib/datamodel.py`.
  - **`references/data-diagrams.md`:** finding stores (driver packages in manifests, connection settings, compose services, DI registration); store kinds and how each is drawn; the per-stack schema sources listed in the spec under "Skill text"; precedence (migrations and SQL beat ORM annotations, and a disagreement is noted in the field's description); defaults left to the ORM, cited at the property; the evidence and inferred rules (as in `c4-diagrams.md`); the model format, with the spec's example JSON; commands and exit codes; and "never copy connection strings, credentials or row values".

- [ ] **Step 4: Run** `uv run pytest -m "not docker and not hostrun" -q`. Expected: PASS.

- [ ] **Step 5: Commit** `feat(diagrams): add the data level with er diagrams and data dictionary`

---

### Task 5: Methodology data checks DATA-16 to DATA-19

**Files:**
- Modify: `software-project-audit/skills/audit/references/methodology.md` (D05 table and its "Typical evidence" line, about lines 323-345)
- Modify: `software-project-audit/skills/audit/references/checklist-data.md`
- Modify (if needed): `references/subagent-briefs.md:178` (the data brief's Task line mentions stores beyond SQL)
- Test: `tests/test_validate.py`

**Interfaces:**
- Consumes: `load_check_ids()`, which parses the methodology at runtime, so no code changes.

- [ ] **Step 1: Write the failing test** `test_validate_coverage_requires_new_data_checks` in `tests/test_validate.py`. Using the existing `coverage(audit, fn)` and `only_error` helpers, drop `DATA-16` from the D05 domain's checks and assert `only_error(audit, "DATA-16", "D05")`. Find the D05 index by `id`, not by position.

- [ ] **Step 2: Run** `uv run pytest tests/test_validate.py::test_validate_coverage_requires_new_data_checks -q`. Expected: FAIL, because DATA-16 is unknown and the audit fixture never lists it.

- [ ] **Step 3: Implement.**
  - Add the four rows to the D05 table, using the spec's text for DATA-16 to DATA-19, and extend "Typical evidence" with "cache and document-store configuration, graph constraints, search mappings".
  - In `checklist-data.md`, add a `### DATA-16` to `### DATA-19` section for each check, with the labels in order:
    - `**How to check (Python):**`
    - `**How to check (JS/TS):**`
    - `**How to check (.NET):**`
    - `**How to check (Java/Kotlin):**`
    - `**Evidence to cite:**`
    - `**Scanner leads:**`
    - `**Common false positives:**`
  - DATA-19's How-to lines cover, per stack:
    - where to find stores (driver packages, `ConnectionStrings`, `spring.data.*`, `REDIS_URL`, `MONGODB_URI`, compose services, DI registration);
    - Redis (key naming, `EXPIRE`/`setex`/TTL options, unbounded keys, persistence when Redis is the only copy);
    - MongoDB (`$jsonSchema` validators, Mongoose and `@Document` schemas, indexes matching queries, embed vs reference, unbounded arrays);
    - Neo4j (`CREATE CONSTRAINT`, indexes on lookup properties, supernodes);
    - Elasticsearch (explicit mappings);
    - Cassandra (partition keys fit queries).

    Its false positives line says: `not_applicable` when no non-relational store exists.
  - Broaden the existing sections, as the spec lists:
    - DATA-01: product facts mapped to enforcement, and write ownership;
    - DATA-06: query paths matched to index column order, unused indexes, N+1;
    - DATA-07: object storage backups, point-in-time recovery, restore duration, repair scripts;
    - DATA-09: concurrent indexes, NOT NULL with a default or after a backfill, batched resumable backfills, failure halfway, backup before destructive steps;
    - DATA-13: partial unique indexes with soft delete, soft delete is not erasure;
    - DATA-14: derived data can be rebuilt.
  - Extend the data brief's Task line with "including caches, document, graph and search stores".
  - Grep `standards.json`, `owasp-top10-2025.md` and `cwe-top25.md` for whole-domain lists of DATA IDs. Roll-ups are optional per check, so add none unless a row genuinely maps.

- [ ] **Step 4: Run** `uv run pytest -m "not docker and not hostrun" -q`. Expected: PASS, including `test_every_check_has_a_checklist_section` and `test_checklist_sections_have_required_labels`.

- [ ] **Step 5: Commit**

```bash
git add software-project-audit/skills/audit/references tests/test_validate.py
git commit -m "docs(methodology)!: add schema and non-relational data checks" -m "Covers exact types, tenant keys in the schema, history and non-relational stores, and broadens the data checklist with the schema review practices the audit lacked." -m "BREAKING CHANGE: audits started before 2.0.0 must review DATA-16 to DATA-19 and add them to coverage, or run again, before they validate and the PDF report can be built."
```

---

### Task 6: Version 2.0.0 and release checks

**Files:**
- Modify: `software-project-audit/plugin.json`, `software-project-audit/.claude-plugin/plugin.json` (`version`, `description`, `keywords`)
- Modify: `metadata.version` in `skills/audit/SKILL.md`, `skills/report/SKILL.md` and `skills/architecture-diagrams/SKILL.md`

- [ ] **Step 1: Set the version and descriptions.**
  - Set `"2.0.0"` in all five places.
  - Both manifests get the description: "Risk-based, evidence-driven audit of Python, JavaScript/TypeScript, .NET and Java/Kotlin projects: architecture, code quality, security (OWASP Top 10:2025, CWE Top 25), dependencies, data, testing, CI/CD and more, with pinned Docker scanners, a validated report, a branded PDF summary, and C4 and data (ER) diagrams."
  - Add the keywords `dotnet`, `java`, `kotlin`, `c4`, `er-diagram`, `data-dictionary`.

- [ ] **Step 2: Run** the full verification:
  - `uv run pytest -q` (the Docker tests skip if Docker isn't running): all pass;
  - `uvx --from "git+https://github.com/agentskills/agentskills#subdirectory=skills-ref" skills-ref validate software-project-audit/skills/architecture-diagrams`, then the same for `audit` and `report`: each reports valid;
  - `claude plugin validate --strict software-project-audit`: passes.

- [ ] **Step 3: Commit** `chore(plugin): bump version to 2.0.0`
