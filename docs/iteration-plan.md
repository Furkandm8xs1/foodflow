# Iteration 3 Plan, Roles, Technical Contract, and Risk List (Team 11)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-26 (Furkan Ali Çetin):** Replaced the Iteration 2 Java monolith schedule with the Iteration 3 Python 3.12+ microservices plan (Catalog `8001`, Ordering `8002`, Delivery `8003`, HTTP Console Client). Locked hand-written `sqlite3` database-per-service persistence, Docker Compose + `run.sh` startup, target directory ownership, design-first Git milestones (`i3-design` before service code), and microservice-specific risks. Iteration 2 remains preserved intact at Git tag `iteration-2` (`1ee356c`).

---

## 1. Iteration 3 Goal & Locked Technical Decisions

FoodFlow Iteration 3 ports the complete Iteration 2 system (**same actors, F1–F18 features, BR-1..BR-18 business rules, and `data/*.json` seed files**) from Java to **Python 3.12+** and decomposes it into **three independent FastAPI microservices** plus a thin **HTTP Console Client**.

### Locked Team Decisions (Agreed 26 Dec 2026)
1. **Runtime & Language:** Python **3.12+** with full type hints, dataclasses, `Enum`, `Protocol`, `@property`, and `Decimal` money arithmetic.
2. **Persistence (No ORM):** Hand-written **`sqlite3`** (standard library) with **parameterised SQL** — **one separate SQLite database file per service** (`catalog.db`, `ordering.db`, `delivery.db`). No ORM (`SQLAlchemy`, `SQLModel`, `Peewee`, etc.), no `pickle`, no `__dict__` dumps, and no Pydantic models stored as DB records.
3. **Orchestration & Startup:** **Docker Compose** (`docker-compose.yml` starting all three services with persistent SQLite storage — optional bonus) **plus** a local `run.sh` fallback script.
4. **Optional Bonuses Targeted (+5% max):**
   - Docker Compose running all three services (`catalog`, `ordering`, `delivery`).
   - Bounded retry on idempotent `Ordering → Catalog` read calls (never blind retries on non-idempotent writes).
   - Cross-service contract test verifying `Ordering`'s gateway expectations against `Catalog`/`Delivery` responses.
5. **Reference & History Safety:** Iteration 2 Java code is permanently frozen at Git tag **`iteration-2`** (`1ee356c`). During porting, `services/` and `client/` live cleanly at the repository root alongside `data/` and `docs/` with zero path collision; once all Python services and tests pass in Phase 3, legacy Java files (`src/`, `pom.xml`) are removed and `.github/workflows/ci.yml` switches from Maven to `pytest`.
6. **Design-First Gate:** **No Python service code (`services/`, `client/`) may be merged into `main` until Phase 1 design artifacts (`D2–D5`) are committed under `docs/` and tagged `i3-design`.**

---

## 2. Equal 5-Member Ownership (Team 11)

Each member carries forward their Iteration 2 domain expertise into an isolated microservice/component slice, owning Design, Implementation, `pytest` Tests, and Analysis/Report updates, with mandatory peer-reviewed Pull Requests from every member.

