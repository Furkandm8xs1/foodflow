# Ordering Service (`8002`) — Python Domain DCD, Cross-Service DSDs & Order State Machine (D4 / D5)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-27 (Necip Toksöz):** Extracted the Customer, Cart, Order, OrderStatus, OrderLine, and DeliveryFeeCalculator bounded context from the Iteration 2 Java monolith (`foodflow.domain` & `foodflow.domain.model`) into the standalone **Ordering Microservice (`services.ordering`, port `8002`)**.
>   - Replaced Java getters, `BigDecimal` boilerplate, and in-process `Restaurant`/`CourierDispatcher` references with idiomatic Python 3.12+ constructs: `@dataclass(frozen=True)` value objects (`Money`, `DeliveryAddress`, `CartLine`, `OrderLine`, `CatalogItemSnapshot`, `CatalogRestaurantMenu`, `CourierAssignment`, `CartView`), `StrEnum` for `OrderStatus`, `@property` read-only accessors, and structural `typing.Protocol` interfaces (`CatalogGateway`, `DeliveryGateway`, plus the repository ports aligned with `i3-dcd-ordering-dal-api.puml`).
>   - `Cart` now stores only `item_id` and `quantity` in `ordering.db` (never caching mutable Catalog prices); live availability, opening hours (`BR-10`), and prices (`BR-17`) are queried synchronously from Catalog (`8001`) via `CatalogGateway` with bounded read retries on `GET`.
>   - `Order` remains the sole Information Expert over `OrderStatus` (`BR-13`, `BR-14`) and splits accept validation (`validate_accept`) from mutation (`accept`) so `OrderingService` validates in memory, calls Delivery (`8003`) `POST /assignments`, and writes to `ordering.db` **only after** Delivery returns `200` — guaranteeing zero half-saved state on `503` (Demo Step 6).
>   - Removed in-process `CourierDispatcher` and `OwnerController` coupling: owner menu commands moved to Catalog (`8001`), courier assignment/waiting queue moved to Delivery (`8003`), and pickup/delivery transitions now arrive via Delivery → Ordering REST callbacks (`POST /orders/{id}/picked-up`, `/delivered`, `/assign-courier`).

---

## 1. Diagram Artifacts

| Deliverable | Description | Source (`.puml`) | Export (`.png`) |
|---|---|---|---|
| **D4** Ordering DCD — Part 1a | Domain models, frozen value objects, gateway snapshots, `Order` state machine & `DomainError` hierarchy | [`diagrams/i3-dcd-ordering-domain-model.puml`](diagrams/i3-dcd-ordering-domain-model.puml) | [`.png`](diagrams/i3-dcd-ordering-domain-model.png) |
| **D4** Ordering DCD — Part 1b | `OrderingService`, `DeliveryFeeCalculator`, domain `Protocol` ports (`CatalogGateway`, `DeliveryGateway`, repositories) & `Httpx*Gateway` adapters | [`diagrams/i3-dcd-ordering-domain-service.puml`](diagrams/i3-dcd-ordering-domain-service.puml) | [`.png`](diagrams/i3-dcd-ordering-domain-service.png) |
| **D4** Ordering DCD — Part 2 *(Furkan)* | Hand-written `sqlite3` DAL (`OrderingDatabase`, `Sqlite*Repository`), thin FastAPI `OrderingRouter`, `ErrorMapper` & Composition Root | [`diagrams/i3-dcd-ordering-dal-api.puml`](diagrams/i3-dcd-ordering-dal-api.puml) | — |
| **D5** Cross-Service DSD | *Add to Cart & Place Order* (`Ordering 8002 → Catalog 8001`, `BR-1..7`, `BR-10..12`, `BR-17`, `503` handling) | [`diagrams/i3-dsd-ordering-place-order.puml`](diagrams/i3-dsd-ordering-place-order.puml) | [`.png`](diagrams/i3-dsd-ordering-place-order.png) |
| **D5** Cross-Service & Failure DSD | *Accept Order & Courier Assignment* (`Ordering 8002 → Delivery 8003`, `ASSIGNED` / `WAITING` / **Delivery Down `503` no-half-save**) | [`diagrams/i3-dsd-ordering-accept-order.puml`](diagrams/i3-dsd-ordering-accept-order.puml) | [`.png`](diagrams/i3-dsd-ordering-accept-order.png) |
| **D1/D4** State Machine | Updated UML *Order State Machine* with REST triggers, microservice boundaries, `503` guard & terminal states | [`diagrams/i3-order-state-machine.puml`](diagrams/i3-order-state-machine.puml) | [`.png`](diagrams/i3-order-state-machine.png) |
| **D3** Frozen REST Contract | Ordering endpoints (Section 3 — 19 endpoints) | [`i3-api-contract.md`](i3-api-contract.md) | — |

