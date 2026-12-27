# AI Usage Log — FoodFlow (Team 11)

This log records how AI tools were used under team direction during **Iteration 3**, **Iteration 2**, and **Iteration 1**: which tool was used, what we asked it for, what we kept, and what we changed or rejected and why. Every design decision, service boundary, diagram element, and line of Python/Java code was reviewed, understood, and verified by the team.

---

## Part 0 — Iteration 3 AI Usage Log (Python Microservices)

### Detailed Iteration 3 Entries

#### 1. Phase 1 — Catalog Service (`8001`) Python DCD, API Validation & D1.3 Glossary Update (Gemini — Mustafa Örnek)
- **Asked:** PlantUML syntax for representing Python 3.12+ types (`list[MenuItem]`, `dict[DayOfWeek, OpeningHours]`, `Restaurant | None`), `typing.Protocol` (`«interface»`), `@dataclass(frozen=True)`, and `@property` accessors in the Catalog Service Design Class Diagram (`i3-dcd-catalog.puml`), plus Markdown table formatting for updating the D1.3 Glossary with microservice ownership.
- **Kept:** Multi-package PlantUML layout matching the team's `i3-dcd-ordering-dal-api.puml` convention, canonical JSON payload examples for `GET /items/{itemId}` and `GET /restaurants/{id}/menu`, and the 46-term Glossary table with an explicit `Owning Service` column.
- **Changed / Rejected & Why:** Kept all domain rules (`BR-10` overnight `OpeningHours`, `F8` sequential item ID creation, live `BR-17` price/availability) inside plain Python domain classes (`Restaurant`, `OpeningHours`, `MenuItem`, `Money`) with zero FastAPI, Pydantic, or `sqlite3` imports. Rejected Java-style `get_*` / `set_*` methods in favor of `@property` and `@dataclass(frozen=True)`, and specified hand-written parameterised `sqlite3` in `CatalogDatabase` / `SqliteRestaurantRepository` (no ORM, no `__dict__` or Pydantic persistence).

#### 2. Phase 1 — Delivery Service (`8003`) Python DCD/DSD & API Validation (Claude — Ahmet Semih Orhan)
- **Asked:** Teaching me the Iteration 2 Java courier code (`Courier`, `DeliveryFeeCalculator`, `CourierDispatcher`, `CourierController`) and the Python idioms needed for Iteration 3 (`@dataclass(frozen=True)`, `typing.Protocol`, type hints). Then a first draft of the Delivery Service Python DCDs (domain model, domain service, DAL, API), the Pick Up & Deliver DSD, the Service-Down failure DSD, and a review of the Delivery section of `i3-api-contract.md`, all in PlantUML.
- **Kept:** All business rules unchanged from Iteration 2: `BR-12` fee (`15 + 7 × ceil(km)`), `BR-15` dispatch (nearest online free courier, tie → lowest id, otherwise FIFO waiting queue) and `BR-16` (one job per courier, only the assigned courier picks up/delivers, no going offline while busy). Kept the three-tier layout (`api → domain ← dal`) with ports (`Protocol`) owned by the domain, `DeliveryService` as controller, `CourierDispatcher` as Pure Fabrication, `OrderingGateway` as an adapter, and the rule that the remote Ordering call happens before any local write. Kept the 4-part DCD split and the two DSDs as drafted.
- **Changed / Rejected & Why:** No business rule or class responsibility was changed from the Iteration 2 design; the Python design is a direct translation of it. Nothing from the AI draft was rejected. The Delivery API findings (V1–V8 in `i3-dcd-delivery.md`) are proposals to the contract owner and were not applied to `i3-api-contract.md` by me.

