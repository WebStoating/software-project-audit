# D09 Observability and operations — checklist

Questions: see methodology.md §4 D09. This file says how to answer them.

Evidence ladder: SDK installed ≠ telemetry emitted ≠ dashboard configured ≠ alert working ≠ someone responding. The repository usually proves only the first two; dashboards and alerts count only when declared as code (Terraform `datadog_monitor`, Grafana JSON, `PrometheusRule`, Sentry alert config). Missing instrumentation in one handler does not prove framework or platform instrumentation is absent: check auto-instrumentation and platform logging first. No scanner covers this domain.

### OBS-01
**How to check (Python):** `LOGGING` dict in Django settings, `logging.basicConfig`, `structlog`/`python-json-logger`, `loguru`; log calls at state changes and failures in critical workflows (`logger.exception` in except blocks).
**How to check (JS/TS):** `pino`/`winston`/`bunyan` setup, `console.*` usage, Next.js `instrumentation.ts`, log levels per environment.
**How to check (.NET):** `ILogger<T>` injected in critical paths with structured message templates (`LogInformation("Order {OrderId} paid", id)`) vs `$"..."` interpolation or concatenation in log calls (CA2254), `LoggerMessage` source generator; Serilog `UseSerilog`/`AddSerilog`, `WriteTo.*` sinks, `Enrich.FromLogContext`; `LogError(ex, ...)` in catch blocks; `Console.WriteLine` used as logging.
**How to check (Java/Kotlin):** SLF4J `LoggerFactory.getLogger`/Lombok `@Slf4j`/Kotlin `KotlinLogging` in critical paths with parameterized messages (`log.info("Order {} paid", id)`) vs string concatenation or Kotlin `"$x"` templates, `log.error("...", ex)` passing the exception in catch blocks, Logback `logback-spring.xml` (or Log4j 2 `log4j2-spring.xml`) with a JSON encoder (`logstash-logback-encoder` `LogstashEncoder`, Spring Boot 3.4+ `logging.structured.format.console=ecs|logstash`), `System.out.println`/`printStackTrace()` used as logging.
**Evidence to cite:** Logger setup file:line and examples in critical paths (or the silent failure branch).
**Scanner leads:** none — manual.
**Common false positives:** Platform request logs (Vercel, Cloud Run, Heroku router) cover access logging; don't demand app-level request logs.

### OBS-02
**How to check (Python):** Request-ID middleware (`django-guid`, `asgi-correlation-id`), OpenTelemetry instrumentation (`opentelemetry-instrumentation-django/fastapi/requests/celery`), propagation of headers to outbound calls and into Celery task headers.
**How to check (JS/TS):** `@opentelemetry/auto-instrumentations-node`, `AsyncLocalStorage` request context, `x-request-id` forwarding in fetch wrappers, Next.js `@vercel/otel`.
**How to check (.NET):** OpenTelemetry `AddOpenTelemetry().WithTracing(...)` with `AddAspNetCoreInstrumentation`/`AddHttpClientInstrumentation` and an OTLP exporter (`AddOtlpExporter`/`UseOtlpExporter`), W3C `traceparent` propagated via `Activity`, `Activity.Current?.TraceId` in logs and `ProblemDetails`, Application Insights `AddApplicationInsightsTelemetry`, context dropped into `BackgroundService` work or queue messages.
**How to check (Java/Kotlin):** MDC correlation IDs set in a servlet `Filter`/`WebFilter` (`MDC.put("requestId", ...)`) and included in the Logback pattern, Micrometer Tracing (`micrometer-tracing-bridge-otel` or `-brave`) with `traceId`/`spanId` in logs, the OpenTelemetry Java agent (`-javaagent:opentelemetry-javaagent.jar`, `OTEL_EXPORTER_OTLP_ENDPOINT`) or `opentelemetry-spring-boot-starter`, propagation through `RestClient`/`RestTemplate`/`WebClient` built from the auto-configured builders (a `new RestTemplate()` skips instrumentation), context lost in `@Async`/executor threads without a `TaskDecorator`/`ContextPropagatingTaskDecorator` or in Kotlin coroutines without `MDCContext()`, Kafka/Rabbit headers carrying `traceparent`.
**Evidence to cite:** Middleware/instrumentation file:line and a boundary where the ID is dropped.
**Scanner leads:** none — manual.
**Common false positives:** Single-process apps with no cross-service hops.

