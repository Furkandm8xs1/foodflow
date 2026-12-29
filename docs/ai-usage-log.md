# AI Usage Log — FoodFlow (Team 11)

This log records how AI tools were used under team direction during **Iteration 3**, **Iteration 2**, and **Iteration 1**: which tool was used, what we asked it for, what we kept, and what we changed or rejected and why. Every design decision, service boundary, diagram element, and line of Python/Java code was reviewed, understood, and verified by the team.

---

## Part 0 — Iteration 3 AI Usage Log (Python Microservices)

### Detailed Iteration 3 Entries

#### 1. Phase 1 — Catalog Service (`8001`) Python DCD, API Validation & D1.3 Glossary Update (Gemini — Mustafa Örnek)
- **Asked:** PlantUML syntax for representing Python 3.12+ types (`list[MenuItem]`, `dict[DayOfWeek, OpeningHours]`, `Restaurant | None`), `typing.Protocol` (`«interface»`), `@dataclass(frozen=True)`, and `@property` accessors in the Catalog Service Design Class Diagram (`i3-dcd-catalog.puml`), plus Markdown table formatting for updating the D1.3 Glossary with microservice ownership.
- **Kept:** Multi-package PlantUML layout matching the team's `i3-dcd-ordering-dal-api.puml` convention, canonical JSON payload examples for `GET /items/{itemId}` and `GET /restaurants/{id}/menu`, and the 46-term Glossary table with an explicit `Owning Service` column.
- **Changed / Rejected & Why:** Kept all domain rules (`BR-10` overnight `OpeningHours`, `F8` sequential item ID creation, live `BR-17` price/availability) inside plain Python domain classes (`Restaurant`, `OpeningHours`, `MenuItem`, `Money`) with zero FastAPI, Pydantic, or `sqlite3` imports. Rejected Java-style `get_*` / `set_*` methods in favor of `@property` and `@dataclass(frozen=True)`, and specified hand-written parameterised `sqlite3` in `CatalogDatabase` / `SqliteRestaurantRepository` (no ORM, no `__dict__` or Pydantic persistence).

