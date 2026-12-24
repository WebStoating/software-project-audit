# D04 Dependencies and software supply chain — checklist

Questions: see methodology.md §4 D04. This file says how to answer them.

OSV-Scanner and Trivy are the advisory sources in the image (pip-audit and npm audit are deliberately excluded). When both report the same package and advisory (or an alias such as the CVE behind a GHSA), `leads.json` holds one lead listing both tools. An advisory lead names a package and version from a manifest or lockfile; it is not a finding until version, applicability, reachability and exposure are checked. If either tool is `failed`/`partial` in `run-ledger.json`, DEP-02 cannot be `reviewed_no_issue`.

### DEP-01
**How to check (Python):** Inventory `packages` lists manifests per package; confirm a lockfile exists for each deployable: `uv.lock`, `poetry.lock`, `Pipfile.lock`, or fully pinned `requirements*.txt` (ideally `pip-compile` output with hashes). `setup.py`/`pyproject` ranges alone are not a lock. Note any committed SBOM (CycloneDX `bom.json`/`*.cdx.json`, SPDX `*.spdx.json`) and whether it matches the lockfile.
**How to check (JS/TS):** `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock` at the workspace root; lockfile committed (not in `.gitignore`); every workspace covered; committed CycloneDX/SPDX SBOMs and whether they are current.
**How to check (.NET):** `<PackageReference>` in each `*.csproj`, central versions in `Directory.Packages.props` (`ManagePackageVersionsCentrally`, `<PackageVersion>`); the lock is `packages.lock.json` per project, written only with `<RestorePackagesWithLockFile>true</RestorePackagesWithLockFile>` and committed; OSV-Scanner reads NuGet only from `packages.lock.json`, so a project without it is partial coverage (Trivy reads `Directory.Packages.props`, and `bin/**/*.deps.json` only after a build); legacy `packages.config`; committed CycloneDX/SPDX SBOMs.
**Evidence to cite:** Manifest, lockfile and SBOM paths per package; any deployable with no lock.
**Scanner leads:** OSV-Scanner and Trivy (which manifests and lockfiles each parsed shows in its raw output: OSV `source.path`, Trivy `Results[].Target`).
**Common false positives:** Libraries (published packages) intentionally ship without a lock; check whether the repo is an app or a library.

### DEP-02
**How to check (Python):** For each advisory lead, read the advisory's affected range against the locked version, then search imports of the affected module/function (`grep -rn "import yaml\|from jinja2"`); is it on a request path with untrusted input?
**How to check (JS/TS):** Same; check if the package is only in `devDependencies` or a build tool, whether it ships in the client bundle, and whether the vulnerable API is called.
**How to check (.NET):** Same for OSV-Scanner, Trivy and `dotnet-vulnerable:<path>` leads (`dotnet list package --vulnerable --include-transitive` from the confirmed host step); check the resolved version in `packages.lock.json` or the host output, which top-level package brings a transitive one, whether it is in a deployed project or only a test project, and whether the vulnerable API is called. `NuGetAudit` set to `false`, `NuGetAuditMode` `direct` (transitives unchecked), a high `NuGetAuditLevel`, or NU1901–NU1904 in `NoWarn` hides advisories at build time: a lead.
**Evidence to cite:** Lead id, advisory id (GHSA/CVE/PYSEC), locked version, fixed version, and the reachability trace or the reason it is unreachable.
**Scanner leads:** OSV-Scanner; Trivy (`extra.installed_version`, `extra.fixed_version`, `extra.vuln_id`).
**Common false positives:** Advisories for features not used (e.g. a CLI subcommand), dev-only tooling, transitive packages never loaded at runtime. Note them in the finding's validation statement rather than dropping silently.

