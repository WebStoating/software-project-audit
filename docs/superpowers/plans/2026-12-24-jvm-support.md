# Java, Kotlin and Spring Boot Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the JVM (Java and Kotlin, with Spring Boot) a fourth supported stack across the `audit`, `report` and `c4` skills, at parity with .NET.

**Architecture:**
- **Discovery:** `discover` learns Maven and Gradle build roots through a new `auditlib/jvm.py`, which reads build files statically.
- **Scanner image:** gains Semgrep `p/java` and `p/kotlin`, and two skill-owned rule files (data access, Spring config). Lizard, jscpd and Semgrep apply to Java and Kotlin.
- **Host step:** the `steps` mechanism built for .NET gets a second runner, `_run_jvm`. For each JVM package it runs, in order:
  - an offline build;
  - the tests, with the skill's JaCoCo agent;
  - a JaCoCo report;
  - SpotBugs with FindSecBugs;
  - an in-process OSV `querybatch` lookup of the resolved dependency graph.
- **Generalization:** everything hard-coded to .NET in the CLI, `hostleads` and the runner dispatch becomes keyed by ecosystem.

**Tech Stack:**
- skill scripts: Python ≥3.9 stdlib;
- dev: pytest via uv;
- the Docker scanner image with Semgrep CE;
- on the developer's host, never in the image: a JDK, Maven or Gradle (or a downloaded wrapper distribution), SpotBugs, FindSecBugs and JaCoCo.

**Spec:** `docs/superpowers/specs/2026-12-24-jvm-support-design.md`. Read it before starting any task. The .NET implementation (`auditlib/dotnet.py`, `_plan_dotnet`, `_run_dotnet`, `hostleads.py`) is the pattern to follow.

## Global Constraints

- **Skill scripts:**
  - Python ≥3.9, stdlib only, no `match` statements;
  - every subprocess takes an argv list, never `shell=True`;
  - no `tomllib` (3.11+): the version catalog parser is hand-written and bounded (1 MB, the `[versions]`/`[libraries]`/`[plugins]` tables only).
- **Untrusted files:**
  - POM, Gradle, catalog, Surefire/Gradle JUnit XML, JaCoCo XML, SARIF and dependency output are untrusted;
  - XML goes through `coverage_parse._read` (50 MB cap) and rejects `<!ENTITY`;
  - `<!DOCTYPE` is allowed only as `<!DOCTYPE name PUBLIC "…" "…">` or `SYSTEM "…"` with no `[` internal subset, and is never resolved.
- **Never install or edit the project:**
  - every Maven call has `-o`, every Gradle call `--offline`;
  - never run `mvnw`, `gradlew` or `gradle-wrapper.jar`; run the already-downloaded distribution's `bin/mvn`/`bin/gradle`;
  - never run `clean`, `package`, `verify`, `install`, `deploy`, `build`, `assemble`, `publish`, `bootRun` or `spring-boot:run`;
  - never write `pom.xml`, `*.gradle(.kts)`, `gradle.properties`, `libs.versions.toml`, lockfiles or `.mvn/`.
- **Gradle flags (every call):** `--offline --no-daemon --console=plain --no-build-cache --init-script <out>/audit.gradle -Porg.gradle.java.installations.auto-download=false`.
- **Maven flags (every call):** `-o -B -ntp -Dstyle.color=never -Dmaven.test.failure.ignore=true -Ddevelocity.scan.disabled=true -Dgradle.scan.disabled=true`.
- **Host-step environment:**
  - `CI=true`;
  - `JAVA_TOOL_OPTIONS`/`JDK_JAVA_OPTIONS` are passed through and named in the preview.
- **Credential stripping** adds:
  - the prefixes `ORG_GRADLE_PROJECT_`, `MAVEN_GPG_`, `SIGNING_`, `JFROG_` and `ARTIFACTORY_`;
  - the names `GRADLE_ENTERPRISE_ACCESS_KEY`, `DEVELOCITY_ACCESS_KEY`, `MAVEN_PASSWORD` and `SONAR_TOKEN`.
- **Values:**
  - ecosystem `jvm`; managers `maven` and `gradle`;
  - test runners `maven-surefire` and `gradle-test`;
  - stacks `java` and `kotlin`, plus `android` in `unsupported_stacks`;
  - `unsupported_stacks` keeps `go`, `ruby`, `php` and `rust`, and loses `java`.
- **Data-access values** (`data_access`, sorted list): `exposed`, `jdbc`, `jdbc-template`, `jooq`, `jpa-hibernate`, `mybatis`, `r2dbc`, `spring-data-jpa`, `spring-data-mongodb`.
- **Migration tools:** `flyway` and `liquibase`.
- **Tool record names:**
  - `jvm-analyzers:<package_path>` and `jvm-vulnerable:<package_path>`;
  - the existing `tests:<package_path>`;
  - states from `SCANNER_STATES`.
- **Allowed writes outside `audit/`:**
  - `target/` next to a `pom.xml`;
  - `build/` and `.gradle/` next to a Gradle build file;
  - `.kotlin/`.

  They are excluded from discovery and from the scanners, and counted in the "build output" note, never in the "tests modified the working tree" warning.
- **Pinned tools:** `assets/tool-versions.json` gets `"jvm_tools": {"spotbugs": …, "findsecbugs": …, "jacoco-agent": …, "jacoco-cli": …}`, each `{"version", "url", "sha256"}` for a jar or archive from Maven Central or the SpotBugs GitHub release. One SHA-256 each, since jars are platform-independent.
- **Release:** `1.4.0` in both manifests and all three `SKILL.md` files. `tests/test_skill_package.py` pins it.
- **Commits:**
  - Conventional Commits, header ≤72 chars, lower-case imperative;
  - no `Co-Authored-By` or AI-attribution lines;
  - one logical change per commit.