| Member | Iteration 3 Role | Phase 1 — Design (`docs/`, before code) | Phase 2–3 — Implementation & `pytest` | Phase 4 — Analysis, Docs & Delivery |
|---|---|---|---|---|
| **Mustafa Örnek** (`@mstfornek`) | **Catalog Service (`8001`) Lead** | **D3** Catalog API validation; **D4** Catalog Python DCD (`Restaurant`, `OpeningHours`, `MenuItem`, `RestaurantRepository`). | Owns `services/catalog/`: domain (`BR-10` incl. overnight hours, `F8`, `BR-17` live price/availability, owner PIN), hand-written `sqlite3` DAL (`restaurants.json` seed → `catalog.db`), thin FastAPI `api/`, `Clock` & `logs/catalog.log`; pytest suite (domain `BR-10/F8/BR-17`, DAL round-trip, `TestClient` API). | **D1** Glossary update + change log; Report section on Catalog & Pythonic porting. |
| **Necip Toksöz** (`@Necip-tksz1314`) | **Ordering (`8002`) Domain & Cross-Service Lead** | **D4** Ordering Python DCD (`Customer`, `Cart`, `Order`, `OrderStatus`, `DeliveryFeeCalculator`, `CatalogGateway`, `DeliveryGateway`); **D5** *Place Order* & *Accept Order + Courier Assignment* DSDs; updated Order State Machine. | Owns `services/ordering/domain/` (`BR-1..9`, `BR-11`, `BR-12`, `BR-13/14`, `BR-17` snapshot, `OrderNumberGenerator`) + `CatalogGateway` & `DeliveryGateway` (`Protocol` + `httpx` clients with timeout, bounded GET retry, no-half-save on `503`); Ordering domain tests + **fake gateway domain tests**. | **D1** Vision, Use Cases & Domain Model updates + change logs; Report design decisions. |
| **Semih** (`@semihahmetorhan`) | **Delivery Service (`8003`) Lead** | **D3** Delivery API validation; **D4** Delivery Python DCD (`Courier`, `CourierDispatcher`, `WaitingQueue`, `OrderingGateway`); **D5** *Pick Up & Deliver* DSD + **Service-Down Failure DSD**. | Owns `services/delivery/`: domain (`BR-15` nearest courier + FIFO waiting queue, `BR-16` single job, pick-up/deliver), hand-written `sqlite3` DAL (own `districts`/`couriers` seed → `delivery.db`), `OrderingGateway` `httpx` client, thin FastAPI `api/`, `Clock` & `logs/delivery.log`; Delivery domain, DAL round-trip, fake gateway & `TestClient` API tests. | **D1** FURPS+ (`requirements.md`) microservice NFRs + change log; GRASP/SOLID verification across DCDs & code. |
| **Furkan Ali Çetin** (`@Furkandm8xs1`) | **Ordering DAL/API, Infrastructure & Service Architecture Lead** | **D2** Service Decomposition (`i3-service-decomposition.md` + `i3-component-diagram.puml`); **D3** Frozen API Contract (`i3-api-contract.md`); Dev & Folder Contract (`i3-python-dev-guide.md`); updated Package/Component Diagram. | Owns Python repo scaffolding (`pyproject.toml`, `.gitignore`, Python `ci.yml`, shared `Clock`/logging patterns), `services/ordering/dal/` (hand-written `sqlite3` DAL + `districts.json` seed → `ordering.db`, `BR-18`), `services/ordering/api/` (thin FastAPI routers, Pydantic DTOs, `400/404/409/503`), `docker-compose.yml` + Dockerfiles + `run.sh` + contract test; Ordering DAL round-trip & `TestClient` API tests. | Remove legacy Java files (`src/`, `pom.xml`) after Phase 3 green; design-to-code traceability table & CI verification. |
| **Ediz Sivrikaya** (`@edizsivrikaya`) | **Console Client, E2E Demo, SSDs & Final Report Lead** | **D1** Updated SSDs & Operation Contracts (`ssds-and-contracts.md`); Console Client command-to-API mapping review. | Owns `client/`: HTTP-only Console Client (Customer / Owner / Courier role switching, zero business rules, friendly `400/404/409/503` errors); exports `/openapi.json` for all 3 services; runs & records full 7-step demo script (`FOODFLOW_TIME=2026-11-20T21:30`, stopped-Delivery refusal check, full restart persistence check). | Compile `Analysis-Design.pdf` (D1–D5 + state machine + package diagram), **D8** `I3-report.pdf` (≤10 pages), updated `README.md`, `docs/ai-usage-log.md`, `iteration-3` release packaging. |

---

## 3. Target Repository Layout & Folder Ownership (Zero Merge Conflicts)

Every teammate edits only their assigned directories during parallel implementation. Shared contracts live in `docs/design/` and are updated via small reviewed PRs.

