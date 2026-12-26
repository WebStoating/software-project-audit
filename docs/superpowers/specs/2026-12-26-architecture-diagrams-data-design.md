# Architecture diagrams skill (C4 + data): design

Date: 2026-12-26. Status: awaiting approval (builder check done).

## Intent

The user first asked for a new "data audit" skill. It would find every data store a project uses from the source code (relational, document, key-value, graph), draw a Mermaid ER diagram, write a data dictionary, review the schema against a checklist such as [Tan Pham's practical database schema review checklist](https://www.tanpham.dev/blog/practical-database-schema-review-checklist/), and recommend improvements.

The audit already has a data domain (D05, DATA-01 to DATA-15), so the user split the request:

- **Drawing** goes into the existing `c4` skill. It is renamed `architecture-diagrams` and gets a new `data` level: an ER diagram plus a data dictionary built from the code.
- **Reviewing** goes into the audit's data domain. New checks and broader checklist guidance cover the article's checklist and our own guidance for non-relational stores. Audit findings already carry evidence and recommendations and appear in the PDF report.
- **The two stay independent.** The audit does not read the data model, and the diagram skill does not review anything.

Why: one place reviews data (the audit), and one place draws it (the diagram skill). There are no duplicate checks that could disagree, and the diagrams keep their own lifecycle.

## Goals

1. **Rename** `skills/c4/` to `skills/architecture-diagrams/`, invoked as `software-project-audit:architecture-diagrams`. The existing four C4 levels behave exactly as they do today.
2. **Add the `data` level.** It is offered alongside context, container, component and code. When the user doesn't name a level, the skill asks, now with five choices.
3. **Cover all data stores** the code uses: SQL databases (SQL Server, PostgreSQL, MySQL, SQLite, Oracle), document stores (MongoDB, Cosmos DB, DynamoDB), key-value stores and caches (Redis, Memcached, `IDistributedCache`), graph databases (Neo4j), search indexes (Elasticsearch, OpenSearch) and wide-column stores (Cassandra).
4. **Draw each store in the form that suits it.**
   - Relational, document, search and wide-column stores: a Mermaid `erDiagram`.
   - Graph stores: a Mermaid `flowchart`, with node labels as nodes and relationship types as labelled edges.
   - Key-value stores: no diagram, only a table of key patterns.
5. **Generate the data dictionary from the same model,** so it can never disagree with the diagram. Each entity has a table of its fields: name, type, key, nullable, default, description, evidence. Redis gets a table of key patterns: type, TTL, description, evidence.
6. **Back everything with evidence,** as the C4 levels are: a store, entity or relationship either cites files or is marked inferred.
7. **Extend the audit's data domain** with new checks DATA-16 to DATA-19 (below) and broader "How to check" guidance in the existing checks, so an audit covers the article's checklist and non-relational stores.

## Non-goals

- **No database connections.** The schema comes from source code only: entities, mappings, migrations, SQL scripts, schema files and the code that reads and writes. There is no live introspection and nothing is run.
- **No review in the diagram skill.** It doesn't score, judge or recommend.
- **No coupling between the two skills.** The audit never reads `audit/diagrams/`, and its SKILL.md and references still never mention the diagram skill (the existing test for `c4` is extended to the new name). The report skill still ignores `audit/diagrams/`.
- **No new stacks.** Python, JS/TS, .NET and Java/Kotlin only.
- **No Docker and no network** for the diagram skill.

## Anti-goals (failure even if it technically works)

- **A schema invented from naming conventions.** A table, column, key or relationship that isn't in code must be marked inferred, never presented as fact.
- **A dictionary that drifts from the diagram.** Both come from one model and `check` catches hand edits.
- **Secrets or personal data in the output.** No connection strings, passwords or sample row values in a model or diagram.
- **Silently broken C4 diagrams.** The rename must not change the output of the four C4 levels.

## Constraints

All hard rules in `AGENTS.md` apply: stdlib-only Python 3.9 or later, no `match`, argv-list subprocesses (none are needed), writes only under `<project>/audit/diagrams/`, agent-neutral wording, the Agent Skills format limits, versions bumped together, and Conventional Commits.

## Approaches considered

1. **Independent skills (chosen by the user).** The diagram skill gains `data`, and the audit gains data checks. Neither reads the other's output. The data may get mapped twice when both are run, but neither depends on the other and audits stay repeatable.
2. **The audit starts from an existing data model.** Rejected: it couples the skills, and an audit's result would depend on whether someone drew diagrams first.
3. **The audit always builds the data dictionary.** Rejected: it puts drawing back inside the audit.

Earlier choice (also the user's): put the review in the audit's data domain (A), not in the diagram skill (B), because B would duplicate D05 and not reach the PDF.

## Design

### Breaking change: the rename

- Folder: `skills/c4/` becomes `skills/architecture-diagrams/`, and the SKILL.md `name` becomes `architecture-diagrams`.
- CLI: `scripts/c4.py` becomes `scripts/diagrams.py`, and `scripts/c4lib/` becomes `scripts/diagramslib/`. Subcommands (`draw`, `list`, `check`) and exit codes are unchanged. Messages and help text that name `c4.py` ("run c4.py draw …", `prog`) now name `diagrams.py`, and tests that assert those strings change with them (my call).
- C4 output paths are unchanged: `audit/diagrams/model/<name>.json` and `audit/diagrams/c4-<name>.md`. Diagrams drawn with 1.x remain valid.
- `assets/c4-model.schema.json` and `references/c4-diagrams.md` keep their names, since they describe C4.
- Version: **2.0.0**, in both manifests and all three SKILL.md files. The commit header carries `!` and a `BREAKING CHANGE:` footer: "the c4 skill is now architecture-diagrams; call `software-project-audit:architecture-diagrams` and `scripts/diagrams.py`".
- Update every reference to the old name: `AGENTS.md` (intro, Read-first table, layout, commands, hard rules, the `c4` commit scope becomes `diagrams`), `README.md`, `pyproject.toml` `pythonpath`, `tests/test_plugin_package.py` (skill list), `tests/test_c4_*.py` (renamed `test_diagrams_*.py`), the comments in `report/scripts/reportlib/status.py` and `audit/scripts/auditlib/paths.py`, and `test_audit_skill_has_no_c4` (now also forbids `architecture-diagrams`). Leave older specs and plans in `docs/` untouched, since they are history.
- Update the description in both `plugin.json` files: it still says "Python and JavaScript/TypeScript". Mention .NET and Java/Kotlin, and architecture and data diagrams.

### The `data` level: how the user picks it

- `draw --level data` with no `--scope` covers every store found. This is the default, and the skill doesn't ask for an area, as with `context`.
- `draw --level data --scope "<store>"` covers one store, but only when the user asks for it.
- Model names: `data` (all stores) or `data-<slug>`. Diagram files: `audit/diagrams/data.md` or `audit/diagrams/data-<slug>.md`.
- `check` also treats `data*.md` files with no model as orphans, in addition to `c4-*.md`.

### Data model format (`audit/diagrams/model/data*.json`, schema `assets/data-model.schema.json`)

```json
{
  "level": "data",
  "scope": null,
  "title": "Shop: data stores",
  "stores": [
    {"id": "sql", "name": "Shop DB", "kind": "relational", "technology": "SQL Server (EF Core)",
     "evidence": ["src/Shop.Data/ShopDbContext.cs:12"], "inferred": false},
    {"id": "cache", "name": "Cache", "kind": "key_value", "technology": "Redis (StackExchange.Redis)",
     "evidence": ["src/Shop.Api/Program.cs:40"], "inferred": false}
  ],
  "entities": [
    {"id": "orders", "store": "sql", "name": "Orders", "description": "Placed orders",
     "fields": [
       {"name": "Id", "type": "int", "keys": ["PK"], "nullable": false},
       {"name": "CustomerId", "type": "int", "keys": ["FK"], "nullable": false},
       {"name": "Total", "type": "decimal(18,2)", "nullable": false, "description": "Order total"}
     ],
     "evidence": ["src/Shop.Data/Order.cs:5", "src/Shop.Data/Migrations/20260101_Init.cs:30-55"],
     "inferred": false},
    {"id": "cart_key", "store": "cache", "name": "cart:{userId}", "redis_type": "hash", "ttl": "7d",
     "description": "Session cart", "fields": [], "evidence": ["src/Shop.Api/CartCache.cs:22"], "inferred": false}
  ],
  "relationships": [
    {"from": "customers", "to": "orders", "from_cardinality": "exactly_one", "to_cardinality": "zero_or_many",
     "label": "places", "evidence": ["src/Shop.Data/Configurations/OrderConfig.cs:14"], "inferred": false}
  ]
}
```

- **Store `kind`:** `relational`, `document`, `key_value`, `graph`, `search` or `wide_column`.
- **Entity:** a table or view, a collection (with embedded sub-documents as their own entities, joined by an `embedded: true` relationship), a node label (graph), a key pattern (key-value), an index (search) or a table (wide-column). `redis_type` (`string`, `hash`, `list`, `set`, `zset`, `stream`, `json`) and `ttl` are allowed only for `key_value`. `ttl: null` means no expiry was found, and the dictionary shows "none".
- **Field:** `name` and `type` are required. `keys` is a subset of `PK`, `FK`, `UK`; `nullable`, `default`, `description` and `evidence` are optional. Types are written as the code declares them (`decimal(18,2)`, `nvarchar(200)`, `ObjectId`, `string`).
- **Relationship:** both ends are entity ids. Cardinalities are `exactly_one`, `zero_or_one`, `zero_or_many` or `one_or_many`, which map to Mermaid's crow's-foot notation. `fields` are allowed only on relationships inside a graph store (Neo4j relationship properties). `embedded: true` is allowed only inside a document store.
- **Validation** (`diagramslib/datamodel.py`): unique ids across stores and entities; every entity's `store` exists; relationship ends exist; type-specific attributes only on matching store kinds; a `key_value` entity takes part in no relationships; evidence follows the C4 rules (relative, inside the project, not under `audit/`, exists), with the evidence checker moved into a shared module; a non-inferred item has evidence; field names are unique within an entity; level and scope match the request.
- **Cross-store relationships** (a Mongo document holding a SQL id) are valid. They are not drawn, and appear in a "Cross-store references" table.

### Rendered file (`audit/diagrams/data*.md`)

1. Title, plus the line "Level: Data. Scope: all stores | <store>. Items marked (inferred) were not confirmed in code."
2. **Stores** table: name, kind, technology, evidence.
3. One section per store:
   - The diagram: `erDiagram` or `flowchart`, or none for key-value. Entity and attribute names and types are sanitized to what Mermaid accepts, and ids get a prefix (as `_cid` does for class diagrams), so names like `Order`, `end` or `style` can't break parsing.
   - The **data dictionary**: one table per entity (Field | Type | Key | Nullable | Default | Description | Evidence), or for key-value stores one table of key patterns (Key pattern | Type | TTL | Description | Evidence).
4. **Cross-store references** table, if there are any.
5. **Evidence** table for stores, entities and relationships, in the same style as the C4 files.

Never edit these files by hand: `check` compares each with its model, as it does for C4 files.

### Skill text

- **SKILL.md:**
  - Step 1 lists five levels.
  - Step 2 says `data` takes no area unless the user names one store.
  - Step 3 points to `references/data-diagrams.md` for the data level.
  - The description adds ER diagrams, data dictionaries, the data store types, and trigger words ("ER diagram", "entity relationship", "data dictionary", "database schema", "data model").
  - The body stays well under 500 lines.
- **New `references/data-diagrams.md`:** finding stores (packages, connection settings, compose services, DI registration); where each stack declares its schema; the evidence and inferred rules (for example, a column type left to EF or Hibernate defaults is cited at the property and described as the default); the model format and the commands. Per stack:
  - **Python:** Django models, SQLAlchemy models and Alembic, Pydantic/Beanie/MongoEngine, redis-py, neo4j driver/neomodel.
  - **JS/TS:** Prisma schema, TypeORM, Sequelize, Drizzle, Knex migrations, Mongoose, ioredis/node-redis, neo4j-driver/OGM.
  - **.NET:** EF Core entities, `OnModelCreating`/`IEntityTypeConfiguration`, migrations and `ModelSnapshot`, EF6, Dapper SQL scripts, FluentMigrator/DbUp, MongoDB.Driver class maps, StackExchange.Redis/`IDistributedCache`, Neo4j.Driver, Cosmos SDK.
  - **Java/Kotlin:** JPA/Hibernate entities, Flyway/Liquibase, jOOQ, Exposed, Spring Data MongoDB `@Document`, Spring Data Redis `@RedisHash`/`RedisTemplate`, Spring Data Neo4j `@Node`/`@Relationship`, Spring Data Elasticsearch `@Document`, Cassandra `@Table`.
  - **Precedence:** migrations and SQL describe the deployed schema better than ORM annotations. When they disagree, model what the migrations say and note the difference in the field's description.

### Audit: new and broadened data checks

New rows in `methodology.md` D05 (wording to be finalized while writing):

| Check | Verification question |
|---|---|
| DATA-16 | Are data types exact and unambiguous: money as exact decimal or integer minor units (never float), timestamps time-zone-aware in UTC with single-meaning names, states protected by check constraints or enums, and fields the application filters, joins or enforces rules on kept out of untyped JSON? |
| DATA-17 | In multi-tenant systems, does the schema itself carry the tenant boundary: a tenant key on every tenant-owned table, unique constraints and leading index columns that include it, and foreign keys that cannot link rows across tenants? |
| DATA-18 | Where the business needs history (payments, subscriptions, permissions, prices, tax rates, plan limits), is it kept as events, audit tables or effective-dated rows rather than overwritten in place? |
| DATA-19 | Is each non-relational store modelled for its access patterns and failure modes? Key-value: key naming, TTLs on cache keys, no unbounded keys, not the only copy of durable data without persistence. Document: schema validation, indexes matching queries, deliberate embed vs reference, no unbounded arrays. Graph: uniqueness and existence constraints, indexes on lookup properties, supernodes. Search and wide-column: explicit mappings, and partition keys that fit the queries. |

Broaden the existing checklist sections with the rest of the article:

- **DATA-01:** list the product facts that must never be wrong and map each to its enforcement (database, application with locks, or none); write ownership per table.
- **DATA-06:** main query paths per screen or job have matching indexes in a useful column order; unused indexes; N+1.
- **DATA-07:** object storage backups, point-in-time recovery, known restore duration, reviewed repair scripts.
- **DATA-09:** indexes created concurrently on large tables, NOT NULL added with a default or after a backfill, batched and resumable backfills, what happens if a migration fails halfway, a backup before destructive steps.
- **DATA-13:** soft deletes with partial unique indexes, and soft delete not counted as erasure.
- **DATA-14:** derived data that can be rebuilt from source.

**Audits started before 2.0.0 (the user's decision: accept the breakage).** `validate` reads the check IDs from the methodology, so an audit started on 1.4.1 fails validation once DATA-16 to DATA-19 exist, and the report skill won't build its PDF for it. That is accepted, and there is no compatibility rule. The fix is to review the four new checks and add them to the coverage, or run the audit again. The methodology commit carries `!` and a `BREAKING CHANGE:` footer that says this.

**The audit changes are text only (my call).** No new discovery code finds the data stores. The DATA-19 checklist section tells the agent where to find each kind of store: driver packages in manifests, connection settings (`ConnectionStrings`, `spring.data.*`, `REDIS_URL`, `MONGODB_URI`), compose services and DI registration. DATA-19 is `not_applicable` when the project has no non-relational store.

The new checks get `references/checklist-data.md` sections in the existing format. Their "How to check" lines go per stack, and DATA-19 adds per-store-kind guidance under the same stack headings. Update the "Typical evidence" line in D05. Then run the suite: `test_every_check_has_a_checklist_section` must pass. Check whether `standards.json` or `subagent-briefs.md` list data checks or counts, and update them if so. The methodology gets no version number.

### Tests (TDD, in the existing style)

- Rename tests, with all C4 tests passing unchanged apart from import paths: this guards against the rename changing any C4 output.
- Data model validation: one test per rule above.
- Rendering: exact expected Mermaid for an `erDiagram`, a `flowchart` and a key-value-only store, and for sanitizing awkward names and types.
- `check`: stale, missing and orphaned `data*.md` files.
- Packaging: skill list, name equals folder, version 2.0.0 everywhere, links resolve, no agent-specific tool names, `skills-ref validate`, `claude plugin validate --strict`.
- Methodology: the new IDs parse, and each has a checklist section.
- Validate: an audit's coverage without DATA-16 to DATA-19 fails validation, naming the missing checks. This shows the accepted breakage is deliberate.

### Commits (suggested order)

1. `refactor(diagrams)!: rename the c4 skill to architecture-diagrams`, with a BREAKING CHANGE footer.
2. `feat(diagrams): add the data level with er diagrams and data dictionary`
3. `docs(methodology)!: add schema and non-relational data checks`, with a BREAKING CHANGE footer: audits started before 2.0.0 must review DATA-16 to DATA-19 or run again before they validate.
4. `chore(plugin): bump version to 2.0.0`

## Left to the builder

- Exact Mermaid sanitizing rules and the prefix scheme. Verify that the output parses with Mermaid's own grammar (by reading its spec, or with a docker-marked test if that's cheap).
- Internal module split in `diagramslib/`, and how the shared evidence checker is factored out.
- Final wording of DATA-16 to DATA-19 and the checklist text, within the scope above.
- Whether `list` shows a store count for data models.
