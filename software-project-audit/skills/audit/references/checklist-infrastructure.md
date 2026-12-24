# D08 Infrastructure and configuration — checklist

Questions: see methodology.md §4 D08. This file says how to answer them.

Inputs: inventory `iac_files`, `k8s_files`, `compose_files`, `dockerfiles`; Checkov, Hadolint and Trivy misconfiguration leads. The repository is the only view: never claim what is running in a cloud account. When no IaC/K8s/compose/Docker files exist, most checks are `not_applicable` with the reason "no declared infrastructure in the repository" — except INFRA-01 (still answer what lies outside) and INFRA-10/INFRA-11, which also apply to application code. Python vs JS/TS rarely matters here; the labels note where it does.

### INFRA-01
**How to check (Python):** List Terraform (`*.tf`), CDK (`cdk.json`, Python stacks), Pulumi (`Pulumi.yaml`), CloudFormation/SAM, Helm charts, K8s manifests, compose, `fly.toml`, `render.yaml`, `Procfile`, `app.yaml`. Note services referenced in code (`DATABASE_URL`, S3 buckets, queues) that no file declares.
**How to check (JS/TS):** Same plus `vercel.json`, `netlify.toml`, `serverless.yml`, `wrangler.toml`, CDK TypeScript stacks, `sst.config.ts`.
**How to check (.NET):** Same plus Bicep (`*.bicep`, `*.bicepparam`), ARM templates, `azure.yaml` (azd), a .NET Aspire AppHost project, Azure Functions `host.json`/`local.settings.json` (`FUNCTIONS_WORKER_RUNTIME`), `web.config`; services in `appsettings.json` `ConnectionStrings` that no file declares.
**How to check (Java/Kotlin):** Same plus Spring Boot `bootBuildImage`/Jib (`jib-maven-plugin`, `com.google.cloud.tools.jib`) image config in `pom.xml`/`build.gradle(.kts)`, Helm values or K8s manifests for the jar, `Procfile` `java -jar`, AWS Elastic Beanstalk/App Engine `app.yaml` with a Java runtime; services in `application*.properties`/`.yml` (`spring.datasource.url`, `spring.kafka.bootstrap-servers`, `spring.data.redis.*`, `spring.rabbitmq.*`, S3/SQS clients) that no file declares.
**Evidence to cite:** Declared resource files and the list of undeclared dependencies (from env reads and SDK calls).
**Scanner leads:** Checkov (its parsed-file list shows what was recognized); Trivy (config `Results[].Target` entries).
**Common false positives:** Resources managed in a separate infra repository; ask the user rather than reporting absence.

### INFRA-02
**How to check (Python):** IAM policies with `"Action": "*"`/`"Resource": "*"`, roles shared across services, `boto3` clients created with static keys, K8s ServiceAccounts with cluster-admin bindings.
**How to check (JS/TS):** Same in CDK TS (`grantReadWrite` on whole buckets, `iam.PolicyStatement` wildcards), serverless function roles.
**How to check (.NET):** Same in Bicep/ARM/Terraform (`Owner`/`Contributor` role assignments at subscription scope); Managed Identity with `DefaultAzureCredential` vs connection strings holding account keys (`AccountKey=`) or SQL `sa` logins.
**How to check (Java/Kotlin):** Same; AWS SDK clients built with `StaticCredentialsProvider`/`AwsBasicCredentials.create(...)` vs the default credentials chain and IRSA/Workload Identity service accounts, Spring Cloud AWS/GCP credentials in `application*.yml` (`spring.cloud.aws.credentials.access-key`), database users with DDL rights used by the app (`spring.datasource.username` shared with Flyway/Liquibase migrations), Actuator endpoints that change state (`shutdown`, `loggers`, `env` POST) open to any authenticated user.
**Evidence to cite:** Policy file:line and the workload using it.
**Scanner leads:** Checkov `CKV_AWS_*` (IAM wildcard, admin policies), `CKV_K8S_*` (RBAC), `CKV_AZURE_*`, `CKV_GCP_*`.
**Common false positives:** Wildcards scoped by conditions or on a single resource ARN pattern; bootstrap/deploy roles separate from runtime roles.