#### 3. Phase 1 & 2 — Service Decomposition, Frozen API Contract, Infra Scaffolding & Ordering SQLite DAL/API (Gemini — Furkan Ali Çetin)
- **Asked:** Drafting the Iteration 3 plan (`docs/iteration-plan.md`), service decomposition (`D2`), frozen REST API contract (`D3`), Docker Compose + per-service `Dockerfile` + GitHub Actions Python CI layout, and implementing the Ordering service's hand-written `sqlite3` DAL (`database.py`, `repositories.py`), thin FastAPI API (`schemas.py`, `routes.py`), and `main.py` composition root.
- **Kept:** Database-per-service isolation (`catalog.db`, `ordering.db`, `delivery.db`), `camelCase` API DTOs separated from `snake_case` Python domain models, explicit `transaction()` connection lifecycle closing `sqlite3.Connection` on every call, `RequestValidationError → 400` mapping (adopting Semih's D3 review V1–V6), and strict zero-ORM/pure-domain CI checks.
- **Changed / Rejected & Why:** Rejected an initial single-PR scaffolding draft that pre-created teammate implementation files (`3000+` lines); trimmed the infra PR down to minimal directory structure, Dockerfiles, and CI (~330 lines) so each member owns their own service PRs cleanly, and kept `services/ordering/` scoped strictly to Ordering DAL, API, and shared ports without implementing Necip's domain rules (`service.py`, `fee.py`, `gateways.py`).

#### 4. Phase 2 & 3 — Catalog Service (`8001`) Python Port, Hand-Written `sqlite3` DAL, FastAPI Tier & `pytest` Suite (Gemini — Mustafa Örnek)
- **Asked:** Idiomatic Python 3.12+ patterns (`@dataclass(frozen=True)`, `StrEnum`, `@property`, `typing.Protocol`) for porting our Iteration 2 `OpeningHours`, `MenuItem`, and `Restaurant` classes, parameterised `sqlite3` upsert/query structure without ORMs, code readability review, and `pytest` / FastAPI `TestClient` boundary test cases for `BR-1`, `BR-10`, `F8`, `BR-17`, and `BR-18`.
- **Kept:** Frozen dataclasses for `Money` (2-decimal `ROUND_HALF_UP`) and `OpeningHours` (same-day and overnight carry-over checks), `CatalogDatabase` + `SqliteRestaurantRepository` seeding `data/restaurants.json` only when `catalog.db` is empty, `RequestValidationError → 400` (`INVALID_REQUEST`) error handling, and per-request/refusal logging to `logs/catalog.log`.
- **Changed / Rejected & Why:** Kept every class, attribute, and method signature 100% aligned with `i3-dcd-catalog.puml`; avoided ORM/Pydantic persistence and wrote explicit `?`-parameterised SQL with corruption detection (`DataAccessError` on damaged SQLite files or tampered rows); replaced verbose comprehensions with readable loops and added unchanged-state assertions across domain, DAL, and API tests.

#### 5. Phase 1 & 2–3 — Ordering Service (`8002`) Python Domain Design, Business Rules, Cross-Service Gateways & `pytest` Suite (Gemini — Necip Toksöz)
- **Asked:** PlantUML layout for the Ordering Python DCDs (`i3-dcd-ordering-domain-model`, `i3-dcd-ordering-domain-service`), cross-service DSDs (*Place Order*, *Accept Order + Delivery 503 Failure*), and updated *Order State Machine*; then idiomatic Python 3.12+ implementation of Ordering domain rules (`Customer`, `Cart`, `Order`, `OrderLine`, `DeliveryFeeCalculator`, `OrderingService`), `HttpxCatalogGateway` / `HttpxDeliveryGateway`, and fake-gateway / `MockTransport` `pytest` tests.
- **Kept:** Preserved every persistence dataclass field in `services/ordering/domain/models.py` for zero conflict with Furkan's `sqlite3` DAL and FastAPI API, split `Order.validate_accept()` from `Order.accept()` so `OrderingService.accept_order` never writes `ordering.db` when Delivery returns `503` (Demo Step 6), and added bounded read-only `GET` retries only on `HttpxCatalogGateway`.
- **Changed / Rejected & Why:** Kept business rules strictly inside plain Python domain classes with zero FastAPI, Pydantic, `sqlite3`, or `httpx` imports; isolated all remote HTTP transport and JSON error translation inside `services/ordering/dal/gateways.py`; rejected blind retries on `HttpxDeliveryGateway.request_assignment` (`POST /assignments`) to prevent duplicate dispatch attempts.

---

## Part 1 — Iteration 2 AI Usage Log

### Summary

| Tool | Used For | Not Used For |
|------|----------|--------------|
| Gemini | PlantUML syntax scaffolding for multi-part DCDs/DSDs; checking edge cases in overnight `OpeningHours` and `Clock` injection; Markdown/HTML layout for PDF exports | Deciding domain responsibilities, GRASP/SOLID trade-offs, or reverse-engineering diagrams after coding |
| GitHub Copilot | Boilerplate autocompletion in JUnit 5 test setup, Javadoc one-liners, and explicit `JsonObject` field getters/setters | Writing business rules automatically or generating reflection serialization |
| Claude | Reviewing three-tier dependency boundaries (`ui → domain ← dal`) and checkable FURPS+ wording | Choosing storage format or designing controller boundaries |

### Detailed Iteration 2 Entries

#### 1. Phase 1 — RAD, Numbered Use-Case Extensions & Checkable FURPS+ (Gemini & Claude)
- **Asked:** Formatting templates for fully dressed use cases (`Place Order`, `Process Order`, `Deliver Order`) with step-numbered extensions (`2a`, `3a`, `4b`, ...) and checkable FURPS+ test criteria covering `--time`, persistence, and logging.
- **Kept:** Markdown table structure and numbered extension layout matching the Iteration 1 instructor feedback.
- **Changed / Rejected & Why:** Replaced generic e-commerce wording (payment gateways, push notifications, timers) with exact FoodFlow Iteration 2 rules (`BR-10..BR-18`, cash-on-delivery only, manual `READY` transition, `15.00 + 7.00 * ceil(km)` fee formula). Rejected an AI suggestion to include a background thread for `prepMinutes` because the brief states time does not pass automatically for orders.

#### 2. Phase 2 — PlantUML DCD & DSD Syntax Before Coding (`i2-design`) (Gemini)
- **Asked:** PlantUML syntax (`skinparam`, `alt`/`loop`/`opt` frames, typed parameters, `set separator none`) to lay out our three-tier package architecture, split Domain/DAL/UI DCDs for 100% zoom readability, and draw typed DSDs prior to coding.
- **Kept:** PlantUML frame syntax and multi-part DCD organization (`Part 1`–`Part 8b`) so every attribute type and parameter signature is readable at 100% zoom.
- **Changed / Rejected & Why:** Designed all GRASP/SOLID allocations ourselves (`OrderLine` value snapshot vs. live `MenuItem` in `CartLine` for `BR-7`/`BR-17`; `CourierDispatcher` Pure Fabrication for `BR-15`). Rejected an AI draft that hid collection generic types (`- lines : List`) and added full UML parameter/return types on every operation.

#### 3. Phase 3 — Domain Model, Overnight Opening Hours & `Clock` Injection (Gemini & GitHub Copilot)
- **Asked:** Clean Java `java.time` patterns for evaluating overnight intervals (`11:00-02:00`) using an injected `java.time.Clock` without calling `LocalDateTime.now()` directly, code readability and simplification feedback, plus JUnit 5 boundary test ideas for `BR-10`, `BR-11`, and `BR-17`.
- **Kept:** Separating `isOpenOnSameDay(LocalTime)` and `isOpenCarryOverNextDay(LocalTime)` inside `OpeningHours` and checking `today` plus `today.minus(1)` in `Restaurant.isOpenAt(LocalDateTime)`.
- **Changed / Rejected & Why:** Replaced overly nested stream pipelines and verbose multi-tag Javadocs with straightforward `for` loops, concise single-line Javadocs, and targeted `// GRASP ...` / `// SOLID ...` comments to improve code readability and maintainability. Kept `CartLine` constructor and `changeQuantity` package-private so `BR-1` (`1..20`) cannot be bypassed outside `Cart`.

#### 4. Phase 3 — Hand-Written JSON DAL & Corrupted-State Validation (Gemini & GitHub Copilot)
- **Asked:** Atomic file replacement patterns in `java.nio.file.Files` (`ATOMIC_MOVE` with fallback) and explicit Gson `JsonObject` tree traversal without reflection serialization.
- **Kept:** `JsonFileStore` temp-file-plus-move write pattern and `JsonFieldReader` helper methods for strict missing/wrong-type detection (`BR-18`).
- **Changed / Rejected & Why:** Rejected any use of `gson.toJson(domainObject)` or `gson.fromJson(reader, Order.class)` (forbidden by Section 7). Wrote explicit field-by-field `*JsonMapper` classes (`OrderJsonMapper`, `RestaurantJsonMapper`, `CourierJsonMapper`, `CustomerJsonMapper`, `DistrictJsonMapper`) and local-collection staging in `load()` so corrupted JSON throws `DataAccessException` before mutating in-memory state.

#### 5. Phase 3 & 4 — Courier Dispatch, Multi-Role Console & Final Diagram Alignment (Gemini)
- **Asked:** Reviewing integration across parallel PRs (`OwnerController`, `CourierDispatcher`, `CourierController`, `CustomerController`, `ConsoleUI`), updating `.puml` diagrams where coding refinements occurred, and formatting HTML-to-PDF stylesheets for `RAD.pdf`, `Design.pdf`, and `I2-report.pdf`.
- **Kept:** `ActiveRole` prompt switching in `ConsoleUI`, `Order.reconstitute(...)` factory for restoring persisted orders without re-running cart rules, and print-CSS layout rules preventing table overflow in A4 PDF exports.
- **Changed / Rejected & Why:** Folded the separate `RestaurantOwner` wrapper class from `i2-design` directly into `Restaurant.verifyOwnerPin(String)` to avoid an anemic single-field class, updated `CourierDispatcher.dispatchNextWaitingTo` to dispatch queued orders even if the owner already marked them `READY`, updated the DCD/DSD `.puml` + `.png` files to match the final code 100%, and recorded every change in the Iteration 2 report.

---

## Part 2 — Iteration 1 AI Usage Log (Historical Record)

### Summary

| Tool | Used for | Not used for |
|------|----------|--------------|
| Gemini | Git/GitHub branch workflow help; structuring markdown documents; generating PlantUML syntax (use case, SSD, domain model); drafting the glossary | Design decisions in diagrams |
| GitHub Copilot | Editing the CI workflow (`.github/workflows/ci.yml`) | Application code, documents |
| Claude | Discussing the project scope; proposing the repository/file hierarchy | Final scope and diagram decisions |

### Entries

1. **Git/GitHub branch workflow (Gemini):** Asked how to organize branches, commits, and PRs; accepted branch-per-task workflow; simplified to our team size and CI setup.
2. **Documentation structure (Gemini):** Asked for vision, use-case, and glossary structure matching the handbook; kept numbered glossary layout; wrote definitions and BR references ourselves and rejected non-FoodFlow generic terms.
3. **PlantUML diagrams (Gemini):** Asked for PlantUML syntax for use cases, SSD, and domain model; kept syntax while fixing concepts, multiplicities, and names to match our glossary.
4. **Project scope discussion (Claude):** Discussed Iteration 1 folder organization; kept separate `docs/` and layered package layout while keeping scope decisions our own.
5. **CI workflow (GitHub Copilot):** Used for `.github/workflows/ci.yml` Java 21 + Maven test steps; verified passing builds on GitHub.
