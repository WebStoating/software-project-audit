# D10 Performance, scalability, and resilience — checklist

Questions: see methodology.md §4 D10. This file says how to answer them.

The Standard Audit runs no load tests or profilers, so findings here come from code and configuration. Do not predict failure at an invented user count or size infrastructure without workload evidence; state assumptions and make measurement the verification step. Lizard leads show where complexity concentrates, not where time is spent.

### PERF-01
**How to check (Python):** N+1: loops over querysets touching relations without `select_related`/`prefetch_related`; SQLAlchemy lazy loads in loops (`lazy="select"`) without `selectinload`; DRF serializers with nested relations; sync vendor calls inside loops; `sorted`/nested loops over large collections in request paths.
**How to check (JS/TS):** `for (...) await prisma.x.findUnique()` instead of `findMany({ where: { id: { in } } })`; GraphQL resolvers without DataLoader; `await` in loops where batching is possible; unbounded `Promise.all` fan-out to vendors.
**How to check (.NET):** EF lazy loading (`UseLazyLoadingProxies` with `virtual` navigations; EF6 `LazyLoadingEnabled` on by default) read in loops, missing `Include`/`ThenInclude`, `FindAsync`/`FirstOrDefaultAsync` or Dapper calls inside `foreach` instead of one `Where(x => ids.Contains(x.Id))` query, `ToList()`/`AsEnumerable()` before `Where` (client-side filtering), several collection `Include`s without `AsSplitQuery` (cartesian explosion), LINQ to SQL deferred loading in loops.
**How to check (Java/Kotlin):** JPA/Hibernate lazy associations (`@OneToMany`, `@ManyToOne(fetch = FetchType.LAZY)`) read in loops without `JOIN FETCH`, `@EntityGraph` or `@BatchSize`/`hibernate.default_batch_fetch_size`, `FetchType.EAGER` collections, `spring.jpa.open-in-view` left on (the default) so serializers trigger lazy loads, `repository.findById`/`JdbcTemplate` calls inside loops instead of `findAllById`/`IN` queries, `findAll()` without `Pageable` loading whole tables, blocking in WebFlux handlers (`.block()`, JDBC/JPA on the event loop, `Thread.sleep`) and Kotlin `runBlocking` in request paths; see `references/profile-jvm.md`.
**Evidence to cite:** Loop file:line, the query or call inside it, and the expected cardinality.
**Scanner leads:** Lizard `lizard.ccn` / `lizard.nloc` for hot functions; mostly manual.
**Common false positives:** Loops over small fixed sets; admin-only pages; ORMs with explicit eager loading configured on the relation.

### PERF-02
**How to check (Python):** Per dependency: timeout (see PERF-09), retry (`tenacity`, `urllib3.Retry`, Celery `autoretry_for`) with backoff and jitter, retry only on idempotent operations, circuit breaker (`pybreaker`) where a slow dependency could exhaust workers.
**How to check (JS/TS):** `axios-retry`, `p-retry`, `got` retries, `opossum` circuit breakers, BullMQ backoff settings.
**How to check (.NET):** Polly (`AddPolicyHandler`, `WaitAndRetryAsync` with jitter, `CircuitBreakerAsync`) or `Microsoft.Extensions.Http.Resilience` `AddStandardResilienceHandler`/`AddResilienceHandler` on `IHttpClientFactory` clients, EF Core `EnableRetryOnFailure`, retries applied to non-idempotent POSTs.
**How to check (Java/Kotlin):** Resilience4j (`@Retry`, `@CircuitBreaker`, `@Bulkhead`, `@RateLimiter`, `@TimeLimiter`, `resilience4j.retry.instances.*` with `exponential-backoff-multiplier` and jitter) or Spring Retry (`@EnableRetry`, `@Retryable(backoff = @Backoff(...))`, `RetryTemplate`), Spring Cloud OpenFeign retryer/circuit breaker, WebClient `retryWhen(Retry.backoff(...))`, retries applied to non-idempotent POSTs, `@Retryable` on a method called from the same class (the proxy is skipped).
**Evidence to cite:** Client config file:line per dependency and the missing behavior.
**Scanner leads:** none — manual.
**Common false positives:** Official SDKs with built-in retries/backoff (Stripe, AWS SDK) — check their config before claiming none.