### OBS-03
**How to check (Python):** `prometheus_client`/`django-prometheus`, StatsD, OTel metrics, Celery queue metrics; metrics for dependency latency and errors.
**How to check (JS/TS):** `prom-client`, OTel metrics, APM SDKs (Datadog `dd-trace`, New Relic) with auto-metrics.
**How to check (.NET):** OpenTelemetry `WithMetrics(...)` (`AddAspNetCoreInstrumentation`, `AddHttpClientInstrumentation`, `AddRuntimeInstrumentation`), `System.Diagnostics.Metrics` `Meter`/`Counter<T>`/`Histogram<T>`, `prometheus-net` (`UseHttpMetrics`, `MapMetrics`) or `MapPrometheusScrapingEndpoint`, Application Insights.
**How to check (Java/Kotlin):** Micrometer `MeterRegistry` with `Counter`/`Timer`/`DistributionSummary`, `@Timed`/`@Counted` (needs `TimedAspect`), `micrometer-registry-prometheus` with `management.endpoints.web.exposure.include=prometheus`, built-in `http.server.requests`, `hikaricp.*`, `jvm.*`, Kafka consumer lag and executor metrics, `management.metrics.distribution.percentiles-histogram`, OTLP metrics (`micrometer-registry-otlp`, Java agent), APM agents (Datadog `dd-java-agent`, New Relic, Elastic APM).
**Evidence to cite:** Metric definitions file:line and the important dependency or queue without one.
**Scanner leads:** none — manual.
**Common false positives:** APM agents that capture latency/throughput automatically once configured.

### OBS-04
**How to check (Python):** For each traced workflow, follow whether one ID or span ties the HTTP handler, the Celery/RQ task, DB calls and vendor calls together.
**How to check (JS/TS):** Same across route handlers, queue consumers (BullMQ jobs carrying context), and third-party calls.
**How to check (.NET):** Same across controllers/endpoints, `BackgroundService` and MassTransit consumers (context carried in message headers), EF Core/SqlClient instrumentation and `HttpClient` calls; custom hops traced with `ActivitySource.StartActivity`.
**How to check (Java/Kotlin):** Same across `@RestController` handlers, `@KafkaListener`/`@RabbitListener`/`@JmsListener` consumers (observation enabled, e.g. `spring.kafka.template.observation-enabled`/`listener.observation-enabled`), `@Scheduled` and `@Async` work, JDBC/JPA spans (OTel agent or `datasource-micrometer`) and outbound `RestClient`/`WebClient` calls; custom hops traced with `Observation.createNotStarted(...)`/`@Observed` or OTel `Tracer.spanBuilder`.
**Evidence to cite:** The workflow trace with each hop's file:line and whether context crosses it.
**Scanner leads:** none — manual.
**Common false positives:** Synchronous single-service flows already covered by one request log.

### OBS-05
**How to check (Python):** Explicit events/logs/metrics for business failures (payment declined, webhook rejected, booking not created) beyond exceptions; reconciliation reports.
**How to check (JS/TS):** Same; analytics events used for operational failure signals.
**How to check (.NET):** Same; `ILogger` calls with an `EventId` and custom `Meter` counters on business failure branches.
**How to check (Java/Kotlin):** Same; SLF4J calls with a stable event marker or MDC field and Micrometer `Counter`s (tagged by outcome) on business failure branches, Spring `ApplicationEvent`s for failed outcomes that something actually consumes.
**Evidence to cite:** File:line of the failure branch and what (if anything) is emitted there.
**Scanner leads:** none — manual.
**Common false positives:** Failures surfaced to users and support via a durable status field that ops can query.

