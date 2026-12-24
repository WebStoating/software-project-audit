# D05 Data architecture and integrity — checklist

Questions: see methodology.md §4 D05. This file says how to answer them.

Start from inventory `migrations_dirs` and the ORM in use (Django ORM, SQLAlchemy/Alembic, Prisma, TypeORM, Drizzle, Sequelize, Mongoose, EF Core/EF6, Dapper, LINQ to SQL, LinqToDB, ADO.NET). The test run uses whatever database the developer started, so data behavior is still established by reading models, migrations and transaction code; database tests that failed are evidence (`verified_fail` for TEST-08), never a pass. Scanners give almost no leads here.

### DATA-01
**How to check (Python):** Django `models.py`: `unique=True`, `UniqueConstraint`, `CheckConstraint`, `on_delete`, `null=True` on fields that are required by business rules; SQLAlchemy `nullable`, `UniqueConstraint`, `ForeignKey`. Uniqueness enforced only in Python (`if Model.objects.filter(...).exists()`) races.
**How to check (JS/TS):** Prisma `@unique`, `@@unique`, relations with `onDelete`; TypeORM `@Unique`, `@Column({ nullable })`; Mongoose `unique: true` (an index, not validation) and missing refs.
**How to check (.NET):** EF Core `OnModelCreating`/`IEntityTypeConfiguration<T>`: `HasIndex(...).IsUnique()`, `[Index(nameof(X), IsUnique = true)]`, `IsRequired()`, `HasMaxLength`, `HasForeignKey` with `OnDelete(DeleteBehavior...)`, `HasCheckConstraint`; DataAnnotations `[Required]`/`[MaxLength]`; nullable reference types deciding column nullability; uniqueness checked only with `AnyAsync(...)` before `Add` races. Dapper/ADO.NET/LinqToDB: constraints live only in SQL or FluentMigrator/DbUp scripts (`.Unique()`, `.ForeignKey()`).
**How to check (Java/Kotlin):** JPA `@Column(nullable = false, unique = true, length = …)`, `@Table(uniqueConstraints = @UniqueConstraint(columnNames = …))`, `@JoinColumn(nullable = false)`, `@ManyToOne(optional = false)`; these annotations only shape the DDL Hibernate generates (`ddl-auto`), so with Flyway or Liquibase read the constraints in the migration SQL or changesets (`UNIQUE`, `NOT NULL`, `FOREIGN KEY ... ON DELETE`, `CHECK`, `addUniqueConstraint`, `addForeignKeyConstraint`); Bean Validation (`@NotNull`, `@Size`, `@Email`) runs in the application only and is not a database constraint; Kotlin non-null properties mapped to nullable columns; uniqueness checked only with `existsBy…` before `save` races. JDBC/jOOQ/MyBatis/Exposed: constraints live only in the migrations or Exposed `uniqueIndex()`/`reference(...)`.
**Evidence to cite:** Model file:line of the missing or weak constraint and the business rule it should enforce.
**Scanner leads:** none — manual.
**Common false positives:** Constraints defined in raw SQL migrations rather than models; check migrations before claiming absence.

### DATA-02
**How to check (Python):** Django `*/migrations/0*.py` ordered and committed; Alembic `versions/` with a linear `down_revision` chain; how migrations run at deploy (entrypoint, release phase, CI job).
**How to check (JS/TS):** `prisma/migrations/*/migration.sql` plus `migrate deploy` (not `db push`) in deploy; TypeORM/Knex/Drizzle migration folders and the deploy command.
**How to check (.NET):** EF Core `Migrations/*.cs` plus `*ModelSnapshot.cs` committed, applied by `dotnet ef database update`, a migrations bundle or `dotnet ef migrations script --idempotent` in deploy, or `Database.Migrate()` at startup (races with several instances); EF6 `Migrations/Configuration.cs` (`AutomaticMigrationsEnabled = true` is a lead) and `Update-Database`/`migrate.exe`; FluentMigrator `[Migration(n)]` numbering and its runner; DbUp `DeployChanges.To…` with embedded scripts and the `PerformUpgrade()` result checked; linq2db migrations; inventory `migration_tools`.
**How to check (Java/Kotlin):** Flyway `db/migration/V<n>__*.sql`, `R__*.sql` and Java migrations ordered with no duplicate versions, `spring.flyway.*` (`out-of-order`, `baseline-on-migrate`, `clean-disabled=false` in production is a lead), `flyway-maven-plugin`/`org.flywaydb.flyway`; Liquibase `db/changelog/db.changelog-master.yaml`/`.xml` with `include`/`includeAll` and `spring.liquibase.*`; how they run at deploy (Spring Boot startup on every instance, a separate job, `flyway migrate`/`liquibase update` in CI); `spring.jpa.hibernate.ddl-auto=update`/`create` or Exposed `SchemaUtils.create` used instead of migrations is a lead; inventory `migration_tools`.
**Evidence to cite:** Migration folder, the deploy command file:line, and any gap (`db push`, manual SQL in docs).
**Scanner leads:** none — manual.
**Common false positives:** Squashed migrations are fine; managed platforms that run migrations from a documented release command.