- **TDD:** watch each new test fail before implementing.
- **Test markers:**
  - `hostrun` tests skip when `java` is missing, or when the harness can't prepare a wrapper distribution and dependency cache (no network);
  - `docker` tests skip without Docker.
- **Recording real output** (dev only):
  - the machine has OpenJDK 27.0.1.1 and no Maven or Gradle;
  - the harness helper `helpers.prepare_jvm(project)` downloads the wrappers' distributions and fills `~/.m2`/`~/.gradle` for a temp copy;
  - the fixtures compile with `--release 21`, so class files are version 65 whatever the JDK;
  - record the Surefire XML, Gradle JUnit XML, JaCoCo XML, SpotBugs SARIF, `dependencies.json`, `dependency:list` output and one OSV `querybatch` response; note the versions in `tests/data/test-output/README.md`, then trim and redact.

## Review Focus

1. **A wrapper whose distribution is not downloaded:** the package is skipped with "project not set up locally: the wrapper's gradle 9.x is not downloaded". Nothing from the repo runs, in the preview or the run, and no plan argv ever names `mvnw`, `gradlew` or `gradle-wrapper.jar`. → Task 6 `test_jvm_wrapper_not_downloaded_skips`, `test_jvm_plan_never_runs_wrapper`.
2. **An offline cache miss:** the build fails on dependency resolution, and the result is skipped as "project not set up locally: dependencies are not in the local Maven cache", never `failed` analyzers. A real compile error stays `failed`. → Task 8 `test_offline_cache_miss_is_not_set_up`, `test_compile_error_stays_failed`.
3. **Stale reports from an earlier build:** Surefire XML older than the step's start is ignored. Gradle reports go only to `<out>`. → Task 8 `test_stale_surefire_reports_ignored`.
4. **An installer plugin is present:** the build argv has its skip switches, the records are `partial` with "<plugin> switched off: …", and the build is never retried with the plugin on. A known plugin with no switch makes the package "not run: …". → Task 5 `test_installer_plugin_switches`, Task 6 `test_jvm_plan_adds_installer_switches`, Task 8 `test_installer_switch_marks_partial`.
5. **Nothing to analyze:**
   - a module without class dirs makes `jvm-analyzers` `partial`;
   - a Gradle package without lock data, where the graph step failed too, makes `jvm-vulnerable` and OSV-Scanner `partial`;
   - neither is ever `completed` with zero leads.

   → Task 8 `test_spotbugs_without_classes_is_partial`, `test_no_dependency_graph_is_partial`, Task 3 `test_gradle_without_lock_data_is_partial`.

---

## File structure

| File | Change |
|---|---|
| `tests/fixtures/java-app/` | new: Maven multi-module Spring Boot (`api`, `data`, `tools`), wrapper props only (no `mvnw.cmd` needed) |
| `tests/fixtures/kotlin-app/` | new: Gradle Kotlin DSL Spring Boot, version catalog, wrapper props |
| `auditlib/jvm.py` | new: static reading of POMs, Gradle files, settings, the catalog and wrappers |
| `auditlib/jvmenv.py` | new: JDK probe, wrapper distribution lookup, project-config skip flags |
| `auditlib/jvmplugins.py` | new: the installer/network plugin table and switches |
| `auditlib/osvquery.py` | new: OSV `querybatch` client and lead conversion |
| `auditlib/discover.py` | JVM packages, stacks, pruning, AI names |
| `auditlib/scanners.py`, `assets/semgrep/jvm-*.yml`, `assets/tool-versions.json` | packs, local rules, applicability, partial, excludes, `jvm_tools` |
| `auditlib/coverage_parse.py`, `auditlib/parsers.py` | JaCoCo, the DOCTYPE allowance, SpotBugs SARIF, dependency lists |
| `auditlib/hostenv.py` | credential names |
| `auditlib/testplan.py`, `auditlib/covtools.py`, `auditlib/testrun.py` | `_plan_jvm`, `AUDIT_GRADLE`, the `jvm-jars` temp tool, `_run_jvm`, a general build-output note |
| `auditlib/hostleads.py`, `scripts/audit.py`, `auditlib/render.py` | host tools keyed by ecosystem |
| `references/*`, `SKILL.md` ×3, `AGENTS.md`, `README.md`, c4 guide | docs |

---

### Task 1: JVM fixtures and build-file reading

**Files:**
- Create: `tests/fixtures/java-app/…`, `tests/fixtures/kotlin-app/…`, `auditlib/jvm.py`, `tests/test_jvm.py`

**Fixtures (planted issues as in spec §7):**
- `java-app/pom.xml` (aggregator, Spring Boot parent, `<java.version>21</java.version>`, modules `api`, `data`, `tools`).
  - `api/`: web, security, actuator, JUnit 5 tests; `SecurityConfig` with `permitAll()` on `/**`; WebFlux or MVC handler with `Thread.sleep`.
  - `data/`: JPA, `spring-jdbc`, MyBatis, jOOQ and JDBC unsafe/safe pairs; `src/main/resources/db/migration/V1__init.sql`; `mapper/OrderMapper.xml` with one `${}` and one `#{}`.
  - `tools/`: no tests.
  - `api/src/main/resources/application.properties`: `management.endpoints.web.exposure.include=*`.
  - `application-dev.yml`: the fake generic secret (same rule as the .NET fixture: generic high-entropy, no provider format).
  - A vulnerable dependency version pinned in `data` (for example an old `com.fasterxml.jackson.core:jackson-databind`).
  - `.mvn/wrapper/maven-wrapper.properties` with an official `distributionUrl`. No `mvnw` script is needed.
