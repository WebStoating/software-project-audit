# C4 diagrams

How to draw the C4 diagrams that `scripts/diagrams.py draw` validates and renders as Mermaid. You read the code and write a JSON model, and the script checks the model and writes the diagram. Every box and arrow must lead back to the code, because the diagrams are used to learn the system and to plan refactoring.

## Levels and what to ask the user

| Level | Scope | Shows | Ask the user first |
|---|---|---|---|
| `context` | Always the whole system; no `--scope` | People, the system, external systems | Nothing |
| `container` | One system | Deployables and data stores inside it, plus the people and external systems they talk to | Which system, if there is more than one |
| `component` | One container | Modules inside it, plus the containers, people and external systems they use | Which container (offer the ones from the container diagram, or the deployables you found) |
| `code` | A folder, module or file the user names | Classes, functions and modules in that area, plus types outside it that they use | Where to look |

The context diagram needs no input. The other levels are drawn for the area the user chooses. Never pick an area for the user.

## Mapping code to C4

- **Person:** a human role that uses the system: an end user, an admin or an operator. Find roles in auth checks, admin routes and CLI tools.
- **System:** the software being drawn, as a whole. External systems are the third-party services it calls (payment, email, LLM APIs, OAuth providers). Find them in SDK imports, vendor hosts in HTTP clients, and env vars such as `STRIPE_*`.
- **Container:** a separately deployed or run unit. Examples:
  - **Python:** a Django/FastAPI/Flask app, a Celery worker, a scheduled job, a CLI.
  - **JS/TS:** a Next.js app, an Express/Fastify server, a worker, a serverless function group, a browser SPA.
  - **.NET:** an ASP.NET Core app (`Sdk="Microsoft.NET.Sdk.Web"`), a Worker Service (`BackgroundService`), an Azure Functions app (`host.json`), a Blazor WebAssembly client, a console tool. A class library project is not a container: it runs inside the project that references it.
  - **Java and Kotlin:** a Spring Boot app (`@SpringBootApplication`, the `spring-boot-maven-plugin` or `org.springframework.boot` Gradle plugin, a Dockerfile `ENTRYPOINT ["java", "-jar", …]`), a worker that only consumes messages (`@KafkaListener`, `@RabbitListener`) or runs `@Scheduled` jobs, a Spring Batch job, a command-line tool (`CommandLineRunner`, picocli). A library module (a Maven module or Gradle subproject with no main class or Boot plugin) is not a container: it runs inside the app that depends on it.
  - **Data stores:** the database (`container_db`) and the queue or broker (`container_queue`) also count as containers.

  Evidence: Dockerfile `CMD`/`ENTRYPOINT`, compose services, `Procfile`, `package.json` `scripts.start`, `[project.scripts]`, the `.csproj` SDK and `Program.cs`, IaC.
- **Component:** a group of code behind one responsibility inside a container. Examples:
  - **Python:** a Django app, a FastAPI router with its services, a package.
  - **JS/TS:** a feature folder, a route group, a `lib/<vendor>.ts` client, a store or module.
  - **.NET:** a class library project (`<ProjectReference>`), a controller or minimal-API endpoint group (`MapGroup`), a service registered in `builder.Services`, a `DbContext` with its repositories, a typed `HttpClient`.
  - **Java and Kotlin:** a module (Maven `<module>` or Gradle `include(...)`) inside the app, a package by feature (`com.example.shop.orders`), a `@RestController` with the `@Service`s and `@Repository`s it injects, a `SecurityFilterChain` configuration, a message listener. Evidence for the relationships: the `@Bean`/`@Component` wiring (constructor injection) and one module's dependency on another (`<dependency>` on a sibling artifact, `implementation(project(":data"))`).

  Evidence: the package or folder, plus the entry file:line that wires it in (router registration, `INSTALLED_APPS`, imports, `builder.Services.Add*` and `app.Map*` in `Program.cs`).