---

## 2. Responsibilities & GRASP/SOLID Mapping Inside `services/ordering/`

Ordering owns **customers, carts, orders (with immutable `OrderLine` snapshots), order lifecycle state, and its own copy of `districts.json` distances** (`ordering.db`) and is the authoritative home for **`BR-1..BR-9`, `BR-11`, `BR-12`, `BR-13`, `BR-14`, the snapshot side of `BR-17`, and `BR-18` for its own data**:

| Module (Owner) | Classes / Protocols | Rules Owned | GRASP & SOLID Justification |
|---|---|---|---|
| `domain/errors.py` *(Necip)* | `DomainError`, `ValidationError`, `NotFoundError`, `ConflictError`, `ServiceUnavailableError` | Typed domain refusals (`BR-9`) | **SOLID SRP & Protected Variations:** Domain raises semantic errors without knowing HTTP status codes (`400/404/409/503`). |
| `domain/models.py` *(Necip)* | `Money`, `DeliveryAddress`, `Customer`, `Cart`, `CartLine`, `Order`, `OrderLine`, `OrderStatus` (`StrEnum`), `CatalogItemSnapshot`, `CatalogMenuItem`, `CatalogRestaurantMenu`, `CourierAssignment`, `CartView`, `CartLineView` | `BR-1..8`, `BR-13`, `BR-14`, `BR-17` (snapshot) | **GRASP Information Expert & Creator; SOLID SRP:** `Customer` validates e-mail (`BR-8`); `Cart` enforces single-restaurant (`BR-2`) and `1..20` quantity (`BR-1`, `BR-3`); `OrderLine.snapshot_of` copies live price/name (`BR-7`, `BR-17`); `Order` owns every state transition (`BR-13`, `BR-14`) with zero raw status setters. |
| `domain/fee.py` *(Necip)* | `DeliveryFeeCalculator` (`«Pure Fabrication»`) | `BR-12` (`15.00 + 7.00 × ceil(km)`) | **GRASP Pure Fabrication & SOLID OCP/DIP:** Isolates distance-based fee calculation from `Cart` and `Order`, depending only on `DistrictRepository`. |
| `domain/ports.py` *(Necip)* | `Clock`, `CustomerRepository`, `CartRepository`, `OrderRepository`, `DistrictRepository`, `CatalogGateway`, `DeliveryGateway` (`«interface»` `Protocol`) | — | **SOLID DIP & ISP; GRASP Protected Variations:** Domain defines narrow `Protocol` interfaces so `domain/` has zero imports from `fastapi`, `pydantic`, `sqlite3`, or `httpx`, and unit tests inject fakes. |
| `domain/service.py` *(Necip)* | `OrderingService` (`«Controller»`) | Use-case orchestration (`F1`, `F5–F7`, `F9–F11`, `F14`, `F16`) | **GRASP Controller & Low Coupling:** Coordinates repositories, `DeliveryFeeCalculator`, and cross-service gateways; enforces **validate → remote call → local commit** so `503` never half-saves `ordering.db`. |
| `dal/gateways.py` *(Necip)* | `HttpxCatalogGateway`, `HttpxDeliveryGateway` (`«Adapter»`) | Cross-service HTTP transport, timeouts (`3.0s`), bounded `GET` retry | **SOLID DIP & LSP; GRASP Indirection (Anti-Corruption Layer):** Isolates `httpx` and `camelCase` JSON parsing outside `domain/`; translates `httpx.TransportError`/timeouts/`5xx` into `ServiceUnavailableError`. |
| `dal/database.py`, `dal/repositories.py`, `api/*`, `main.py` *(Furkan)* | `OrderingDatabase`, `Sqlite*Repository`, `OrderingRouter`, `ErrorMapper`, `OrderingAppFactory` | `BR-18` (Ordering SQLite), `F18` (`logs/ordering.log`), thin HTTP layer | **GRASP Pure Fabrication & Composition Root (DI):** Hand-written parameterised `sqlite3` (no ORM) and thin FastAPI routers matching `i3-dcd-ordering-dal-api.puml`. |