- `kotlin-app/`:
  - `settings.gradle.kts` including `app`;
  - `gradle/libs.versions.toml`;
  - `gradle/wrapper/gradle-wrapper.properties`;
  - `app/build.gradle.kts` with the Boot and Kotlin plugins and `jvmToolchain(21)`;
  - Exposed, R2DBC and JDBC-template unsafe/safe pairs, including a Kotlin string template in a JDBC call;
  - a `csrf { disable() }`;
  - JUnit 5 tests;
  - no lockfile.

**Interfaces (produces, `auditlib/jvm.py`):**
- `BUILD_DIRS_MAVEN = ("target",)`, `BUILD_DIRS_GRADLE = ("build", ".gradle")`, `KOTLIN_DIR = ".kotlin"`.
- `read_pom(path) -> dict`, with the keys:
  - `modules` (list of relative dirs);
  - `packaging`;
  - `properties` (dict);
  - `parent` (dict or None);
  - `dependencies` (list of `{"group","artifact","version","scope"}`, with `${…}` resolved from `properties`);
  - `plugins` (list of `"group:artifact"`);
  - `surefire_argline` (the literal `<argLine>` text, or None);
  - `skip_tests` (bool);
  - `java_release` (str or None).
- `read_gradle_build(path) -> dict`, with the keys:
  - `plugins` (ids, including `alias(libs.plugins.x)` resolved later);
  - `dependencies` (list of `{"configuration","notation"}`);
  - `toolchain` (int or None);
  - `source_compat`;
  - `tests_disabled` (bool, for `test { enabled = false }` and `tasks.test { enabled = false }`).
- `read_settings(path) -> {"includes": [dirs], "include_builds": [dirs]}`. `include(":a:b")` maps to `a/b`; `projectDir` overrides are honoured when literal.
- `read_version_catalog(path) -> {"versions": {}, "libraries": {alias: "g:a:v"}, "plugins": {alias: id}}`.
- `wrapper(dir) -> dict | None`: `{"tool": "maven"|"gradle", "distribution_url", "version"}`, read from the properties file only.
- `gradle_dist_dir(url, gradle_home) -> Path` and `maven_dist_dir(url, m2_home) -> Path`. Each is the folder the wrapper would unpack into. Gradle's hash is base-36 of the MD5 of the URL. The builder confirms both against a real downloaded distribution and records the example in the test.
- `data_access(coords, source_texts) -> list` and `migration_tools(coords, dirs) -> list`, with the values in Global Constraints.

- [ ] **Step 1: Write the failing tests** in `tests/test_jvm.py`:
  - `test_read_pom_modules_and_properties` (the fixture root: modules `["api","data","tools"]`, `java_release == "21"`);
  - `test_read_pom_resolves_property_versions`;
  - `test_pom_with_entity_rejected`;
  - `test_read_gradle_build_kts` (toolchain 21, Boot plugin, Exposed dependency);
  - `test_read_gradle_groovy_notations` (string and map notation);
  - `test_read_settings_includes`;
  - `test_version_catalog_minimal_toml` (quoted keys, inline tables, `version.ref`, comments, and a 2 MB file rejected);
  - `test_wrapper_properties` (both tools);
  - `test_gradle_dist_dir_hash` (the recorded example);
  - `test_data_access_values` (each value from a coordinate or import);
  - `test_migration_tools`.
- [ ] **Step 2: Run** `uv run pytest tests/test_jvm.py -q`. Expected: FAIL (no module).
- [ ] **Step 3: Implement** `auditlib/jvm.py`. Reuse `dotnet._xml`'s safe XML reading (move the shared helper to a small `auditlib/safexml.py` if both need it). Gradle files are read with bounded regexes, never evaluated.
- [ ] **Step 4: Run** the same command. Expected: PASS. Also run `uv run pytest -m "not docker and not hostrun" -q`. Expected: PASS.
- [ ] **Step 5: Commit** `test: add java and kotlin fixtures` (fixtures only), then `feat(discover): read maven and gradle build files`.

### Task 2: Discover JVM packages

**Files:** Modify `auditlib/discover.py`, `assets/inventory.schema.json` (or whichever schema file holds packages). Test: `tests/test_discover.py`.

**Interfaces:**
- **Consumes:** Task 1 functions.
- **Produces:** JVM package dicts with the keys:
  - `path`, `ecosystem` (`"jvm"`), `manager`, `manifest`, `lockfile`;
  - `runtime_version` and `runtime_version_source`;
  - `test_runner`, `has_tests`;
  - the `JVM_KEYS` tuple: `wrapper`, `modules`, `test_modules`, `spring_boot`, `data_access`, `migration_tools`, `build_plugins` (all plugin ids and coordinates, for Task 5) and `android` (bool).

  Stacks gain `java` and `kotlin`; `unsupported_stacks` gains `android`.

