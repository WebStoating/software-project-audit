# Java, Kotlin and Spring Boot support across the plugin: design

Date: 2026-12-24. Status: approved 2026-12-24.

## Intent

Make the JVM (Java and Kotlin, with Spring Boot as the main framework) a fourth supported stack, next to Python, JavaScript/TypeScript and .NET. The user asked to "do similar to .NET audit support for Java and Spring Boot", with Kotlin in scope.

Every skill should treat a JVM project the way it treats a .NET project today:
- **`audit`:**
  - discovery and scanners;
  - the architecture review and every other domain;
  - the security review (OWASP/CWE);
  - a confirmed build, analysis, test and coverage run on the host;
  - the report.
- **`report`:** the PDF of a JVM audit.
- **`c4`:** diagrams of a Java or Kotlin codebase.

The .NET work is the template: the same consent, preview, recording and safety rules, and the lessons from its final review (listed under Anti-goals) are design requirements here from the start.

## Goals

- **Discovery:** `discover` reports JVM builds as a supported stack, instead of listing `java` under `unsupported_stacks`.
  - The ecosystem is `jvm`.
  - The manager is `maven` or `gradle`.
  - `stacks` gains `java` and/or `kotlin` from the source files present.
- **Scanners:** the tools that can read Java, Kotlin or Maven/Gradle files run on JVM projects:
  - Semgrep `p/java` and `p/kotlin`, plus the skill's own rules;
  - Lizard, jscpd, OSV-Scanner, Trivy and Gitleaks.
- **The host step (approach B, chosen by the user):** in the confirmed test step, for every JVM package, tests or not:
  - an offline build;
  - **SpotBugs with FindSecBugs** on the compiled classes;
  - the unit tests with **JaCoCo** coverage;
  - a lookup of the **resolved dependency graph** against OSV, so transitive dependencies are covered even without a lockfile.
- **Data access** is covered in discovery, the SQL-injection rules, the checklists (D03, D05, D10) and the profile. The libraries:
  - JDBC (`Statement`, `PreparedStatement`);
  - JPA and Hibernate (JPQL/HQL, native queries, Criteria);
  - Spring Data JPA `@Query`;
  - Spring `JdbcTemplate` and `NamedParameterJdbcTemplate`;
  - MyBatis (`${}` vs `#{}`, in XML mappers and annotations);
  - jOOQ plain-SQL APIs;
  - Kotlin Exposed;
  - Spring Data MongoDB and R2DBC.

  Migrations are covered with Flyway and Liquibase.
- **Spring Boot** is covered in depth:
  - Spring Security filter chains;
  - Actuator exposure;
  - profiles and `application*.properties`/`.yml`;
  - secrets in config;
  - CORS and CSRF;
  - error detail exposure.
- **Documentation:**
  - the methodology, a new `profile-jvm.md`, the subagent briefs, the c4 guide and the skill descriptions all cover the JVM;
  - every check with a "How to check (Python)" line gets a "How to check (Java/Kotlin)" line.
- **Mixed repositories** are covered for both stacks, for example a Spring Boot API with a React frontend at the same root.

## Non-goals

- Android apps (`com.android.application`/`library` plugins): discovered and recorded as out of scope, not built.
- Scala and Groovy application code. Groovy build scripts are read, not audited as application code.
- Dedicated guidance for Quarkus, Micronaut, Ktor or Jakarta EE servers. They get the generic Java/Kotlin guidance only.
- Integration-test phases: Maven `verify`/Failsafe, and Gradle tasks other than `test`. Only unit tests run, as for the other stacks.
- OWASP Dependency-Check, and any JDK, Maven or Gradle inside the scanner image.
- No change to the report skill's look or page set.

## Anti-goals (failure even if it works)

