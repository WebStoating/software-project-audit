# D06 Testing and quality assurance — checklist

Questions: see methodology.md §4 D06. This file says how to answer them.

Primary inputs: `audit/raw/test-results.json` (status, failed_phase, exit codes, pass/fail/skip/error counts, line/branch coverage per package, notes) and the raw output under each result's `raw_dir`; CI workflow files; the test files themselves. Keep the four states apart: tests present / configured / executed (in the audit's confirmed local run) / enforced before merge (CI plus branch protection, which YAML alone cannot prove). Never run tests yourself outside the confirmed `test --run`.

### TEST-01
**How to check (Python):** `tests/`, `test_*.py`, `*_test.py`, `conftest.py`, `pytest.ini`/`[tool.pytest.ini_options]`, `tox.ini`, `noxfile.py`; Django `tests.py` per app; group by unit / integration (DB, HTTP) / E2E.
**How to check (JS/TS):** `*.test.ts(x)`, `*.spec.ts`, `__tests__/`, `vitest.config.*`, `jest.config.*`, `playwright.config.*`, `cypress/`; map tests to the modules they import.
**How to check (.NET):** Test projects marked `<IsTestProject>true</IsTestProject>` or referencing `Microsoft.NET.Test.Sdk` (usually `*.Tests.csproj`), with xUnit `[Fact]`/`[Theory]`, NUnit `[Test]`/`[TestCase]`, MSTest `[TestClass]`/`[TestMethod]` or TUnit `[Test]`; check each is in the `.sln`/`.slnx`; map tests to the projects they `<ProjectReference>`; group unit / integration (`WebApplicationFactory<Program>`, Testcontainers) / E2E.
**Evidence to cite:** Suite list with paths and counts, and the critical modules with no test importing them.
**Scanner leads:** none — manual (test-results.json gives executed counts).
**Common false positives:** Example or template tests left from scaffolding (`App.test.tsx` "renders learn react link").

### TEST-02
**How to check (Python):** Read sample tests in critical areas: do they call the function/endpoint and assert outputs and state, or only `assert mock.called`, `assert "route" in urls`, `import module`?
**How to check (JS/TS):** Snapshot-only tests, `expect(fn).toHaveBeenCalled()` without result checks, tests asserting a component renders without asserting behavior.
**How to check (.NET):** `Assert.NotNull(result)` or `Assert.IsType<OkObjectResult>` without checking the body, `mock.Verify(...)` / `Received()` as the only assertion, FluentAssertions `.Should().NotBeNull()` alone, tests that catch the exception they should assert with `Assert.Throws`.
**Evidence to cite:** Test file:line examples of hollow assertions next to the behavior they leave untested.
**Scanner leads:** none — manual.
**Common false positives:** Interaction tests where the call itself is the behavior (e.g. "sends exactly one email").

### TEST-03
**How to check (Python):** For each traced critical workflow, search tests for its handler/service names; look for 403/404 assertions on other users' objects, error branches, retry and duplicate-event cases.
**How to check (JS/TS):** Same; supertest/`fetch` against route handlers asserting 401/403; tests of state machines and failure paths.
**How to check (.NET):** Same; `WebApplicationFactory<Program>` `CreateClient()` tests asserting `HttpStatusCode.Unauthorized`/`Forbidden`/`NotFound` on another user's resource (with a test auth scheme), `Assert.ThrowsAsync<...>` on failure paths, `[Theory]`/`[InlineData]`/`[TestCase]` over state transitions and duplicate events.
**Evidence to cite:** Workflow → test file:line mapping, and the negative cases that are missing.
**Scanner leads:** none — manual.
**Common false positives:** Authorization tested centrally once (middleware test) when every route provably uses that middleware.

### TEST-04
**How to check (Python):** `pytest` marks for integration, `TestCase` with DB, `testcontainers`, `pytest-django` `db` fixture, contract tests (schemathesis, pact), RLS tests run as the app role.
**How to check (JS/TS):** Integration suites hitting a real DB (Prisma test DB, testcontainers), Playwright/Cypress E2E, MSW contract fixtures, Pact.
**How to check (.NET):** `WebApplicationFactory<Program>` suites with `IClassFixture<>`, Testcontainers (`Testcontainers.PostgreSql`, `Testcontainers.MsSql`), `Microsoft.Playwright` E2E, PactNet; EF `UseInMemoryDatabase` is a lead (no relational constraints, transactions or raw SQL), SQLite in-memory differs from SQL Server/Postgres in SQL and types; xUnit `[Trait("Category", "Integration")]`/NUnit `[Category]` and the `--filter` CI uses.
**Evidence to cite:** Suite paths and whether CI runs them (job file:line).
**Scanner leads:** none — manual.
**Common false positives:** Absence of E2E in a backend-only library is not a gap.

