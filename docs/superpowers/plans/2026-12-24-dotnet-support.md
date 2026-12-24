# .NET Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make .NET (C#) a third supported stack across the `audit`, `report` and `c4` skills, at parity with Python and JS/TS.

**Architecture:**
- **Discovery:** `discover` learns .NET solutions and projects.
- **Scanner image:** gains Semgrep `p/csharp` and a skill-owned C# data-access rule file. Lizard, jscpd and Semgrep apply to .NET.
- **Host step:** the confirmed `test` step grows from "one test command per package" into ordered **steps** per package. For .NET these are: build with analyzers (SARIF), `dotnet test` (TRX and Cobertura), and `dotnet list package --vulnerable` (JSON).
- **Leads:** the host step's SARIF and vulnerable-package output become leads, merged into `leads.json` with the scanner leads.

**Tech Stack:** Python ≥3.9 stdlib (skill scripts), pytest via uv (dev), Docker (scanner image), Semgrep CE, .NET SDK on the developer's host (never in the image).

**Spec:** `docs/superpowers/specs/2026-12-24-dotnet-support-design.md`. Read it before starting any task.

## Global Constraints

- **Skill scripts:**
  - Python ≥3.9, stdlib only, no `match` statements;
  - every subprocess takes an argv list, never `shell=True`.
- **XML from the project's run** (TRX, Cobertura, SARIF is JSON) goes through the existing `coverage_parse._read` size cap (50 MB). XML with `<!DOCTYPE` or `<!ENTITY` is rejected.
- **Never restore or edit the project:**
  - never run `dotnet restore`;
  - every `dotnet build`/`test`/`list` gets `--no-restore` where the command accepts it;
  - never write `.csproj`, `Directory.*.props`/`.targets`, `packages.lock.json`, `global.json` or `nuget.config` in the project.
- **Host-step environment:** `DOTNET_CLI_TELEMETRY_OPTOUT=1`, `DOTNET_NOLOGO=1`, `DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1`, `CI=true`.
- **Credential stripping** adds:
  - the prefixes `NUGET_` and `NuGetPackageSourceCredentials_`;
  - the name `VSS_NUGET_EXTERNAL_FEED_ENDPOINTS`.
- **Ecosystem, manager and runner values:**
  - the ecosystem string is `dotnet` and the manager is `dotnet`;
  - the test runner is `dotnet-test`;
  - `unsupported_stacks` keeps `go`, `java`, `ruby`, `php` and `rust`.
- **Tool record names in the ledger:**
  - `dotnet-analyzers:<package_path>` and `dotnet-vulnerable:<package_path>`;
  - the existing `tests:<package_path>`;
  - all with states from `SCANNER_STATES`.
- **Data-access values** (`data_access`, sorted list): `ado-net`, `dapper`, `ef-core`, `ef6`, `linq-to-sql`, `linq2db`.
- **No package cap:**
  - `MAX_RUNS` and the "cap of 10 reached" reason are deleted for every stack;
  - the per-package time limit (1200 s per phase) stays.
- **Release:** the plugin version is `1.3.0` in both manifests and all three `SKILL.md` `metadata.version`.
- **Allowed writes outside `audit/`:** `bin/` and `obj/` in the audited project may be written by the host step. They are excluded from discovery but **not** from `hostenv.snapshot`.
- **Commits:**
  - Conventional Commits, header ≤72 chars, lower-case imperative;
  - no `Co-Authored-By` or AI-attribution lines;
  - one logical change per commit.
- **TDD:** watch each new test fail before implementing.
- **Test markers:**
  - `hostrun` tests skip when `shutil.which("dotnet")` is None;
  - `docker` tests skip without Docker.
- **Recording real .NET output** (dev only, never shipped): the developer's machine has .NET SDK 11.0.101 at `/opt/homebrew/bin/dotnet`. Record the TRX, Cobertura, SARIF and `dotnet list package` samples by running the fixture locally, on a temp copy restored by the test harness. Note the SDK version and commands in `tests/data/test-output/README.md`, and trim and redact the samples like the existing ones.

## Review Focus

1. **A solution whose projects are not restored** (`obj/project.assets.json` missing in one project): the whole package is skipped with "project not set up locally: <project> is not restored". Nothing runs. → Task 5 `test_dotnet_unrestored_project_skips_package`.
2. **A build that fails:**
   - tests are not run;
   - `tests:<pkg>` is `failed` with `failed_phase == "build"`;
   - `dotnet-analyzers:<pkg>` is `failed`, never `completed` with zero leads.

   → Task 6 `test_build_failure_marks_analyzers_failed_and_skips_tests`.
3. **A .NET package with no test project:**
   - it still gets a build plan and analyzer and vulnerable records;
   - it gets no `tests:` record and is listed under `skipped` with "no tests".

   → Task 5 `test_dotnet_package_without_tests_gets_build_only_plan`, Task 7 `test_cmd_test_build_only_package_records`.
4. **Developer declined (no `test_run_consent`):** the rendered tool ledger shows `dotnet-analyzers:<pkg>` and `dotnet-vulnerable:<pkg>` as `not_requested`, and never omits them. → Task 7 `test_tool_ledger_marks_missing_dotnet_host_tools_not_requested`.
5. **Interpolated SQL that is safe vs unsafe:**
   - `FromSqlInterpolated($"…{id}")` and linq2db `FromSql($"…{id}")` (a `FormattableString`) give no lead;
   - Dapper `Query($"…{id}")` gives one.

   → Task 3 Semgrep `ok:`/`ruleid:` cases.

---

## File structure

| File | Responsibility |
|---|---|
| `software-project-audit/skills/audit/scripts/auditlib/dotnet.py` (new) | Pure .NET project-file reading: solution parsing, project facts (test project, packages, target frameworks), data-access mapping |
| `…/auditlib/discover.py` | Calls `dotnet.py` to add `dotnet` packages; splits excluded dirs |
| `…/auditlib/hostenv.py` | Snapshot exclusion set, credential names |
| `…/auditlib/scanners.py` | Applicability for `dotnet`; NuGet lock-data partial check |
| `…/assets/semgrep/csharp-data-access.yml` (new) | Skill-owned Semgrep rules |
| `…/assets/scanner.Dockerfile`, `…/auditlib/dockerutil.py` | Copy the rules into the image; include them in the image tag hash |
| `…/auditlib/coverage_parse.py` | TRX and Cobertura parsers |
| `…/auditlib/parsers.py` | SARIF and `dotnet list package` lead parsers |
| `…/auditlib/dotnetenv.py` (new) | Host probe: `dotnet --version` in a directory (the SDK, not project code) |
| `…/auditlib/testplan.py` | `TestPlan.steps`, `_plan_dotnet`, no cap, audit `.targets` file content |
| `…/auditlib/covtools.py` | `dotnet-tool` temporary install kind |
| `…/auditlib/testrun.py` | Runs steps in order, parses multi-file artifacts, returns host leads |
| `…/auditlib/hostleads.py` (new) | Reads and writes `raw/host-leads.json`; synthesizes `not_requested` .NET records |
| `…/scripts/audit.py` | `cmd_test` prints steps and records .NET tools; `cmd_scan`/`cmd_test` both rebuild `leads.json` |
| `…/auditlib/render.py` | Tool ledger includes synthesized `not_requested` rows |
| `tests/fixtures/dotnet-app/` (new) | ASP.NET Core solution with planted issues |
| `references/*.md`, `SKILL.md` ×3, `methodology.md`, `AGENTS.md`, `README.md` | Docs and version |