### PERF-03
**How to check (Python):** Celery: `time_limit`/`soft_time_limit`, `acks_late` + idempotency, `max_retries`, `rate_limit`, prefetch multiplier for long tasks; RQ job timeouts; tasks that enqueue themselves without bounds.
**How to check (JS/TS):** BullMQ `attempts`, `backoff`, job timeouts, concurrency; SQS visibility timeout vs processing time; Lambda timeouts.
**How to check (.NET):** `BackgroundService.ExecuteAsync` loops without try/catch (an unhandled exception stops the host by default since .NET 6) or using `Thread.Sleep` instead of `Task.Delay(..., stoppingToken)`; Hangfire `[AutomaticRetry(Attempts = ...)]`, MassTransit `UseMessageRetry`, Service Bus `MaxDeliveryCount`/lock duration vs processing time, Azure Functions `functionTimeout` in `host.json`.
**How to check (Java/Kotlin):** `@Scheduled` methods without try/catch or ShedLock (`@SchedulerLock`), `fixedRate` jobs overlapping long runs, `@Async` on the default executor (`SimpleAsyncTaskExecutor`: a thread per task) vs a bounded `ThreadPoolTaskExecutor` (`spring.task.execution.pool.max-size`, `queue-capacity`), Spring Kafka `DefaultErrorHandler` back-off and idempotent consumers, `@KafkaListener` `max.poll.interval.ms` vs processing time, RabbitMQ `default-requeue-rejected` loops, Spring Batch restartability, Kotlin `GlobalScope.launch` fire-and-forget work.
**Evidence to cite:** Task definition file:line and the unbounded or non-idempotent aspect.
**Scanner leads:** none — manual.
**Common false positives:** Short tasks where defaults are adequate.

### PERF-04
**How to check (Python):** Hot read paths without caching (`cache_page`, `functools.lru_cache` misuse on per-user data), bulk ops (`bulk_create`, `executemany`) vs per-row saves, pagination on list endpoints, indexes for filters (pairs with DATA-06).
**How to check (JS/TS):** `createMany`, batched writes, React Query/SWR caching, Next.js `fetch` cache/revalidate settings, CDN caching headers on public assets.
**How to check (.NET):** `AsNoTracking` on read paths, `AddDbContextPool`, caching (`IMemoryCache`, `IDistributedCache`, `HybridCache`, `AddOutputCache`/`[OutputCache]`, `[ResponseCache]`), response compression (`AddResponseCompression`/`UseResponseCompression`), bulk writes (`AddRange` with one `SaveChanges`, `ExecuteUpdate`/`ExecuteDelete`, `SqlBulkCopy`, LinqToDB `BulkCopy`) vs `SaveChanges` per row.
**How to check (Java/Kotlin):** Caching with `@Cacheable`/`@EnableCaching` and a real provider (Caffeine `spring.cache.caffeine.spec` with size and TTL, Redis `spring.cache.redis.time-to-live`) vs unbounded `ConcurrentMapCacheManager`, `@Cacheable` keys on per-user data, `Pageable`/`Slice` on list endpoints and repositories, JDBC batching (`spring.jpa.properties.hibernate.jdbc.batch_size`, `order_inserts`, `JdbcTemplate.batchUpdate`) vs `save()` per row (`GenerationType.IDENTITY` disables Hibernate insert batching), `@Transactional(readOnly = true)` on read paths, `server.compression.enabled`, HTTP cache headers (`CacheControl`, `spring.web.resources.cache.*`).
**Evidence to cite:** Endpoint/query file:line and why the workload makes it matter.
**Scanner leads:** none — manual.
**Common false positives:** Low-traffic endpoints; caches that would add invalidation risk with little gain.

