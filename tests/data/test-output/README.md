Real tool output recorded by running `audit.py test` in the pinned runtime images (python 3.12 / node 22).
- pytest-junit.xml, coveragepy.json: scratch python project (pass, fail, skip, setup error; branchy code).
- coveragepy-nobranch.json: tests/fixtures/py-app (no branches present).
- vitest-junit.xml: scratch vitest project (pass, fail, skip). istanbul-summary.json: tests/fixtures/ts-app.
- jest.json: scratch jest project (no fixture uses jest): pass, fail, skip, todo, plus a suite that cannot load.
  The bulky `coverageMap` key was removed.
- dotnet.trx, dotnet-coverage.cobertura.xml, dotnet-analyzers.sarif, dotnet-vulnerable.json: tests/fixtures/dotnet-app,
  restored on the host with .NET SDK 11.0.101, then `dotnet build --no-restore` with the audit analyzer settings
  (`-p:CustomBeforeMicrosoftCommonTargets=<audit.targets>`), `dotnet test --no-build --no-restore --logger trx
  --collect "XPlat Code Coverage"` and `dotnet list package --vulnerable --include-transitive --format json`.
  Paths were rewritten to /home/dev/shop and the machine name to devbox. The SARIF sample merges the per-project
  logs that have results and drops each run's `rules` list.
- jvm-*: tests/fixtures/java-app on the host with OpenJDK 27.0.1.1 and Maven 3.9.16 (Surefire 3.6.1), dev only.
  `mvn -o test dependency:list -DoutputFile=target/audit-deps.txt -DincludeScope=test` with the JaCoCo 0.8.16 agent
  in `-DargLine`, then `jacococli report --xml`, then SpotBugs 4.10.5 + FindSecBugs 1.14.0 `-textui -sarif` over
  api/data `target/classes`. jvm-maven-offline-miss.txt is the offline run before the Surefire JUnit provider was
  cached; jvm-maven-reactor-unresolved.txt is `dependency:list` run alone (sibling module not packaged).
  jvm-osv-querybatch.json / jvm-osv-vuln.json are real api.osv.dev answers for jackson-databind 2.9.8 and
  mybatis 3.6.0. Surefire `<properties>` removed, the JaCoCo session id and SARIF base URI rewritten, SARIF rule
  descriptions dropped, dependency lists trimmed.
- jvm-gradle-dependencies.json: the audit init script's `auditDependencies` output from Gradle 9.9.4 (OpenJDK
  27.0.1.1) on tests/fixtures/kotlin-app, paths rewritten to /work/kotlin-app and the dependency list trimmed to six.
  jvm-gradle-offline-plugin-miss.txt is the same build run `--offline` with an empty GRADLE_USER_HOME (trimmed to the
  failure).