### DATA-03
**How to check (Python):** `transaction.atomic`, `select_for_update`, `F()` expressions vs read-modify-write (`obj.count += 1; obj.save()`); SQLAlchemy `with session.begin()`, `with_for_update()`; Celery task retries re-running non-idempotent writes.
**How to check (JS/TS):** `prisma.$transaction`, optimistic concurrency (`version` column, `updateMany` with a where on version), `findOne` then `save` races, Mongo updates without `$inc`.
**How to check (.NET):** `SaveChanges` boundaries (several `SaveChanges` calls in one business operation without `BeginTransaction`/`Database.BeginTransactionAsync` or `TransactionScope`, which needs `TransactionScopeAsyncFlowOption.Enabled` with `await`); concurrency tokens `[ConcurrencyCheck]`, `[Timestamp]`/`rowversion`, `IsConcurrencyToken()`/`IsRowVersion()` and `DbUpdateConcurrencyException` handled; load-modify-`SaveChanges` counters vs `ExecuteUpdate`; Dapper calls inside `BeginTransaction` that omit the `transaction:` argument; LinqToDB `BeginTransaction`.
**How to check (Java/Kotlin):** `@Transactional` boundaries: several `save` calls in one business operation without a transaction; self-invocation (`this.method()` in the same class skips the proxy), `@Transactional` on `private` methods or on final Kotlin classes without the `kotlin-spring` plugin; only unchecked exceptions roll back by default, so checked exceptions need `rollbackFor = Exception.class` (Kotlin has no checked exceptions, so a thrown `IOException` commits); `readOnly = true` on a path that writes; optimistic locking with `@Version` and `ObjectOptimisticLockingFailureException`/`OptimisticLockException` handled; `@Lock(LockModeType.PESSIMISTIC_WRITE)` or `SELECT ... FOR UPDATE`; load-modify-`save` counters vs `@Modifying @Query("update ... set n = n + 1")`; R2DBC without `TransactionalOperator`, Exposed access outside `transaction {}`.
**Evidence to cite:** The read-modify-write or multi-step write file:line and the concurrent path (two requests, a retry) that corrupts it.
**Scanner leads:** none — manual.
**Common false positives:** Single-writer flows (one worker, serialized queue) where races cannot occur; document that assumption.

### DATA-04
**How to check (Python):** Payment/webhook handlers: idempotency key stored with a unique constraint, event ID dedupe (`stripe` `event.id`), `get_or_create` race handling, Celery `acks_late` combined with non-idempotent tasks.
**How to check (JS/TS):** Same in webhook route handlers; `Idempotency-Key` headers to Stripe; queue consumers (BullMQ, SQS) that process a message twice on retry.
**How to check (.NET):** Webhook controllers and minimal-API endpoints, `BackgroundService` queue loops, MassTransit `IConsumer<T>`, Azure Service Bus processors and Hangfire jobs (`[AutomaticRetry]`): processed-event IDs or `Idempotency-Key` stored under a unique index, MassTransit outbox/inbox, and handlers that redo non-idempotent writes on redelivery.
**How to check (Java/Kotlin):** Webhook `@PostMapping` handlers, `@KafkaListener`/`@RabbitListener`/`@JmsListener`/`@SqsListener` consumers and Spring Batch or `@Scheduled` jobs: processed-event IDs or `Idempotency-Key` stored under a unique constraint (with `DataIntegrityViolationException` handled), Spring Retry `@Retryable` or Kafka `DefaultErrorHandler` retries redoing non-idempotent writes, acks sent after side effects on at-least-once delivery, Kafka `enable.idempotence` (producer-side only) mistaken for consumer idempotency, Spring Modulith or Debezium outbox.
**Evidence to cite:** Handler file:line, the dedupe mechanism (or its absence), and the duplicate-delivery consequence.
**Scanner leads:** none — manual.
**Common false positives:** Natural idempotency (upsert by external ID with a unique constraint).