### TEST-05
**How to check (Python):** Order-dependent fixtures (module-scoped state mutated), `time.sleep` in tests, `@pytest.mark.flaky`, `pytest-rerunfailures`, retries in CI; compare failures in test-results.json raw output with timing/randomness.
**How to check (JS/TS):** `jest.retryTimes`, Playwright `retries`, arbitrary `waitForTimeout`, shared mutable mocks across tests, missing `vi.restoreAllMocks`.
**How to check (.NET):** `Thread.Sleep`/`Task.Delay` waits, `async void` test methods, static mutable state across test classes (xUnit runs collections in parallel; `[Collection]`, `CollectionBehavior(DisableTestParallelization = true)`), a shared DB fixture never reset between tests, NUnit `[Retry]`/`[Order]`, rerun loops around `dotnet test` in CI.
**Evidence to cite:** File:line of flake-prone constructs and any rerun configuration.
**Scanner leads:** none — manual.
**Common false positives:** Playwright retries on CI as a documented policy with tracking.

### TEST-06
**How to check (Python):** In `.github/workflows/*.yml` (or GitLab/other CI files), find the step that runs `pytest`/`tox`/`nox`/`make test`; check it targets the right paths, is not `|| true` or `continue-on-error: true`, and runs on `pull_request`.
**How to check (JS/TS):** The `npm test`/`pnpm test`/`vitest run` step; scripts in `package.json` it calls (does `test` exist, does it include all workspaces, `--passWithNoTests`).
**How to check (.NET):** The `dotnet test` step (or Azure Pipelines `DotNetCoreCLI@2` with `command: test`): does it target the `.sln`/`.slnx` that contains every test project, use a `--filter` that drops suites, sit behind `continue-on-error: true` or `|| true`, and run on `pull_request`.
**Evidence to cite:** Workflow file:line and package.json/Makefile file:line of the invoked command.
**Scanner leads:** actionlint (broken workflow syntax/expressions); zizmor; mostly manual.
**Common false positives:** Tests run in a separate reusable workflow (`workflow_call`) or by an external CI service with config in the repo.

### TEST-07
**How to check (Python):** Per-package line/branch coverage in test-results.json; open the coverage raw data for the critical modules (auth, billing, data writes) rather than the total; `fail_under` in `.coveragerc` / `[tool.coverage.report]`.
**How to check (JS/TS):** Same from the coverage summary; `coverageThreshold` in Jest/Vitest config; `collectCoverageFrom` excluding critical folders.
**How to check (.NET):** Per-package line/branch coverage in test-results.json (Cobertura from `coverlet.collector` or the temporary `dotnet-coverage`); open the coverage raw data for the critical assemblies; `coverlet.msbuild` `<Threshold>`/`<ThresholdType>`, `.runsettings` `Exclude`/`ExcludeByAttribute` and `[ExcludeFromCodeCoverage]` on critical code.
**Evidence to cite:** Coverage numbers for named critical modules from test-results.json and config file:line.
**Scanner leads:** none — test-results.json.
**Common false positives:** High total coverage driven by trivial code; low coverage in generated or admin code that carries little risk.

### TEST-08
**How to check (Python):** First read `test_run_consent` in context.json. If it is `false`, the developer declined the test run: no tests ran, test-results.json does not exist, and TEST-08 is `not_reviewed` with the reason "developer declined the test run". Otherwise read test-results.json: `status`, `failed_phase` (setup, test), exit codes, counts, coverage, notes, `coverage_tool_suggestion`, and the `skipped` list. The tests ran in the developer's prepared environment, so failures, including a required service being down, are `verified_fail` (the suite is not reliably re-runnable). A package skipped as "project not set up locally", or a declined run, is `not_reviewed` with that reason. Failures caused by the agent's own sandbox are `needs_verification`. A "tests modified the working tree" note is evidence of a re-runnability issue, and a `coverage_tool_suggestion` is a recommendation to relay.
**How to check (JS/TS):** Same.
**How to check (.NET):** Same; the run is `dotnet build --no-restore` (SDK analyzers) then `dotnet test --no-build` with TRX and Cobertura results under `raw_dir`, recorded as `tests:<path>`. A failed build skips the tests; changes under `bin/` and `obj/` are build output, not tests modifying the working tree; Microsoft.Testing.Platform projects (`global.json` `test.runner`, `<TestingPlatformDotnetTestSupport>`) are built but their tests reported not run, so TEST-08 is `not_reviewed` for them with that reason.
**Evidence to cite:** test-results.json entry (package, status, counts, coverage) and the relevant raw-output excerpt (no secrets).
**Scanner leads:** none — test-results.json.
**Common false positives:** none — the validator rejects a TEST-08 outcome inconsistent with test-results.json or with a declined test run.

### TEST-09
**How to check (Python):** Pick 2–3 critical functions from the workflow traces; name a concrete mutation (flip `>=` to `>`, drop the owner filter, skip a state check) and read the tests that exercise the function: would any assertion fail?
**How to check (JS/TS):** Same.
**How to check (.NET):** Same.
**Evidence to cite:** Function file:line, the mutation, and the test file:line that would catch it — or the statement that none would.
**Scanner leads:** none — manual reasoning (do not edit the project to try it).
**Common false positives:** Tests that would catch the mutation indirectly through an integration path; trace it before concluding.