### OBS-06
**How to check (Python):** Alert definitions as code, routing (PagerDuty/Opsgenie integrations), runbook links in alert descriptions, `docs/runbooks/`.
**How to check (JS/TS):** Same.
**How to check (.NET):** Same; Azure Monitor alert rules as code (`azurerm_monitor_metric_alert`, `azurerm_monitor_scheduled_query_rules_alert_v2`, Bicep).
**How to check (Java/Kotlin):** Same; Prometheus `PrometheusRule`/Alertmanager config for Micrometer metrics (`http_server_requests_seconds`, `hikaricp_connections_pending`), Grafana alert provisioning.
**Evidence to cite:** Alert resource file:line and runbook path; otherwise `needs_verification` (alerts may live in a vendor UI).
**Scanner leads:** none — manual.
**Common false positives:** Absence in the repo is not absence in production; ask the user before calling it a gap.

### OBS-07
**How to check (Python):** `sentry_sdk.init` (DSN from env, `send_default_pii`, `before_send` scrubbing), exceptions swallowed before reaching it (pairs with CODE-04), Celery task failure handlers.
**How to check (JS/TS):** `@sentry/node`/`@sentry/nextjs` setup, Express error middleware forwarding to Sentry, unhandled rejection handlers.
**How to check (.NET):** `UseExceptionHandler` with `AddProblemDetails`/`IExceptionHandler`, `UseDeveloperExceptionPage` outside Development, Sentry `UseSentry` (`SendDefaultPii`, `SetBeforeSend`) or Application Insights exception telemetry, empty `catch (Exception)` blocks, `TaskScheduler.UnobservedTaskException`/`AppDomain.CurrentDomain.UnhandledException` handlers.
**How to check (Java/Kotlin):** `@ControllerAdvice`/`@RestControllerAdvice` with `@ExceptionHandler` (or `ResponseEntityExceptionHandler`, `ProblemDetail`, `spring.mvc.problemdetails.enabled`) vs stack traces in responses (`server.error.include-stacktrace=always`, `include-message=always`), Sentry `sentry-spring-boot-starter` (`sentry.dsn` from env, `sentry.send-default-pii`, `BeforeSendCallback`), empty `catch (Exception e) {}` or Kotlin `runCatching { }` results ignored, `@Async` void methods without an `AsyncUncaughtExceptionHandler`, `Thread.setDefaultUncaughtExceptionHandler`, Kotlin `CoroutineExceptionHandler` for `launch` and `GlobalScope`.
**Evidence to cite:** Init file:line and swallowing sites.
**Scanner leads:** Bandit B110/B112 and Ruff `BLE001` when enabled point to swallowed exceptions.
**Common false positives:** Expected exceptions (validation errors, 404s) filtered out deliberately.

### OBS-08
**How to check (Python):** Log fields carrying emails, tokens, full request bodies; high-cardinality metric labels (user IDs, URLs with IDs); retention settings in IaC (`retention_in_days`).
**How to check (JS/TS):** `pino` redact paths, Sentry `beforeSend`, metric labels from `req.path`.
**How to check (.NET):** `EnableSensitiveDataLogging()`/`EnableDetailedErrors()` outside Development (logs parameter values), `AddHttpLogging` logging bodies or `Authorization`/cookie headers, Serilog `{@Object}` destructuring of users or requests, tokens or emails in message templates, redaction (`Microsoft.Extensions.Compliance.Redaction`), metric tags built from raw paths or user IDs, Application Insights/Log Analytics retention in IaC.
**How to check (Java/Kotlin):** Secrets, tokens, passwords or emails in log messages and MDC, request/response body logging (`CommonsRequestLoggingFilter` with `setIncludePayload(true)`/`setIncludeHeaders(true)`, Logbook without obfuscation), `logging.level.org.hibernate.orm.jdbc.bind=TRACE` or `spring.jpa.show-sql`/`format_sql` logging bind values, user input logged without neutralizing CR/LF (log injection), Logback masking (`MaskingPatternLayout`, `logstash-logback-encoder` `MaskingJsonGeneratorDecorator`), Micrometer tags from raw URIs or user IDs (`management.metrics.web.server.max-uri-tags`, `MeterFilter.maximumAllowableTags`), log store retention in IaC.
**Evidence to cite:** File:line of the sensitive field or label and the retention setting.
**Scanner leads:** none — manual (Checkov flags log groups without retention or encryption in IaC).
**Common false positives:** Hashed or tokenized identifiers.