---

### Task 1: .NET fixture and project-file reading

**Files:**
- Create: `tests/fixtures/dotnet-app/` with:
  - `DotnetApp.sln` listing `src/Shop.Api/Shop.Api.csproj`, `src/Shop.Data/Shop.Data.csproj` and `tests/Shop.Tests/Shop.Tests.csproj`;
  - `global.json` (`{"sdk": {"version": "11.0.100", "rollForward": "latestFeature"}}`);
  - `Directory.Packages.props` (central package management);
  - `tools/Standalone/Standalone.csproj`, a console project listed by no solution.
- Create: `software-project-audit/skills/audit/scripts/auditlib/dotnet.py`
- Test: `tests/test_dotnet.py`

**Fixture content:**
- **`Shop.Api`:** `Sdk="Microsoft.NET.Sdk.Web"`, `net11.0`. A minimal API `Program.cs` with:
  - one endpoint without authorization;
  - a `Thread.Sleep` in a handler;
  - a generic fake secret: a high-entropy string in `appsettings.Development.json` under a key like `"ApiSigningValue"`, matching only Gitleaks' generic rule.
- **`Shop.Data`:** references `Microsoft.EntityFrameworkCore.SqlServer`, `Dapper`, `linq2db` and `Microsoft.Data.SqlClient`, plus a `System.Data.Linq` usage file under `#if NETFRAMEWORK` so it still compiles. It has one unsafe and one safe call per library:
  - EF `FromSqlRaw("…" + id)` / `FromSqlInterpolated($"…{id}")`;
  - Dapper `conn.Query<Order>($"…{id}")` / `conn.Query<Order>("… @id", new { id })`;
  - linq2db `db.Query<Order>("…" + id)` / `db.FromSql<Order>($"…{id}")`;
  - LINQ to SQL `ctx.ExecuteQuery<Order>(string.Format("…{0}", id))` / `ctx.ExecuteQuery<Order>("… {0}", id)`;
  - ADO.NET `new SqlCommand("…" + id, conn)` / `cmd.Parameters.AddWithValue`.

  Also an outdated `Newtonsoft.Json` version that has a published advisory, and `Migrations/` with one EF migration.
- **`Shop.Tests`:** xUnit, `Microsoft.NET.Test.Sdk`, `coverlet.collector`, two passing tests.
- No `bin/`, no `obj/`, no lockfile in git. Add a `.gitignore` with `bin/ obj/`.

**Interfaces:**
- Produces in `auditlib/dotnet.py`:
  - `PROJECT_EXTS = (".csproj", ".fsproj", ".vbproj")`
  - `solution_projects(path: Path) -> list[str]`: project paths listed by a `.sln` (lines `Project("{…}") = "Name", "rel\\path.csproj", …`) or `.slnx` (`<Project Path="…"/>`). Paths are relative to the solution's directory, with `/` separators and only `PROJECT_EXTS` kept. `.slnx` uses the DTD-rejecting XML read.
  - `project_facts(path: Path) -> dict` with keys:
    - `target_frameworks: list[str]`;
    - `package_refs: list[str]` (from `PackageReference Include`);
    - `is_test: bool`;
    - `sdk: str | None`.
  - `is_test` is true for `<IsTestProject>true</IsTestProject>` or a reference to `Microsoft.NET.Test.Sdk`, or to a name starting with `xunit`, `NUnit`, `MSTest` or `TUnit`.
  - `data_access(package_refs: list[str], source_texts: list[str]) -> list[str]`: the sorted values from Global Constraints. Mapping:
    - `Microsoft.EntityFrameworkCore*` → `ef-core`;
    - `EntityFramework` → `ef6`;
    - `Dapper*` → `dapper`;
    - `linq2db*` → `linq2db`;
    - `Microsoft.Data.SqlClient`, `System.Data.SqlClient`, `Npgsql*`, `MySqlConnector`, `MySql.Data`, `Microsoft.Data.Sqlite*`, `Oracle.ManagedDataAccess*` → `ado-net`;
    - any source text containing `using System.Data.Linq` → `linq-to-sql`.
  - `migration_tools(package_refs, dirs) -> list[str]`: from `FluentMigrator*`, `dbup*`/`DbUp*`, `linq2db.Migrations*` (hypothetical name prefixes are fine) and EF `Migrations` folders. Values: `ef-migrations`, `fluentmigrator`, `dbup`, `linq2db-migrations`.

- [ ] **Step 1: Write the failing tests** in `tests/test_dotnet.py`:
  - `test_solution_projects_sln` asserts the fixture `.sln` returns `["src/Shop.Api/Shop.Api.csproj", "src/Shop.Data/Shop.Data.csproj", "tests/Shop.Tests/Shop.Tests.csproj"]`. Solution folders, i.e. `Project` lines whose path has no project extension, are excluded.
  - `test_solution_projects_slnx`: an inline `.slnx` written to `tmp_path` gives the same list form.
  - `test_slnx_with_doctype_rejected`: raises `ValueError`.
  - `test_project_facts_test_project`: `Shop.Tests` has `is_test is True` and `target_frameworks == ["net11.0"]`. The `.csproj` uses `<TargetFrameworks>net10.0;net11.0</TargetFrameworks>` in a second inline case, which gives `["net10.0", "net11.0"]`.
  - `test_data_access_mapping`: `data_access(["Microsoft.EntityFrameworkCore.SqlServer", "Dapper", "linq2db", "Microsoft.Data.SqlClient"], ["using System.Data.Linq;"]) == ["ado-net", "dapper", "ef-core", "linq-to-sql", "linq2db"]`. A separate assertion: `data_access(["EntityFramework"], []) == ["ef6"]`.
- [ ] **Step 2: Run** `uv run pytest tests/test_dotnet.py -v`. Expected: FAIL, `ModuleNotFoundError: auditlib.dotnet`.
- [ ] **Step 3: Implement `auditlib/dotnet.py`** with the signatures above. Parse project files with `xml.etree.ElementTree` after the DTD check. Strip XML namespaces, because old-style projects use the MSBuild namespace.
- [ ] **Step 4: Run** `uv run pytest tests/test_dotnet.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(discover): read dotnet solutions and project files` (fixture and module together).