> **Plan vocabulary → diagram names:** The iteration plan mentions `OrderNumberGenerator`; in the SQLite-backed Ordering Service (`BR-6`, `BR-18`), sequential order numbering starting at `1001` (`max(id) + 1`) is provided directly by `OrderRepository.next_order_id()` so order numbers survive restarts without a separate stateful counter. Likewise, `CatalogGateway` and `DeliveryGateway` are the domain `Protocol` ports in `domain/ports.py`, and `HttpxCatalogGateway` / `HttpxDeliveryGateway` are their `httpx` adapters in `dal/gateways.py`.

---

## 3. Key Design Decisions (Ordering Domain & Cross-Service)

### Decision 1 — Split `Order.validate_accept()` from `Order.accept()` for No-Half-Save Atomicity
- **Alternative A (Mutate & Save `ACCEPTED`, Then Call Delivery — Rejected):** If Delivery (`8003`) is stopped or times out, `ordering.db` is left with an `ACCEPTED` order that Delivery has never heard of (violates Demo Step 6 and Risk R1).
- **Alternative B (`validate_accept` in Memory → `DeliveryGateway.request_assignment` → `accept` & `orders.save` — Chosen):** All `BR-13`/`BR-14` guards (`PLACED`, restaurant ownership, `5..90` prep minutes) run locally first so invalid requests never hit Delivery; only when Delivery returns `200` (`ASSIGNED` or `WAITING`) does `OrderingService` transition the order to `ACCEPTED` and commit `ordering.db`. On `ServiceUnavailableError` (`503`), `ordering.db` stays completely untouched (`PLACED`).

### Decision 2 — Cart Persists References (`item_id`, `quantity`), Not Cached Catalog Prices (`BR-17`)
- **Alternative A (Store Price & Availability Inside `cart_lines` — Rejected):** When an owner updates a price or marks an item unavailable in Catalog (`8001`), Ordering's persisted cart would serve stale prices or allow unavailable items to check out.
- **Alternative B (Reference-Only Cart + Live Catalog Lookup at View/Checkout — Chosen):** `cart_lines` in `ordering.db` stores only `(customer_id, item_id, quantity)`. Viewing a cart (`GET /customers/{id}/cart`) or placing an order (`POST /customers/{id}/orders`) queries Catalog live via `CatalogGateway` (with bounded `GET` retries for transient errors), evaluates `BR-10`/`BR-11`/`BR-17`, and freezes immutable `OrderLine` snapshots at placement (`BR-7`).

### Decision 3 — Bounded Retry Only on Idempotent `CatalogGateway` `GET` Calls (Never on `POST /assignments`)
- **Alternative A (Retry All Outbound HTTP Calls Uniformly — Rejected):** Retrying `POST /assignments` on timeout could produce duplicate assignment attempts or conflict errors (`409`) if Delivery processed the first call before the response timed out.
- **Alternative B (Max 2 Retries with `0.1s` / `0.2s` Backoff on `CatalogGateway` `GET` Only — Chosen):** Read calls (`GET /items/{itemId}`, `GET /restaurants/{id}/menu`) are safely idempotent and benefit from short bounded retries (optional bonus); `HttpxDeliveryGateway.request_assignment` uses a strict `3.0s` timeout with zero blind retries and fails fast with `ServiceUnavailableError` (`503`).
