# .NET support across the plugin: design

Date: 2026-12-24. Status: approved 2026-12-24.

## Intent

Make .NET (C#) a third supported stack, next to Python and JavaScript/TypeScript. Every skill should treat a .NET project the way it treats a Python or JS/TS project today:
- the `audit` skill: discovery, scanners, the architecture review and every other domain, the security review (OWASP/CWE), the unit-test and coverage run, the report;
- the `report` skill: the PDF of a .NET audit;
- the `c4` skill: diagrams of a .NET codebase.

The user's request is parity: "we do all similar to Python and TypeScript/JavaScript projects: diagrams, architecture review, security review, full audit".

## Goals

- `discover` reports .NET projects as a supported stack (`dotnet`), with packages, managers, lockfiles, runtime versions, test runners and tests, instead of listing `dotnet` under `unsupported_stacks`.
- The scanners that can read C# or NuGet files run on .NET projects.
- **The .NET SDK analyzers run on the host**, as part of the confirmed test step: the built-in CA security and quality rules, plus `dotnet list package --vulnerable`. They are the .NET counterpart of Bandit and Ruff. (This is approach B, chosen by the user.)
- `test --run` runs `dotnet test` with coverage in the developer's prepared environment, under the same two-step consent, preview, isolation and recording rules as pytest and vitest/jest.
- The methodology, the 11 domain checklists, a new `profile-dotnet.md`, the subagent briefs, the c4 mapping guide and the skill descriptions all cover .NET. Every check that has a "How to check (Python)" section also gets a "How to check (.NET)" section.
- The audit of a mixed repository (for example an ASP.NET Core API with a React frontend) covers both stacks.
- **Data access is covered for every common .NET library, not only Entity Framework:**
  - EF Core and EF6;
  - Dapper;
  - LINQ to SQL (`System.Data.Linq`);
  - LinqToDB (linq2db);
  - raw ADO.NET.

  Each one is covered in discovery, the SQL-injection scan, the checklists (D03, D05, D10) and the profile. (User requirement, added 2026-12-24.)

## Non-goals

- No .NET SDK in the scanner image and no NuGet restore or MSBuild build inside a container (approach C was rejected).
- No other new stacks: Go, Java, Ruby, PHP and Rust stay in `unsupported_stacks`.
- No F# or VB.NET-specific guidance. Their projects (`.fsproj`, `.vbproj`) are discovered and tested the same way, but the checklists and Semgrep rules target C#.
- No change to the report skill's look or page set.

## Anti-goals (failure even if it works)

- **Restoring or installing:** the skill restores NuGet packages, installs a workload or SDK, or edits a `.csproj`, `Directory.*.props`, `packages.lock.json` or `global.json`. For example, adding `coverlet.collector` to a test project to get coverage is not allowed.
- **Running without consent:** project code, including MSBuild targets in a build, runs without the developer's recorded yes and preview confirmation.
- **Empty means clean:** a .NET project with no `packages.lock.json` gets a clean dependency result because OSV-Scanner found nothing to read. Missing lock data is `partial`, never clean.
- **Silent analyzers:** the analyzers did not run (the developer declined, or the build failed), but the report presents C# security as scanned.
- **Telemetry:** the .NET CLI sends telemetry during the run.

## Constraints

From `AGENTS.md` and the methodology. All of these still hold:
- **Skill scripts:**
  - Python ≥3.9, stdlib only;
  - argv lists, never a shell;
  - XML from the project's run is untrusted: size caps, no DTDs or entities (as `coverage_parse.py` does now).
- **Versions:**
  - every new tool version is pinned in `assets/tool-versions.json`;
  - check IDs are parsed from the methodology, never hard-coded;
  - vocabularies are unchanged.
- **Release:** the plugin version bumps in all five places, to 1.3.0 (a new stack is a feature).
- **Tests:** TDD. Tests that need the .NET SDK are `hostrun`-marked and skip when `dotnet` is not on PATH. Parser tests use real recorded output in `tests/data/`.
- **Scope rule:** the "No .NET or other stacks" rule in `AGENTS.md` becomes "No stacks other than Python, JS/TS and .NET". README and methodology "Supported stacks" change to match.

## Approaches

Three ways were weighed. They differ in how deep the automated C# security and lint coverage goes. Python has Bandit and Ruff, and there is no close source-only equivalent for C#.

| | Approach | Trade-off |
|---|---|---|
| A | Source-only: Semgrep `p/csharp`, plus the existing tools that read C# or NuGet files | Smallest change, but thin automated C# security coverage |
| **B** | **A + the .NET SDK's built-in analyzers and `dotnet list package --vulnerable`, run on the host in the confirmed test step** | Nearly matches Python. Needs consent to run, and falls back to A when the developer declines |
| C | A + the .NET SDK in the scanner image, building there | Always runs. But MSBuild targets in the project are arbitrary code, so this breaks "project code runs only in `test --run`". It also adds about 700 MB to the image |

**The user picked B.**

## Design

### 1. Discovery (`discover.py`)

- **Stack:** remove `dotnet` from `UNSUPPORTED`. The ecosystem is `dotnet` and the manager is `dotnet`; add it to `MANAGERS` in `testplan.py`.
- **Package unit:** one package per solution (`*.sln`, `*.slnx`), at the solution's directory. A project file (`*.csproj`, `*.fsproj`, `*.vbproj`) that no solution lists becomes its own package, at its directory.
  - A project is "listed" if a solution references it.
  - Parse `.sln` `Project(...) = "...", "<path>"` lines and `.slnx` `<Project Path=...>` with the safe XML rules.
  - A directory with several solutions: one package per solution, keyed by the solution file, so `path` stays unique. The builder picks the key format and records it in the schema.
- **Package fields:**
  - `manifest`: the solution or project file.
  - `lockfile`: `packages.lock.json` if any project in the package has one, else `null`. Central package management (`Directory.Packages.props`) is recorded too.
  - `runtime_version`: `global.json` `sdk.version` first (source `global.json`). Otherwise the highest `<TargetFramework>` or `<TargetFrameworks>` found (source: the project file).
- **Tests:**
  - A project is a test project if it has `<IsTestProject>true</IsTestProject>` or references `Microsoft.NET.Test.Sdk`, `xunit*`, `NUnit*`, `MSTest*` or `TUnit`.
  - `has_tests` is true if the package contains one.
  - `test_runner` is `dotnet-test`.
- **Skipped directories:** discovery skips `bin` and `obj`. The test-run snapshot does not (see decision 3).
- **AI profile:** extend the AI package detection with the NuGet names `OpenAI`, `Anthropic`, `Azure.AI.OpenAI` and `Microsoft.Extensions.AI*`, and the prefixes `Microsoft.SemanticKernel*` and `LangChain*`.
- **Data-access libraries:** record each .NET package's data-access libraries from its `PackageReference`s and `Directory.Packages.props`, in a new inventory field `data_access`:
  - `Microsoft.EntityFrameworkCore*` / `EntityFramework` → `ef-core` / `ef6`;
  - `Dapper*` → `dapper`;
  - `linq2db*` → `linq2db`;
  - `Microsoft.Data.SqlClient` / `System.Data.SqlClient` / `Npgsql` / `MySqlConnector` / `Microsoft.Data.Sqlite` → `ado-net`;
  - LINQ to SQL, which has no NuGet package: a `System.Data.Linq` reference or `using System.Data.Linq` → `linq-to-sql`.

  Migration tools are recorded as well: EF migrations folders, FluentMigrator, DbUp and the linq2db migrations. The D05 checklist and the agent use this field to choose which "How to check" steps apply.
- **Inventory schema:** the schema in `assets/` gets the new ecosystem, manager, runner and `data_access` values.

### 2. Scanners in the image

- **Semgrep:** add `p/csharp` to `semgrep_packs`. It is snapshotted into the image at build, like the other packs.
- **Lizard and jscpd:** apply when the `dotnet` stack is present. Both read C#.
- **OSV-Scanner and Trivy:** they read NuGet lock data. Before relying on either, the builder checks against recorded real output which .NET files each reads in the pinned version: `packages.lock.json`, `packages.config`, `*.deps.json`, `Directory.Packages.props`, `*.csproj`.
  - A .NET package with no file either tool can read gets the state `partial`, with the reason "no NuGet lock data".
  - Host step 4 below then supplies the resolved, transitive picture.
- **Data-access rules:** `p/csharp` does not cover every library's raw-SQL entry points. The skill therefore ships its own Semgrep rules file, `assets/semgrep/csharp-data-access.yml`, versioned with the skill and passed with `--config` next to the packs.
  - **What the rules flag:** SQL built by string concatenation, `string.Format`, or interpolation into a plain `string` (not a `FormattableString`), when that SQL reaches one of these sinks:
    - **EF Core / EF6:** `FromSqlRaw`, `ExecuteSqlRaw(Async)`, `SqlQueryRaw`, `Database.SqlQuery` (EF6), `ExecuteSqlCommand` (EF6, EF Core ≤2).
    - **Dapper:** `Query*`, `Execute*`, `ExecuteScalar*`, `QueryFirst*`, `QuerySingle*`, `QueryMultiple*` on `IDbConnection`. An interpolated `$"..."` string is unsafe here, because Dapper does not parameterize interpolation.
    - **LINQ to SQL:** `DataContext.ExecuteQuery` and `ExecuteCommand`.
    - **LinqToDB:** `FromSql`, `Query<T>`, `Execute`, `SetCommand` and `DataConnection.Execute*`, when passed a plain `string`.
    - **ADO.NET:** `SqlCommand`/`DbCommand` `CommandText` and constructor arguments.
  - **What the rules leave alone:** safe forms such as EF `FromSql`/`FromSqlInterpolated` with an interpolated `FormattableString`, `@param` placeholders with a parameter object, and linq2db's `FormattableString` overloads. A false positive on these would be noise.
  - **Leads only:** as with every scanner, a hit is a lead. The agent confirms the data flow before it becomes a finding.
  - **Tests:** each rule gets positive and negative cases, using Semgrep's `ruleid:`/`ok:` annotations, under `tests/data/semgrep-csharp/`. A docker-marked test runs `semgrep --test` on them.
- **Unchanged:** Gitleaks, Checkov, Hadolint, zizmor and actionlint apply as now.
- **Not applicable to C#:** Bandit and Ruff stay Python-only.

### 3. The host step: build, analyze, test (`testplan.py`, `testrun.py`, `covtools.py`)

For each .NET package, tests or not, with consent recorded (decisions 1 and 2), the plan has these steps, previewed and confirmed together:

1. **Environment check (no execution):**
   - `dotnet` is on PATH, and `dotnet --version` satisfies `global.json` if there is one. Running `dotnet --version` is the SDK, not project code.
   - Every project in the package has `obj/project.assets.json`, which means it is restored.
   - If either check fails, the package is skipped with "project not set up locally: …".
2. **Build with analyzers:**
   - `dotnet build <manifest> --no-restore` with the SDK's analyzers turned up: `EnableNETAnalyzers=true`, `AnalysisMode` raised so the CA security rules (CA2xxx, CA3xxx, CA5xxx) are on.
   - Warnings are not treated as errors.
   - SARIF goes to `audit/raw/tests/<slug>/out/analyzers/`, one file per project. A single shared `ErrorLog` path would be overwritten. The builder chooses the MSBuild mechanism and proves it with a two-project fixture.
   - The project's own `.editorconfig` severities are respected, the same way Ruff respects project config.
3. **Test:**
   - `dotnet test <manifest> --no-build --no-restore`, with the TRX logger writing to the out dir and `--results-directory` under `audit/`.
4. **Dependencies:**
   - `dotnet list <manifest> package --vulnerable --include-transitive --format json`, with output written under `audit/`. It reads the restored assets and queries the NuGet advisory feed: package names and versions only, which the network rule allows.
   - Its results are a third dependency source, deduplicated against OSV-Scanner and Trivy by package and advisory ID.

**Coverage:**
- If the test projects reference `coverlet.collector`, use `--collect "XPlat Code Coverage"` with Cobertura output.
- Otherwise install `dotnet-coverage` temporarily under `audit/.tools/dotnet/<slug>` with `dotnet tool install --tool-path` at a version pinned in `coverage_tools`. Then wrap the test command in `dotnet-coverage collect -f cobertura -o … --`.
- The temporary install is recorded before it is made, removed after the run and cleaned up after an interrupted run, like the vitest provider.
- If neither path is possible, the tests still run, with the note "coverage not measured".

**Environment for every step:**
- `DOTNET_CLI_TELEMETRY_OPTOUT=1`, `DOTNET_NOLOGO=1`, `DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1`, `CI=true`.
- Credential stripping adds `NUGET_` and `NuGetPackageSourceCredentials_` prefixes and `VSS_NUGET_EXTERNAL_FEED_ENDPOINTS`. With `--no-restore` no feed credentials are needed.

**Microsoft.Testing.Platform:** a package that opts in (`global.json` `test.runner`, or `<TestingPlatformDotnetTestSupport>`) needs different `dotnet test` arguments. The builder either supports it with the same TRX and Cobertura outputs, or skips it with the reason "Microsoft.Testing.Platform runner not supported yet". It must never run with wrong flags and count as passed.

**Parsers (`coverage_parse.py`, `parsers.py`):**
- TRX gives passed, failed, skipped and errors counts.
- Cobertura gives line and branch rate, merged across test projects by summing lines and branches, not by averaging rates.
- SARIF 2.1 gives analyzer leads, each with rule ID, level, file and line, and a CWE where the rule maps to one.
- `dotnet list package` JSON gives dependency leads.
- All use the existing size caps and the no-DTD rule.

**Tool states:**
- The analyzers and the vulnerable-package lookup are recorded as tool results with the methodology's state vocabulary, under the names `dotnet-analyzers` and `dotnet-vulnerable`:
  - `not_requested` when the developer declined in Phase 1 or at the preview;
  - `failed` when the build fails;
  - `completed` otherwise.
- A failed build also means the tests did not run, so TEST-08 follows the existing rules.

### 4. Methodology and references

- **`methodology.md`:**
  - "Supported stacks" and the §2 scope row include .NET.
  - §5 gets a .NET language profile line.
  - §6.1 gets rows for Semgrep `p/csharp` plus the skill's own C# data-access rules, and for the two host-run .NET tools. Mark them "runs on the host in §6.2, not in the image", since the table is otherwise the image allowlist.
  - §6.2 gets .NET in steps 2 (restored `obj/`, no restore), 3 (`dotnet test`) and 5 (`coverlet.collector` / `dotnet-coverage`).
  - The safety-boundary text gets the build-output exception (decision 3).
- **`profile-dotnet.md`:** packaging (SDK-style projects, central package management, lock files), hosts:
  - ASP.NET Core minimal APIs and MVC/Web API controllers;
  - Worker Services and `BackgroundService`;
  - Azure Functions;
  - Blazor Server/WASM;
  - console tools.

  Also data access:
  - EF Core/EF6 and migrations;
  - Dapper;
  - LINQ to SQL (legacy .NET Framework);
  - LinqToDB;
  - raw ADO.NET.

  For each: its safe and unsafe raw-SQL forms, how it does transactions, and its N+1 and unbounded-query traps.

  Also nullable reference types and `TreatWarningsAsErrors`, analyzers and `.editorconfig`, and the test frameworks xUnit, NUnit, MSTest and TUnit with coverlet.
- **Checklists:** every `checklist-*.md` section that has a Python "How to check" gets a .NET one. Examples:
  - D01: `Program.cs` hosting and `builder.Services` wiring;
  - D03: `[Authorize]` and fallback policies, `FromSqlRaw`, `BinaryFormatter`, Data Protection;
  - D03 SQL injection: the raw-SQL sinks of every library in `data_access`;
  - D05 per library:
    - migrations and schema drift (EF migrations, FluentMigrator, DbUp, linq2db);
    - transactions (`TransactionScope`, `BeginTransaction`, EF `SaveChanges` boundaries);
    - constraints;
  - D10: N+1 and unbounded queries (EF lazy loading and `Include`, Dapper calls in loops, `ToList()` before filtering, no `Take`) and missing `CancellationToken`/async;
  - D09: `ILogger` and OpenTelemetry.
- **`subagent-briefs.md`:** names the .NET profile wherever it names the Python and JS profiles.
- **`audit/SKILL.md`:** stack list, the description (stays ≤1024 chars) and the `compatibility` field. Mention the .NET SDK as needed only for the test step.

### 5. c4 skill

- `c4/references/c4-diagrams.md` gets .NET examples:
  - Containers: an ASP.NET Core app, a Worker Service, an Azure Functions app, a Blazor WASM client, a console tool. Evidence: `Program.cs`, `<OutputType>`, `Sdk="Microsoft.NET.Sdk.Web"`, Dockerfile `ENTRYPOINT`, `launchSettings.json`.
  - Components: a project in the solution, a feature folder, a controller group with its services. Evidence: the `builder.Services.Add…` / `app.Map…` line that wires it in.
  - Code: classes, interfaces and records.
- The skill description lists .NET.
- No script change: the c4 scripts are already language-neutral.

### 6. Report skill

- **Code:** no change expected, since it has no stack-specific code.
- **Check:** the builder confirms that a .NET audit renders, and that the scope page shows the new tool results.

### 7. Tests and fixtures

- `tests/fixtures/dotnet-app/`: a small ASP.NET Core solution with an app project and an xUnit test project with coverlet, plus planted issues:
  - SQL injection through each data-access library: an EF `FromSqlRaw` with concatenation, a Dapper `Query` with `$"..."`, a linq2db `Query<T>` with concatenation, and a LINQ to SQL `ExecuteQuery` with `string.Format`;
  - safe counterparts of each, which must produce no lead;
  - a missing `[Authorize]`;
  - an outdated vulnerable package version;
  - a fake generic secret matching only Gitleaks' generic rule;
  - a slow blocking call in a request handler.
- Tests: discovery (pure), plan building (pure), and parsers against recorded TRX, Cobertura, SARIF and `dotnet list package` output. Docker tests check that Semgrep, OSV-Scanner, Trivy, Lizard and jscpd produce .NET leads.
- `hostrun`-marked end-to-end on the fixture. Before it runs, the fixture is restored in the temp copy by the test harness, never by the skill. It skips without `dotnet`.

## Decisions made with the user

1. **Every package is built and run: no package cap.**
   - The 10-package cap (`MAX_RUNS` in `testplan.py`) is removed for every stack, not only .NET.
   - Every .NET package is built with analyzers and gets the vulnerable-package lookup, whether or not it has tests. Tests run in every package that has them.
   - `audit/SKILL.md` drops "up to 10 packages", and the planner's "cap of 10 reached" skip reason goes, along with its test.
   - The per-run time limit stays.
2. **One consent covers the whole host step.**
   - The Phase 1 question names it all: "build, analyze and run the tests".
   - One preview and one confirmation, as today.
   - A no in either place means nothing runs, and `dotnet-analyzers` and `dotnet-vulnerable` are `not_requested`.
3. **Build output in the project (my proposal, implied by "build everything"; the user confirms by approving this document).** `dotnet build` and `dotnet test` write `bin/` and `obj/` inside the audited project, as the developer's own Debug build does. This can't be avoided: `--no-restore` needs the restore data in `obj/`.
   - **The exception:** this becomes a second documented exception to "never write outside `audit/`", in `AGENTS.md` and methodology §1/§6.2.
   - **Effect on the developer's build:** analyzers add warnings but do not change the compiled output, so the developer's binaries stay equivalent. At most their next build is a full rebuild instead of an incremental one.
   - **Split exclusion lists (my call):** `bin/` and `obj/` are excluded from discovery but not from the working-tree snapshot (`hostenv.snapshot`), so the record of files the tests changed still lists them. This means `EXCLUDED_DIRS` splits into a discovery set and a snapshot set.

## Left to the builder

- The MSBuild properties that turn the analyzers up and write one SARIF file per project.
- Which .NET files the pinned OSV-Scanner and Trivy read, proven with recorded output.
- Microsoft.Testing.Platform: supported or skipped with a reason.
- The package key when one directory holds several solutions.
- The pinned `dotnet-coverage` version and how its checksum or pin is recorded.
- The wording of the new checklist sections, following the existing sections' style.