### OBS-09
**How to check (Python):** `/health` vs `/ready` endpoints (does readiness check the DB?), K8s/compose healthchecks pointing at them, Celery worker health.
**How to check (JS/TS):** Same; Next.js route handler for health, Docker `HEALTHCHECK`.
**How to check (.NET):** `AddHealthChecks()` (with `AddDbContextCheck<T>` or `AspNetCore.HealthChecks.*` checks) and `MapHealthChecks` with separate liveness and readiness endpoints (`HealthCheckOptions.Predicate` on tags), probes in K8s/compose/`HEALTHCHECK` pointing at them, detailed health output exposed anonymously.
**How to check (Java/Kotlin):** Spring Boot Actuator `/actuator/health` with `management.endpoint.health.probes.enabled=true` (`/actuator/health/liveness` and `/actuator/health/readiness`), health groups (`management.endpoint.health.group.readiness.include=db,redis`), custom `HealthIndicator`/`ReactiveHealthIndicator` beans for critical dependencies, external dependencies kept out of liveness, K8s/compose/`HEALTHCHECK` probes pointing at them, `management.endpoint.health.show-details=always` or `show-components` exposed anonymously.
**Evidence to cite:** Endpoint file:line and probe config file:line.
**Scanner leads:** Checkov `CKV_DOCKER_2`, `CKV_K8S_*` probe checks.
**Common false positives:** Liveness that deliberately avoids dependency checks (correct; readiness should check them).

### OBS-10
**How to check (Python):** SLO definitions (docs, `slo.yaml`, Terraform SLO resources) only if the product has reliability commitments (SLA, contract) per context.json.
**How to check (JS/TS):** Same.
**How to check (.NET):** Same.
**How to check (Java/Kotlin):** Same.
**Evidence to cite:** SLO file:line, or `not_applicable` with "no stated reliability objective".
**Scanner leads:** none — manual.
**Common false positives:** Early-stage products without commitments do not need SLOs.

### OBS-11
**How to check (Python):** Celery `task_failure` signals, `autoretry_for` with `max_retries` and a terminal handler, dead-letter queues, Flower exposure, heartbeat pings (Healthchecks.io, Cronitor, Sentry Crons) for beat/cron jobs.
**How to check (JS/TS):** BullMQ `failed` events and `removeOnFail`, SQS DLQ in IaC, `node-cron` job error handling, Vercel cron monitoring.
**How to check (.NET):** `BackgroundService` failures (`BackgroundServiceExceptionBehavior`), Hangfire failed-job state and `UseHangfireDashboard` authorization, MassTransit `_error`/`_skipped` queues, Service Bus dead-letter queues, Quartz.NET job listeners, Azure Functions timer-trigger failure alerts.
**How to check (Java/Kotlin):** `@Scheduled` methods with errors only logged by `TaskUtils.LOG_AND_SUPPRESS_ERROR_HANDLER` (no metric or alert), ShedLock/Quartz job listeners and `JobExecutionException` handling, Spring Batch `JobExecution` status and `JobRepository` failures, Spring Kafka `DefaultErrorHandler` with `DeadLetterPublishingRecoverer` (`.DLT` topics) and `@RetryableTopic`, RabbitMQ dead-letter exchanges (`x-dead-letter-exchange`), JMS redelivery limits, heartbeat pings for scheduled jobs, `@Scheduled` task metrics (`tasks.scheduled.execution`).
**Evidence to cite:** Job definition file:line and the failure visibility mechanism.
**Scanner leads:** none — manual (Checkov may flag SQS queues without DLQ in IaC).
**Common false positives:** Jobs whose failure is self-healing and surfaced by a downstream check you can cite.

