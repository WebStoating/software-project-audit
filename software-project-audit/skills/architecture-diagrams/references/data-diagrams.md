# Data diagrams

How to draw the data diagrams that `scripts/diagrams.py draw --level data` validates and renders. You read the code and write one JSON model of every data store the project uses, with its entities, fields and relationships. The script checks the model and writes, per store, a Mermaid diagram and a data dictionary. The schema comes from the source code only. Never connect to a database, and never run the project.

## Scope

- **All stores (default):** `--level data` with no `--scope`. The model is `audit/diagrams/model/data.json` and the diagram is `audit/diagrams/data.md`. Don't ask the user for an area.
- **One store:** only when the user names one, `--level data --scope "<store>"`. The model is `data-<slug>.json` and holds exactly that one store. `<slug>` is the scope in lower case with each run of other characters replaced by `-`.

## Finding the stores

Look in all of these, and treat each as a lead to confirm in the code that uses it:
- driver and ORM packages in the manifests (`requirements*.txt`, `pyproject.toml`, `package.json`, `*.csproj`, `pom.xml`, `build.gradle(.kts)`);
- connection settings: `ConnectionStrings` in `appsettings*.json`, `spring.datasource.*` and `spring.data.*`, `DATABASE_URL`, `REDIS_URL`, `MONGODB_URI`, `NEO4J_URI`, `ELASTICSEARCH_URL` in `.env.example`, settings modules and IaC. Cite the key, never its value;
- compose services and K8s manifests (`postgres`, `mssql`, `redis`, `mongo`, `neo4j`, `elasticsearch`, `cassandra` images);
- dependency-injection registration (`AddDbContext`, `AddStackExchangeRedisCache`, `IMongoClient`, `@EnableMongoRepositories`, Django `DATABASES`, `CACHES`).

A store configured but never used in code is still a store: mark it `inferred` and say so in its `description`.

## Store kinds and how each is drawn

| `kind` | Examples | Drawn as | Entities are |
|---|---|---|---|
| `relational` | SQL Server, PostgreSQL, MySQL, SQLite, Oracle | Mermaid `erDiagram` | tables and views |
| `document` | MongoDB, Cosmos DB, DynamoDB, Firestore | Mermaid `erDiagram` | collections; embedded sub-documents as their own entities, joined by a relationship with `"embedded": true` |
| `key_value` | Redis, Memcached, `IDistributedCache` | no diagram, a table of key patterns | key patterns such as `cart:{userId}`, with `redis_type` and `ttl` |
| `graph` | Neo4j, Neptune | Mermaid `flowchart` | node labels; relationship types are relationships and may carry `fields` (properties) |
| `search` | Elasticsearch, OpenSearch, Meilisearch | Mermaid `erDiagram` | indexes and their mapped fields |
| `wide_column` | Cassandra, ScyllaDB, Bigtable | Mermaid `erDiagram` | tables; mark partition and clustering keys in the field `description` |

A relationship between entities in different stores (a Mongo document holding a SQL id) is valid. It is listed under "Cross-store references", not drawn.

## Where each stack declares its schema

The data level covers every language the audit supports: Python, JavaScript and TypeScript, C# (.NET), Java and Kotlin.