### PERF-05
**How to check (Python):** `request.body`/`await request.body()` reading whole uploads, `DATA_UPLOAD_MAX_MEMORY_SIZE`/`FILE_UPLOAD_MAX_MEMORY_SIZE`, `.read()` of uploaded files, unbounded `asyncio.gather`, pandas loads of user files, gunicorn `--timeout`.
**How to check (JS/TS):** `express.json()` without `limit`, `multer` without `limits`, buffering streams into memory, `Promise.all(items.map(...))` over user-sized arrays, `JSON.parse` of large bodies.
**How to check (.NET):** Kestrel `Limits` (`MaxRequestBodySize`, `MaxConcurrentConnections`), `[RequestSizeLimit]` and `[DisableRequestSizeLimit]` (a lead), `FormOptions.MultipartBodyLengthLimit`, `IFormFile` buffering vs streaming with `MultipartReader`, `ReadToEndAsync`/`MemoryStream` copies of whole bodies, `Task.WhenAll` over user-sized lists, `Parallel.ForEach` without `MaxDegreeOfParallelism`.
**How to check (Java/Kotlin):** `spring.servlet.multipart.max-file-size`/`max-request-size`, `server.tomcat.max-swallow-size`/`max-http-form-post-size`, WebFlux `spring.codec.max-in-memory-size`, `MultipartFile.getBytes()`/`readAllBytes()` on uploads vs streaming, `findAll()` or `stream()` results collected into memory, Tomcat `server.tomcat.threads.max`/`accept-count`/`max-connections`, Hikari `spring.datasource.hikari.maximum-pool-size` and `connection-timeout` (pool exhaustion under load), unbounded `Executors.newCachedThreadPool()`, `parallelStream()` over user-sized lists, `CompletableFuture.allOf` fan-out, virtual threads (`spring.threads.virtual.enabled=true`) without limits on downstream concurrency or with `synchronized` pinning.
**Evidence to cite:** Handler file:line and the missing bound.
**Scanner leads:** Semgrep `p/cwe-top-25` (CWE-770 resource allocation); mostly manual.
**Common false positives:** Limits enforced by a reverse proxy (`client_max_body_size`, ALB limits) declared in config.

### PERF-06
**How to check (Python):** Compare declared topology (single DB, single worker, one Redis) with stated RTO/RPO or availability requirements; recovery mechanisms (retries on reconnect, worker restart policies).
**How to check (JS/TS):** Same.
**How to check (.NET):** Same.
**How to check (Java/Kotlin):** Same.
**Evidence to cite:** IaC/compose file:line and the stated target (or "no stated target").
**Scanner leads:** none — manual (pairs with INFRA-06).
**Common false positives:** No stated targets: record as information, not a defect.

### PERF-07
**How to check (Python):** Vendor calls per request (LLM, maps, email, SMS), vendor rate limits and quotas handled (429 handling, backoff), cost per call multiplied by retries or loops.
**How to check (JS/TS):** Same; client-side calls to paid APIs that users can trigger repeatedly.
**How to check (.NET):** Same; `HttpClient` calls to paid APIs without `429`/`Retry-After` handling.
**How to check (Java/Kotlin):** Same; `RestClient`/`WebClient`/OpenFeign calls to paid APIs without `429`/`Retry-After` handling or a Resilience4j `RateLimiter`.
**Evidence to cite:** Call site file:line, trigger frequency, and 429/limit handling.
**Scanner leads:** none — manual.
**Common false positives:** Calls cached or batched upstream.