- **Installing:** the skill downloads project dependencies, a Maven or Gradle distribution, or a JDK, or edits `pom.xml`, `build.gradle(.kts)`, `settings.gradle(.kts)`, `gradle.properties`, a version catalog or a lockfile. Adding the JaCoCo plugin to a build file to get coverage is not allowed.
- **Project code before confirmation:** anything from the repository runs during the preview. This includes `./gradlew --version` or `./mvnw -v`, because the Gradle wrapper jar is committed in the repo and the Maven wrapper script is in the repo.
- **Empty means clean:**
  - a Gradle project without lock data gets a clean dependency result because no scanner could read `build.gradle`;
  - SpotBugs found no compiled classes and reports zero leads.

  Both are `partial` or `failed`, never clean.
- **Silent analyzers:** the project disables or skips something and the run still looks complete. For example `-DskipTests` in `.mvn/maven.config`, or `test.enabled = false`.
- **Tests not run shown as completed:** a build-only package, or one whose tests were skipped, appears as a completed test run in the results, the report or the PDF.
- **Uploads and telemetry:** a Develocity or Gradle Enterprise build scan is published during the run.
- **Lingering processes:** a Gradle daemon or a forked test JVM outlives the run.

## Constraints

From `AGENTS.md`, the methodology and the .NET review:
- **Skill scripts:**
  - Python ≥3.9, stdlib only;
  - argv lists, never a shell.
- **Untrusted files:**
  - Maven POMs, Gradle files, version catalogs and every report file are untrusted;
  - XML keeps the size caps and the no-entity rule;
  - JaCoCo's XML report carries a `<!DOCTYPE report PUBLIC …>` line, so the parser must accept a DOCTYPE with only an external ID and no internal subset, without ever fetching the DTD. Entities stay rejected.
- **TOML:** there is no TOML parser in the Python 3.9 stdlib. Gradle version catalogs (`gradle/libs.versions.toml`) are read with a small, bounded parser for the `[versions]`, `[libraries]` and `[plugins]` tables only.
- **Versions:**
  - every new tool (SpotBugs, FindSecBugs, the JaCoCo agent and CLI) is pinned in `assets/tool-versions.json` by exact version and SHA-256;
  - check IDs are parsed from the methodology, never hard-coded;
  - vocabularies are unchanged.
- **Release:** the plugin version bumps in all five places, to 1.4.0.
- **Tests:**
  - TDD;
  - tests that need a JDK, Maven or Gradle are `hostrun`-marked and skip when the tool or the prepared cache is missing;
  - parser tests use real recorded output in `tests/data/`.
- **Scope rule:** `AGENTS.md` changes from "No stacks other than Python, JS/TS and .NET" to "… Python, JS/TS, .NET and JVM (Java/Kotlin)". README and methodology "Supported stacks" change to match.

## Approaches

| | Approach | Trade-off |
|---|---|---|
| A | Source-only scanners (Semgrep `p/java`/`p/kotlin` plus local rules, OSV, Trivy), plus the confirmed offline build and tests with JaCoCo | Cheapest. Gradle projects without a lockfile get almost no dependency coverage, and there is no bytecode analyzer |
| **B** | **A, plus SpotBugs+FindSecBugs on the compiled classes and an OSV lookup of the resolved dependency graph, in the confirmed host step** | The JVM counterpart of the .NET analyzers and `dotnet list package --vulnerable`. Runs only with consent, and falls back to A when the developer declines |
| C | B, plus OWASP Dependency-Check | Needs an NVD database download and an API key, and largely repeats OSV |

**The user picked B.**

## Design

### 1. Discovery (`discover.py`, new `auditlib/jvm.py`)