### DATA-05
**How to check (Python):** Tenant-scoped managers (`objects.for_tenant`), `django-tenants` schemas, SQLAlchemy queries without `tenant_id` filter, raw SQL in reports and exports, Postgres RLS policies in migrations and the role the app connects as (RLS is bypassed by table owners and `BYPASSRLS`).
**How to check (JS/TS):** Prisma middleware/extensions adding `orgId`, Supabase RLS policies in `supabase/migrations`, use of the `service_role` key (bypasses RLS) in server code reachable by users.
**How to check (.NET):** EF Core global query filters (`HasQueryFilter(e => e.TenantId == ...)`) and every `IgnoreQueryFilters()` call site, `FromSql*`/Dapper/ADO.NET SQL without the tenant predicate, Finbuckle.MultiTenant setup, SQL Server `CREATE SECURITY POLICY` or Postgres RLS in migrations and the login the connection string uses.
**How to check (Java/Kotlin):** Hibernate `@TenantId`, or `@Filter`/`@FilterDef` and every path that skips `session.enableFilter` (native queries ignore filters), `MultiTenantConnectionProvider`/`CurrentTenantIdentifierResolver` setup, Spring Data `@Query`/`JdbcTemplate`/jOOQ/MyBatis SQL without the `tenant_id` predicate, a `ThreadLocal` tenant context lost in `@Async`, coroutines or WebFlux, Postgres RLS policies in Flyway/Liquibase migrations and the role `spring.datasource.username` connects as.
**Evidence to cite:** Query file:line lacking the tenant filter, or the policy SQL file:line and the connecting role.
**Scanner leads:** none — manual (pairs with SEC-02).
**Common false positives:** Admin/reporting code that is meant to be cross-tenant behind staff-only auth.

