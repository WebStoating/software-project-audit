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