- [ ] **Step 1: Write the failing tests:**
  - `test_discover_maven_multimodule_is_one_package`: `java-app` gives one `jvm` package at `.`, with `manager == "maven"`, `modules == ["api","data","tools"]`, `test_modules == ["api"]` and `runtime_version == "21"` from `pom.xml`;
  - `test_discover_gradle_kotlin_package`: `kotlin-app` has `manager == "gradle"`, `spring_boot is True`, `"exposed" in data_access`, `stacks` containing `kotlin` and `lockfile is None`;
  - `test_pom_not_in_modules_is_own_package`;
  - `test_gradle_build_without_settings_is_own_package`;
  - `test_maven_and_gradle_in_one_dir_get_unique_paths`;
  - `test_android_module_marks_build_android`: `android is True`, `"android" in unsupported_stacks`;
  - `test_target_and_build_pruned_only_next_to_build_files` (a Python `build/` script dir is still walked);
  - `test_java_no_longer_unsupported`;
  - `test_jvm_ai_sdks` (`dev.langchain4j:langchain4j` gives an AI SDK entry).
- [ ] **Step 2: Run** `uv run pytest tests/test_discover.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** `_jvm_packages(project, all_files, all_dirs)` next to `_dotnet_packages`. Generalize the `_walk` pruning to a table: `{"bin","obj"}` next to .NET project files, `target` next to `pom.xml`, `build`/`.gradle` next to a Gradle build file, and `.kotlin` anywhere. Use the `.java`/`.kt` file-count fallback for stacks, as for `.cs`. Update the schema.
- [ ] **Step 4: Run** the fast suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(discover): discover maven and gradle builds as jvm packages`.

### Task 3: Scanners for Java and Kotlin, and the local rules

**Files:**
- Create: `assets/semgrep/jvm-data-access.yml`, `assets/semgrep/jvm-spring.yml`, `tests/data/semgrep-jvm/*.java|*.kt|*.xml|*.properties|*.yml`.
- Modify: `assets/tool-versions.json` (packs), `auditlib/scanners.py`.
- Test: `tests/test_scanners.py`, `tests/test_scanner_image.py` (docker), `tests/test_scan_integration.py` (docker).

**Interfaces (produces):**
- `LOCAL_JVM_RULES = ("/rules/local/jvm-data-access.yml", "/rules/local/jvm-spring.yml")`, added to Semgrep's argv when the `java` or `kotlin` stack is present.
- `SOURCE_STACKS` gains `java` and `kotlin`.
- `_gradle_partial(inv)` returns "no Gradle lock data in: <paths>" for Gradle packages with `lockfile is None`. It is chained with `_nuget_partial` in the OSV and Trivy specs.
- `_build_dirs(inv)`: the generalized `_dotnet_build_dirs`.

- [ ] **Step 1: Record pinned behaviour first** (docker, scratch): what OSV-Scanner and Trivy read on both fixtures. Record the outputs into `tests/data/`.
  - If OSV reads `pom.xml` transitively, Maven packages are not partial.
  - Confirm `p/kotlin` exists and list `p/java`'s Spring rules.
  - Note every finding in the ledger as a ruling.
- [ ] **Step 2: Write the failing tests:**
  - `test_semgrep_adds_jvm_rules_for_java_and_kotlin`;
  - `test_lizard_jscpd_apply_to_jvm`;
  - `test_gradle_without_lock_data_is_partial`;
  - `test_maven_package_not_partial` (if Step 1 confirms OSV reads POMs; otherwise invert and ledger it);
  - `test_jvm_build_dirs_excluded_for_semgrep_lizard_jscpd`;
  - docker: `test_jvm_rules_semgrep_test` (`semgrep --test` on `tests/data/semgrep-jvm`) and `test_scan_end_to_end_java_and_kotlin_fixtures` (a lead for each planted data-access pair, none for the safe ones, Actuator and `permitAll` leads).
- [ ] **Step 3: Write the rule files** to spec §2. Every sink gets a `ruleid:` case, and every safe form an `ok:` case, in Java and in Kotlin where the library is used from Kotlin. MyBatis rules cover the XML mappers (`languages: [generic]` with paths `**/*Mapper.xml`) and the annotations. The Spring rules cover properties and YAML (generic or `yaml`) and the Java/Kotlin DSL. Add only rules for gaps `p/java` leaves; ledger the list. Add the packs to `semgrep_packs`.
- [ ] **Step 4: Run** the fast suite. Expected: PASS. Then rebuild the image and run `uv run pytest -m docker -k "jvm or java or kotlin" -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(scanners): add java and kotlin rules and scanner coverage`.

### Task 4: Parsers for JVM host output

**Files:** Modify `auditlib/coverage_parse.py`, `auditlib/parsers.py`. Create `auditlib/osvquery.py`. Test: `tests/test_coverage_parse.py`, `tests/test_parsers.py`, `tests/test_osvquery.py`. Data: `tests/data/test-output/jvm-*`.