- **Python:** Django `models.py` (fields, `Meta.constraints`, `Meta.indexes`, `ForeignKey(on_delete=…)`) and `*/migrations/`; SQLAlchemy models (`Column`, `mapped_column`, `relationship`, `ForeignKey`) and Alembic `versions/`; SQLModel `table=True` classes; Tortoise ORM `Model` classes (`fields.ForeignKeyField`, `Meta.unique_together`) and Aerich migrations; Peewee `Model` classes (`ForeignKeyField`, `Meta.indexes`) and playhouse migrations; raw `CREATE TABLE` SQL run through `psycopg`/`sqlite3`; MongoEngine, Beanie and ODMantic documents, Pydantic models passed to `pymongo`; `redis-py` calls (`set`/`setex`/`hset`/`expire`) for key patterns and TTLs; `neo4j` driver Cypher (`MERGE (:Label)`, `-[:TYPE]->`) and neomodel `StructuredNode`; `elasticsearch` index mappings.
- **JS/TS:** Prisma `prisma/schema.prisma` (`model`, `@id`, `@unique`, `@relation`) and `prisma/migrations/*/migration.sql`; TypeORM entities (`@Entity`, `@Column`, `@ManyToOne`) and migrations; Sequelize `define`/`init` and migrations; Drizzle `pgTable`/`mysqlTable` and `drizzle/` SQL; Knex migrations; raw SQL through `pg` and `mysql2` (the `CREATE TABLE` scripts it runs, or the tables its queries name, marked inferred); Supabase `supabase/migrations/*.sql` (tables, RLS policies) and generated `database.types.ts`; Mongoose `Schema` (sub-schemas are embedded entities, `ref` is a reference); Firestore through `firebase-admin` or the client SDK (`collection(...)`/`doc(...)` paths are document entities, fields from the TypeScript types or converters written to them, `firestore.rules` and `firestore.indexes.json`); `ioredis`/`node-redis` calls for key patterns and TTLs; `neo4j-driver` Cypher and Neo4j OGM; Elasticsearch client `indices.create` mappings.
- **.NET:** EF Core entities and `DbSet<T>`, `OnModelCreating` and `IEntityTypeConfiguration<T>` (`HasKey`, `HasIndex(...).IsUnique()`, `HasOne/WithMany`, `HasForeignKey`, `HasMaxLength`, `HasPrecision`, `HasColumnType`), `Migrations/*.cs` and `*ModelSnapshot.cs`; EF6 `DbContext`, `EntityTypeConfiguration<T>` and migrations; Dapper and ADO.NET (`SqlCommand`, `NpgsqlCommand`) with the SQL scripts or `.sqlproj` they rely on, the C# records they map rows to giving field types; LinqToDB `[Table]`/`[Column]`/`[PrimaryKey]`/`[Association]` attributes or `FluentMappingBuilder`, and LinqToDB migrations; LINQ to SQL `[Table]`/`[Column(IsPrimaryKey = true)]`/`[Association]` classes and `.dbml` files; FluentMigrator `[Migration]` classes and DbUp scripts; MongoDB.Driver `BsonClassMap` and `[BsonElement]`; StackExchange.Redis (`StringSet`, `HashSet`, `KeyExpire`) and `IDistributedCache` (`DistributedCacheEntryOptions`); Neo4j.Driver Cypher; the Cosmos SDK container and partition key; NEST/Elastic.Clients.Elasticsearch mappings.
- **Java/Kotlin:** JPA/Hibernate `@Entity`, `@Table`, `@Column`, `@Id`, `@ManyToOne`/`@OneToMany`/`@ManyToMany`, `@JoinColumn`, `@Embeddable`, with Spring Data JPA repositories showing which entities are used; Spring Data JDBC and Spring Data R2DBC `@Table`/`@Id`/`@MappedCollection` aggregates (R2DBC has no relationship mapping, so take relationships from the migrations); JdbcTemplate and plain JDBC (`java.sql`) with `schema.sql` or the migrations, the row mappers' classes giving field types; MyBatis mapper XML (`resultMap`, `association`, `collection`) and `@Select`/`@Insert` annotations, with the tables from the migrations; Flyway `db/migration/V*__*.sql` and Liquibase changelogs; jOOQ generated tables; Exposed `Table` objects; Spring Data MongoDB `@Document`, `@DBRef`, `@Indexed`; Spring Data Redis `@RedisHash`, `@TimeToLive` and `RedisTemplate` keys; Spring Data Neo4j `@Node`, `@Relationship`, `@RelationshipProperties`; Spring Data Elasticsearch `@Document` and `@Field`; Spring Data Cassandra `@Table`, `@PrimaryKeyColumn`.

**Which source wins:** migrations and SQL describe the deployed schema better than ORM annotations. When they disagree, model what the migrations say, and note the difference in the field's `description` ("entity says nullable; migration says NOT NULL"). A column type left to the ORM's defaults (a `string` property with no `HasMaxLength`) is cited at the property, and its `type` is the default the ORM uses, described as the default.

## Evidence and inferred items

The rules are the C4 ones (`references/c4-diagrams.md`):
- each `evidence` entry is a path relative to the project, optionally followed by `:LINE` or `:START-END`; paths outside the project, into `audit/`, or that don't exist are rejected;
- a store, entity or relationship you confirmed in code has `"inferred": false` and at least one evidence entry;
- anything you could not confirm (only in docs, only implied by configuration, guessed from naming) is `"inferred": true`. The diagram and tables add "(inferred)".

