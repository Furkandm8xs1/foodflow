# Ordering Service (`8002`) — Python Domain DCD, Cross-Service DSDs & Order State Machine (D4 / D5)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-28 (Necip Toksöz — Phase 4 Code Sync):** Synchronized all Ordering DCDs (`i3-dcd-ordering-domain-model.puml`, `i3-dcd-ordering-domain-service.puml`), cross-service DSDs (`i3-dsd-ordering-place-order.puml`, `i3-dsd-ordering-accept-order.puml`), and the Order State Machine (`i3-order-state-machine.puml`) 100% with the final merged Python implementation (`services/ordering/domain/*`, `services/ordering/dal/gateways.py`), and documented every Phase 1 → Final Code refinement in Section 4 below for the Iteration 3 Report (`D8`).
> - **2026-12-27 (Necip Toksöz — Phase 1 Design):** Extracted the Customer, Cart, Order, OrderStatus, OrderLine, and DeliveryFeeCalculator bounded context from the Iteration 2 Java monolith (`foodflow.domain` & `foodflow.domain.model`) into the standalone **Ordering Microservice (`services.ordering`, port `8002`)**.
>   - Replaced Java getters, `BigDecimal` boilerplate, and in-process `Restaurant`/`CourierDispatcher` references with idiomatic Python 3.12+ constructs: `@dataclass(frozen=True)` value objects, `StrEnum` for `OrderStatus`, `@property` read-only accessors, exact 2-decimal `Decimal` money normalization (`quantize_money`), and structural `typing.Protocol` interfaces (`OrderingUseCases`, `CatalogGateway`, `DeliveryGateway`, and repository ports).
>   - `Cart` persists only `item_id` and `quantity` (`CartItemEntry`) in `ordering.db` (never caching mutable Catalog prices); live availability, opening hours (`BR-10`), and prices (`BR-17`) are queried synchronously from Catalog (`8001`) via `CatalogGateway` with bounded read retries on `GET`.
>   - `Order` remains the sole Information Expert over `OrderStatus` (`BR-13`, `BR-14`) and splits accept validation (`validate_accept`) from mutation (`accept`) so `OrderingService` validates in memory, calls Delivery (`8003`) `POST /assignments`, and writes to `ordering.db` **only after** Delivery returns `200` — guaranteeing zero half-saved state on `503` (Demo Step 6).

---

## 1. Diagram Artifacts

| Deliverable | Description | Source (`.puml`) | Export (`.png`) |
|---|---|---|---|
| **D4** Ordering DCD — Part 1a | Domain models, frozen value objects, gateway snapshots, `Order` state machine & `DomainError` hierarchy | [`diagrams/i3-dcd-ordering-domain-model.puml`](diagrams/i3-dcd-ordering-domain-model.puml) | [`.png`](diagrams/i3-dcd-ordering-domain-model.png) |
| **D4** Ordering DCD — Part 1b | `OrderingService` (`OrderingUseCases`), `DeliveryFeeCalculator`, domain `Protocol` ports (`CatalogGateway`, `DeliveryGateway`, repositories) & `Httpx*Gateway` adapters | [`diagrams/i3-dcd-ordering-domain-service.puml`](diagrams/i3-dcd-ordering-domain-service.puml) | [`.png`](diagrams/i3-dcd-ordering-domain-service.png) |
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
| `domain/errors.py` *(Necip)* | `DomainError`, `ValidationError`, `NotFoundError`, `ConflictError`, `ServiceUnavailableError` | Typed domain refusals (`BR-9`) | **SOLID SRP & Protected Variations:** Domain raises semantic errors carrying `(message, code)` without knowing HTTP status codes (`400/404/409/503`). |
| `domain/models.py` *(Necip)* | `quantize_money`, `DeliveryAddress`, `Customer`, `Cart`, `CartItemEntry`, `CartLineView`, `CartSummary`, `Order`, `OrderLine`, `OrderStatus` (`StrEnum`), `CatalogItemSnapshot`, `CatalogMenuItem`, `CatalogMenuSnapshot`, `AssignmentResult` | `BR-1..8`, `BR-13`, `BR-14`, `BR-17` (snapshot) | **GRASP Information Expert & Creator; SOLID SRP:** `Customer.create` validates e-mail (`BR-8`); `Cart` enforces single-restaurant (`BR-2`) and `1..20` quantity (`BR-1`, `BR-3`); `OrderLine.snapshot_of` freezes live price/name (`BR-7`, `BR-17`); `Order` owns every state transition (`BR-13`, `BR-14`). |
| `domain/fee.py` *(Necip)* | `DeliveryFeeCalculator` (`«Pure Fabrication»`) | `BR-12` (`15.00 + 7.00 × ceil(km)`) | **GRASP Pure Fabrication & SOLID OCP/DIP:** Isolates distance-based fee calculation from `Cart` and `Order`, depending only on `DistrictRepository`. |
| `domain/ports.py` *(Necip)* | `Clock`, `CustomerRepository`, `CartRepository`, `OrderRepository`, `DistrictRepository`, `CatalogGateway`, `DeliveryGateway`, `OrderingUseCases` (`«Protocol»`) | — | **SOLID DIP & ISP; GRASP Protected Variations:** Domain defines narrow `Protocol` interfaces so `domain/` has zero imports from `fastapi`, `pydantic`, `sqlite3`, or `httpx`, and unit tests inject fakes. |
| `domain/service.py` *(Necip)* | `OrderingService` (`«Controller»`, implements `OrderingUseCases`) | Use-case orchestration (`F1`, `F5–F7`, `F9–F11`, `F14`, `F16`) | **GRASP Controller & Low Coupling:** Coordinates repositories, `DeliveryFeeCalculator`, and cross-service gateways; enforces **validate → remote call → local commit** so `503` never half-saves `ordering.db`. |
| `dal/gateways.py` *(Necip)* | `HttpxCatalogGateway`, `HttpxDeliveryGateway` (`«Adapter»`) | Cross-service HTTP transport, timeouts (`3.0s`), bounded `GET` retry | **SOLID DIP & LSP; GRASP Indirection (Anti-Corruption Layer):** Isolates `httpx` and `camelCase` JSON parsing outside `domain/`; translates `httpx.HTTPError`/timeouts/`5xx` into `ServiceUnavailableError`. |
| `dal/database.py`, `dal/repositories.py`, `api/*`, `main.py` *(Furkan)* | `OrderingDatabase`, `Sqlite*Repository`, FastAPI routers/schemas, `create_app` | `BR-18` (Ordering SQLite), `F18` (`logs/ordering.log`), thin HTTP layer | **GRASP Pure Fabrication & Composition Root (DI):** Hand-written parameterised `sqlite3` (no ORM) and thin FastAPI routers matching `i3-dcd-ordering-dal-api.puml`. |