### DATA-06
**How to check (Python):** Filters and ordering on unindexed columns (`db_index`, `Meta.indexes`, Alembic `create_index`), `.all()` without pagination, DRF without `DEFAULT_PAGINATION_CLASS`, offset pagination on huge tables, tables that only grow (logs, events) with no retention.
**How to check (JS/TS):** Prisma `findMany` without `take`, `@@index`, Mongo queries without matching indexes, endpoints returning entire collections.
**How to check (.NET):** `HasIndex`/`[Index]` for filtered and ordered columns (or the migration's `CreateIndex`), `ToList()`/`ToListAsync()` without `Skip`/`Take`, actions returning whole `DbSet`s or `IQueryable`, OData `[EnableQuery]` without `PageSize`/`MaxTop`, Dapper `Query<T>` with no `TOP`/`LIMIT`, ever-growing audit/log tables with no retention job.
**How to check (Java/Kotlin):** `@Table(indexes = @Index(...))` or migration `CREATE INDEX` for filtered and ordered columns, repository methods returning `List<T>`/`findAll()` without `Pageable` (`Page<T>`/`Slice<T>`), `@Query` and `JdbcTemplate.queryForList` with no `LIMIT`, `FetchType.EAGER` and lazy-loading N+1 (no `JOIN FETCH`, `@EntityGraph` or `@BatchSize`), `spring.jpa.open-in-view` left on, offset `PageRequest` on huge tables, ever-growing audit/event tables with no retention job.
**Evidence to cite:** Query file:line, the filter columns, and the index (or migration) that exists or not.
**Scanner leads:** none — manual.
**Common false positives:** Small reference tables; primary-key and unique columns are already indexed.

### DATA-07
**How to check (Python):** IaC (`backup_retention_period`, `point_in_time_recovery`), runbooks, scripts that run `pg_dump`, documented restore tests.
**How to check (JS/TS):** Same; managed-DB settings in Terraform/Pulumi/`supabase` config.
**How to check (.NET):** Same; Azure SQL `short_term_retention_policy`/`long_term_retention_policy` on `azurerm_mssql_database`, Bicep/ARM backup settings, `BACKUP DATABASE`/`pg_dump` scripts.
**How to check (Java/Kotlin):** Same; `pg_dump`/`mysqldump` scripts or `@Scheduled` backup jobs in the repository, and restore tests (for example with Testcontainers) if any.
**Evidence to cite:** IaC or doc file:line; state plainly that a restore test cannot be verified from the repository.
**Scanner leads:** Checkov backup/retention checks on IaC (`CKV_AWS_*` for RDS, DynamoDB PITR).
**Common false positives:** Platform defaults (many managed DBs back up by default) — record as `needs_verification`, not absent.

### DATA-08
**How to check (Python):** Event/message payload schemas (Pydantic, JSON Schema, Avro), version fields, consumers tolerant of unknown fields; webhook payload parsing that crashes on new fields.
**How to check (JS/TS):** Zod schemas for incoming events, `strict()` rejecting additive changes, TypeScript types used as if they were runtime validation.
**How to check (.NET):** Message contracts (MassTransit message types, Service Bus payload DTOs), version fields, `System.Text.Json` `JsonUnmappedMemberHandling.Disallow` or Newtonsoft `MissingMemberHandling.Error` rejecting additive fields, `[JsonRequired]` on new properties breaking old producers.
**How to check (Java/Kotlin):** Message contracts (Avro/Protobuf schemas and the schema registry compatibility mode, `@KafkaListener` payload DTOs, Spring Cloud Stream bindings), version fields, a custom `ObjectMapper` enabling `FAIL_ON_UNKNOWN_PROPERTIES` (Spring Boot disables it by default) or `@JsonIgnoreProperties(ignoreUnknown = false)` rejecting additive fields, Kotlin non-null constructor properties without defaults failing on missing fields (`jackson-module-kotlin`, `kotlinx.serialization` with `ignoreUnknownKeys = false`).
**Evidence to cite:** Producer and consumer file:line and the compatibility gap.
**Scanner leads:** none — manual.
**Common false positives:** Internal events with producer and consumer deployed atomically together.

### DATA-09
**How to check (Python):** Read the latest migrations: `RemoveField`/`DeleteModel`/`AlterField` to non-null without default, renames, `RunPython` backfills in the same migration as schema changes, index creation without `AddIndexConcurrently` on Postgres.
**How to check (JS/TS):** Prisma migration SQL with `DROP COLUMN`, `ALTER COLUMN ... SET NOT NULL`, renames; TypeORM migrations doing data updates inline.
**How to check (.NET):** Latest migrations' `Up()`: `migrationBuilder.DropColumn`/`DropTable`/`RenameColumn`, `AlterColumn` to `nullable: false` without `defaultValue`, `migrationBuilder.Sql(...)` backfills in the same migration as schema changes, an empty `Down()`; FluentMigrator `Delete.Column`/`Delete.Table`/`Rename`; DbUp scripts with `DROP` or `ALTER ... NOT NULL`.
**How to check (Java/Kotlin):** Latest Flyway `V*.sql` and Liquibase changesets: `DROP COLUMN`/`DROP TABLE`/`dropColumn`/`dropTable`/`renameColumn`, `ALTER ... SET NOT NULL` or `addNotNullConstraint` without a default or backfill, data `UPDATE`s in the same migration as schema changes, `CREATE INDEX` without `CONCURRENTLY` on Postgres (which Flyway must run outside a transaction), Liquibase changesets with no `rollback`; Java migrations (`BaseJavaMigration`) doing backfills.
**Evidence to cite:** Migration file:line and the deploy order that would break running code.
**Scanner leads:** none — manual.
**Common false positives:** Small tables, apps with planned downtime windows, migrations on tables created in the same release.

### DATA-10
**How to check (Python):** Django: model fields that do not appear in any migration (a missing `makemigrations`), migrations edited after commit (`git log --follow` on a migration file showing later changes). Alembic: several heads (`down_revision` values reused), `Base.metadata.create_all()` in app startup.
**How to check (JS/TS):** Prisma `schema.prisma` changes without a matching migration folder; TypeORM `synchronize: true` outside tests; Sequelize `sync({ alter: true })`.
**How to check (.NET):** Entity or `OnModelCreating` changes newer than the last `*ModelSnapshot.cs` change (a missing `dotnet ef migrations add`), migration files edited after commit, `EnsureCreated()` outside tests (bypasses migrations), EF6 `AutomaticMigrationsEnabled = true` or `Database.SetInitializer` with `DropCreateDatabase*`.
**How to check (Java/Kotlin):** JPA `@Entity` field changes newer than the last Flyway/Liquibase migration (no migration adds the column), Flyway migrations edited after commit (checksum mismatch hidden by `validate-on-migrate=false` or `flyway repair` in deploy), Liquibase changesets edited in place (`runOnChange`, `validCheckSum`), `spring.jpa.hibernate.ddl-auto=update`/`create`/`create-drop` outside tests (bypasses migrations; `validate` or `none` is the safe value), Exposed `SchemaUtils.createMissingTablesAndColumns` at startup.
**Evidence to cite:** Model file:line versus migration file:line, or the `create_all`/`synchronize` call site.
**Scanner leads:** none — manual.
**Common false positives:** `create_all` used only in tests or a local dev script.

### DATA-11
**How to check (Python):** A DB write followed by `send_mail`, `celery_task.delay()`, `stripe.*` call or webhook POST inside or after `transaction.atomic` — use of `transaction.on_commit`, an outbox table, or a reconciliation job.
**How to check (JS/TS):** `await db.insert(...)` then `await queue.add(...)` with no outbox; payment API called before the order is committed; `$transaction` wrapping external calls.
**How to check (.NET):** `SaveChangesAsync()` followed by `IEmailSender`, `HttpClient`, `IPublishEndpoint.Publish`/`ISendEndpoint.Send` or a payment SDK call (or the reverse order), external calls inside `BeginTransaction`/`TransactionScope`, domain events dispatched before commit; use of an outbox (MassTransit transactional outbox, an outbox table written in the same `SaveChanges`) or a reconciliation job.
**How to check (Java/Kotlin):** `repository.save(...)` in a `@Transactional` method followed by `JavaMailSender.send`, `RestTemplate`/`WebClient` calls, `KafkaTemplate.send`/`RabbitTemplate.convertAndSend` or a payment SDK call before the commit (or after it with no retry), external calls held inside the transaction; plain `@EventListener` (runs before commit) vs `@TransactionalEventListener(phase = AFTER_COMMIT)`; use of an outbox (Spring Modulith event publication registry, an outbox table written in the same transaction, Debezium) or a reconciliation job.
**Evidence to cite:** The two operations' file:line and the failure window between them.
**Scanner leads:** none — manual.
**Common false positives:** Side effects that are naturally retried and idempotent, or reconciled by a scheduled job you can cite.

### DATA-12
**How to check (Python):** SQLAlchemy `sessionmaker` scope (one per request via dependency with `yield`), sessions stored globally, `pool_size`/`max_overflow` vs gunicorn workers × threads; Django `CONN_MAX_AGE` with async; async engines shared across event loops.
**How to check (JS/TS):** Prisma client instantiated per request or per hot-reload (the `globalThis` pattern), `pg.Pool` max vs serverless concurrency, missing pooler (PgBouncer, Prisma Accelerate, Supabase pooler) in serverless.
**How to check (.NET):** `AddDbContext` (scoped) vs a `DbContext` held in a singleton, `static` field or `BackgroundService` without `IServiceScopeFactory`/`IDbContextFactory<T>`; `AddDbContextPool`; `SqlConnection`/`NpgsqlConnection` not disposed (`using`); `Max Pool Size` in the connection string vs instance count; connection strings read from `ConnectionStrings` config (`GetConnectionString`, user secrets, Key Vault), not hard-coded in code or committed `appsettings*.json`.
**How to check (Java/Kotlin):** `EntityManager` injected with `@PersistenceContext` (a thread-safe proxy) vs one from `EntityManagerFactory.createEntityManager()` kept in a field or never closed; `Connection`/`ResultSet` not closed (try-with-resources, Kotlin `use {}`); Hikari `spring.datasource.hikari.maximum-pool-size` vs instance count and the database's `max_connections`, `leak-detection-threshold`; blocking JDBC in WebFlux or coroutines without `Dispatchers.IO`; `spring.datasource.url`/`password` from environment placeholders, not hard-coded in code or committed `application*.yml`.
**Evidence to cite:** Engine/client creation file:line and the worker/concurrency settings.
**Scanner leads:** none — manual.
**Common false positives:** Low-concurrency internal apps; poolers configured at the platform level (check config).

### DATA-13
**How to check (Python):** `is_deleted`/`deleted_at` flags applied inconsistently in queries; `on_delete=CASCADE` deleting audit data; GDPR export/erase endpoints or scripts; files in storage left behind after DB deletion.
**How to check (JS/TS):** Prisma `onDelete: Cascade`, soft-delete middleware, orphaned uploads, account deletion flows.
**How to check (.NET):** Soft delete via `HasQueryFilter(e => !e.IsDeleted)` and `IgnoreQueryFilters()`/Dapper SQL that ignores it; `OnDelete(DeleteBehavior.Cascade)` (EF Core's default for required relationships) removing audit rows; ASP.NET Core Identity `[PersonalData]` with download/delete personal-data flows; blobs left in storage after the row is deleted; PII retention jobs.
**How to check (Java/Kotlin):** Soft delete via Hibernate `@SoftDelete` or `@SQLDelete` with `@SQLRestriction`/`@Where`, and native queries or `JdbcTemplate` SQL that ignore it; `CascadeType.REMOVE`/`CascadeType.ALL`/`orphanRemoval = true` and `ON DELETE CASCADE` in migrations removing audit rows; personal-data export and erase flows; files left in storage after the row is deleted; PII retention `@Scheduled` jobs.
**Evidence to cite:** Model/relationship file:line and the query that ignores soft-delete or leaves orphans.
**Scanner leads:** none — manual.
**Common false positives:** Systems with no personal data and no erasure obligation — mark the privacy part `not_applicable` with reason.

### DATA-14
**How to check (Python):** Redis/`django.core.cache` keys set on read with no invalidation on write; denormalized counters updated outside transactions; Elasticsearch/Meilisearch sync via signals that fail silently; rebuild commands.
**How to check (JS/TS):** React Query/SWR cache invalidation after mutations, Next.js `revalidatePath`/`revalidateTag` missing after writes, `unstable_cache` keys, CDN caching of authenticated responses.
**How to check (.NET):** `IMemoryCache`/`IDistributedCache`/`HybridCache` entries set on read with no `Remove` on write, output caching without `EvictByTagAsync` after mutations, `[ResponseCache]`/`Cache-Control: public` on authenticated responses.
**How to check (Java/Kotlin):** Spring Cache `@Cacheable` without a matching `@CacheEvict`/`@CachePut` on write paths (self-invocation skips the cache proxy too), Caffeine/Redis TTLs, Hibernate second-level cache (`@Cache`) bypassed by `@Modifying` bulk updates or native SQL, `CacheControl.maxAge(...).cachePublic()` or `Cache-Control: public` on authenticated responses, search-index sync through `@EventListener`s that fail silently.
**Evidence to cite:** Write path file:line that does not invalidate, and the read path that serves stale data.
**Scanner leads:** none — manual.
**Common false positives:** TTL-based caches where staleness is acceptable by requirement.

### DATA-15
**How to check (Python):** Fixture files (`fixtures/*.json`, `*.sql`, `*.csv`, `seed.py`) with realistic emails, names, phone numbers; test settings pointing at shared DB hosts.
**How to check (JS/TS):** `prisma/seed.ts`, `__fixtures__`, recorded HTTP cassettes containing real data or tokens; test `.env` with staging URLs.
**How to check (.NET):** `HasData(...)` seed data in `OnModelCreating`, `SeedData.cs`/`DbInitializer.cs`, `*.sql` seed scripts, test `appsettings.*.json` or `launchSettings.json` pointing at shared database hosts.
**How to check (Java/Kotlin):** `src/main/resources/data.sql`/`import.sql` (run in production with `spring.sql.init.mode=always`), Flyway `R__seed*.sql` or Liquibase seed changesets without a `context: dev`, `CommandLineRunner` seeders, `src/test/resources` fixtures with realistic personal data, and `application-test.yml` pointing at shared database hosts.
**Evidence to cite:** File path and record type only; never reproduce personal data in the evidence text.
**Scanner leads:** Gitleaks (credentials inside dumps); mostly manual.
**Common false positives:** Faker-generated data, `example.com` addresses.