```text
foodflow/
├── docs/
│   ├── iteration-plan.md                       # Team plan & ownership (Furkan)
│   ├── ai-usage-log.md                         # Team AI usage log (All; compiled by Ediz)
│   ├── analysis/                               # D1 updated I1–I2 analysis artifacts + change logs
│   ├── design/
│   │   ├── i3-service-decomposition.md         # D2 service boundaries & rationale (Furkan)
│   │   ├── i3-api-contract.md                  # D3 frozen API & SQLite contract (Furkan + All)
│   │   ├── openapi/                            # Exported catalog/ordering/delivery openapi.json (Ediz)
│   │   └── diagrams/                           # D2/D4/D5 PlantUML (.puml) & PNGs (All)
│   └── guides/
│       └── i3-python-dev-guide.md              # Folder, SQLite, Docker & Pythonic rules (Furkan)
├── data/                                       # Immutable I2 seed files (NEVER modified at runtime)
│   ├── restaurants.json
│   ├── couriers.json
│   └── districts.json
├── services/
│   ├── catalog/                                # Port 8001 — Owner: Mustafa
│   │   ├── api/                                # FastAPI routers, Pydantic DTOs, error handlers
│   │   ├── domain/                             # Pure Python domain + Repository Protocol
│   │   ├── dal/                                # Hand-written sqlite3 repositories + seed loader
│   │   ├── tests/                              # Domain, DAL round-trip & TestClient API tests
│   │   ├── main.py                             # Composition root (Clock, DB init, logging, FastAPI app)
│   │   └── Dockerfile
│   ├── ordering/                               # Port 8002 — Domain: Necip | DAL & API: Furkan
│   │   ├── api/                                # FastAPI routers & Pydantic DTOs (Furkan)
│   │   ├── domain/                             # Pure Python domain + Repo/Gateway Protocols (Necip)
│   │   ├── dal/                                # sqlite3 repos (Furkan) + httpx gateways (Necip)
│   │   ├── tests/                              # Domain + fake gateway (Necip) | DAL + API (Furkan)
│   │   ├── main.py                             # Composition root (Furkan)
│   │   └── Dockerfile
│   └── delivery/                               # Port 8003 — Owner: Semih
│       ├── api/                                # FastAPI routers, Pydantic DTOs, error handlers
│       ├── domain/                             # Pure Python domain + Repo/Gateway Protocols
│       ├── dal/                                # sqlite3 repos + httpx OrderingGateway + seed loader
│       ├── tests/                              # Domain, fake gateway, DAL round-trip & API tests
│       ├── main.py                             # Composition root
│       └── Dockerfile
├── client/                                     # HTTP-only Console Client — Owner: Ediz
│   ├── api_client.py                           # httpx calls to 8001 / 8002 / 8003
│   ├── cli.py                                  # Command parser, session state, friendly formatting
│   └── tests/                                  # Client command/error-handling tests
├── tests/                                      # Cross-service contract tests (Furkan)
├── pyproject.toml                              # Python 3.12+ config & dependencies (Furkan)
├── docker-compose.yml                          # Starts catalog, ordering, delivery (Furkan)
├── run.sh                                      # Local venv startup script fallback (Furkan)
└── README.md                                   # Setup, ports, Docker/run.sh, demo script (Ediz)
```

> **Runtime directories (gitignored):** `runtime/` (SQLite files: `runtime/catalog/catalog.db`, `runtime/ordering/ordering.db`, `runtime/delivery/delivery.db`) and `logs/` (`logs/catalog.log`, `logs/ordering.log`, `logs/delivery.log`).

---

## 4. Iteration 3 Timeline & Checkpoints (26 Dec – 29 Dec 2026)

| Phase & Window | Milestone & Activities | Evidence / Git Artifact | Owners |
|---|---|---|---|
| **Phase 0: Alignment & Contract**<br>Sat 26 Dec Evening | Freeze service decomposition (D2), full REST API contract (D3), SQLite schemas, folder map, and engineering standards; publish PR `docs/i3-plan` for team review. | Merged PR `docs/i3-plan` on `main` (`docs/` only, zero service code) | Furkan (author) + All 4 review |
| **Phase 1: Design (Before Code)**<br>Sun 27 Dec, by **14:00** | Complete and merge per-service Python DCDs (D4: Catalog, Ordering, Delivery), cross-service & failure DSDs (D5), and updated Order State Machine / Package diagrams in `docs/design/`. | All D2–D5 `.puml` + `.png` committed on `main`; **Git tag `i3-design`** created **before** any `services/` code PR | Mustafa, Necip, Semih, Furkan, Ediz |
| **Phase 2: Port First (No HTTP yet)**<br>Sun 27 Dec, by **23:59** | Merge Python scaffolding (`pyproject.toml`, `.gitignore`). Port I2 domain classes & rules to idiomatic Python per service + hand-written `sqlite3` DAL + domain, DAL round-trip, and fake-gateway `pytest` suites. | Reviewed PRs from all 5 members; pure domain & DAL `pytest` suites green | All 5 Members |
| **Phase 3: Split Second (FastAPI, Docker & Client)**<br>Mon 28 Dec, by **22:00** | Wrap each service in thin FastAPI routers + Pydantic DTOs; wire `httpx` gateways with timeouts & `503` rollback protection; build `client/` Console Client; add `docker-compose.yml` & `run.sh`; run `TestClient` API tests & contract test; export `/openapi.json`; run full 7-step demo (incl. stopped Delivery & restart persistence); remove legacy Java files (`src/`, `pom.xml`) and switch `.github/workflows/ci.yml` to `pytest`. | Demo script runs end-to-end; Python GitHub Actions CI green; reviewed PRs from every member | All 5 Members |
| **Phase 4: Analysis Update, Report & Delivery**<br>Tue 29 Dec, **17:00 freeze → 19:00 due** | Update all D1 analysis artifacts with change logs; verify 100% diagram-to-code sync; build `Analysis-Design.pdf` and `I3-report.pdf` (≤10 pages); finalize `README.md` and `docs/ai-usage-log.md`; rehearse full demo & Q&A so every member can explain all 3 services. | **Git tag `iteration-3`** on `main`; Classroom submission (repo URL + commit hash, `Analysis-Design.pdf`, `I3-report.pdf`, repo `.zip`); individual peer evaluation forms | Ediz (compile) + All 5 Members |
| **Final-Exam Period**<br>TBA on Classroom | 15-minute live demo + individual oral questions for every member on any part of analysis, design, and code. | Demo & individual Q&A | All 5 Members |