### INFRA-03
**How to check (Python):** Security groups with `0.0.0.0/0` on non-HTTP ports, load balancers without TLS listeners, `aws_db_instance.publicly_accessible`, K8s `Service` type `LoadBalancer`/`NodePort` for internal services, Ingress without TLS.
**How to check (JS/TS):** Same in CDK/Pulumi TS; edge config (`vercel.json` rewrites to internal hosts).
**How to check (.NET):** Same in Bicep/ARM/Terraform (App Service `httpsOnly: false`, low `minTlsVersion`, `publicNetworkAccess: 'Enabled'` on SQL/Storage); Kestrel binding from `ASPNETCORE_URLS`/`ASPNETCORE_HTTP_PORTS`/`Kestrel:Endpoints`; behind a proxy, `UseForwardedHeaders` or `ASPNETCORE_FORWARDEDHEADERS_ENABLED` and the trusted `KnownProxies`.
**How to check (Java/Kotlin):** Same; `server.port`/`server.address` binding, `server.ssl.*` vs a TLS terminator, behind a proxy `server.forward-headers-strategy=native|framework` (`ForwardedHeaderFilter`) and Tomcat `server.tomcat.remoteip.internal-proxies`, Actuator on the public port vs a separate `management.server.port`/`management.server.address`, `server.http2.enabled`.
**Evidence to cite:** Resource file:line and the exposed port/path.
**Scanner leads:** Checkov `CKV_AWS_*` (security groups, TLS policy), `CKV_K8S_*`.
**Common false positives:** Public HTTP(S) on a load balancer is intended; bastion SG open to a known IP range.

### INFRA-04
**How to check (Python):** Storage resources: encryption flags (`storage_encrypted`, bucket SSE, KMS), versioning, backup retention, deletion protection, lifecycle rules.
**How to check (JS/TS):** Same in CDK/Pulumi TS (`removalPolicy: DESTROY` on data stores is a red flag).
**How to check (.NET):** Same in Bicep/ARM/Terraform (Storage soft delete and versioning, SQL backup retention, `CanNotDelete` resource locks, Key Vault `enablePurgeProtection`).
**How to check (Java/Kotlin):** Same; for embedded or file-based stores (H2 `jdbc:h2:file:`, SQLite, Kafka/Elasticsearch in compose without volumes) declared persistence and backups, `spring.jpa.hibernate.ddl-auto=create`/`create-drop` able to wipe data, Flyway `spring.flyway.clean-disabled=false` in production.
**Evidence to cite:** Resource file:line per setting.
**Scanner leads:** Checkov `CKV_AWS_*` (encryption, versioning, backup, deletion protection).
**Common false positives:** Provider defaults that now encrypt by default (S3 SSE-S3 since 2023); dev stacks.

### INFRA-05
**How to check (Python):** Terraform workspaces/`tfvars` per environment, separate state backends, hardcoded account IDs/regions, CDK context per stage.
**How to check (JS/TS):** Same; `sst` stages, `serverless.yml` stages, Vercel projects per environment.
**How to check (.NET):** Same; Bicep `.bicepparam`/ARM parameter files per environment, `appsettings.{Environment}.json`, `ASPNETCORE_ENVIRONMENT` set to `Production` (the default when unset) in deploy config and never `Development`, App Service slots.
**How to check (Java/Kotlin):** Same; `application-{profile}.properties`/`.yml` per environment, `spring.profiles.active` (or `SPRING_PROFILES_ACTIVE`) set in Dockerfile/compose/K8s env and never `dev`/`local` in production manifests, `spring.config.import` (`configserver:`, `optional:file:`), Maven `<profiles>`/Gradle properties that change deploy targets, configuration supplied through `SPRING_*` env variables vs values baked into the jar.
**Evidence to cite:** Parameterization file:line or the hardcoded values.
**Scanner leads:** none — manual.
**Common false positives:** Single-environment projects at early stage (record as `accepted_tradeoff` if stated).