Fields may carry their own `evidence` (the property or migration line).

## Model format

```json
{
  "level": "data",
  "scope": null,
  "title": "Shop: data stores",
  "stores": [
    {"id": "sql", "name": "Shop DB", "kind": "relational", "technology": "SQL Server (EF Core)",
     "evidence": ["src/Shop.Data/ShopDbContext.cs:12"], "inferred": false},
    {"id": "cache", "name": "Cache", "kind": "key_value", "technology": "Redis (StackExchange.Redis)",
     "evidence": ["src/Shop.Api/Program.cs:40"], "inferred": false}
  ],
  "entities": [
    {"id": "customers", "store": "sql", "name": "Customers",
     "fields": [
       {"name": "Id", "type": "int", "keys": ["PK"], "nullable": false},
       {"name": "Email", "type": "nvarchar(256)", "keys": ["UK"], "nullable": false}
     ],
     "evidence": ["src/Shop.Data/Customer.cs:5"], "inferred": false},
    {"id": "orders", "store": "sql", "name": "Orders", "description": "Placed orders",
     "fields": [
       {"name": "Id", "type": "int", "keys": ["PK"], "nullable": false},
       {"name": "CustomerId", "type": "int", "keys": ["FK"], "nullable": false},
       {"name": "Total", "type": "decimal(18,2)", "nullable": false, "description": "Order total"}
     ],
     "evidence": ["src/Shop.Data/Order.cs:5", "src/Shop.Data/Migrations/20260101_Init.cs:30-55"],
     "inferred": false},
    {"id": "cart_key", "store": "cache", "name": "cart:{userId}", "redis_type": "hash", "ttl": "7d",
     "description": "Session cart", "fields": [], "evidence": ["src/Shop.Api/CartCache.cs:22"], "inferred": false}
  ],
  "relationships": [
    {"from": "customers", "to": "orders", "from_cardinality": "exactly_one", "to_cardinality": "zero_or_many",
     "label": "places", "evidence": ["src/Shop.Data/Configurations/OrderConfig.cs:14"], "inferred": false}
  ]
}
```

- `id`: a letter followed by letters, digits or `_`, unique across stores and entities.
- Store `kind`: `relational`, `document`, `key_value`, `graph`, `search` or `wide_column`.
- Entity: `store` names a store id. `redis_type` (`string`, `hash`, `list`, `set`, `zset`, `stream`, `json`) and `ttl` are only for `key_value` stores; `ttl: null` means the code sets no expiry (shown as "none"); leave `ttl` out when you could not determine it (shown as "unknown"). A key pattern's `fields` are its hash fields or JSON properties.
- Field: `name` and `type` are required, with the type written as the code declares it (`nvarchar(200)`, `ObjectId`, `timestamptz`). Optional: `keys` (any of `PK`, `FK`, `UK`), `nullable`, `default`, `description`, `evidence`.
- Relationship: `from` and `to` are entity ids. `from_cardinality` and `to_cardinality` are each `exactly_one`, `zero_or_one`, `zero_or_many` or `one_or_many`, read as "each `to` has `from_cardinality` `from`" and "each `from` has `to_cardinality` `to`". `fields` only inside one graph store; `embedded` only inside one document store. Key-value entities take no relationships.
- The schema is `assets/data-model.schema.json`.

## Commands

- `python3 <skill>/scripts/diagrams.py draw --project <project> --level data`
- `python3 <skill>/scripts/diagrams.py draw --project <project> --level data --scope "<store>"`
- `python3 <skill>/scripts/diagrams.py check --project <project>` checks every model, C4 and data, and that each diagram still matches its model.
- `python3 <skill>/scripts/diagrams.py list --project <project>` lists the models and which are drawn.

The exit codes of `draw`:
- **0:** the diagram was written to `audit/diagrams/data.md` or `data-<slug>.md`.
- **1:** the model has errors, printed one per line, and nothing was written. Fix the model, not the evidence rules.
- **2:** a usage problem, such as a scope with no letter or digit, a missing or unreadable model, or a symbolic link.

Never edit `data*.md` by hand. `check` compares each one with its model and reports any edit as stale.

## Never

- Never copy connection strings, passwords, keys, tokens or sample row values into a model, even as evidence text. Cite the file and line instead.
- Never invent tables, columns or relationships from naming conventions alone; mark what you could not confirm as `inferred`.
