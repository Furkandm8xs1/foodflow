# Microservices & Three-Tier Package Architecture Rationale (D2 / Package Diagram)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-26 (Furkan Ali Çetin):** Updated the Iteration 2 single-process Java three-tier architecture (`foodflow.ui`, `foodflow.domain`, `foodflow.dal`) to the Iteration 3 Python 3.12+ microservices architecture (**Catalog `8001`**, **Ordering `8002`**, **Delivery `8003`**, and HTTP **Console Client**). Preserved the strict three-tier structure (`api → domain ← dal`) *inside every service*, replaced `ConsoleUI` direct controller calls with REST calls (`httpx`), introduced domain-owned `Protocol` gateways (`CatalogGateway`, `DeliveryGateway`, `OrderingGateway`) for cross-service SOLID DIP, and replaced JSON state files with isolated per-service `sqlite3` databases (`catalog.db`, `ordering.db`, `delivery.db`) orchestrated via Docker Compose and `run.sh`.

*Reference diagrams: [`diagrams/package-diagram.puml`](diagrams/package-diagram.puml) · [`diagrams/i3-component-diagram.puml`](diagrams/i3-component-diagram.puml)*  
*Service boundary & cohesion rationale: [`i3-service-decomposition.md`](i3-service-decomposition.md)*

---

## 1. Two-Level Architectural Structure

FoodFlow Iteration 3 combines **macro-level service decomposition** (three independent FastAPI processes plus a console client) with **micro-level three-tier layering** inside every service:

### 1.1 Macro Level — Four Processes
- **Catalog (`services/catalog`, port `8001`):** Owns restaurants, opening hours (`BR-10`), owner PINs, and live menu items (`F8`, `BR-17`). Leaf service with zero outbound HTTP calls.
- **Ordering (`services/ordering`, port `8002`):** Owns customers, carts, placed orders, immutable order-line snapshots (`BR-7`, `BR-17`), distance delivery fees (`BR-12`), and the `OrderStatus` state machine (`BR-13`, `BR-14`). Calls Catalog and Delivery synchronously via `httpx`.
- **Delivery (`services/delivery`, port `8003`):** Owns couriers, online/offline status, single active job enforcement (`BR-16`), nearest-courier dispatch and FIFO waiting queue (`BR-15`), and its own copy of district distances. Calls Ordering synchronously via `httpx`.
- **Console Client (`client/`):** Stateless CLI process holding only ephemeral active session state (role + logged-in ID). Contains **zero business rules** and **zero persistent storage**; sends HTTP requests to the appropriate service and prints formatted output or friendly `400/404/409/503` error messages (`BR-9`).

### 1.2 Micro Level — Three Tiers Inside Every Service
Every service enforces **`api → domain ← dal`** with strict module boundaries:

- **API Tier (`services/<name>/api/`):** Thin FastAPI routers (`routes.py`) and Pydantic request/response DTOs (`schemas.py`). Translates `camelCase` JSON payloads to domain inputs, calls a single domain service method, maps domain/gateway exceptions to HTTP status codes (`400`, `404`, `409`, `503`), and writes request/refusal logs (`logging`). **Zero business rules and zero SQL.**
- **Domain Tier (`services/<name>/domain/`):** Pure Python 3.12+ classes (`@dataclass(frozen=True)` value objects, `Enum` statuses, `@property` accessors, full type hints) implementing all business rules (`BR-1..BR-17`). Imports **no FastAPI, no Pydantic, no `sqlite3`, and no `httpx`**. Defines `typing.Protocol` interfaces (`ports.py`) for both its own repositories and any remote service gateways it calls.
- **DAL & Gateway Tier (`services/<name>/dal/`):** Concrete `sqlite3` repositories using hand-written parameterised SQL (no ORM, no `pickle`, no `__dict__` dumps) plus concrete `httpx` gateway clients with explicit timeouts. Each service writes exclusively to its own SQLite file (`catalog.db`, `ordering.db`, `delivery.db`) and never reads another service's database.

---

## 2. Dependency Inversion & SOLID Principles Across Services

```text
client (httpx) ──▶ api (FastAPI/Pydantic) ──▶ domain (Pure Python + Protocols) ◀── dal (sqlite3 + httpx gateways)
```

1. **SOLID — Dependency Inversion (DIP) & Interface Segregation (ISP):** Each service's `domain/ports.py` declares narrow `Protocol` interfaces (`RestaurantRepository`, `OrderRepository`, `CatalogGateway`, `DeliveryGateway`, `OrderingGateway`, `Clock`). Concrete `sqlite3` repositories and `httpx` gateways in `dal/` implement these protocols structurally. Domain tests run at full speed with in-memory fake repositories, fake gateways, and a `FixedClock` — zero HTTP servers, zero disk I/O, and zero wall-clock nondeterminism.
2. **SOLID — Single Responsibility (SRP) & GRASP — Information Expert:** Every business rule `BR-1..BR-18` lives in exactly one service and one domain class inside that service (`OpeningHours`/`Restaurant` in Catalog for `BR-10`; `Order` in Ordering for `BR-13/14`; `CourierDispatcher`/`Courier` in Delivery for `BR-15/16`). When another service needs that rule, it calls the owning service's API rather than duplicating logic.
3. **GRASP — Protected Variations:** Transport details (URLs, JSON casing, HTTP timeouts, GET retry policy) are hidden behind gateway `Protocol`s, and storage details (SQLite DDL, row-to-domain mapping) are hidden behind repository `Protocol`s.

---

## 3. Composition Root & Startup Wiring (`services/<name>/main.py`)

Each service has its own composition root `create_app()` inside `services/<name>/main.py` with zero global mutable domain state:
1. Reads environment variables (`FOODFLOW_TIME`, `DB_PATH`, `LOG_PATH`, `SEED_DATA_DIR`, downstream `*_URL`, `HTTP_TIMEOUT_SECONDS`).
2. Configures the service's dedicated file logger (`logs/<service>.log`).
3. Builds the `Clock` (anchored to `FOODFLOW_TIME` when set, otherwise system clock).
4. Initializes the service's private `sqlite3` schema (`CREATE TABLE IF NOT EXISTS ...`) and seeds reference rows from read-only `data/*.json` **only when empty** (`BR-18`).
5. Instantiates concrete repositories and `httpx` gateways, injects them into the domain service (`CatalogService`, `OrderingService`, `DeliveryService`), and mounts the FastAPI router with centralized exception-to-HTTP mapping.