### INFRA-06
**How to check (Python):** Replica counts, autoscaling bounds, single-AZ databases (`multi_az = false`), single Redis node, Lambda reserved concurrency, gunicorn worker counts against container CPU.
**How to check (JS/TS):** Same; Node cluster/PM2 settings vs CPU limits, serverless timeouts and memory.
**How to check (.NET):** Same; App Service plan SKU, instance count and zone redundancy, Functions plan and `functionTimeout` in `host.json`, sync-over-async (`.Result`, `.Wait()`) starving the thread pool under container CPU limits.
**How to check (Java/Kotlin):** Same; JVM heap against container memory limits (`-XX:MaxRAMPercentage`/`-Xmx` in `JAVA_TOOL_OPTIONS`/`JAVA_OPTS`/`ENTRYPOINT`, a fixed `-Xmx` above the limit or no flag at all), `-XX:ActiveProcessorCount` and GC choice vs CPU limits, Tomcat `server.tomcat.threads.max` and Hikari `spring.datasource.hikari.maximum-pool-size` multiplied by replicas vs the database `max_connections`, `@Scheduled` jobs that assume one instance.
**Evidence to cite:** Resource file:line and the stated availability requirement (from context or docs).
**Scanner leads:** Checkov (multi-AZ, HA-related checks).
**Common false positives:** No stated availability target: report the SPOF as information, not a defect.

### INFRA-07
**How to check (Python):** Oversized instance classes, NAT gateways per AZ in tiny stacks, provisioned IOPS, always-on GPU instances, log retention "never expire", paid API calls in loops (pairs with PERF-07).
**How to check (JS/TS):** Same; Vercel/Netlify function invocations per request, image optimization on every request, edge middleware on all paths.
**How to check (.NET):** Same; Premium App Service/Functions plans for small apps, always-ready Functions instances, Application Insights with sampling off and verbose logging, Log Analytics retention.
**How to check (Java/Kotlin):** Same; JDK images or fat images (`FROM eclipse-temurin:*-jdk`, `maven:` as the runtime stage) inflating storage and pull time, oversized heap requests for small services, debug or `TRACE` logging shipped to a paid log store, APM Java agents with full sampling.
**Evidence to cite:** Resource file:line and why the cost is plausible (scale from docs; do not invent prices without a source).
**Scanner leads:** none — manual.
**Common false positives:** Sizes justified by load measurements in docs.

### INFRA-08
**How to check (Python):** Is infrastructure applied by CI (`terraform plan/apply` job) or by hand? Remote state with locking? Drift detection (scheduled plan)? Manual console steps in docs?
**How to check (JS/TS):** Same (`cdk deploy`, `pulumi up`, `sst deploy` in workflows).
**How to check (.NET):** Same (`az deployment group create`, `azd up`, Azure Pipelines `AzureResourceManagerTemplateDeployment@3`, `terraform apply` in workflows; portal steps in docs).
**How to check (Java/Kotlin):** Same (`mvn deploy`/`./gradlew bootBuildImage`/`jib` pushing images, `helm upgrade`, `kubectl apply`, `terraform apply` in workflows; manual `java -jar` or `scp` of jars in docs).
**Evidence to cite:** Workflow file:line or doc file:line describing manual steps.
**Scanner leads:** none — manual.
**Common false positives:** Small managed-platform apps where the platform config file is the whole infrastructure.