---

## 5. Top-6 Iteration 3 Risks & Mitigations

| # | Risk | Likelihood / Impact | Mitigation Strategy |
|---|---|---|---|
| **R1** | **Half-saved state when a downstream service is down** (e.g., Ordering saves `ACCEPTED` before Delivery fails on `POST /assignments`, or Delivery frees a courier before Ordering confirms `DELIVERED`). | High / Critical | Enforce **validate-first → call remote HTTP → commit local SQLite transaction last**. If `httpx` raises timeout/connection error or non-2xx, roll back / skip commit and return `503` (or propagate refusal). Verify explicitly in demo Step 6 and automated tests. |
| **R2** | **API JSON mismatch across 5 parallel developers** (e.g., `courier_id` vs `courierId`, float vs string money, mismatched status codes). | High / High | Freeze [`docs/design/i3-api-contract.md`](design/i3-api-contract.md) in Phase 0 before coding; enforce `camelCase` JSON keys, 2-decimal string money, standard `{"detail", "code"}` error envelope, and a cross-service contract test. |
| **R3** | **Accidental violation of Iteration 3 prohibitions** (shared SQLite file, ORM import, Pydantic model persisted directly, business rules inside FastAPI routers or Console Client). | Medium / Critical | Each service has its own isolated `DB_PATH` (`catalog.db`, `ordering.db`, `delivery.db`) and Docker volume/dir. PR checklist explicitly verifies: zero ORM imports, zero SQL/FastAPI/`httpx` imports inside `domain/`, zero rules in `api/` or `client/`. |
| **R4** | **Git history order penalty** (service code committed before D2–D5 design documents). | Medium / High | Enforce hard gate: only `docs/` PRs merge until **`i3-design`** tag is pushed on `main`. Feature branches for `services/` open PRs only after `i3-design`. |
| **R5** | **Time-dependent tests or demo failures (`BR-10` Friday 21:30 / overnight `11:00-02:00`)** if services read wall clock directly. | Medium / High | Every service reads `FOODFLOW_TIME` at startup into an injected `Clock` object (`Protocol`) passed into domain methods; `pytest` always injects a `FixedClock`. |
| **R6** | **Unupdated I1–I2 analysis/design docs or code drifting from DCDs/DSDs** near the 29 Dec deadline. | High / High | Assign explicit D1/D4/D5 owners per slice; any API/class signature change during Phase 2–3 must update its `.puml`/`.png` and `i3-api-contract.md` in the same PR; freeze code at 17:00 on 29 Dec to leave 2 full hours for PDF & consistency checks. |

---

## 6. Iteration 2 Retrospective Carried Forward

- **Keep:** Strict three-tier separation (`ui/api → domain ← dal`), domain-owned interfaces (SOLID DIP), deterministic clock injection, explicit field-by-field persistence mapping, and mandatory peer review on every PR.
- **Improve for Iteration 3:** Freeze the inter-service HTTP contract and exact folder ownership on Day 0 so 5 members can develop 3 services + client completely in parallel; move from multi-file JSON to per-service SQLite transactions to eliminate split-write windows inside a service; keep `docs/ai-usage-log.md` updated continuously in each PR rather than at the very end.