### OBS-12
**How to check (Python):** Sentry `release=`, OTel `service.version`, log fields with commit SHA, build args passing `GIT_SHA` into the image.
**How to check (JS/TS):** Same; `@sentry/nextjs` release injection, `VERCEL_GIT_COMMIT_SHA`.
**How to check (.NET):** OpenTelemetry `ConfigureResource(r => r.AddService(name, serviceVersion: ...))`, `<Version>`/`<InformationalVersion>` and `SourceRevisionId` in `.csproj`/`Directory.Build.props`, Sentry `Release`, Application Insights `ApplicationVersion`.
**How to check (Java/Kotlin):** Actuator `info` with `build-info` (`spring-boot-maven-plugin` `build-info` goal, Gradle `springBoot { buildInfo() }`) and `git-commit-id-maven-plugin`/`com.gorylenko.gradle-git-properties` (`git.properties`), Micrometer common tags (`management.observations.key-values.*`, `management.metrics.tags.version`), OTel `service.version`/`OTEL_RESOURCE_ATTRIBUTES`, Sentry `sentry.release`, `Implementation-Version` in the jar manifest.
**Evidence to cite:** Init or build file:line.
**Scanner leads:** none — manual.
**Common false positives:** Platforms that tag telemetry with the deployment automatically.

### OBS-13
**How to check (Python):** Usually `not_applicable` for backend-only projects.
**How to check (JS/TS):** `@sentry/react`/`@sentry/nextjs` browser init, source map upload in CI (and not publicly served), `web-vitals`/`reportWebVitals`, Vercel Speed Insights.
**How to check (.NET):** Usually `not_applicable` for APIs; Blazor WebAssembly or MVC/Razor front ends: Application Insights JavaScript SDK or Sentry browser setup in `_Layout.cshtml`/`App.razor`, source maps for bundled scripts.
**How to check (Java/Kotlin):** Usually `not_applicable` for APIs; server-rendered front ends (Thymeleaf, JSP, Vaadin): Sentry browser or RUM script in the base template, source maps for bundled scripts (`frontend-maven-plugin`, `com.github.node-gradle.node` builds) not served publicly.
**Evidence to cite:** Client init file:line and source-map upload step file:line.
**Scanner leads:** none — manual.
**Common false positives:** Internal admin UIs with low criticality.

### OBS-14
**How to check (Python):** Log level per environment (`LOG_LEVEL` env, DEBUG in prod), request/response body logging middleware, `print(` as the only error path (`grep -rn "print(" --include=*.py` in non-CLI code), stack traces at INFO.
**How to check (JS/TS):** `console.log` as error handling, `morgan('dev')` in production, body-logging middleware, pino level config.
**How to check (.NET):** `Logging:LogLevel` in `appsettings.json` vs `appsettings.{Environment}.json` (`Default` at `Debug`/`Trace` in Production, noisy `Microsoft.EntityFrameworkCore.Database.Command`), Serilog `MinimumLevel`, `AddHttpLogging` with body fields, `Console.WriteLine` as the error path, `ASPNETCORE_ENVIRONMENT=Development` in deploy config.
**How to check (Java/Kotlin):** `logging.level.*` in `application.yml` vs `application-{profile}.yml` (`root` at `DEBUG`/`TRACE` in production, `logging.level.org.hibernate.SQL=DEBUG`, `org.springframework.web=DEBUG`), `<springProfile>` blocks in `logback-spring.xml` setting levels per profile, `spring.jpa.show-sql=true`, `debug=true`/`trace=true`, `CommonsRequestLoggingFilter`/Logbook body logging, `e.printStackTrace()`/`System.out.println` as the error path, stack traces logged at INFO, `spring.profiles.active=dev` in deploy config.
**Evidence to cite:** Config file:line and representative noisy or silent sites.
**Scanner leads:** Ruff `T20` (print) when enabled; mostly manual.
**Common false positives:** CLIs and scripts where printing is the interface.