#### 2. Phase 1 & 2 — Delivery Service (`8003`): Python Design (DCD/DSD, API Validation) and Implementation with Tests (Claude — Ahmet Semih Orhan)
- **Asked:** (1) Teaching me the Iteration 2 Java courier code (`Courier`, `DeliveryFeeCalculator`, `CourierDispatcher`, `CourierController`) and the Python idioms needed for Iteration 3 (`@dataclass(frozen=True)`, `typing.Protocol`, type hints). (2) A first draft of the Delivery Service Python DCDs (domain model, domain service, DAL, API), the Pick Up & Deliver DSD, the Service-Down failure DSD, and a review of the Delivery section of `i3-api-contract.md`, in PlantUML. (3) After the design PR (#46) was merged: a first implementation of the Delivery service following those diagrams (`Courier`, `CourierDispatcher`, `DeliveryService`, sqlite3 repositories, `HttpxOrderingGateway`, thin FastAPI routes, composition root) and 56 pytest tests (domain with fake ports, DAL on a temporary SQLite file, gateway with `httpx.MockTransport`, API with `TestClient`).
- **Kept:** The business rules unchanged from Iteration 2 (`BR-12` fee, `BR-15` nearest online free courier with tie → lowest id then FIFO waiting queue, `BR-16` one job per courier) and the three-tier layout (`api → domain ← dal`) with domain-owned `Protocol` ports. Kept the design decisions: remote call before local write, atomic `assign_job` / `complete_job` (one SQLite transaction), "assign first, dequeue second" with stale-entry skipping, a new order never overtaking the waiting queue, best-effort queue sync after delivery (`200`, `nextAssignedOrderId: null`), and all error-to-HTTP mapping in one place (`ErrorMapper`).
- **Changed / Rejected & Why:**
  - Design: no business rule or class responsibility was changed from the Iteration 2 design. The API findings V1, V2 and V5 from our D3 review were accepted by the contract owner and now appear in `i3-api-contract.md`; the Delivery design matches the updated contract.
  - Code, after checking the merged `main` (Ordering, Catalog, contract): replaced the first draft's error codes (derived from class names) with the team-wide machine codes (`VALIDATION_ERROR`, `NOT_FOUND`, `CONFLICT`, `SERVICE_UNAVAILABLE`) and added a test for them; kept FastAPI `422` → `400 INVALID_REQUEST` as in Ordering.
  - Tests: the first fake courier repository returned the same object that the service had changed in memory, which hid the rule "an unsaved change is not stored" and made a test fail. Replaced it with a fake that hands out copies, like the real SQLite repository.
  - Deviations from the DCD, decided to follow team convention and the Dockerfile (`uvicorn ... --factory`): module-level `create_app()` / `make_clock()` instead of a `DeliveryAppFactory` class, `create_delivery_router()` instead of a `DeliveryRouter` class, and `ErrorMapper` / `RequestLogger` receive a logger. These will be recorded in the DCD change log in a follow-up PR.
  - Not verified yet: a live end-to-end run against the real Ordering service (its domain service was not merged when the code was written).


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

#### 6. Phase 4 — D1 Analysis Updates (Vision, Use Cases, Conceptual Domain Model), Ordering DCD/DSD Sync & Report Design Decisions (Gemini — Necip Toksöz)
- **Asked:** Updating the Iteration 2 analysis artifacts (`docs/analysis/vision.md`, `use-cases.md`, `domain-model.md`, and their PlantUML diagrams) with Iteration 3 change logs and `503` service-down extensions, auditing our Phase 1 Ordering DCD/DSD diagrams line-by-line against the final merged Python code (`models.py`, `ports.py`, `fee.py`, `service.py`, `gateways.py`), and structuring the Iteration 3 Design Decisions & Design Changes document (`docs/design/i3-design-decisions.md`) for D8 `I3-report.pdf`.
- **Kept:** Single-source PlantUML PNG links in Markdown (matching Ediz's `ssds-and-contracts.md`), bounded-context grouping in the conceptual Domain Model, explicit `503` no-half-save extensions in UC5/UC10/UC13, and exact class/method synchronization (`CartItemEntry`, `CartSummary`, `CatalogMenuSnapshot`, `AssignmentResult`, `OrderingUseCases`, `Decimal` + `quantize_money`).
- **Changed / Rejected & Why:** Kept the conceptual Domain Model strictly conceptual with zero operations, zero Python types, and zero software/API/gateway classes; relabeled out-of-scope `UC14`/`UC15` from `(I3)` to `(Future)` to match the Iteration 3 brief; verified every rendered PNG visually at 100% zoom to prevent text clipping.

#### 7. Phase 4 — Delivery Service (`8003`): D1 FURPS+ Update, Diagram-to-Code Sync & GRASP/SOLID Verification (Claude — Ahmet Semih Orhan)
- **Asked:** (1) Updating `docs/analysis/requirements.md` for the microservice architecture (FURPS+ non-functional requirements with a checkable verification for each, owning service per feature, change log). (2) Bringing the three Delivery DCDs (`api`, `dal`, `domain-model`) and `i3-dcd-delivery.md` in line with the implemented code of PR #53. (3) A GRASP/SOLID verification of the Delivery classes against the code (`docs/design/i3-grasp-solid-verification.md`).
- **Kept:** All business rules and feature/rule numbering (`F1–F18`, `BR-1..BR-18`) unchanged; the FURPS+ structure of Iteration 2 with every Java-specific requirement replaced by its microservice equivalent (per-service logs, `FOODFLOW_TIME`, SQLite per service, no half-save, timeouts, atomic writes); measured results for the Delivery service in the requirements (start-up 43 ms, median 4.8 ms per assignment request, exit status `1` on a damaged database); the list of 8 design-to-code deviations (module functions instead of `DeliveryRouter` / `DeliveryAppFactory` classes, loggers in `ErrorMapper` / `RequestLogger`, `default_code` error codes, `transaction()`, `_update_courier_row`, `close()`) recorded in the DCD change log and in Section 8.
- **Changed / Rejected & Why:**
  - Statements that the code or a run did not support were corrected before delivery: "`transaction()` is the only commit point" (`initialize()` commits its seeding itself), a claim that all tests had passed before the full suite was run on the merged `main`, a check of overnight opening hours that was only inherited from Iteration 2, and a wrong split of the 56 tests per file (the real split is 15 + 17 + 8 + 7 + 9).
  - Diagram problems found by looking at the rendered images and fixed: a long method signature split into lines was rendered in the wrong order, `--factory ... --port` in a note was drawn struck-through (PlantUML creole), and the API diagram had grown to 4590 px; it was reduced to 3917 px by wrapping notes and placing the DTOs in two rows. The DAL diagram stays wide (4512 px) but readable.
  - The verification document records four weak spots instead of hiding them: `DeliveryService` depends on the concrete `CourierDispatcher`; there is no atomicity across two services (Ordering can say `DELIVERED` while the local write fails); the "already assigned but still queued" repair branch has no dedicated test; the domain uses the standard `logging` module for two warnings.
  - The GRASP/SOLID reading covers Delivery only; Catalog and Ordering are reviewed by their owners (only the mechanical CI-style import checks were run for all three services).

#### 8. Phase 1–4 — D1 SSDs & Operation Contracts, HTTP Console Client, README & `Analysis-Design.pdf` (Claude — Ediz Sivrikaya)
- **Asked:** (1) Updating the five Iteration 2 SSDs and the operation contracts in `docs/analysis/ssds-and-contracts.md` for the three services (PR #47). (2) A first draft of the HTTP-only console client (`client/api_client.py`, `client/formatter.py`, `client/cli.py`) (PR #51). (3) Recording the demo script of the brief (steps 2–7) into `docs/sample-run.txt`, and rewriting `README.md` for Iteration 3 (PR #54). (4) Building `docs/Analysis-Design.pdf` from the analysis and design Markdown files and PlantUML sources. (5) Building the report.
- **Kept:**
  - Demo and README: the run was recorded with fresh databases and `FOODFLOW_TIME=2026-11-20T21:30`, including the Delivery-down refusal (order stays `PLACED`) and the full restart, with the log lines of the three services. README covers Python version, pip set-up, ports, `run.sh`, environment variables, client commands with their service and the demo script.
  - PDF: every diagram is rendered again from its `.puml` file, so the pictures always match the sources.
- **Changed / Rejected & Why:**
  - PDF: the rendered pages were checked by eye and three problems were fixed before delivery: two diagrams were cut at PlantUML's default 4096 px limit, wide diagrams on landscape pages left empty portrait pages behind them, and lists right after a paragraph were merged into one line. The build script was kept out of the repository because it is a one-off tool, not part of the system.
  - The AI never committed or pushed; every change was reviewed, committed and pushed by Ediz.

#### 9. Phase 4 — Cross-Service Contract Tests, Diagram-to-Code Synchronization, Design-to-Code Table & Java Cleanup (Gemini — Furkan Ali Çetin)
- **Asked:** Writing in-process cross-service contract tests (`tests/test_contracts.py`) wiring Ordering's and Delivery's real `httpx` gateways directly to live FastAPI apps, rendering and visually checking `i3-component-diagram.png`, `package-diagram.png`, and `i3-dcd-ordering-dal-api.png` for A4 readability, synchronizing `i3-dcd-ordering-dal-api.puml` and `dal-design.md` with the final module functions (`create_ordering_router`, `register_exception_handlers`, `create_app`), compiling the system-wide Design-to-Code traceability table (`docs/design/i3-design-to-code.md`), and removing legacy Iteration 2 Java artifacts (`src/`, `pom.xml`, root `Dockerfile`).
- **Kept:** `_ClientBridgeTransport` (`httpx.BaseTransport`) testing all three live service boundaries (`Ordering → Catalog`, `Ordering → Delivery`, `Delivery → Ordering`) without mocks or open TCP sockets (`123` passing tests with `-W error::ResourceWarning`), compact UML package layout for `package-diagram.png`, and direct top-level composition-root wiring in `services/ordering/main.py`.
- **Changed / Rejected & Why:** Replaced the initial horizontal `linetype ortho` `package-diagram.puml` after visual inspection showed unreadable shrunk labels on A4, removed the temporary `_PendingDomainService` fallback from `services/ordering/main.py` once `OrderingService` was merged, and replaced `OrderingRouter` / `OrderingAppFactory` class boxes in `i3-dcd-ordering-dal-api.puml` with the actual module functions used by `uvicorn --factory`.

#### 10. Phase 4 — Java-to-Python Porting Report Section, Catalog DCD/Test Traceability & GRASP/SOLID Verification (Gemini — Mustafa Örnek)
- **Asked:** Structuring the Iteration 3 Java-to-Python idiomatic porting comparison (`@dataclass(frozen=True)`, `@property`, `typing.Protocol`, `StrEnum`, `Decimal`, hand-written `sqlite3` transactions) and Catalog Service GRASP/SOLID verification (`docs/design/i3-pythonic-porting-and-catalog.md`) for D8 `I3-report.pdf`, plus auditing `i3-dcd-catalog.puml`, `i3-dcd-catalog.md`, and `docs/analysis/README.md` against the final merged codebase.
- **Kept:** Side-by-side Java 21 vs. Python 3.12+ idiom table grounded in concrete Catalog, Ordering, and Delivery classes, the 33-test Catalog rule-to-`pytest` matrix in `i3-dcd-catalog.md`, and exact helper method synchronization (`DomainError.default_code`, `CatalogDatabase.db_path`, `ErrorMapper.status_for`, `CatalogRouter.build_api_router`) in `i3-dcd-catalog.puml` / `.png`.
- **Changed / Rejected & Why:** Documented honest Catalog design trade-offs (eager aggregate loading of `opening_hours` and `menu_items` in `SqliteRestaurantRepository._load_restaurant`, and direct `CatalogService` injection in `CatalogRouter`) rather than claiming idealized abstractions, and updated stale Iteration 2 references in `docs/analysis/README.md` to match the final repository state.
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