### INFRA-09
**How to check (Python):** Group Checkov/Hadolint/Trivy leads by resource (the same issue often appears once per tool); for each High/Critical-hinted lead, read the resource and context (provider default, compensating control, dev-only stack) before promoting it.
**How to check (JS/TS):** Same.
**How to check (.NET):** Same.
**How to check (Java/Kotlin):** Same.
**Evidence to cite:** Lead ids with your verdict per lead group (confirmed, mitigated, not applicable).
**Scanner leads:** Checkov, Hadolint, Trivy misconfiguration checks.
**Common false positives:** Checkov checks for features irrelevant to the workload (e.g. S3 access logging on a public static assets bucket), example/test IaC folders.

### INFRA-10
**How to check (Python):** `FileSystemStorage`/`MEDIA_ROOT` uploads on local disk, `SESSION_ENGINE` file/locmem, `LocMemCache`, in-memory rate limiters, APScheduler in web processes, `/tmp` used as shared state.
**How to check (JS/TS):** `multer` disk storage, `express-session` MemoryStore (default), in-memory caches (`node-cache`, `Map` at module scope) assumed shared, `node-cron` in the server; Next.js writing to the filesystem at runtime.
**How to check (.NET):** `IMemoryCache`/`AddDistributedMemoryCache` assumed shared, sessions on the memory cache, Data Protection keys on local disk (lost on restart, not shared, so auth cookies and antiforgery break across instances; look for `PersistKeysToAzureBlobStorage`/`PersistKeysToDbContext`/`PersistKeysToStackExchangeRedis`), SignalR without a backplane, `BackgroundService`/Hangfire/Quartz jobs in every web replica, uploads written under `wwwroot` or `ContentRootPath`, `AddRateLimiter` limits per instance.
**How to check (Java/Kotlin):** `ConcurrentHashMap`/Caffeine/`ConcurrentMapCacheManager` caches (`@Cacheable` without Redis/Hazelcast) assumed shared, HTTP sessions in memory without Spring Session (`spring-session-data-redis`/`-jdbc`), uploads written with `MultipartFile.transferTo` to local paths, `@Scheduled`/Quartz (`spring.quartz.job-store-type=memory`) jobs in every replica without ShedLock or a clustered job store, Bucket4j/Resilience4j `RateLimiter` limits per instance, WebSocket/STOMP `enableSimpleBroker` without an external broker relay.
**Evidence to cite:** File:line of the stateful component and the replica count or autoscaling config.
**Scanner leads:** none — manual.
**Common false positives:** Deliberately single-instance deployments documented as such; per-instance caches of immutable data.

### INFRA-11
**How to check (Python):** Committed `.env` (Gitleaks), passwords in compose `environment:`, K8s `Secret` manifests with base64 data in git, Terraform variables with defaults holding secrets, `aws_access_key_id` in config, references to Secrets Manager/SSM/Vault.
**How to check (JS/TS):** Same; `vercel env` usage, secrets in `serverless.yml`.
**How to check (.NET):** Same; `appsettings*.json` with `Password=`/keys in `ConnectionStrings`, Functions `local.settings.json` committed, user-secrets values copied into `appsettings.Development.json`, Bicep/ARM `appSettings` with literal secrets vs `@secure()` params and Key Vault references (`@Microsoft.KeyVault(SecretUri=...)`), `AddAzureKeyVault` configuration.
**How to check (Java/Kotlin):** Same; `application*.properties`/`.yml` with `spring.datasource.password`, `spring.mail.password`, JWT signing keys or API keys as literals vs `${ENV_VAR}` placeholders and `SPRING_*` env variables, committed keystores (`*.jks`, `*.p12`) and `server.ssl.key-store-password`, Spring Cloud Config/Vault (`spring.cloud.vault.*`, `spring.config.import=vault://`) or AWS Secrets Manager (`spring.config.import=aws-secretsmanager:`), Jasypt `ENC(...)` values with the password committed alongside.
**Evidence to cite:** File:line and Gitleaks lead id (values redacted).
**Scanner leads:** Gitleaks; Checkov (`CKV_SECRET_*` is skipped by the runner — rely on Gitleaks), `CKV_K8S_*`, `CKV_AWS_*` for plaintext secrets in resources.
**Common false positives:** Local-only compose passwords for dev databases (still note if reused in deploy configs); sealed-secrets/SOPS-encrypted files.