### TEST-10
**How to check (Python):** Tests mocking the ORM/session (`MagicMock()` for `db`), `requests` mocked everywhere with hand-written payloads that differ from the real API, auth dependencies overridden in every test (`app.dependency_overrides`).
**How to check (JS/TS):** `jest.mock('../db')` everywhere, Prisma mocked with `jest-mock-extended` for query logic, MSW handlers returning shapes that do not match the API types.
**How to check (.NET):** Moq `Mock<T>`/NSubstitute `Substitute.For<T>()` for every collaborator including `DbContext`/`DbSet<T>` (query logic never runs), `HttpMessageHandler` stubs returning hand-written JSON that differs from the real API, a test auth handler replacing authorization in every test, EF `UseInMemoryDatabase` standing in for relational behavior.
**Evidence to cite:** Mock file:line and the real contract it diverges from.
**Scanner leads:** none — manual.
**Common false positives:** Mocking third-party paid APIs at the boundary is correct when the mock matches recorded real responses.

### TEST-11
**How to check (Python):** `grep -rn "@pytest.mark.skip\|skipif\|xfail\|@unittest.skip"` in critical tests; commented-out test functions; `--deselect` or `-k "not ..."` in CI.
**How to check (JS/TS):** `grep -rn "\.only(\|\.skip(\|xit(\|xdescribe(\|it\.todo"`; check for a real guard against a committed `.only`: Playwright `forbidOnly: !!process.env.CI`, Mocha `--forbid-only`, Vitest `allowOnly` (false by default when the `CI` env var is set), or ESLint `jest/no-focused-tests` / `vitest/no-focused-tests` enforced in CI. Jest has no built-in guard (`--ci` does not reject `.only`).
**How to check (.NET):** `grep -rn "Skip =\|\[Ignore\|\[Explicit"`: xUnit `[Fact(Skip = "...")]`/`[Theory(Skip = ...)]`, NUnit `[Ignore("...")]`/`[Explicit]`, MSTest `[Ignore]`; commented-out or `#if false` test methods; `dotnet test --filter "Category!=..."` in CI; skipped counts in the TRX results.
**Evidence to cite:** File:line of each skip/only in critical areas and test-results.json skip counts.
**Scanner leads:** none — manual.
**Common false positives:** Platform-specific `skipif(sys.platform == ...)`.

### TEST-12
**How to check (Python):** Tests calling real URLs (`requests.get("https://`), `datetime.now()` without `freezegun`/`time-machine`, `random` without a seed, reading `~/` or absolute paths, `DATABASE_URL` defaulting to a shared host. Network-dependent failures in test-results.json raw output.
**How to check (JS/TS):** Real `fetch` to third parties, `Date.now()` without fake timers, order-dependent `beforeAll` state, `.env.test` pointing at staging.
**How to check (.NET):** `new HttpClient()` to real third-party URLs, `DateTime.Now`/`DateTime.UtcNow` without `TimeProvider` (`FakeTimeProvider`), `new Random()` without a seed, absolute paths, `appsettings.Testing.json`/env connection strings pointing at a shared or staging server.
**Evidence to cite:** Test file:line and the external dependency.
**Scanner leads:** none — manual.
**Common false positives:** Marked, opt-in live tests excluded from the default run.

### TEST-13
**How to check (Python):** Usually `not_applicable` for pure backends; for server-rendered UIs check view tests that exercise templates.
**How to check (JS/TS):** React Testing Library / Vue Test Utils for complex components, one Playwright/Cypress smoke for the main journey (sign-in, checkout), `axe` checks if accessibility is a stated requirement.
**How to check (.NET):** Usually `not_applicable` for APIs; bUnit for complex Blazor components, Razor Pages/MVC views exercised through `WebApplicationFactory` responses, one `Microsoft.Playwright` smoke for the main journey.
**Evidence to cite:** Component/E2E test paths mapped to the critical journeys.
**Scanner leads:** none — manual.
**Common false positives:** Simple presentational components need no tests.

### TEST-14
**How to check (Python):** README/CONTRIBUTING test command; `make test`/`tox`; whether test-results.json needed an inferred command (the plan's notes say how it was found); duration from the run.
**How to check (JS/TS):** `npm test` exists and runs everything; durations; separate slow suites documented.
**How to check (.NET):** README/CONTRIBUTING `dotnet test` command and the `.sln`/`.slnx` it targets, `global.json` SDK pin, `dotnet tool restore` needs; whether test-results.json needed an inferred setup (plan notes); build and test duration from the run.
**Evidence to cite:** Doc file:line of the command, the command the audit actually used, and its duration.
**Scanner leads:** none — test-results.json.
**Common false positives:** Monorepos with per-package commands documented in each package.