### DEP-03
**How to check (Python):** `requires-python`, `.python-version`, Docker base tags: is the Python release past end of life? Django/Flask/FastAPI major versions out of security support (Django non-LTS releases expire fast).
**How to check (JS/TS):** `.nvmrc`, `engines.node`, base images: Node odd/EOL majors; React/Next.js/Angular/Vue majors past support; deprecated packages (`request`, `node-sass`, `moment` in new code).
**How to check (.NET):** `<TargetFramework>`/`<TargetFrameworks>`, `global.json` and `mcr.microsoft.com/dotnet/*` base tags against the .NET support policy (cite it): net5.0, net6.0 and net7.0 are out of support, and net8.0 and net9.0 support ended in November 2026; .NET Framework before 4.6.2 is out of support and 4.6.2–4.8.1 gets only security fixes tied to Windows; ASP.NET Core/EF Core package majors behind the TFM; deprecated packages (`dotnet list package --deprecated`, for example `System.Data.SqlClient` in favour of `Microsoft.Data.SqlClient`); LINQ to SQL and EF6 as modernization leads.
**Evidence to cite:** Version declaration file:line and the published end-of-life date (cite the source); impact if a security fix is needed.
**Scanner leads:** none — manual (OSV leads on old frameworks are a symptom).
**Common false positives:** Vendor-supported LTS distributions; an upgrade already in progress on a branch (ask the user).

### DEP-04
**How to check (Python):** Version specifiers (`>=`, `*`, no pin) in deployable apps; `pip install` without `-r` lock in Dockerfiles; lock hashes (`pip install --require-hashes -r requirements.txt`); `uv sync --frozen`/`uv sync --locked`; Poetry with a committed `poetry.lock` checked by `poetry check --lock` and installed by `poetry sync` (Poetry 2) or `poetry install --sync` (Poetry 1.x) in CI and images. `poetry install --no-root` only skips the root package; it is not what makes the install locked.
**How to check (JS/TS):** `npm install` vs `npm ci` in CI/Dockerfiles; `pnpm install --frozen-lockfile`; `^`/`~` ranges are fine with a lock; `latest`/`*` versions; lockfile drift (package.json changed without lock).
**How to check (.NET):** Floating versions (`Version="*"`, `1.*`) and ranges (`[1.0,2.0)`) in `<PackageReference>`/`<PackageVersion>`; `VersionOverride` under central management; without `packages.lock.json`, transitive versions are chosen at each restore; CI and Dockerfiles running `dotnet restore` without `--locked-mode` (or `RestoreLockedMode`); `global.json` pinning the SDK `version` with a narrow `rollForward` (`latestMajor` loosens it).
**Evidence to cite:** Install command file:line and the manifest ranges.
**Scanner leads:** Hadolint DL3013 (pip without pin), DL3016 (npm without pin), DL3008 (apt without pin); Checkov and Trivy (`DS-*`) Dockerfile checks.
**Common false positives:** Ranges in libraries; apt packages unpinned in a pinned-digest base where reproducibility is not a requirement.

### DEP-05
**How to check (Python):** Committed binaries/wheels/`.so`; `setup.py` executing network code; Dockerfile `curl | sh`; base images by tag not digest; `pip install git+https://...`.
**How to check (JS/TS):** `postinstall`/`preinstall` scripts in the root and in dependencies (look in the lockfile for `hasInstallScript`), committed `vendor/*.min.js`, CDN scripts without `integrity=`; GitHub Actions `uses:` by tag or branch.
**How to check (.NET):** Committed `*.dll`/`*.nupkg` and `<Reference>` with `<HintPath>` to checked-in binaries; MSBuild `<Exec>` or download tasks in `Directory.Build.props`/`.targets` and custom `.targets`; packages shipping `build/` targets that run at build; local tools in `.config/dotnet-tools.json`; `nuget.config` `signatureValidationMode`/`<trustedSigners>`; `mcr.microsoft.com/dotnet/*` bases by tag, not digest; GitHub Actions `uses:` by tag or branch.
**Evidence to cite:** File:line of each uncontrolled input (script, binary, action ref, base tag).
**Scanner leads:** zizmor (`unpinned-uses`), actionlint; Hadolint DL3006/DL3007 (untagged/`latest` bases), DL4006; Checkov `CKV_DOCKER_*`, `CKV_GHA_*`.
**Common false positives:** First-party actions (`actions/checkout`) by major tag are a common accepted practice; still report under CICD-09 policy if the threat model requires SHA pinning.