**Interfaces (produces):**
- `coverage_parse._xml_root` accepts an external-ID-only DOCTYPE. A DOCTYPE with `[`, or any `<!ENTITY`, is still rejected.
- `coverage_parse.parse_jacoco(paths) -> {"line_pct", "branch_pct", "files"}`: summed report-level `LINE`/`BRANCH` counters across files. `branch_pct` is None when there are no branches; `files` is the number of distinct `sourcefile`s.
- `coverage_parse.parse_junit_many(paths) -> counts`: sums `parse_junit` over files.
- `parsers.FINDSECBUGS_CWE` (pattern prefix → CWE) and `parsers.SPOTBUGS_CATEGORIES = ("SECURITY", "MALICIOUS_CODE", "MT_CORRECTNESS")`.
- `parsers.parse_spotbugs_sarif(path, project_root, source_dirs) -> list[Lead]`, with tool `jvm-analyzers`. It keeps only the categories above, resolves relative locations against `source_dirs`, and drops build dirs, paths outside the project and missing files.
- `parsers.parse_gradle_deps(path) -> list[(group, artifact, version, [file paths])]` and `parsers.parse_maven_dep_list(paths) -> same`.
- `osvquery.query(coords, timeout=30, urlopen=urllib.request.urlopen) -> dict[(name, version)] -> [advisory ids]`. It POSTs `https://api.osv.dev/v1/querybatch` with ecosystem `Maven` and name `group:artifact`, in batches of ≤1000, follows `next_page_token`, and fetches `https://api.osv.dev/v1/vulns/<id>` for summary and severity (deduplicated, bounded to 500 ids). It raises `osvquery.LookupFailed` on network, HTTP or JSON errors.
- `osvquery.to_leads(hits, declared_in) -> list[Lead]`, with tool `jvm-vulnerable`: the file is the build file that declares the dependency (else the root manifest), the rule id is the advisory id, and `extra` is `{"package", "version"}`.

- [ ] **Step 1: Record** the samples (see Global Constraints) and the README note.
- [ ] **Step 2: Write the failing tests:**
  - `test_jacoco_xml_with_doctype_parses`;
  - `test_doctype_with_internal_subset_rejected`;
  - `test_entity_still_rejected`;
  - `test_jacoco_sums_counters_across_files`;
  - `test_junit_many_sums_modules`;
  - `test_spotbugs_sarif_security_only` (the recorded sample: only `SECURITY`/`MALICIOUS_CODE`/`MT_CORRECTNESS` leads, CWE 89 on the `SQL_INJECTION_JDBC` lead, paths relative to the project);
  - `test_spotbugs_drops_missing_and_build_paths`;
  - `test_gradle_deps_json`;
  - `test_maven_dep_list`;
  - `test_osv_query_batches_and_pages` (fake `urlopen`: two pages, then vuln details);
  - `test_osv_sends_only_names_and_versions` (assert the request bodies hold no path, host name or file content);
  - `test_osv_failure_raises_lookup_failed`;
  - `test_osv_leads_point_at_declaring_build_file`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the fast suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(tests-run): parse jacoco, spotbugs and jvm dependency output`, then `feat(tests-run): look up resolved jvm dependencies in osv`.

### Task 5: JVM host environment and the plugin table

**Files:** Create `auditlib/jvmenv.py`, `auditlib/jvmplugins.py`. Modify `auditlib/hostenv.py`. Test: `tests/test_jvmenv.py`, `tests/test_jvmplugins.py`, `tests/test_hostenv.py`.

**Interfaces (produces):**
- `jvmenv.java_major(env) -> int | None`: runs `<java> -version` from `JAVA_HOME/bin/java`, or `java` on the env's PATH. The cwd is the skill's own folder, never the project, and the env is already stripped by the caller. It parses `version "21.0.5"` as 21 and `"1.8.0_x"` as 8.
- `jvmenv.build_tool(pkg, project, env, home) -> (argv0: str | None, label: str, reason: str | None)`:
  - with a wrapper: the distribution's `bin/mvn` or `bin/gradle` if it exists, else the reason "project not set up locally: the wrapper's <tool> <version> is not downloaded";
  - without a wrapper: `mvn`/`gradle` on PATH, else "project not set up locally: no <tool> found".
  - The label is the preview text, for example "gradle 9.2.1 (downloaded by the wrapper from <url>)", with an "unofficial distribution host" warning when the host is not an official one.
- `jvmenv.config_skip_flags(project, pkg) -> list[str]`: notes for `-DskipTests`/`-Dmaven.test.skip` in `.mvn/maven.config`, `skip_tests` in a POM, and `tests_disabled` in a Gradle build.
- `jvmplugins.KNOWN`: a tuple of `{"id", "manager", "what", "skip": [args] or None}`. It covers:
  - `com.github.eirslett:frontend-maven-plugin` (`-Dskip.installnodenpm -Dskip.npm -Dskip.yarn -Dskip.pnpm`);
  - `com.github.node-gradle.node`, plus `com.moowork.node` (`-x npmInstall -x npm_install` style task excludes; the builder confirms the task names);
  - `org.jooq:jooq-codegen-maven` and the jOOQ Gradle plugin (`-Djooq.codegen.skip=true` / task exclude);
  - `org.flywaydb:flyway-maven-plugin` (when bound to a lifecycle phase: `-Dflyway.skip=true`);
  - `org.openapitools:openapi-generator-maven-plugin` with a URL `inputSpec` (`-Dcodegen.skip=true`);
  - `com.google.cloud.tools:jib-maven-plugin` (`-Djib.skip=true`);
  - `io.fabric8:docker-maven-plugin` (`-Ddocker.skip=true`).

  The builder verifies every switch against the plugin docs and ledgers any change.
- `jvmplugins.switches(pkg) -> (args: list, partial_notes: list, blockers: list)`.
- `hostenv`: the credential names in Global Constraints.

- [ ] **Step 1: Write the failing tests:**
  - `test_java_major_parses_versions`;
  - `test_java_probe_runs_outside_project` (a fake `java` script records its cwd and env; assert the cwd is not under the project and no credential variables);
  - `test_wrapper_distribution_found_runs_dist_bin`;
  - `test_wrapper_not_downloaded_reason`;
  - `test_unofficial_wrapper_host_warned`;
  - `test_config_skip_flags_detected`;
  - `test_installer_plugin_switches` (`frontend-maven-plugin` gives its switches and the partial note "frontend-maven-plugin switched off: downloads Node and runs npm install");
  - `test_plugin_without_switch_blocks`;
  - `test_build_env_strips_jvm_credentials`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the fast suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(tests-run): find the jdk and build tool without running project code`, then `feat(tests-run): switch off installer and network build plugins`.