- **Stack:** remove `java` from `UNSUPPORTED`.
  - The ecosystem is `jvm`; the manager is `maven` or `gradle`. Add both to `MANAGERS`.
  - `stacks` gets `java` when `.java` files exist and `kotlin` when `.kt`/`.kts` sources exist (build scripts don't count).
  - Android builds are recorded under `unsupported_stacks` as `android`. A Gradle build root with any Android module (`com.android.application`/`library`/`test`) is treated as Android as a whole: it can't configure offline without the Android SDK and plugin. Its Java and Kotlin sources are still scanned in Docker, but the host step skips it with "not run: Android build". A backend kept as its own Gradle build is unaffected.
- **Package unit:** one package per build root.
  - **Maven:** a `pom.xml` that is not listed in another POM's `<modules>` is a root. Its modules (recursively, including profile-free `<modules>` only) belong to it. A parent POM referenced only by `<parent><relativePath>` does not merge builds.
  - **Gradle:** a directory with `settings.gradle` or `settings.gradle.kts` is a root. Its `include(...)` projects belong to it. A `build.gradle(.kts)` outside any settings root is its own package. Composite `includeBuild` targets are their own packages.
  - **Both tools in one directory:** one package per build tool, with the path made unique the same way as .NET's two-solutions rule.
- **Package fields:**
  - `manifest`: the root `pom.xml` or settings file.
  - `wrapper`: `mvnw` or `gradlew` with the distribution URL from `.mvn/wrapper/maven-wrapper.properties` or `gradle/wrapper/gradle-wrapper.properties`, or `null`.
  - `lockfile`: `gradle.lockfile`, `gradle/verification-metadata.xml` or `null`.
  - `runtime_version`, in this order:
    1. `.java-version`, `.sdkmanrc` or `.tool-versions`;
    2. Gradle `toolchain`/`jvmToolchain(N)`;
    3. Maven `maven.compiler.release`, `<release>` or Spring Boot's `<java.version>`;
    4. `sourceCompatibility`.

    The source is recorded.
  - `modules`: the module paths.
  - `test_modules`: modules with `src/test/java` or `src/test/kotlin` files and a test framework dependency. The frameworks are JUnit 4/5, TestNG, Kotest and Spock.
  - `spring_boot`: true when the Spring Boot plugin or a `spring-boot-starter*` dependency is present.
  - `data_access`, `migration_tools`.
- **Dependency coordinates:** dependencies are read statically from:
  - POM `<dependencies>`, `<dependencyManagement>` and properties;
  - Gradle `dependencies { … }` string and map notations;
  - the version catalog.

  This is for discovery facts only. The authoritative graph comes from the host step.
- **`data_access` values:**
  - `jdbc`: plain JDBC drivers, `java.sql` imports;
  - `jpa-hibernate`: `jakarta.persistence`/`javax.persistence`, `hibernate-core`, `spring-boot-starter-data-jpa`;
  - `spring-data-jpa`;
  - `jdbc-template`: `spring-jdbc`, `spring-boot-starter-jdbc`;
  - `mybatis`;
  - `jooq`;
  - `exposed`;
  - `spring-data-mongodb`;
  - `r2dbc`.
- **`migration_tools`:** `flyway` (also `db/migration/`) and `liquibase` (also `db/changelog/`).
- **Directories:**
  - discovery prunes `target/` next to a `pom.xml`;
  - it prunes `build/` and `.gradle/` next to a Gradle build file, and `.kotlin/`;
  - the working-tree snapshot does not prune them; see 3.6.
- **AI profile:**
  - `org.springframework.ai*`;
  - `dev.langchain4j*`;
  - `com.openai:openai-java`;
  - `com.anthropic:anthropic-java`;
  - `com.azure:azure-ai-openai`;
  - `com.google.genai*`.
- **Inventory schema:** gets the new ecosystem, managers and fields.

### 2. Scanners in the image

- **Semgrep:** add `p/java` and `p/kotlin` to `semgrep_packs`. The builder confirms that both exist and checks which Spring rules `p/java` already has.
- **Local rules:** a new rules file, `assets/semgrep/jvm-data-access.yml`, plus `jvm-spring.yml` for gaps the packs leave. Both get `ruleid:`/`ok:` tests run with `semgrep --test`.
  - **Data access (Java and Kotlin):** a string built by concatenation, `String.format`, `formatted()`, `StringBuilder` or a Kotlin string template that reaches one of these sinks:
    - JDBC `Statement.execute*`/`addBatch`, and `Connection.prepareStatement`/`prepareCall` with a built string;
    - JPA `EntityManager.createQuery`/`createNativeQuery`, and Hibernate `Session.createQuery`/`createNativeQuery`/`createSQLQuery`;
    - `JdbcTemplate` `query*`/`update`/`execute`/`batchUpdate`, and `NamedParameterJdbcTemplate`;
    - MyBatis `${…}` in mapper XML and in `@Select`/`@Update`/`@Insert`/`@Delete` strings;
    - jOOQ `DSL.field`/`condition`/`query`/`resultQuery`/`sql` and `DSLContext.fetch`/`execute(String)`;
    - Exposed `exec(...)`;
    - R2DBC `DatabaseClient.sql(String)`;
    - Spring Data MongoDB `BasicQuery`/`Criteria.where(...).regex` with raw input, and `$where`.
  - **Safe forms, no lead:**
    - `PreparedStatement` with `?` placeholders;
    - JPA named or positional parameters;
    - `JdbcTemplate` with argument arrays;
    - MyBatis `#{…}`;
    - jOOQ bind values and `{0}` templates with arguments;
    - Exposed DSL.
  - **Spring (gaps only):**
    - `management.endpoints.web.exposure.include=*` in properties/YAML;
    - `management.endpoint.*.show-details=always`, `server.error.include-stacktrace=always`/`include-message=always`;
    - `spring.h2.console.enabled=true`;
    - `csrf().disable()` and `csrf { it.disable() }`;
    - `permitAll()` on `/**` or `anyRequest()`;
    - `@CrossOrigin("*")` and `allowedOrigins("*")` with `allowCredentials(true)`.
- **Lizard and jscpd:** apply when the `java` or `kotlin` stack is present. The builder confirms Kotlin support in the pinned Lizard.
- **OSV-Scanner and Trivy:** the builder checks against recorded output which JVM files each pinned version reads: `pom.xml` with transitive resolution, `gradle.lockfile`, `buildscript-gradle.lockfile`, `verification-metadata.xml`.
  - Maven packages: OSV is used as it is.
  - Gradle packages without lock data are `partial` with the reason "no Gradle lock data in: …". The host step supplies the resolved graph.
  - Build output dirs are excluded for Semgrep, Lizard and jscpd, per package, as for .NET.
- **Unchanged:** Gitleaks, Checkov, Hadolint, zizmor, actionlint.

### 3. The host step (`testplan.py`, `testrun.py`, `covtools.py`, new `auditlib/jvmenv.py`)

#### 3.1 Preflight (no execution of anything from the repo)

- **JDK:** `JAVA_HOME`/`java` from the credential-stripped `PATH`. It is probed with `java -version` from a working directory outside the project, with the stripped environment.
  - If the required version is newer than the JDK and the build declares no toolchain, the package is skipped with "project not set up locally: needs JDK N, found M".
- **Build tool, without running it:**
  - **Wrapper present:** the skill never runs the wrapper itself (`mvnw`, `gradlew` or the committed `gradle-wrapper.jar`). It finds the distribution the wrapper would use, already downloaded under `~/.m2/wrapper/dists/` (Maven) or `~/.gradle/wrapper/dists/<name>/<hash>/` (Gradle, with the hash computed from the distribution URL as Gradle does), and runs that distribution's `bin/mvn` or `bin/gradle` directly. The result is the same build, and a tampered wrapper jar or script never runs. If the distribution is not downloaded, the package is skipped with "project not set up locally: the wrapper's <tool> <version> is not downloaded".
  - **No wrapper:** `mvn`/`gradle` on PATH is used.
  - **Never run in the preview:** the wrapper's version is read from its properties file, never by running it.
  - **The preview names:** the distribution that will run and where it came from (the wrapper's distribution URL), and says that the repository's build scripts and plugins run as part of the build.
- **Distribution URL:** a wrapper whose URL is not on the official hosts (`services.gradle.org`, `repo.maven.apache.org`/`repo1.maven.org`) is shown in the preview with a warning. It is not refused, because company mirrors are common. The builder may decide to refuse instead and record that as a ruling.
- **Dependencies:** no reliable static check exists. An offline build that fails on dependency resolution is reclassified from "build failed" to skipped with "project not set up locally: dependencies are not in the local Maven/Gradle cache". The builder defines the log patterns from recorded real failures.

#### 3.2 Build and test commands (offline, previewed, confirmed together)

- **Maven:**
  - `<mvn> -o -B -ntp -Dstyle.color=never -Dmaven.test.failure.ignore=true -Djacoco…` then `test-compile` for a package without tests, or `test` for one with tests.
  - It never runs `package`, `verify`, `install`, `deploy` or `spring-boot:run`.
- **Gradle:**
  - `<gradle> --offline --no-daemon --console=plain --no-build-cache --init-script <out>/audit.gradle -Porg.gradle.java.installations.auto-download=false` then `testClasses` for a package without tests, or `test --continue` for one with tests.
  - It never runs `build`, `assemble`, `publish` or `bootRun`.
  - `--no-daemon` and the existing process-group kill ensure nothing lingers.
- **The init script (`audit.gradle`, written under `audit/` and passed on the command line, like `audit.targets`):**
  - adds the JaCoCo agent to every `Test` task's JVM arguments;
  - turns off build scans;
  - adds a task that writes every project's resolved `runtimeClasspath` and `compileClasspath` coordinates to `<out>/dependencies.json`.
  - It never changes the compiled output.
- **Maven dependency graph:** `dependency:list` (with `-DoutputFile` under `audit/`) is used only if `maven-dependency-plugin` is already in the local cache. Otherwise the lookup falls back to OSV-Scanner's own `pom.xml` resolution from the scan, with a `partial` note.
- **Build scans off:**
  - Gradle: `--no-scan` where supported, plus the init script;
  - Maven: `-Ddevelocity.scan.disabled=true -Dgradle.scan.disabled=true`.
  - The builder verifies both with the Develocity extension present.
- **Project config that skips work:** `.mvn/maven.config` and `.mvn/jvm.config` are read statically. A `-DskipTests`, `-Dmaven.test.skip` or `skipTests` in the POM is reported as a note, and the result is `partial`, never a silent pass.
- **Stale output:** the skill never runs `clean`, so the developer's build output is kept. It never trusts what was there before the step:
  - Gradle: the init script points every `Test` task's JUnit XML at `<out>/test-results/<project>/`;
  - Maven: only Surefire reports written after the step started are copied into `<out>/` and parsed from there, so the existing rule that only files under `audit/raw/tests/<slug>/out/` are parsed still holds;
  - SpotBugs leads whose source file no longer exists are dropped, which covers classes left from deleted sources.
- **Plugins:** builds run the project's plugins. The preview says so and names the well-known ones found in the build files.
- **Plugins that install or reach outside the machine (user decision 4):** offline mode does not reliably stop some plugins from downloading tools or contacting other systems. Examples:
  - Node and `npm install` from `frontend-maven-plugin` or the Gradle node plugins;
  - jOOQ or Flyway code generation against a live database;
  - OpenAPI generators fetching a remote spec;
  - Docker image builds (Jib, the Spring Boot `build-image` goal).

  When discovery finds one, the build command gets that plugin's known skip switch, for example `-Dskip.installnodenpm -Dskip.npm` for `frontend-maven-plugin`, or `-x` for the Gradle node tasks. The tool records are `partial`, with the reason "<plugin> switched off: <what it would have done>".
  - If the build then fails, it is `failed` with the build log and that reason. It is never retried with the plugin on.
  - A known plugin without a usable skip switch makes the package "not run: <plugin> installs or connects outside the machine".
  - The table of known plugins, their switches and what each would do lives in one module with tests, and the methodology names the rule.

#### 3.3 Analyzer: SpotBugs with FindSecBugs

- **Tool:** a temporary install under `audit/raw/.tools/jvm/<slug>`: the SpotBugs distribution and the FindSecBugs plugin jar, pinned and SHA-256 verified, from Maven Central.
  - It runs as `java -jar spotbugs.jar -textui -sarif=<out>/spotbugs.sarif -pluginList findsecbugs.jar -effort:max -low` with the host JDK.
  - It reads bytecode and never executes it, so it may run after the build even if the tests fail.
  - It is removed afterwards and cleaned up after an interrupted run.
- **Inputs:**
  - every module's compiled main classes (`target/classes`, `build/classes/java/main`, `build/classes/kotlin/main`);
  - the module's resolved classpath as the auxiliary classpath, when the dependency step produced it;
  - the source dirs as source path, so SARIF locations map to files.
- **States:**
  - `failed` when the build failed;
  - `partial` when a module has no class dir, or the auxiliary classpath is missing (with the reason named);
  - `completed` otherwise.
- **Categories:** only security-relevant findings become leads: the FindSecBugs `SECURITY` category, plus SpotBugs `MALICIOUS_CODE` and `MT_CORRECTNESS`. The other SpotBugs categories are dropped. Code quality already has Lizard and jscpd, and on Kotlin bytecode the general detectors mostly produce false positives from generated null checks.
- **Leads:** parsed with the existing SARIF parser, extended with a FindSecBugs pattern → CWE table. Examples: `SQL_INJECTION*` → 89, `COMMAND_INJECTION` → 78, `XXE_*` → 611, `PATH_TRAVERSAL_*` → 22, `OBJECT_DESERIALIZATION` → 502, `PREDICTABLE_RANDOM` → 330, `HARD_CODE_PASSWORD` → 798, `SPRING_CSRF_PROTECTION_DISABLED` → 352. Paths in `target/`/`build/` and outside the project are dropped.
- **Tool name:** `jvm-analyzers:<path>`.

#### 3.4 Dependency lookup

- **Input:** the resolved coordinates from `dependencies.json` (Gradle) or the `dependency:list` output (Maven).
- **Query:** they are checked against OSV with the `querybatch` API from Python (stdlib `urllib`). Only names and versions are sent, which the network rule allows. This is my call; see "Decisions".
- **Leads:** one per vulnerable package and advisory, at the build file that declares it, deduplicated against OSV-Scanner and Trivy by package and advisory ID.
- **Tool name:** `jvm-vulnerable:<path>`. It is `partial` when the graph could not be produced.

#### 3.5 Tests and coverage

- **Test counts:** from JUnit XML: Maven `target/surefire-reports/TEST-*.xml`, Gradle `build/test-results/test/*.xml`, across modules. This reuses the existing JUnit parser.
- **Coverage tool:** always the skill's own temporary JaCoCo agent and CLI (pinned, SHA-256), installed under `audit/raw/.tools/jvm/<slug>`, so the project's build files never change.
  - **Maven:** `-DargLine=-javaagent:…=destfile=<out>/jacoco/<module>.exec`.
    - When the POM sets a literal `<argLine>` in the Surefire configuration, the agent cannot attach. Then the result is "coverage not measured" with that reason.
    - When it uses `@{argLine}` or `${argLine}`, the agent attaches.
  - **Gradle:** the init script adds the agent.
  - **Report:** `jacococli report <execs> --classfiles … --sourcefiles … --xml <out>/jacoco.xml`. Line and branch rates come from the summed `LINE` and `BRANCH` counters, never averaged.
- **Suggestion:** when coverage was measured only through the skill's own agent, the developer gets a suggestion to add the JaCoCo plugin to the build, like the `pytest-cov` suggestion.

#### 3.6 Environment, writes and records

- **Environment:**
  - `CI=true`;
  - `MAVEN_OPTS`/`GRADLE_OPTS` are left as the developer set them;
  - `JAVA_TOOL_OPTIONS` and `JDK_JAVA_OPTIONS` are passed through but named in the preview.
- **Credential stripping** adds:
  - `ORG_GRADLE_PROJECT_*` (Gradle project properties from the environment, a common place for repository passwords);
  - `GRADLE_ENTERPRISE_ACCESS_KEY`, `DEVELOCITY_ACCESS_KEY`;
  - `MAVEN_PASSWORD`, `MAVEN_GPG_*`, `SIGNING_*`;
  - `JFROG_*`, `ARTIFACTORY_*`;
  - `SONAR_TOKEN`.

  Offline mode means no repository authentication is needed.
- **Writes:** the build writes `target/`, `build/`, `.gradle/` and `.kotlin/` inside the project, the developer's normal build output. This is the JVM entry in the documented build-output exception.
  - The working-tree note counts those paths separately as build output, next to a build file, as for .NET's `bin/`/`obj/`.
  - Any other changed path keeps the "tests modified the working tree" warning.
  - The build also writes to `~/.m2` and `~/.gradle` caches, as the developer's own build does. This is outside the project and not an exception to the rule.
- **Records:**
  - `tests:<path>` only for packages with tests, including `failed` after a failed build;
  - `jvm-analyzers:<path>` and `jvm-vulnerable:<path>` for every JVM package;
  - `not_requested` rows in the tool ledger when the step never ran.
- **Planning-time skips:** build-only packages and packages whose tests cannot run appear under `skipped` with their reason, and never as completed test rows.

### 4. Methodology and references

- **`methodology.md`:**
  - Supported stacks;
  - the §2 scope row;
  - a §5 JVM profile line;
  - §6.1 rows for `p/java`/`p/kotlin` plus the local rules, and for the two host-run JVM tools (marked "runs on the host in §6.2");
  - §6.2 JVM text for steps 1 to 5: offline cache, wrapper distribution, the JDK, commands and JaCoCo;
  - the build-output exception gains `target/`, `build/`, `.gradle/` and `.kotlin/`.
- **`profile-jvm.md`** covers:
  - **Packaging:** Maven, Gradle (Groovy/Kotlin DSL), version catalogs, BOMs, wrappers.
  - **Hosts:**
    - Spring Boot MVC and WebFlux;
    - `@Scheduled` and `@KafkaListener`/`@RabbitListener`;
    - Spring Batch;
    - command-line runners.
  - **Spring wiring:** `@Configuration`/`@Bean`, component scanning, profiles, `@ConfigurationProperties`.
  - **Spring Security:** `SecurityFilterChain`, method security.
  - **Actuator.**
  - **Data access:** each library in the list, with its unsafe and safe raw-query forms, transactions (`@Transactional` pitfalls: self-invocation, checked exceptions, `readOnly`) and N+1 traps (lazy loading, `open-in-view`).
  - **Flyway/Liquibase.**
  - **Kotlin specifics:** nullability at Java boundaries, coroutines in Spring, `!!`, `lateinit`.
  - **Tests:** JUnit 5, Mockito/MockK, `@SpringBootTest` vs slices, Testcontainers.
  - **Dangerous APIs:** `ObjectInputStream`, XML factories without secure processing, `Runtime.exec`/`ProcessBuilder`, SpEL with user input, `ScriptEngine`.
- **Checklists:** every section with a Python line gets `**How to check (Java/Kotlin):**`. `test_every_python_how_to_check_has_dotnet` is generalized to check both stacks.
- **`subagent-briefs.md` and `audit/SKILL.md`:**
  - the profile links;
  - the stack list;
  - the description (≤1024 chars) and `compatibility`: a JDK, with the build tool or a downloaded wrapper and a filled dependency cache, needed only for the host step;
  - consent wording ("build, analyze and run the tests" already fits);
  - the JVM results notes.

### 5. c4 skill

`c4-diagrams.md` gets JVM examples:
- **Containers:**
  - a Spring Boot app (`@SpringBootApplication`, the Boot plugin, Dockerfile `ENTRYPOINT`/`java -jar`);
  - a worker with listeners;
  - a batch job;
  - a CLI.

  A library module is not a container.
- **Components:**
  - a module;
  - a package by feature;
  - a `@RestController` with its services and repositories.

  Evidence: the `@Bean`/`@Component` wiring and the module's dependency on another.
- **Code:** classes, interfaces, records and data classes, Kotlin objects.

The skill description lists Java and Kotlin. No script change.

### 6. Report skill

No code change expected. Two tests check:
- facts accept `jvm-analyzers:`/`jvm-vulnerable:` records;
- build-only JVM packages are not counted as test runs.

### 7. Tests and fixtures

- **`tests/fixtures/java-app/`:** a Maven multi-module Spring Boot build: `api` (web, security, actuator) and `data` (JPA, JdbcTemplate, MyBatis, jOOQ, plain JDBC), with JUnit 5 tests in `api`. Planted:
  - unsafe and safe pairs for each data-access library;
  - `permitAll` on `/**`;
  - Actuator `include=*`;
  - a vulnerable dependency version;
  - a fake generic secret matching only Gitleaks' generic rule;
  - a blocking call in a WebFlux handler;
  - a Flyway migration;
  - a module with no tests.
- **`tests/fixtures/kotlin-app/`:** a Gradle Kotlin DSL Spring Boot build with a version catalog. Planted: Exposed and R2DBC unsafe/safe pairs, a Kotlin string template in a JDBC call, CSRF disabled. Kotest or JUnit tests.
- **Pure tests:**
  - discovery;
  - plan building, including the wrapper-not-downloaded and JDK-mismatch skips;
  - the parsers, against recorded SpotBugs SARIF, JaCoCo XML (with its DOCTYPE), surefire and Gradle JUnit XML, `dependencies.json` and an OSV `querybatch` response.
- **Docker tests:** Semgrep packs and local rules, Lizard/jscpd on both fixtures, OSV/Trivy behaviour on `pom.xml` and Gradle files.
- **`hostrun` end-to-end:** the test harness, never the skill, fills the Maven/Gradle cache and wrapper distribution for the temp copy. Skips when the JDK or the network is unavailable.

## Decisions made with the user

1. **Scope:** Java and Kotlin, with Spring Boot. Maven and Gradle, with and without wrappers.
2. **Approach B:** host-side SpotBugs+FindSecBugs and a resolved-graph dependency lookup in the confirmed step.
3. **Data-access libraries:** the list in Goals (my proposal, accepted along with the approach).
4. **Installer and network plugins** are switched off with their skip flags, and the result is `partial` (option b). They are never run, and the package is not skipped while a switch exists.

## My calls (please check while reading)

- **Offline builds only, with "not set up locally" when the cache or wrapper distribution is missing.** This is how "never install the project's dependencies" applies to Maven and Gradle, the counterpart of .NET's `--no-restore`.
- **Wrappers:** a wrapper is used only when its distribution is already downloaded, and is never run in the preview.
- **Non-official wrapper URLs:** shown with a warning rather than refused.
- **SpotBugs and JaCoCo on the host** as temporary, checksum-verified tools under `audit/`, not in the Docker image. The host already needs a JDK for the build, and this keeps `test --run` free of Docker, as it is today. The cost: the analyzer runs on the developer's JDK, whose version can vary.
- **OSV `querybatch` from Python** for the resolved graph, rather than a second Docker run from the test step. It is order-independent from `scan` and needs no Docker. The cost: a new, small network client in the skill.
- **Ecosystem `jvm`, stacks `java`/`kotlin`, tool names `jvm-analyzers` and `jvm-vulnerable`.**
- **Wrappers are never executed;** their downloaded distribution runs directly (builder-check question 1).
- **No `clean`;** only this run's reports are parsed (question 3).
- **SpotBugs leads limited to security categories** (question 4).
- **A Gradle build with any Android module is skipped as Android as a whole** (question 5).
- **Version 1.4.0.**

## Left to the builder

- Which JVM files the pinned OSV-Scanner and Trivy read, proven with recorded output.
- Confirming `p/kotlin` exists and which Spring rules `p/java` has, before writing local Spring rules.
- The Gradle wrapper distribution hash, matched to Gradle's algorithm with a recorded example.
- The log patterns that tell an offline-cache miss from a real build failure.
- Build-scan switches that work with the Develocity extensions.
- Pinned versions of SpotBugs, FindSecBugs and JaCoCo that run on the test machine's JDK.
- The package key when one directory holds both a Maven and a Gradle build.
- The wording of the new checklist lines, in the existing style.