> **Plan vocabulary → final code:** The iteration plan mentions `OrderNumberGenerator`; in the SQLite-backed Ordering Service (`BR-6`, `BR-18`), sequential order numbering starting at `1001` (`max(id) + 1`) is provided directly by `OrderRepository.next_order_id()` so order numbers survive restarts without a separate stateful counter.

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
- **Alternative B (Max 2 Retries with `0.1s` / `0.2s` Backoff on `CatalogGateway` `GET` Only — Chosen):** Read calls (`GET /items/{itemId}`, `GET /restaurants/{id}/menu`, `GET /restaurants/{id}/open`) are safely idempotent and benefit from short bounded retries (optional bonus); `HttpxDeliveryGateway.request_assignment` uses a strict `3.0s` timeout with zero blind retries and fails fast with `ServiceUnavailableError` (`503`).

---

## 4. Design Changes During Coding (`i3-design` → Final Code)

During Phase 2 parallel integration between Ordering Domain (Necip) and Ordering DAL/API (Furkan), we kept all responsibilities, rules, and service boundaries identical while making a small set of Pythonic naming alignments with the shared persistence/API contract (`services/ordering/domain/models.py` & `ports.py`):

| Phase 1 Design (`i3-design`) | Final Code (`main`) | Reason for Alignment |
|---|---|---|
| `Money` wrapper dataclass | `Decimal` + `quantize_money(value)` helper | Matched Furkan's `SqliteOrderRepository` and FastAPI Pydantic DTOs directly, eliminating double wrapping/unwrapping while keeping exact 2-decimal `ROUND_HALF_UP` arithmetic (`BR-5`). |
| `CartLine` / `CartView` | `CartItemEntry` / `CartSummary` | Distinguished stored cart line references (`CartItemEntry`) cleanly from enriched live-priced read views (`CartLineView`, `CartSummary`) in `ports.py` and `routes.py`. |
| `CatalogRestaurantMenu` / `CourierAssignment` | `CatalogMenuSnapshot` / `AssignmentResult` | Aligned naming with `CatalogItemSnapshot` and Delivery's assignment response contract; flattened `CatalogItemSnapshot` fields to remove redundant nesting. |
| `CatalogGateway.get_item(...)` | `CatalogGateway.get_item_with_restaurant(...)` + `is_restaurant_open(...)` | Clarified that `GET /items/{itemId}` returns parent restaurant metadata (`open`, `minimumBasket`, `district`) alongside item fields, and exposed the open-status endpoint in the port. |
| `OrderingService.mark_order_ready / mark_order_picked_up / mark_order_delivered` | `OrderingUseCases` `Protocol` + `mark_ready / mark_picked_up / mark_delivered` | Introduced an explicit `OrderingUseCases` `Protocol` so FastAPI `routes.py` depends on an abstraction (SOLID DIP) with concise verb names. |
| `Order` private `_id` / `restore(...)` | `@dataclass Order` with `delivery_address: DeliveryAddress` | Python `@dataclass` fields let `SqliteOrderRepository` construct persisted `Order` aggregates directly without a redundant 16-argument `restore()` factory, while all mutations still pass through validated domain methods (`place`, `accept`, `reject`, `cancel`, `mark_ready`, `assign_courier`, `mark_picked_up`, `mark_delivered`). |