### DEP-06
**How to check (Python):** Read `License` classifiers of direct dependencies only if the engagement asks for license review (context.json goal); look for AGPL/GPL packages in proprietary distributed software.
**How to check (JS/TS):** `license` fields in the lockfile metadata for direct dependencies; copyleft in frontend bundles that are distributed.
**How to check (.NET):** License metadata of direct packages (nuspec `license`/`PackageLicenseExpression`; lock files do not record it, so check the package page); packages that moved to commercial or dual licenses in newer majors (for example FluentAssertions 8+, ImageSharp) in distributed or commercial software.
**Evidence to cite:** Package, version and license, and the distribution model.
**Scanner leads:** Trivy license leads (`license:<name>`; `extra.category` is Trivy's classification: forbidden, restricted, reciprocal, notice, permissive, unencumbered, unknown). Trivy sees a license only where a lockfile or package metadata records one (npm lockfiles do, `requirements.txt` does not), so missing license leads are not evidence of no obligations.
**Common false positives:** GPL tooling used only at build time; SaaS without distribution. Mark `not_applicable` with reason when licensing is out of the engagement's scope.

### DEP-07
**How to check (Python):** Read the OSV-Scanner and Trivy run records in `run-ledger.json` (status, version, timestamp) and its raw output for unparsed manifests or packages without versions (unpinned requirements, git deps).
**How to check (JS/TS):** Same; note lockfile versions OSV-Scanner or Trivy could not parse and workspaces it skipped.
**How to check (.NET):** Same; list projects without `packages.lock.json` (not covered by OSV-Scanner), whether Trivy saw `bin/**/*.deps.json` (only after a build), and the status of the host `dotnet-vulnerable:<path>` run; without lock data or the host step, transitive NuGet dependencies are not covered: say so.
**Evidence to cite:** Ledger entry (tool, version, status, started_at) and the unresolved items.
**Scanner leads:** OSV-Scanner and Trivy ledger records.
**Common false positives:** none — this check documents limits; it should almost never be `not_reviewed`.

### DEP-08
**How to check (Python):** Compare declared dependencies with imports (`grep -rn "^import \|^from "`); find overlaps (`requests` + `httpx` + `aiohttp`; two date libraries); check critical packages for last release date and maintainer count.
**How to check (JS/TS):** Declared vs imported packages; overlaps (`axios` + `got` + `node-fetch`, `moment` + `dayjs` + `date-fns`, two state libraries); `@types/*` in dependencies; tiny single-maintainer packages in auth or crypto paths.
**How to check (.NET):** `<PackageReference>` vs `using` namespaces; overlaps (`Newtonsoft.Json` + `System.Text.Json`, `RestSharp` + `HttpClient`/Refit, Serilog + NLog + log4net, AutoMapper + Mapster); packages already in the shared framework (old `Microsoft.AspNetCore.*` 2.x packages on modern TFMs); single-maintainer packages in auth or crypto paths.
**Evidence to cite:** Package names with manifest file:line and the import evidence (or none).
**Scanner leads:** none — manual.
**Common false positives:** Packages used via plugins/config strings (pytest plugins, Babel presets, ESLint configs, Django `INSTALLED_APPS`) look unused by import search.

### DEP-09
**How to check (Python):** `.github/dependabot.yml` or `renovate.json` covering `pip`/`uv`/`poetry` ecosystems and Docker; `git log -1 --format=%cs -- uv.lock` for lockfile age; major-version lag of Django/FastAPI/SQLAlchemy.
**How to check (JS/TS):** Same for `npm` ecosystem; open update PR policy; Next.js/React/TypeScript major lag.
**How to check (.NET):** Dependabot `package-ecosystem: "nuget"` (and `docker` for `mcr.microsoft.com/dotnet` bases) or Renovate's `nuget` manager; `dotnet list package --outdated` from the host step if run; `git log -1 --format=%cs -- packages.lock.json Directory.Packages.props` for age; major lag of ASP.NET Core/EF Core packages and the TFM.
**Evidence to cite:** Config file:line, lockfile last-change date, and the lagging majors.
**Scanner leads:** none — manual.
**Common false positives:** Repos where updates are batched deliberately on a documented cadence.

### DEP-10
**How to check (Python):** `--extra-index-url` (dependency-confusion classic) in requirements, Dockerfiles, `pip.conf`, `uv` `[[tool.uv.index]]`, Poetry sources; internal package names that also exist on PyPI; `git+` / URL dependencies.
**How to check (JS/TS):** `.npmrc` registry and scope mapping (`@company:registry=`), unscoped internal names, `github:`/tarball/`file:` deps in `package.json`; lookalike names (typosquats) of popular packages.
**How to check (.NET):** `nuget.config` `<packageSources>` with several feeds and no `<clear/>` and no `<packageSourceMapping>` (dependency confusion: an internal package ID can resolve from nuget.org); internal package IDs not covered by a reserved nuget.org prefix; plain `http://` feeds; lookalike package IDs of popular packages.
**Evidence to cite:** Config file:line and the package names at risk.
**Scanner leads:** none — manual (OSV-Scanner reports known-malicious packages only if an advisory exists).
**Common false positives:** `--index-url` replacing PyPI entirely with a proxy that mirrors it is the safe pattern.

### DEP-11
**How to check (Python):** Compare `.python-version`, `requires-python`, Dockerfile `FROM python:X`, CI `setup-python` `python-version`, `runtime.txt`, serverless runtime settings.
**How to check (JS/TS):** Compare `.nvmrc`, `engines.node`, `packageManager`, CI `setup-node` `node-version`, Dockerfile `FROM node:X`, Vercel/Netlify settings.
**How to check (.NET):** Compare `global.json` `sdk.version`/`rollForward`, `<TargetFramework>`, Dockerfile `FROM mcr.microsoft.com/dotnet/sdk:X` and `aspnet:X`/`runtime:X`, CI `actions/setup-dotnet` `dotnet-version`, and App Service/Functions runtime settings in IaC (`linuxFxVersion`, `netFrameworkVersion`).
**Evidence to cite:** Each declaration file:line with its value; the mismatch.
**Scanner leads:** none — manual.
**Common false positives:** CI matrices that intentionally test several versions including the deployed one.

### DEP-12
**How to check (Python):** `pytest`, `black`, `mypy` in main dependencies instead of a dev group/extra; Dockerfile installing dev groups (`uv sync` without `--no-dev`, `poetry install` without `--only main`).
**How to check (JS/TS):** Test/build tooling in `dependencies`; Docker images running `npm ci` without `--omit=dev` in the final stage; client bundles importing server-only or dev packages.
**How to check (.NET):** Test packages (`Microsoft.NET.Test.Sdk`, xUnit/NUnit/MSTest, Moq, `coverlet.*`) referenced from production projects; analyzers and `Microsoft.EntityFrameworkCore.Design`/`Tools` without `PrivateAssets="all"`; final Docker stage on the `sdk` image instead of `aspnet`/`runtime`, `dotnet publish -c Debug`, or test projects published.
**Evidence to cite:** Manifest file:line and the image or bundle that includes them.
**Scanner leads:** Hadolint and Checkov Dockerfile rules (indirect); mostly manual.
**Common false positives:** Next.js/Vite apps where build tooling must be present at build stage only; multi-stage images that copy only build output.