### INFRA-12
**How to check (Python):** K8s `resources.limits`, `livenessProbe`/`readinessProbe`, `securityContext` (`runAsNonRoot`, `readOnlyRootFilesystem`, `allowPrivilegeEscalation: false`), compose `privileged: true`, `/var/run/docker.sock` mounts, `restart:` policy, Dockerfile `HEALTHCHECK`.
**How to check (JS/TS):** Same.
**How to check (.NET):** Same; Dockerfile `FROM mcr.microsoft.com/dotnet/aspnet:`/`runtime:` pinned by tag or digest, `USER app`/`USER $APP_UID` (.NET 8+ images still default to root), chiseled/distroless variants (no shell or `curl` for `HEALTHCHECK`), probes pointed at `MapHealthChecks` endpoints (separate live/ready), `ASPNETCORE_HTTP_PORTS` (default 8080 from .NET 8) matching the container port.
**How to check (Java/Kotlin):** Same; Dockerfile `FROM eclipse-temurin:`/`amazoncorretto:`/distroless `java` pinned by tag or digest, a JRE runtime stage (`*-jre`, `jlink` image) rather than a JDK or `maven:`/`gradle:` image, a non-root `USER` (Temurin and Corretto images default to root; distroless `:nonroot`), layered jars (`java -Djarmode=tools -jar app.jar extract --layers`) or `bootBuildImage`/Jib images, container-aware memory flags (`-XX:MaxRAMPercentage`), exec-form `ENTRYPOINT ["java", ...]`, K8s probes on `/actuator/health/liveness` and `/actuator/health/readiness` (`management.endpoint.health.probes.enabled`) with a `startupProbe` or `initialDelaySeconds` sized for JVM startup.
**Evidence to cite:** Manifest file:line per missing or unsafe setting.
**Scanner leads:** Checkov `CKV_K8S_*`, `CKV_DOCKER_2`, `CKV_DOCKER_3`; Hadolint DL3002; Trivy `DS-0002` (root user) and its Kubernetes checks.
**Common false positives:** CI-only compose files; sidecars that legitimately need extra capabilities (document why).

### INFRA-13
**How to check (Python):** Compose `ports: "5432:5432"`/`"6379:6379"` (binds all interfaces), admin UIs (pgAdmin, Flower, Redis Commander) published, `aws_s3_bucket_public_access_block` missing, Elasticsearch without auth.
**How to check (JS/TS):** Same; Mongo Express, Bull Board mounted without auth in the app.
**How to check (.NET):** Same; compose SQL Server `"1433:1433"`, Hangfire Dashboard with an `Authorization` filter that allows everyone, Swagger UI (`UseSwaggerUI`) or `MapOpenApi` enabled outside Development, Storage `allowBlobPublicAccess: true`, Aspire dashboard or Seq published.
**How to check (Java/Kotlin):** Same; Actuator `management.endpoints.web.exposure.include=*` reachable from outside (`heapdump`, `env`), `spring.h2.console.enabled=true`, springdoc/Swagger UI (`springdoc.swagger-ui.enabled`) public in production, Spring Boot Admin, Kafka UI/AKHQ, JMX (`com.sun.management.jmxremote` without auth) or the debug agent (`-agentlib:jdwp`) published in compose/K8s; see `references/profile-jvm.md`.
**Evidence to cite:** File:line of the published port/ACL and whether that file is used beyond local dev.
**Scanner leads:** Checkov `CKV_AWS_*` (public buckets, public DB), `CKV_K8S_*`.
**Common false positives:** Local development compose files binding to `127.0.0.1`; public buckets for static website assets by design.