### Task 2: Discover .NET packages

**Files:**
- Modify: `…/auditlib/discover.py` (`EXCLUDED_DIRS`, `UNSUPPORTED`, package loop, tests loop, `stacks`, AI detection, `migrations_dirs`)
- Modify: `…/auditlib/hostenv.py` (`snapshot` uses its own set)
- Test: `tests/test_discover.py`, `tests/test_hostenv.py`

**Interfaces:**
- Consumes: `dotnet.solution_projects`, `dotnet.project_facts`, `dotnet.data_access`, `dotnet.migration_tools`.
- Produces:
  - **Exclusion sets:** `discover.EXCLUDED_DIRS` gains `"bin"` and `"obj"`. `hostenv.SNAPSHOT_EXCLUDED = EXCLUDED_DIRS - {"bin", "obj"}`, used by `snapshot()`. `scanners._EXCLUDED` keeps using `EXCLUDED_DIRS`.
  - **Package shape:** a `dotnet` package dict has the common keys (`path`, `ecosystem="dotnet"`, `manager="dotnet"`, `manifest`, `lockfile`, `runtime_version`, `runtime_version_source`, `test_runner`, `has_tests`), plus:
    - `projects: list[str]`, project-relative project files, sorted;
    - `test_projects: list[str]`;
    - `data_access: list[str]`;
    - `migration_tools: list[str]`;
    - `central_packages: bool`.
  - **Keys on other ecosystems:** Python and JS packages do not get these keys. Change the final `keys` filter to keep these extra keys only when `ecosystem == "dotnet"`.
  - **Package paths:** `path` is the solution's directory. When one directory holds several solutions, `path` is `<dir>/<SolutionFile.sln>` (`<SolutionFile.sln>` alone at the root). When there's only one, `path` is just the directory (`.` at the root). A project file no solution lists is its own package at its directory, with `manifest` set to the project file.
  - **Lock and runtime fields:**
    - `lockfile` is `"packages.lock.json"` if any listed project directory has one, else `None`;
    - `runtime_version` comes from `global.json` `sdk.version` (source `"global.json"`), else the highest `netX.Y` target framework (source: that project file);
    - `test_runner` is `"dotnet-test"` when `test_projects` is non-empty, else `None`;
    - `has_tests == bool(test_projects)`.
  - **Inventory-level fields:**
    - `ai_sdks` gains matches for the NuGet names `OpenAI`, `Anthropic`, `Azure.AI.OpenAI`, `Microsoft.Extensions.AI*`, `Microsoft.SemanticKernel*` and `LangChain*`;
    - `migrations_dirs` gains `Migrations` folders inside .NET projects.

- [ ] **Step 1: Write failing tests** in `tests/test_discover.py`:
  - `test_discover_dotnet_fixture` asserts:
    - `inv["stacks"] == ["dotnet"]` and `"dotnet" not in inv["unsupported_stacks"]`;
    - two packages: `"."` (the solution; `has_tests` True, `test_projects == ["tests/Shop.Tests/Shop.Tests.csproj"]`, `runtime_version == "11.0.100"`, `runtime_version_source == "global.json"`, `data_access == ["ado-net", "dapper", "ef-core", "linq-to-sql", "linq2db"]`, `"ef-migrations" in migration_tools`, `central_packages is True`) and `"tools/Standalone"` (`has_tests` False, `test_runner is None`, `manifest == "tools/Standalone/Standalone.csproj"`).

    Also check that the set of inventory top-level keys is unchanged. Adjust `test_discover_reports_unsupported_stack` so it still asserts `go`.
  - `test_discover_two_solutions_one_dir`: two `.sln` files at the root give package paths `"A.sln"` and `"B.sln"`.
  - `test_discover_skips_bin_obj`: a `.cs` file under `src/X/bin/` and a `.csproj` under `obj/` are not counted or discovered.
  - `test_snapshot_sees_bin_obj` in `tests/test_hostenv.py`: a file written under `bin/` between two snapshots appears in `changed_paths`.
  - `test_discover_dotnet_ai_sdk`: a `.csproj` referencing `Microsoft.SemanticKernel` adds it to `ai_sdks`.
  - `test_discover_mixed_dotnet_and_ts`: the dotnet fixture plus a `web/package.json` with vitest gives `stacks == ["dotnet", "javascript"]` and both packages.
  - `test_discover_fsproj_counts_as_dotnet`: a lone `Lib.fsproj` gives a `dotnet` package.
- [ ] **Step 2: Run** `uv run pytest tests/test_discover.py tests/test_hostenv.py -v`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** in `discover.py` and `hostenv.py` as the Interfaces block says. Only the presence of `go.mod`, `pom.xml` and the others still adds to `unsupported_stacks`.
- [ ] **Step 4: Run** `uv run pytest -m "not docker and not hostrun"`. Expected: PASS (fix any existing test that pinned `UNSUPPORTED` containing dotnet).
- [ ] **Step 5: Commit** `feat(discover): detect dotnet solutions as a supported stack`

### Task 3: Scanners for .NET and the C# data-access rules

**Files:**
- Create: `…/assets/semgrep/csharp-data-access.yml`
- Create: `tests/data/semgrep-csharp/csharp-data-access.cs` (the annotated test target; Semgrep pairs it with the rule file by name when you copy both into one temp dir)
- Modify: `…/assets/tool-versions.json` (`"p/csharp"` added to `semgrep_packs`)
- Modify: `…/assets/scanner.Dockerfile` (`COPY semgrep/ /rules/local/`, then `chmod`)
- Modify: `…/auditlib/dockerutil.py`: `image_tag` hashes the bytes of every file under `assets/semgrep/` (sorted by name) as well as the versions and Dockerfile
- Modify: `…/auditlib/scanners.py`:
  - `_semgrep_argv` adds `--config /rules/local/csharp-data-access.yml` when `"dotnet"` is in stacks;
  - `_semgrep_applies`, lizard and jscpd include `"dotnet"`;
  - a new NuGet partial check for osv-scanner and trivy.
- Test: `tests/test_scanners.py`, `tests/test_dockerutil.py`, `tests/test_scanner_image.py` (docker)

**Rules:**
- **Rule IDs** in `csharp-data-access.yml`:
  - `csharp-sqli-efcore-raw`, `csharp-sqli-ef6-raw`, `csharp-sqli-dapper`, `csharp-sqli-linq-to-sql`, `csharp-sqli-linq2db`, `csharp-sqli-adonet`.