- **Code:** `class`, `function` or `module` elements for the named area. Use `external` for a type the area depends on that lives elsewhere. Keep to what explains the design. Leave out every helper and getter. For .NET, `class` covers classes, records and structs, and an interface the area implements or injects (`IOrderRepository`) is a `class` element too; a namespace or project is a `module`. For Java and Kotlin, `class` covers classes, interfaces, records, enums, Kotlin `data class`es and `object`s; a package or build module is a `module`.
- **Relationships:** a call, a read, a write, a published message or a webhook. Label each with what it does ("charges card", "reads orders"), and give the protocol or library as `technology`. The evidence is the line that makes the call.

## Evidence and inferred elements

- Each `evidence` entry is a path relative to the project, optionally followed by `:LINE` or `:START-END`. The script rejects paths that don't exist, that point outside the project, or that point into `audit/`.
- If you confirmed an element or relationship in code, set `"inferred": false` and give at least one evidence entry.
- If you could not confirm it (it is documented but not found in code, or only implied by configuration), set `"inferred": true`. Cite the doc or config path when there is one. The diagram adds "(inferred)" to its label.
- READMEs and existing diagrams are hypotheses. An element they describe that you can't find in code is `inferred`, with the doc path as its evidence.

## Model format

Save the model at `audit/diagrams/model/<name>.json`:
- `<name>` is `context` for the context level;
- for the other levels it is `<level>-<slug>`, where `<slug>` is the scope in lower case with each run of other characters replaced by `-`;
- if the file is missing, `c4` prints the exact path it expects.

```json
{
  "level": "component",
  "scope": "API",
  "title": "API service: components",
  "elements": [
    {"id": "api", "kind": "container", "name": "API", "technology": "FastAPI",
     "evidence": ["src/api/main.py:8"], "inferred": false},
    {"id": "auth", "kind": "component", "name": "Auth", "technology": "FastAPI router",
     "description": "Login and sessions", "parent": "api",
     "evidence": ["src/api/auth/router.py:12"], "inferred": false},
    {"id": "db", "kind": "container_db", "name": "Postgres",
     "evidence": ["docker-compose.yml:20"], "inferred": false},
    {"id": "idp", "kind": "system", "name": "Identity provider", "external": true,
     "evidence": ["docs/architecture.md"], "inferred": true}
  ],
  "relationships": [
    {"from": "auth", "to": "db", "label": "reads users", "technology": "SQLAlchemy",
     "evidence": ["src/api/auth/service.py:40"], "inferred": false},
    {"from": "auth", "to": "idp", "label": "verifies tokens", "evidence": [], "inferred": true}
  ]
}
```

- `id`: a letter followed by letters, digits or `_`, and unique within the model.
- `kind` per level:
  - context: `person`, `system`;
  - container: `person`, `system`, `container`, `container_db`, `container_queue`;
  - component: the container kinds plus `component`, `component_db`;
  - code: `class`, `function`, `module`, `external`.
- `external: true` marks something outside the system being drawn.
- `parent` puts an element inside a `system` or `container`. That parent is drawn as a boundary around its children, so a relationship can't start or end at it: connect to one of its children instead. Its description and technology are not shown.
- The schema is `assets/c4-model.schema.json`.

## Commands

- `python3 <skill>/scripts/diagrams.py draw --project <project> --level context`
- `python3 <skill>/scripts/diagrams.py draw --project <project> --level container|component|code --scope "<area the user chose>"`
- `python3 <skill>/scripts/diagrams.py list --project <project>` lists the models and which are drawn.
- `python3 <skill>/scripts/diagrams.py check --project <project>` checks every model, and that every diagram still matches its model.

The exit codes of `draw`:
- **0:** the diagram was written to `audit/diagrams/c4-<name>.md`.
- **1:** the model has errors, printed one per line, and nothing was written. Fix the model, not the evidence rules.
- **2:** a usage problem, such as a missing scope, a missing or unreadable model, or a symbolic link.

Never edit `c4-*.md` by hand. `check` compares each one with its model and reports any edit as stale.