### PERF-08
**How to check (Python):** README/docs claims ("handles 10k rps", "scales horizontally") and any benchmark scripts, load-test configs or results committed.
**How to check (JS/TS):** Same; Lighthouse CI budgets, bundle analysis reports.
**How to check (.NET):** Same; BenchmarkDotNet projects (`[Benchmark]`), NBomber or k6 scripts and committed results.
**How to check (Java/Kotlin):** Same; JMH benchmarks (`@Benchmark`, `jmh-maven-plugin`, `me.champeau.jmh`), Gatling (`gatling-maven-plugin`, `*Simulation.scala`/`.java`/`.kt`), JMeter `*.jmx` or k6 scripts and committed results.
**Evidence to cite:** Claim file:line and the supporting measurement or its absence.
**Scanner leads:** none — manual.
**Common false positives:** Claims explicitly labelled as goals.

### PERF-09
**How to check (Python):** `grep -rn "requests\.\(get\|post\|put\|delete\|request\)(" --include=*.py` without `timeout=`; `httpx` clients (default 5 s, check overrides to `None`); `urllib.request.urlopen` without timeout; `requests.Session` created per call (no reuse); DB `connect_timeout`/statement timeout.
**How to check (JS/TS):** `fetch` without `AbortSignal.timeout()`; `axios` without `timeout` (default none); `got`/`undici` config; new agents per request (no keep-alive).
**How to check (.NET):** `new HttpClient()` per request (socket exhaustion) vs `IHttpClientFactory`/typed clients, `HttpClient.Timeout` (default 100 s) set to `Timeout.InfiniteTimeSpan`, sync-over-async (`.Result`, `.Wait()`, `GetAwaiter().GetResult()`) and `Thread.Sleep` in request handlers (thread-pool starvation), `CancellationToken` (`HttpContext.RequestAborted`) not passed to EF/`HttpClient`/Dapper calls, DB `CommandTimeout`, legacy `WebClient`/`HttpWebRequest`.
**How to check (Java/Kotlin):** `RestTemplate` built with `new RestTemplate()` (no connect or read timeout) vs `RestTemplateBuilder.connectTimeout`/`readTimeout` (`setConnectTimeout`/`setReadTimeout` before Boot 3.4), `RestClient` request factory timeouts (`spring.http.client.connect-timeout`/`read-timeout`), `WebClient` without `HttpClient.create().responseTimeout(...)`/`option(ChannelOption.CONNECT_TIMEOUT_MILLIS, ...)` or `.timeout(...)`, Java `HttpClient` without `connectTimeout` and per-request `timeout`, OkHttp `callTimeout`/`readTimeout`, OpenFeign `connectTimeout`/`readTimeout`, `URL.openConnection()` without `setConnectTimeout`/`setReadTimeout`, clients built per call instead of a shared bean, DB timeouts (Hikari `connection-timeout`, `spring.jpa.properties.jakarta.persistence.query.timeout`, `@Transactional(timeout = ...)`), `CompletableFuture.get()` without a timeout.
**Evidence to cite:** Call site file:line per missing timeout and the request path it blocks.
**Scanner leads:** Bandit B113 (requests without timeout); Semgrep `p/python` (requests timeout rules).
**Common false positives:** Calls wrapped by a client factory that sets timeouts centrally — read the factory.

### PERF-10
**How to check (Python):** `limit`/`page_size` from query params without max (`max_page_size` in DRF pagination), bulk export endpoints without async jobs, `re` patterns with nested quantifiers on user input, GraphQL (Strawberry/Graphene) without depth/complexity limits.
**How to check (JS/TS):** Same; Apollo/Yoga without depth limit or cost analysis, `new RegExp(userInput)`, regexes like `(a+)+$`.
**How to check (.NET):** `pageSize`/`take` query parameters without a maximum, OData `[EnableQuery]` without `MaxTop`/`MaxExpansionDepth`, Hot Chocolate GraphQL without `AddMaxExecutionDepthRule` or cost limits, `new Regex(userInput)` or patterns on user input without a `matchTimeout` or `RegexOptions.NonBacktracking`.
**How to check (Java/Kotlin):** `size`/`limit` request parameters without a maximum (`spring.data.web.pageable.max-page-size`, default 2000, raised or bypassed with custom `PageRequest.of(page, size)`), export endpoints building whole result sets, Spring for GraphQL/graphql-java without `MaxQueryDepthInstrumentation`/`MaxQueryComplexityInstrumentation`, `Pattern.compile(userInput)` or user input matched against nested-quantifier patterns (`(a+)+`), Resilience4j/Spring Retry settings multiplying calls to paid APIs.
**Evidence to cite:** Parameter or regex file:line and the amplification factor.
**Scanner leads:** Semgrep `p/javascript`, `r/javascript.lang.security` (ReDoS, non-literal RegExp), `p/python`.
**Common false positives:** Regexes applied only to trusted or length-limited input.