### Task 6: Plan the JVM host step

**Files:** Modify `auditlib/testplan.py`, `assets/tool-versions.json` (`jvm_tools`, `coverage_tools` untouched). Test: `tests/test_testplan.py`.

**Interfaces:**
- **Consumes:** Tasks 2 and 5.
- **Produces:**
  - `testplan.MANAGERS` gains `maven` and `gradle`.
  - `AUDIT_GRADLE`: init-script text with a `@OUT@` placeholder, filled at run time. It:
    - adds `-javaagent:<agent>=destfile=@OUT@/jacoco/<project>-<task>.exec` to every `Test` task;
    - points `reports.junitXml.outputLocation` at `@OUT@/test-results/<project path>`;
    - turns build scans off where the Develocity plugin is applied;
    - registers `auditDependencies`, which writes `@OUT@/dependencies.json` from every project's resolved `runtimeClasspath` and `compileClasspath`, with the file paths for SpotBugs' auxiliary classpath.
  - `_plan_jvm(pkg, project, pkg_dir, out, tools, environ, java_probe, versions) -> (TestPlan | None, reason | None)`. The steps (each `{"phase", "argv", "stdout", "internal"}`) are:
    1. `build`:
       - Maven: `test-compile`, plus `dependency:list -DoutputFile=<out>/maven-deps/<artifact>.txt -DoutputAbsoluteArtifactFilename=true -DincludeScope=runtime` only when `maven-dependency-plugin` is in `~/.m2/repository`;
       - Gradle: `testClasses auditDependencies`.
    2. `test` (only when `has_tests`):
       - Maven: `test -DargLine=-javaagent:…` (omitted when `surefire_argline` is literal, which adds the note "coverage not measured: the POM sets a literal Surefire argLine");
       - Gradle: `test --continue`.
    3. `coverage` (only after `test`): `java -jar <jacococli> report <out>/jacoco/*.exec --classfiles <class dirs> --sourcefiles <src dirs> --xml <out>/jacoco.xml`. The glob is expanded at run time by the runner, never by a shell.
    4. `analyze`: `java -jar <spotbugs>/lib/spotbugs.jar -textui -effort:max -low -sarif=<out>/spotbugs.sarif -pluginList <findsecbugs.jar> -auxclasspathFromFile <out>/auxclasspath.txt -sourcepath <src dirs> <class dirs>`. The aux classpath file is written by the runner from the dependency output.
    5. `vulnerable`: `internal: "osv"`, `argv: []`.
  - The JVM temp tool `{"kind": "jvm-jars", "target": <tools>/jvm/<slug>, "packages": {name: version}}` is listed in `temp_tools`.
  - Plan `artifacts`: `class_dirs`, `source_dirs`, `junit_dirs` (Maven: each module's `target/surefire-reports`; Gradle: `<out>/test-results`), `jacoco_xml`, `spotbugs_sarif` and `deps` (paths).
  - The preview data: `plan.notes` with the build-tool label, the "build scripts and plugins run" note, any `JAVA_TOOL_OPTIONS`/`JDK_JAVA_OPTIONS` passthrough, config skip flags and installer partial notes.
- **Skips:**
  - an Android build gives "not run: Android build";
  - a blocker plugin gives "not run: <id> installs or connects outside the machine";
  - no JDK, a JDK too old without a toolchain, or the build tool missing gives the Task 5 reasons;
  - a package without tests is planned and listed under `skipped` with "no tests", as for .NET.
- `--command` for JVM packages raises `ValueError`, as for .NET.

- [ ] **Step 1: Write the failing tests:**
  - `test_jvm_maven_plan_steps_and_flags` (every Maven flag from Global Constraints, the `-o`, phases `["build","test","coverage","analyze","vulnerable"]`, no `clean`/`package`/`install`);
  - `test_jvm_gradle_plan_steps_and_flags`;
  - `test_jvm_plan_never_runs_wrapper` (no argv contains `mvnw`, `gradlew` or `gradle-wrapper.jar`);
  - `test_jvm_wrapper_not_downloaded_skips`;
  - `test_jvm_jdk_too_old_skips` and `test_jvm_toolchain_allows_older_host_jdk`;
  - `test_jvm_android_build_not_run`;
  - `test_jvm_plan_adds_installer_switches`;
  - `test_jvm_blocker_plugin_not_run`;
  - `test_jvm_package_without_tests_build_only` (no `test`/`coverage` steps; `analyze` and `vulnerable` kept; listed in `skipped`);
  - `test_jvm_literal_argline_notes_coverage`;
  - `test_jvm_command_override_rejected`;
  - `test_jvm_probe_gets_no_credentials`;
  - `test_jvm_plan_digest_changes_with_steps`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Pin `jvm_tools` with real URLs and SHA-256s, computed from downloaded files (ledger the versions; they must run on JDK 21+).
- [ ] **Step 4: Run** the fast suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(tests-run): plan jvm build, tests, coverage, analyzers and lookup`.

### Task 7: The temporary JVM tools

**Files:** Modify `auditlib/covtools.py`. Test: `tests/test_covtools.py`.

**Interfaces (produces):**
- `install()` handles `kind == "jvm-jars"`. For each package in `tool["packages"]`, it downloads `versions["jvm_tools"][name]["url"]` with `urllib`, verifies the SHA-256 (a mismatch deletes the file and adds the note "coverage not measured: <name> checksum mismatch", or "analyzer not available: …" for SpotBugs and FindSecBugs), and extracts the SpotBugs archive with `tarfile`/`zipfile` path checks (no absolute paths, no `..`, no links).
- It is recorded in `temp-tools.json` before downloading. `remove()` and `cleanup_leftovers()` delete the target. The JaCoCo suggestion: "Add the JaCoCo plugin (org.jacoco:jacoco-maven-plugin / the Gradle `jacoco` plugin) so coverage is measured in your own build and CI."

- [ ] **Step 1: Write the failing tests** (a local fake HTTP server or monkeypatched `urlopen`):
  - `test_jvm_jars_download_and_verify`;
  - `test_jvm_jars_checksum_mismatch_notes_and_cleans`;
  - `test_spotbugs_archive_rejects_traversal`;
  - `test_jvm_jars_removed_after_run_and_on_leftovers`.
- [ ] **Step 2–4:** fail, implement, then run the fast suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(tests-run): install pinned spotbugs and jacoco temporarily`.

### Task 8: Run the JVM steps

**Files:** Modify `auditlib/testrun.py`. Test: `tests/test_testrun.py` (fake `mvn`/`gradle`/`java` Python scripts, as the .NET tests do).

**Interfaces:**
- **Consumes:** Tasks 4, 6 and 7.
- **Produces:**
  - `run_test_plan` dispatches by ecosystem: `{"dotnet": _run_dotnet, "jvm": _run_jvm}`.
  - `_run_jvm(plan, paths, env, out_dir, out, res, timeout)` writes `audit.gradle` from `AUDIT_GRADLE` and runs the steps in order:
    1. **Build fails:**
       - if the log matches `OFFLINE_MISS` patterns (for example "Cannot access … in offline mode", "No cached version of … available for offline mode", "has not been downloaded from it before"), the result is `status = "skipped"` with the note "project not set up locally: dependencies are not in the local <Maven/Gradle> cache", and both host tools are `failed` with that reason;
       - else `failed`, `failed_phase = "build"`;
       - either way the tests are not run, and `analyze`/`vulnerable` still run if classes and the dependency output exist.
    2. **Test:** the step's start time is recorded. Maven Surefire XML whose mtime is ≥ that start is copied into `<out>/junit/<module>/`, older files are ignored, and only `<out>` is parsed. Gradle reports are already in `<out>`.
    3. **Coverage:** `<out>/jacoco/*.exec` is expanded; none means "coverage missing".
    4. **Analyze:** `auxclasspath.txt` is written from the dependency output, then SpotBugs runs.
       - `partial` when a module's class dir is missing ("no compiled classes for: …") or the aux classpath is empty ("no dependency classpath");
       - `failed` when the build failed and no classes exist;
       - `completed` otherwise.
    5. **Vulnerable:** coordinates are read from `deps` and passed to `osvquery.query`.
       - `LookupFailed` gives `failed` with the reason;
       - no dependency output gives `partial` ("no resolved dependency graph"; for Maven, also "OSV-Scanner's pom.xml resolution is the only source");
       - success gives `completed`.

    Installer partial notes force both host tools to at least `partial`.
  - `_is_build_output(project, rel)` generalizes to:
    - `bin`/`obj` next to a .NET project;
    - `target` next to `pom.xml`;
    - `build`/`.gradle` next to a Gradle build file;
    - `.kotlin` anywhere.
  - `TestResult.runtime_version` for JVM is "Java <major> · <label>".

- [ ] **Step 1: Write the failing tests:**
  - `test_jvm_steps_run_in_order_and_collect` (counts from the recorded XML, JaCoCo pct, SpotBugs leads, OSV leads through a fake `urlopen`);
  - `test_offline_cache_miss_is_not_set_up`;
  - `test_compile_error_stays_failed`;
  - `test_stale_surefire_reports_ignored`;
  - `test_spotbugs_without_classes_is_partial`;
  - `test_no_dependency_graph_is_partial`;
  - `test_osv_failure_marks_vulnerable_failed`;
  - `test_installer_switch_marks_partial`;
  - `test_jvm_build_output_is_not_reported_as_tests_writing`;
  - `test_dotnet_runner_unchanged` (an existing .NET plan still goes to `_run_dotnet`).
- [ ] **Step 2–4:** fail, implement, then run the fast suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(tests-run): run jvm build, tests, coverage, analyzers and lookup`.

### Task 9: CLI, leads and report, keyed by ecosystem

**Files:** Modify `scripts/audit.py`, `auditlib/hostleads.py`, `auditlib/render.py`, and `report/scripts/reportlib/facts.py` only if needed. Test: `tests/test_test_command.py`, `tests/test_hostleads.py`, `tests/test_render.py`, `tests/test_report_skill.py`.

**Interfaces (produces):**
- `hostleads.HOST_TOOLS = {"dotnet": ("dotnet-analyzers", "dotnet-vulnerable"), "jvm": ("jvm-analyzers", "jvm-vulnerable")}`. `missing_records` iterates over it.
- `audit.HOST_TOOL_PHASES = {"dotnet-analyzers": "build", "dotnet-vulnerable": "vulnerable", "jvm-analyzers": "analyze", "jvm-vulnerable": "vulnerable"}`. `HOST_TOOL_PREFIXES` is derived from it, plus `tests:`. The `cmd_test` record loop uses the tools for `plan.ecosystem`.
- `_print_plan` prints each step (an internal step prints "vulnerable: OSV lookup of the resolved dependencies (names and versions only)") and the notes. The writes line is per ecosystem: "writes: target/ (Maven) or build/ and .gradle/ (Gradle) in the project, the developer's normal build output".
- The `test --run` summary names JVM packages skipped as "not set up locally".

- [ ] **Step 1: Write the failing tests:**
  - `test_cmd_test_records_jvm_tools` (two runs, no duplicate records);
  - `test_cmd_test_jvm_build_only_package_records`;
  - `test_failed_jvm_build_records_failed_tests`;
  - `test_preview_names_jvm_distribution_and_writes`;
  - `test_tool_ledger_marks_missing_jvm_host_tools_not_requested`;
  - `test_report_facts_accept_jvm_ledger`;
  - `test_validate_accepts_jvm_host_tool_refs`.
- [ ] **Step 2–4:** fail, implement, then run the fast suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(cli): record jvm host tools and key host tools by ecosystem`.

### Task 10: Real JVM host runs

**Files:** Modify `tests/helpers.py` (`prepare_jvm`) and `tests/test_hostrun_integration.py`.

- [ ] **Step 1: Write** `helpers.prepare_jvm(project)` (harness only). It downloads each wrapper's distribution into the real `~/.m2/wrapper/dists` or `~/.gradle/wrapper/dists`, and fills the caches with an online build of the temp copy. It skips the test (`pytest.skip`) without network.
- [ ] **Step 2: Write the hostrun tests:**
  - `test_java_fixture_host_run`: `tests:.` completed with passed > 0 and coverage > 0; a `jvm-analyzers` lead with CWE 89 in `data/`; a `jvm-vulnerable` lead for the planted package; no file changed outside `target/` and `audit/`; no `.tools` left.
  - `test_kotlin_fixture_host_run`: the same for Gradle, plus `dependencies.json` present and no Gradle daemon left (`pgrep -f GradleDaemon` finds none started by the run).
  - `test_jvm_fixture_without_cache_is_skipped`: a fresh temp `GRADLE_USER_HOME`/`-Dmaven.repo.local` gives "not set up locally", and nothing changes in the project.
- [ ] **Step 3: Run** `uv run pytest -m hostrun -k "java or kotlin or jvm" -q`. Expected: PASS, or SKIPPED only for a missing network or JDK (ledger it). Fix the code, never the expectations, when the real run disagrees with the fakes. Ledger each such finding.
- [ ] **Step 4: Commit** `test: run the java and kotlin fixtures on the host`.

### Task 11: Methodology, profile, SKILL.md and repo docs

Follow spec §4. Tests: `test_jvm_profile_linked` in `tests/test_references.py` (`SKILL.md` links `references/profile-jvm.md`; the profile names every data-access library and Flyway and Liquibase). Run `skills-ref validate` for the audit skill. Three commits:
- `docs(methodology): add java and kotlin as a supported stack`;
- `docs(skill): add the jvm profile and drive jvm audits`;
- `docs: list java and kotlin as supported in AGENTS.md and README`.

### Task 12: Java/Kotlin in every checklist

- [ ] **Step 1: Write the failing test:** generalize `test_every_python_how_to_check_has_dotnet` to `test_every_python_how_to_check_has_dotnet_and_jvm`. The `.NET` line follows the JS/TS line, and `**How to check (Java/Kotlin):**` follows the `.NET` line, non-empty.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Write** the lines, one batch per group of checklists, in the existing style. Required content:
  - **D01:** `@SpringBootApplication`, `@Configuration`/`@Bean`, modules and their dependencies, listeners and `@Scheduled`.
  - **D03:**
    - `SecurityFilterChain`, `permitAll`, CSRF, method security;
    - every data-access library's unsafe and safe forms;
    - `ObjectInputStream`, XXE factories, `ProcessBuilder`, SpEL;
    - Actuator, CORS, secrets in `application*.yml`.
  - **D04:** BOMs, version catalogs, Gradle locking, `dependencyManagement`, wrapper validation, Java end of support.
  - **D05:** Flyway and Liquibase, `@Transactional` pitfalls, JPA constraints, optimistic locking (`@Version`).
  - **D06:** JUnit 5, Mockito/MockK, `@SpringBootTest` vs slices, Testcontainers, JaCoCo.
  - **D09:** SLF4J/Logback, Micrometer, Actuator health, OpenTelemetry.
  - **D10:** N+1 (lazy loading, `open-in-view`), unbounded `findAll`, blocking in WebFlux, connection pool sizing.
- [ ] **Step 4: Run** the fast suite. Expected: PASS.
- [ ] **Step 5: Commit** `docs(references): add java and kotlin how-to-check steps`.

### Task 13: c4 guidance, report check and version 1.4.0

- [ ] **Step 1: Write the failing test** `test_c4_guide_covers_jvm`: `Java` under the Container, Component and Code bullets, `Spring Boot` in the guide, and `Java` in the description.
- [ ] **Step 2: Edit** the c4 guide and description to spec §5, then bump to `1.4.0` everywhere, including `tests/test_skill_package.py`.
- [ ] **Step 3: Full verification:**
  - `uv run pytest` with Docker;
  - `skills-ref validate` for all three skills;
  - `claude plugin validate --strict software-project-audit`.

  Expected: all PASS, with skips only for the missing Codex CLI and any ledgered network-dependent hostrun skips.
- [ ] **Step 4: Commit** `docs(c4): map java and kotlin projects to c4 levels`, then `chore(plugin): bump version to 1.4.0 for jvm support`.