- **Metadata on each rule:**
  - `cwe: ["CWE-89: Improper Neutralization of Special Elements used in an SQL Command ('SQL Injection')"]`;
  - `owasp: ["A05:2025 - Injection"]`, using the same OWASP label form `parsers._owasp` already accepts (check the existing `p/` packs' metadata form and match it);
  - `severity: ERROR` and `confidence: MEDIUM`.
- **What each rule flags:** the sink receives a string built by `+`, `string.Format`, `string.Concat`, or `$"…"` holding interpolation holes, when it is passed as a plain `string`.
- **Not flagged:**
  - EF `FromSql`, `FromSqlInterpolated` and `ExecuteSqlInterpolated`;
  - linq2db overloads that take `FormattableString`;
  - constant strings.

**Partial check:**
- `_nuget_partial(inv) -> str | None` returns `"no NuGet lock data in: <paths>"` for `dotnet` packages whose `lockfile is None`, else `None`.
- `ScannerSpec` gets a new optional field `inventory_partial: Optional[Callable[[dict], Optional[str]]] = None`, which `_run_one` applies after a `completed` parse. It sets `partial` and appends to `reason`.
- Wire it into osv-scanner and trivy.

- [ ] **Step 1: Write failing tests:**
  - **`test_semgrep_argv_adds_local_rules_for_dotnet`:** with stacks `["dotnet"]`, the argv contains `"/rules/local/csharp-data-access.yml"`; with stacks `["python"]` it doesn't.
  - **`test_lizard_jscpd_semgrep_apply_to_dotnet`:** each spec's `applies({"stacks": ["dotnet"]})` is True.
  - **`test_osv_partial_without_nuget_lock`:** `_nuget_partial` with a dotnet package `lockfile=None` returns a string naming its path; with `"packages.lock.json"` it returns None.
  - **`test_image_tag_changes_with_local_rules`** (`test_dockerutil.py`): `image_tag(v, d, rules_bytes=b"a") != image_tag(v, d, rules_bytes=b"b")`. Extend the `image_tag` signature with a keyword `rules_bytes: bytes = b""`.
  - **`test_csharp_rules_semgrep_test`** (docker, in `test_scanner_image.py`):
    - copy the rule file and `csharp-data-access.cs` into `tmp_path`;
    - run `semgrep --test --metrics=off /work` in the scanner image with `tmp_path` mounted at `/work`, read-only;
    - assert exit 0.

    The `.cs` file carries a `// ruleid: <id>` line above each unsafe call and `// ok: <id>` above each safe one, covering every row of the spec's sink list (EF Core, EF6, Dapper, LINQ to SQL, LinqToDB, ADO.NET).
- [ ] **Step 2: Run** `uv run pytest tests/test_scanners.py tests/test_dockerutil.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the rules file, then the Dockerfile `COPY`, the `image_tag` change and the scanner changes above.
- [ ] **Step 4: Run** `uv run pytest tests/test_scanners.py tests/test_dockerutil.py -v`, then `uv run pytest tests/test_scanner_image.py -m docker -k csharp -v`. Expected: PASS.
- [ ] **Step 5: Docker integration.** Add `test_scan_end_to_end_dotnet_fixture` to `tests/test_scan_integration.py`, modeled on the Python one. Assert that:
  - semgrep, lizard and jscpd are `completed`;
  - `leads.json` holds a lead with `rule_id` ending in `csharp-sqli-dapper` at `src/Shop.Data/…`;
  - osv-scanner is `partial` or `completed` with the NuGet reason when it is partial;
  - gitleaks reports the planted generic secret, redacted;
  - the host fixture tree is unchanged.

  Record which .NET files the pinned OSV-Scanner and Trivy read, as a comment in the test. If neither reads `Directory.Packages.props` or `.csproj`, keep the partial behavior as is.
- [ ] **Step 6: Commit** in two parts: `feat(scanners): add c# data-access semgrep rules` (rules, image, tests), then `feat(scanners): run semgrep, lizard and jscpd on dotnet projects`.

### Task 4: Parsers for .NET host output

**Files:**
- Create: `tests/data/test-output/dotnet.trx`, `dotnet-coverage.cobertura.xml`, `dotnet-coverage-2.cobertura.xml`, `dotnet-analyzers.sarif`, `dotnet-vulnerable.json`. These are real outputs recorded from the fixture with the local .NET SDK 11.0.101, trimmed. Note the recording command in `tests/data/test-output/README.md`.
- Modify: `…/auditlib/coverage_parse.py`, `…/auditlib/parsers.py`
- Test: `tests/test_coverage_parse.py`, `tests/test_parsers.py`

**Interfaces (produces):**
- **`coverage_parse.parse_trx(paths: list) -> dict`:** keys `passed`, `failed`, `skipped`, `errors`, summed over files. It reads `UnitTestResult/@outcome`:
  - `Passed` counts as passed;
  - `Failed` counts as failed;
  - `NotExecuted` and `Inconclusive` count as skipped;
  - `Error`, `Timeout` and `Aborted` count as errors.

  Namespaces are stripped.
- **`coverage_parse.parse_cobertura(paths: list) -> dict`:** keys `line_pct`, `branch_pct` (None when there are no branches) and `files`. It sums `lines-covered`/`lines-valid` and `branches-covered`/`branches-valid` from each root `<coverage>`, and counts distinct `class/@filename`. It never averages rates.
- **`parsers.parse_sarif(path: Path, project_root: str, tool: str = "dotnet-analyzers") -> list[Lead]`:** one Lead per `runs[].results[]`:
  - `rule_id` from `ruleId`;
  - `message` from `message.text`;
  - `path` and `start_line` from the first `locations[].physicalLocation`. Turn the URI into a path relative to `project_root`. Leads pointing outside it, or into `bin/`/`obj/`, are dropped.
  - `severity_hint` from `level`: `error` → High, `warning` → Medium, `note` → Low;
  - `cwe` from a curated map `DOTNET_RULE_CWE` in `parsers.py`: CA2100 → CWE-89; CA3001 → CWE-89; CA3002 → CWE-79; CA3003 → CWE-22; CA3006 → CWE-78; CA3075 → CWE-611; CA3147 → CWE-352; CA5350/CA5351 → CWE-327; CA2300–CA2330 (BinaryFormatter and other insecure deserializers) → CWE-502; CA5359/CA5386/CA5397 → CWE-295.
- **`parsers.parse_dotnet_vulnerable(path: Path, manifest: str) -> list[Lead]`:** one Lead per `projects[].frameworks[].topLevelPackages[]` and `transitivePackages[]` with `vulnerabilities[]`:
  - `tool="dotnet-vulnerable"`;
  - `rule_id` is the advisory ID, taken from the last path part of `advisoryurl` (for example `GHSA-xxxx`);
  - `path` is the project's path relative to the project root;
  - `severity_hint` from `severity`: Critical, High, Moderate → Medium, Low;
  - `extra` holds `{"package": id, "version": resolvedVersion, "ecosystem": "NuGet", "ids": [ghsa], "aliases": [], "transitive": bool}`.

  This shape lets `dedupe._advisory_keys` merge it with OSV-Scanner and Trivy leads of the same package and advisory.

- [ ] **Step 1: Write failing tests:**
  - **`test_parse_trx_counts`:** the counts equal the recorded run (2 passed, 0 failed, 0 skipped, 0 errors), and two copies of the file sum to 4 passed.
  - **`test_parse_trx_rejects_doctype`:** raises `ValueError`.
  - **`test_parse_cobertura_merges_by_sum`:** two files with known totals give `line_pct == round((c1+c2)/(v1+v2)*100, 2)`.
  - **`test_parse_sarif_maps_cwe_and_drops_bin`:** a recorded CA2100 result gives `cwe == ["CWE-89"]`, `tool == "dotnet-analyzers"` and a relative `path`. An injected result in `obj/` is dropped.
  - **`test_parse_dotnet_vulnerable_transitive`:** the Newtonsoft.Json lead has `extra["ecosystem"] == "NuGet"` and the GHSA ID in `ids`.
  - **`test_dedupe_merges_dotnet_vulnerable_with_osv`:** a `dotnet-vulnerable` lead and an `osv-scanner` lead for the same package, path and GHSA merge into one, with both tools listed.
- [ ] **Step 2: Run** `uv run pytest tests/test_coverage_parse.py tests/test_parsers.py tests/test_dedupe.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the four parsers.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(tests-run): parse trx, cobertura, sarif and dotnet vulnerable output`

### Task 5: Plan the .NET host step and remove the package cap

**Files:**
- Create: `…/auditlib/dotnetenv.py`
- Modify: `…/auditlib/testplan.py`, `…/auditlib/hostenv.py` (credential names)
- Test: `tests/test_testplan.py`, `tests/test_hostenv.py`

**Interfaces (produces):**
- **`dotnetenv.sdk_version(cwd: Path, env: dict) -> str | None`:**
  - runs `[shutil.which("dotnet", path=env["PATH"]), "--version"]` in `cwd` with a 30 s timeout;
  - returns stdout stripped on exit 0, else None.

  This is the only thing the planner executes. `plan_tests` gains the keyword `sdk_probe=dotnetenv.sdk_version` so tests inject a fake.
- **`TestPlan` gains `steps: list`,** a list of dicts `{"phase": "build" | "test" | "vulnerable", "argv": list, "stdout": str | None}`:
  - `stdout` is a path to store stdout, used by `vulnerable`;
  - for Python and JS plans `steps` stays empty and `argv` is used as today;
  - for .NET plans `argv` is `[]` and `steps` holds the ordered commands;
  - `plan_digest` adds `"steps"` to its keys.
- **`TestPlan` also gains `tests: bool = True`,** False for a build-only .NET plan.
- **`testplan.AUDIT_TARGETS` (str):** the content of the MSBuild file the planner writes to `<out>/audit.targets`. It sets, per project:
  - `<ErrorLog>$(AuditSarifDir)$(MSBuildProjectName)-$(TargetFramework).sarif,version=2.1</ErrorLog>`;
  - `<EnableNETAnalyzers>true</EnableNETAnalyzers>`;
  - `<AnalysisModeSecurity>All</AnalysisModeSecurity>`;
  - `<TreatWarningsAsErrors>false</TreatWarningsAsErrors>`;
  - `<CodeAnalysisTreatWarningsAsErrors>false</CodeAnalysisTreatWarningsAsErrors>`.

  The planner writes it at **run** time, not plan time. `plan_tests` stays pure, so `testrun` writes it before the build step. Its path appears in the plan and the preview.
- **`.NET` steps for a package with manifest `M`, out dir `O`:**
  1. `build`: `["dotnet", "build", M, "--no-restore", "-nologo", "-p:CustomBeforeMicrosoftCommonTargets=" + O/"audit.targets", "-p:AuditSarifDir=" + O/"analyzers" + "/"]`
  2. `test` (only when `has_tests`): `["dotnet", "test", M, "--no-build", "--no-restore", "--logger", "trx", "--results-directory", O/"results"]`, plus `["--collect", "XPlat Code Coverage"]` when every test project references `coverlet.collector`. Otherwise the plan has a `temp_tools` entry of kind `dotnet-tool` (Task 6), and the step argv becomes `[<tool>/dotnet-coverage, "collect", "-f", "cobertura", "-o", O/"coverage.cobertura.xml", "--", "dotnet", "test", …same args…]`.
  3. `vulnerable`: `["dotnet", "list", M, "package", "--vulnerable", "--include-transitive", "--format", "json"]`, with `stdout = O/"vulnerable.json"`.
- **Artifacts:** `{"trx_dir": O/"results", "cobertura_dir": O/"results"}` (or `{"cobertura": O/"coverage.cobertura.xml"}` with dotnet-coverage), `"sarif_dir": O/"analyzers"` and `"vulnerable": O/"vulnerable.json"`.
- **Plan fields:**
  - `extra_env`: the four `DOTNET_*`/`CI` values from Global Constraints;
  - `environment`: `{"kind": "dotnet-sdk", "path": <sdk version>}`;
  - `bin_dirs`: empty.
- **Skip reasons:**
  - `"project not set up locally: dotnet SDK not found"` when `sdk_probe` returns None;
  - `"project not set up locally: <project> is not restored"` for the first listed project with no `obj/project.assets.json`.
- **Microsoft.Testing.Platform:** if `global.json` has `"test": {"runner": "Microsoft.Testing.Platform"}`, or any test project sets `<TestingPlatformDotnetTestSupport>true`, the test step is left out and the plan notes `"tests not run: Microsoft.Testing.Platform runner not supported yet"`. The build and vulnerable steps remain.
- **`.NET` packages with `has_tests` False** are planned (`tests=False`) **and** added to `skipped` with `"no tests"`. All other stacks keep the "no tests" skip as today.
- **No cap:** `MAX_RUNS` and its branch are deleted. `MANAGERS` gains `"dotnet"`.
- **Credentials:** `hostenv.CREDENTIAL_PREFIXES` gains `"NUGET_"` and `"NuGetPackageSourceCredentials_"`; `CREDENTIAL_NAMES` gains `"VSS_NUGET_EXTERNAL_FEED_ENDPOINTS"`.

- [ ] **Step 1: Write failing tests** in `tests/test_testplan.py`. Add a `_dotnet(path=".", **kw)` package helper and a `_restore(dir)` helper that writes `obj/project.assets.json` for each project.
  - **`test_dotnet_plan_steps_and_flags`:** for the restored fixture copy, the plan has `[s["phase"] for s in plan.steps] == ["build", "test", "vulnerable"]`. Every step argv contains `"--no-restore"` (except `list`, whose argv has no restore step), and none contains `"restore"` as `argv[1]`. The build argv has the `CustomBeforeMicrosoftCommonTargets` property. The test argv contains `"XPlat Code Coverage"`. `plan.extra_env["DOTNET_CLI_TELEMETRY_OPTOUT"] == "1"`.
  - **`test_dotnet_package_without_tests_gets_build_only_plan`:** the `tools/Standalone` package has phases `["build", "vulnerable"]`, `plan.tests is False`, and `{"package_path": "tools/Standalone", "reason": "no tests"}` in `skipped`.
  - **`test_dotnet_unrestored_project_skips_package`:** delete one project's `obj/project.assets.json`. The package is in `skipped` with a reason starting `"project not set up locally:"` and naming that project. No plan is made for it.
  - **`test_dotnet_no_sdk_skips`:** `sdk_probe=lambda cwd, env: None` gives the reason `"project not set up locally: dotnet SDK not found"`.
  - **`test_dotnet_without_coverlet_uses_dotnet_coverage`:** remove `coverlet.collector` from the test `.csproj` in the copy. `plan.temp_tools[0]["kind"] == "dotnet-tool"`, and the test step `argv[1] == "collect"`.
  - **`test_dotnet_mtp_skips_test_step`:** the phases are `["build", "vulnerable"]` and the note above is present.
  - **`test_no_package_cap`:** replace the existing cap test. 12 Python packages with venvs give 12 plans and no "cap" reason.
  - **`test_plan_digest_changes_with_steps`.**
  - **`test_nuget_credentials_stripped`** in `tests/test_hostenv.py`: `build_env({"NUGET_API_KEY": "x", "NuGetPackageSourceCredentials_feed": "y", "VSS_NUGET_EXTERNAL_FEED_ENDPOINTS": "z", "PATH": "/bin"}, [], {})` strips all three.
- [ ] **Step 2: Run** `uv run pytest tests/test_testplan.py tests/test_hostenv.py -v`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** `dotnetenv.py`, `_plan_dotnet(pkg, project, pkg_dir, out, tools, environ, sdk_probe, pins)`, and the `TestPlan`, `plan_tests` and `plan_digest` changes above.
- [ ] **Step 4: Run** `uv run pytest -m "not docker and not hostrun"`. Expected: PASS.
- [ ] **Step 5: Commit**, in two parts:
  - `feat(tests-run)!: remove the 10-package cap on test runs`, with the footer `BREAKING CHANGE: test --run plans every package; the "cap of 10 reached" skip reason no longer appears.`
  - `feat(tests-run): plan dotnet build, analyzers, tests and vulnerable lookup`.

### Task 6: Run the .NET steps and collect host leads

**Files:**
- Create: `…/auditlib/hostleads.py`
- Modify: `…/auditlib/testrun.py`, `…/auditlib/covtools.py`
- Modify: `…/assets/tool-versions.json`: `coverage_tools` gains `"dotnet-coverage": "<exact version>"`. Pick the current release on nuget.org and record it; NuGet verifies package signatures.
- Test: `tests/test_testrun.py`, `tests/test_covtools.py`

**Interfaces:**
- Consumes: `TestPlan.steps`, `TestPlan.tests`, `testplan.AUDIT_TARGETS`, and the Task 4 parsers.
- Produces:
  - **`TestResult` gains** `host_tools: dict` (`{"dotnet-analyzers": {"status", "reason", "leads"}, "dotnet-vulnerable": {…}}`, empty for Python and JS) and `tests_run: bool`.
  - **`testrun.PHASES`** becomes `("setup", "build", "test", "vulnerable")`. `exit_codes` has one key per phase.
  - **`run_test_plan`:** when `plan.steps` is non-empty:
    1. writes `AUDIT_TARGETS` to `<out>/audit.targets`;
    2. runs each step in order with the same env, process group, timeout, log cap and kill as the existing test run. The logs are `build.log`, `test.log` and `vulnerable.log`; `stdout` is redirected to the step's file instead when it is set.

    Each phase's outcome:
    - **Build exits non-zero:** `status="failed"`, `failed_phase="build"`, the test step is not run, `host_tools["dotnet-analyzers"]["status"] = "failed"` with the reason `"build failed (exit N); see build.log"`. The vulnerable step still runs, because it does not need a build.
    - **Build exits zero:** parse every `*.sarif` under `sarif_dir`. `dotnet-analyzers` becomes `completed`, or `partial` with the reason `"no SARIF for: <projects>"` when a listed project wrote none.
    - **Test step:** TRX and Cobertura come from `results/**/` (glob `*.trx` and `coverage.cobertura.xml`) or from the single `cobertura` artifact. The existing status rules apply: `completed` needs both counts and coverage.
    - **`vulnerable` exits non-zero, or its output does not parse:** `dotnet-vulnerable` is `failed`; otherwise it is `completed`.
    - **Build-only plans:** `status` reflects the build: `completed` when it exits 0. `tests_run=False`.
  - **`covtools.install` kind `dotnet-tool`:** argv `["dotnet", "tool", "install", "dotnet-coverage", "--tool-path", target, "--version", pin]`. On failure it notes `"coverage not measured: coverage tool install failed"`, and `testrun` then drops the `collect` wrapper with `strip_coverage_dotnet(argv) -> list`, which returns the args after `"--"`.
  - **`covtools.suggestion`:** for manager `dotnet` it returns ``"Add coverlet.collector to your test projects so coverage can be measured locally and in CI: `dotnet add <test project> package coverlet.collector`"``.
  - **`hostleads.write(paths: AuditPaths, leads: list[Lead]) -> None`** and **`hostleads.load(paths) -> list[Lead]`** for `raw/host-leads.json`. `write` replaces the file.
  - **`hostleads.missing_records(inventory: dict, runs: list[RunRecord]) -> list[RunRecord]`:** for each `dotnet` package with no `dotnet-analyzers:<path>` or `dotnet-vulnerable:<path>` run, it returns a `RunRecord(tool, None, [], <now>, 0.0, None, "not_requested", reason="host step not run: the developer did not agree to run project code, or test was not run")`.

- [ ] **Step 1: Write failing tests** in `tests/test_testrun.py`. Use fake `dotnet` scripts in a temp `bin/` on PATH: small `#!/bin/sh` scripts that write the recorded sample files to the paths given in their argv and exit with a chosen code, the same way the existing fake-runner tests work. Tests:
  - **`test_dotnet_steps_run_in_order_and_collect`:** the order of logs is build, test, vulnerable. `res.counts` and `res.coverage` come from the samples. `host_tools["dotnet-analyzers"]["status"] == "completed"` and `"dotnet-vulnerable"` is `completed`. `audit.targets` exists under `out/` and contains `ErrorLog`.
  - **`test_build_failure_marks_analyzers_failed_and_skips_tests`:** the fake build exits 1. The test step never runs (its fake would write a marker file, which is absent). `res.failed_phase == "build"`, the analyzers are `failed`, and the vulnerable step is `completed`.
  - **`test_build_only_plan_completes`:** `tests=False` gives `res.tests_run is False`, `res.status == "completed"`, `res.counts is None`.
  - **`test_bin_obj_writes_reported`:** the fake build writes `src/X/bin/a.dll`. The notes contain `"tests modified the working tree"` and name that path.
  - **`test_dotnet_coverage_install_failure_keeps_tests`** (`tests/test_covtools.py` or `test_testrun.py`): the fake `dotnet tool install` exits 1. The test step runs without the `collect` wrapper, and `"coverage not measured"` is in the notes.
- [ ] **Step 2: Run** `uv run pytest tests/test_testrun.py tests/test_covtools.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Refactor the existing single-command body of `run_test_plan` into `_run_step(argv, cwd, env, log, stdout_path, timeout) -> int`, used by every path, so the Python and JS behavior is unchanged. All existing `test_testrun.py` tests must still pass.
- [ ] **Step 4: Run** `uv run pytest -m "not docker and not hostrun"`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(tests-run): run dotnet build, analyzers and vulnerable lookup`

### Task 7: Record .NET tools in the CLI, leads and report

**Files:**
- Modify: `…/scripts/audit.py` (`_print_plan`, `cmd_test`, `cmd_scan`)
- Modify: `…/auditlib/render.py` (`tool_ledger` caller in the render entry point)
- Test: `tests/test_test_command.py`, `tests/test_render.py`, `tests/test_validate.py`

**Interfaces:**
- Consumes: `TestResult.host_tools`, `hostleads.*`, `scanners.collect_leads`, `dedupe.dedupe`.
- Produces:
  - **`audit.rebuild_leads(paths) -> int`:** writes `raw/leads.json` as `dedupe.dedupe(scanner leads from current scanner records + hostleads.load(paths))` and returns the count. `cmd_scan` calls it instead of writing `leads.json` itself. `cmd_test --run` calls it after writing `host-leads.json`.
  - **`_print_plan`** prints each step as `"  build: <cmd>"`, `"  test: <cmd>"` and `"  vulnerable: <cmd>"` for plans with steps. It also prints `"  writes: bin/ and obj/ in the project (the developer's normal build output)"` and `"  analyzer settings file: <out>/audit.targets"`.
  - **`cmd_test --run`:**
    - appends `tests:<pkg>` records only when `res.tests_run`;
    - appends `dotnet-analyzers:<pkg>` and `dotnet-vulnerable:<pkg>` `RunRecord`s from `res.host_tools`, with `counts={"leads": n}`;
    - `replace_runs` keeps records whose tool starts with none of `"tests:"`, `"dotnet-analyzers:"` and `"dotnet-vulnerable:"`;
    - writes `host-leads.json` from all results' host leads, then calls `rebuild_leads`.
  - **Rendering:** the render entry point passes `runs + hostleads.missing_records(inventory, runs)` to `tool_ledger`.
  - **`validate`:** a `tool_refs` entry such as `dotnet-analyzers:.` is accepted, since it is in `load_runs`. Verify this with a test; no code change is expected.

- [ ] **Step 1: Write failing tests:**
  - **`test_cmd_test_records_dotnet_tools`** (`test_test_command.py`, with fake `dotnet` as in Task 6): after `test --run`, the ledger has `tests:.`, `dotnet-analyzers:.` and `dotnet-vulnerable:.`. `leads.json` contains a `dotnet-analyzers` lead. A second `test --run` replaces the three records instead of duplicating them.
  - **`test_cmd_test_build_only_package_records`:** `tools/Standalone` has analyzer and vulnerable records, and no `tests:tools/Standalone` record.
  - **`test_scan_keeps_host_leads`:** with an existing `host-leads.json`, `rebuild_leads` after a scan keeps the host leads in `leads.json`. Use fake scanner records with no raw output, so no Docker is needed.
  - **`test_tool_ledger_marks_missing_dotnet_host_tools_not_requested`** (`test_render.py`): an inventory with a dotnet package and no host records gives two rows with state `not_requested`.
  - **`test_preview_names_bin_obj_writes`:** the stdout of `test` without `--run` contains `"bin/ and obj/"`.
- [ ] **Step 2: Run** `uv run pytest tests/test_test_command.py tests/test_render.py tests/test_validate.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** as above.
- [ ] **Step 4: Run** `uv run pytest -m "not docker and not hostrun"`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(cli): record dotnet host tools and merge host leads`

### Task 8: Real .NET host run

**Files:**
- Modify: `tests/test_hostrun_integration.py`, `tests/helpers.py` (add `restore_dotnet(project)`, which runs `dotnet restore` in the **temp copy** from the test harness, never from the skill)

- [ ] **Step 1: Write the tests:**
  - **`test_dotnet_fixture_host_run`** (`hostrun`; skips when `shutil.which("dotnet")` is None):
    - copy the fixture and restore it;
    - write the context; run discover, `test`, then `test --run`.

    Assert:
    - `tests:.` is `completed` with 2 passed and line coverage > 0;
    - `dotnet-analyzers:.` is `completed`, and `leads.json` has a CA2100 lead in `src/Shop.Data/`;
    - `dotnet-vulnerable:.` is `completed`, with a Newtonsoft.Json lead;
    - the SARIF dir holds one file per project and target framework (≥3);
    - every file the run changed lies under a `bin/` or `obj/` folder, or under `audit/`;
    - no `.csproj`, `.props` or lockfile changed.
  - **`test_dotnet_fixture_not_restored_is_skipped`:** without a restore, the package is skipped with the "not restored" reason, and no `dotnet build` ran: no `bin/` exists.
- [ ] **Step 2: Run** `uv run pytest tests/test_hostrun_integration.py -m hostrun -k dotnet -v`. Expected: PASS on the developer's machine (SDK 11.0.101), and SKIPPED only where no SDK is installed. If `CustomBeforeMicrosoftCommonTargets` does not produce one SARIF per project, fix `AUDIT_TARGETS` here and update the Task 5 test.
- [ ] **Step 3: Commit** `test: run the dotnet fixture on the host`

### Task 9: Methodology, profile, SKILL.md and repo docs

**Files:**
- Modify: `software-project-audit/skills/audit/references/methodology.md`:
  - top "Supported stacks" line;
  - §1 Safety boundary: the `bin/`/`obj/` exception;
  - §2 Stack row;
  - §3 Phase 1: the consent question names "build, analyze and run the tests";
  - §5 Language profiles: a .NET line;
  - §6.1 table: add `p/csharp` to the Semgrep row, plus the skill-owned C# data-access rules; lizard and jscpd "always" stays. Add two rows, "C# analyzers (.NET SDK CA rules)" and "NuGet vulnerable packages (`dotnet list package --vulnerable`)", marked "runs on the host in §6.2, not in the image";
  - §6.2: .NET in steps 1, 2, 3 and 5, plus "every package is run; there is no package cap";
  - §10 Scope section: no change beyond the stack name.
- Create: `…/references/profile-dotnet.md`, structured like `profile-python.md`. Its data-access section covers EF Core/EF6, Dapper, LINQ to SQL, LinqToDB and ADO.NET: safe and unsafe raw SQL, transactions, and N+1 and unbounded-query traps.
- Modify: `…/references/subagent-briefs.md` (name `profile-dotnet.md` wherever the Python and JS profiles are named), and `…/audit/SKILL.md`:
  - description and `compatibility` (".NET SDK on the host, only for the test step"), with the description ≤1024 chars;
  - "tests up to 10 packages" becomes "tests every package";
  - the Phase 1 consent wording;
  - the reference link to `profile-dotnet.md`.
- Modify: `AGENTS.md`:
  - the opening paragraph's stack list;
  - the safety boundary: the `bin/`/`obj/` exception;
  - the scope line: "No stacks other than Python, JS/TS and .NET".
- Modify: `README.md`: the stack list, and the .NET SDK under prerequisites for the test step.
- Test: `tests/test_skill_md.py`, `tests/test_references.py`, `tests/test_methodology.py`

- [ ] **Step 1: Write the failing test** `test_dotnet_profile_linked` in `tests/test_references.py`: `SKILL.md` links `references/profile-dotnet.md`, the file exists, and it names `Dapper`, `LINQ to SQL`, `LinqToDB` and `Entity Framework`.
- [ ] **Step 2: Run** `uv run pytest tests/test_references.py -v`. Expected: FAIL.
- [ ] **Step 3: Edit the docs** listed above.
- [ ] **Step 4: Run** `uv run pytest -m "not docker and not hostrun"`, then `uvx --from "git+https://github.com/agentskills/agentskills#subdirectory=skills-ref" skills-ref validate software-project-audit/skills/audit`. Expected: PASS.
- [ ] **Step 5: Commit** in three parts: `docs(methodology): add dotnet as a supported stack`, `docs(references): add the dotnet profile`, and `docs: describe dotnet support in agents.md and readme`.

### Task 10: .NET in every checklist

**Files:**
- Modify: all 11 `…/references/checklist-*.md`.
- Test: `tests/test_references.py`

- [ ] **Step 1: Write the failing test** `test_every_python_how_to_check_has_dotnet`: in each checklist, every check section containing `**How to check (Python):**` also contains `**How to check (.NET):**`.
- [ ] **Step 2: Run** `uv run pytest tests/test_references.py -k dotnet -v`. Expected: FAIL, listing the sections.
- [ ] **Step 3: Write the .NET sections,** matching the style of the existing ones. Write one subagent-sized batch per checklist; the checklists are independent. Required content:
  - **D01:** `Program.cs`, `builder.Services`, `app.Map*`, `Sdk="Microsoft.NET.Sdk.Web"`, Worker `BackgroundService`, Azure Functions `host.json`, project references between solution projects.
  - **D03:** `[Authorize]`/`[AllowAnonymous]`, `RequireAuthorization` and fallback policies; SQL injection sinks per `data_access` library (the exact list in the spec, section 2); `BinaryFormatter` and other insecure serializers; `Process.Start` with user input; XXE via `XmlDocument`/`XmlReaderSettings.DtdProcessing`; Data Protection keys; antiforgery; CORS `AllowAnyOrigin` with credentials.
  - **D04:** `Directory.Packages.props`, `packages.lock.json` presence, `NuGetAudit`, target framework end-of-support.
  - **D05:** per library: migrations (EF migrations, FluentMigrator, DbUp, linq2db), transactions (`TransactionScope`, `BeginTransaction`, `SaveChanges` boundaries), constraints.
  - **D06:** xUnit, NUnit, MSTest and TUnit; `WebApplicationFactory` integration tests; coverlet.
  - **D09:** `ILogger`, Serilog, OpenTelemetry, health checks.
  - **D10:** EF lazy loading and missing `Include`, Dapper calls in loops, `ToList()` before filtering, missing `Take`, sync-over-async (`.Result`, `.Wait()`), missing `CancellationToken`.
- [ ] **Step 4: Run** `uv run pytest -m "not docker and not hostrun"`. Expected: PASS, including `test_every_check_has_a_checklist_section`.
- [ ] **Step 5: Commit** `docs(references): add dotnet how-to-check steps to every checklist`

### Task 11: c4 guidance, report check, version 1.3.0

**Files:**
- Modify: `software-project-audit/skills/c4/references/c4-diagrams.md`: a `.NET:` bullet under Container, Component and Code, and evidence lines, taken from spec section 5.
- Modify: `software-project-audit/skills/c4/SKILL.md` description: add ".NET" to the stack list; keep it ≤1024 chars.
- Modify: `software-project-audit/skills/report/SKILL.md` and its `references/content-guide.md`, only if they list stacks. `grep -n "Python" …` first.
- Modify: version `1.3.0` in `software-project-audit/.claude-plugin/plugin.json`, `software-project-audit/plugin.json`, and the three `SKILL.md` `metadata.version`.
- Test: `tests/test_c4_skill.py`, `tests/test_report_skill.py`, `tests/test_plugin_package.py`

- [ ] **Step 1: Write the failing test** `test_c4_guide_covers_dotnet` in `tests/test_c4_skill.py`: `c4-diagrams.md` contains `.NET` under each of the Container, Component and Code bullets, and `ASP.NET Core`.
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Edit** the c4 guide and description, and bump the versions.
- [ ] **Step 4: Report check.** In `tests/test_report_skill.py`, add `test_report_facts_accept_dotnet_ledger`: build facts from `tests/data/valid-audit` with its ledger extended by `dotnet-analyzers:.` and `dotnet-vulnerable:.` records. Assert that `report.py facts` succeeds and lists both tools. If it fails, fix `reportlib` in this task.
- [ ] **Step 5: Full verification.** Run:
  - `uv run pytest` (full suite, Docker running);
  - `skills-ref validate` for all three skills;
  - `claude plugin validate --strict software-project-audit`.

  Expected: all PASS, with hostrun .NET tests SKIPPED only if the SDK is absent.
- [ ] **Step 6: Commit,** in three parts: `docs(c4): map dotnet projects to c4 levels`, `test(report): cover dotnet host tools in report facts`, and `chore(plugin): bump version to 1.3.0 for dotnet support`.