### PERF-11
**How to check (Python):** gunicorn/uvicorn config (`workers`, `graceful_timeout`, `--timeout`), Celery `worker_concurrency`, SIGTERM handling in custom workers, FastAPI lifespan shutdown closing clients.
**How to check (JS/TS):** `process.on('SIGTERM')` with `server.close()`, BullMQ `worker.close()`, PM2/cluster settings, container `STOPSIGNAL` and stop grace periods.
**How to check (.NET):** `IHostApplicationLifetime.ApplicationStopping`, `HostOptions.ShutdownTimeout`, `BackgroundService` honoring `stoppingToken`, clients and consumers stopped in `StopAsync`, exec-form `ENTRYPOINT ["dotnet", "App.dll"]` in the Dockerfile.
**How to check (Java/Kotlin):** `server.shutdown=graceful` with `spring.lifecycle.timeout-per-shutdown-phase`, `@PreDestroy`/`DisposableBean`/`SmartLifecycle` closing clients and consumers, `ThreadPoolTaskExecutor.setWaitForTasksToCompleteOnShutdown` and `spring.task.execution.shutdown.await-termination`, Kafka listener containers stopping before the context closes, exec-form `ENTRYPOINT ["java", "-jar", "app.jar"]` (a shell-form `java` never gets SIGTERM), K8s `terminationGracePeriodSeconds` and a `preStop` hook against the shutdown phase timeout, Tomcat `server.tomcat.threads.max` and virtual threads (`spring.threads.virtual.enabled`) suited to the workload.
**Evidence to cite:** Config/entrypoint file:line; note if the shell-form `CMD` prevents signal delivery.
**Scanner leads:** Hadolint DL3025 (JSON-form `CMD` for signal handling).
**Common false positives:** Platforms that drain connections at the load balancer; stateless request handlers with short timeouts.

### PERF-12
**How to check (Python):** Usually `not_applicable` for backend-only projects.
**How to check (JS/TS):** Heavy client imports (`moment`, full `lodash`, chart libraries) in critical routes, missing `next/dynamic`/`React.lazy`, `<img>` instead of `next/image` for large media, client-side fetch waterfalls, context providers re-rendering whole trees.
**How to check (.NET):** Usually `not_applicable` for APIs; Blazor WebAssembly download size (`PublishTrimmed`, `BlazorWebAssemblyLazyLoad`, `BlazorWebAssemblyLoadAllGlobalizationData`), static file cache headers in `UseStaticFiles`/`MapStaticAssets`, heavy scripts in `_Layout.cshtml`.
**How to check (Java/Kotlin):** Usually `not_applicable` for APIs; server-rendered front ends (Thymeleaf, JSP, Vaadin): bundle size of the Vaadin production build (`vaadin.productionMode`), static resource caching and content hashing (`spring.web.resources.chain.strategy.content.enabled`, `spring.web.resources.cache.cachecontrol.max-age`), heavy scripts in shared layout templates.
**Evidence to cite:** Import or component file:line and the critical journey affected.
**Scanner leads:** none — manual.
**Common false positives:** Internal tools where load time is not a requirement.
