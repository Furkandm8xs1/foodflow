# Iteration 3 Design Decisions & Design Changes During Coding (Input for D8 `I3-report.pdf`)

> **Author:** Necip Toksöz (`@Necip-tksz1314`) — **Date:** 2026-12-28
> **Purpose:** Ready-to-integrate **Design Decisions (with Alternatives Considered)** and **Design Changes During Coding** sections for the final Iteration 3 Report (`I3-report.pdf`, Deliverable D8).

---

## 1. Key Design Decisions & Alternatives Considered (Iteration 3)

### Decision 1 — Database-per-Service with Independent `districts.json` Copies (Ordering & Delivery)
- **Context:** Both **Ordering (`8002`)** (for `BR-12` delivery fees: `15.00 + 7.00 × ceil(km)`) and **Delivery (`8003`)** (for `BR-15` nearest online courier selection) require symmetric inter-district road distances from `data/districts.json`.
- **Alternatives Considered:**
  1. *Alternative A — Shared SQLite Database File (Rejected):* Allowing Ordering and Delivery to read a common `.db` file breaks microservice data isolation, creates cross-service schema coupling, and violates the Iteration 3 database-per-service rule.
  2. *Alternative B — Fourth "Geography / Distance" Microservice (Rejected):* Introducing a 4th HTTP service for static 6-district reference data adds network hops, another failure point (`503` during fee calculation and dispatch), and extra deployment complexity for data that never mutates at runtime.
  3. *Alternative C — Seed Read-Only `districts.json` Independently into Both `ordering.db` and `delivery.db` (Chosen):* Each service seeds its own `districts` and `district_distances` tables once on startup via hand-written `sqlite3`.
- **Consequences:** Zero cross-service DB coupling, zero extra runtime HTTP calls for static distance lookups, and complete service autonomy when testing or running either service independently.

### Decision 2 — Validate-First → Remote HTTP Call → Local SQLite Commit (No-Half-Save on `503`)
- **Context:** In a distributed architecture without a single shared transaction, two cross-service mutations can fail midway if a downstream service is stopped: (a) `Ordering.accept_order` calling `Delivery POST /assignments`, and (b) `Delivery.pick_up / deliver` calling `Ordering POST /orders/{id}/picked-up` or `/delivered`.
- **Alternatives Considered:**
  1. *Alternative A — Commit Locally First, Then Notify Downstream (Rejected):* Saving `ACCEPTED` in `ordering.db` before calling Delivery leaves an accepted order that Delivery never queued or dispatched if Delivery is stopped (directly failing Demo Step 6 and violating `BR-15`).
  2. *Alternative B — Two-Phase Commit (2PC) or Asynchronous Message Broker (Rejected):* Heavyweight distributed transactions or broker infrastructure (RabbitMQ/Kafka) are out of scope for three synchronous FastAPI services and add unnecessary operational complexity.
  3. *Alternative C — Split Validation from Mutation (`validate_accept` → Remote HTTP → `accept` & Commit) (Chosen):* `Order.validate_accept()` runs all local `BR-13`/`BR-14` checks in memory first so invalid requests (`400`/`409`) never hit Delivery. Only after Delivery returns `200` (`ASSIGNED` or `WAITING`) does `OrderingService` call `order.accept(...)` and `orders.save(order)`. Delivery follows the exact same pattern when calling Ordering on `pickup` and `deliver`.
- **Consequences:** Stopping Delivery (`8003`) during `accept` returns a clean `503 Service Unavailable` while keeping the order strictly `PLACED` in `ordering.db`. Once Delivery restarts, the owner simply retries `accept` cleanly with zero manual cleanup.

### Decision 3 — Reference-Only Persisted Cart + Live Catalog Lookup vs. Immutable `OrderLine` Snapshots (`BR-7` / `BR-17`)
- **Context:** `BR-17` requires owner menu edits (price changes, availability toggles) in **Catalog (`8001`)** to immediately affect open carts and future orders, whereas `BR-7` requires already placed orders in **Ordering (`8002`)** to stay permanently immutable.
- **Alternatives Considered:**
  1. *Alternative A — Cache Item Prices and Availability Inside `ordering.db` `cart_lines` (Rejected):* Would serve stale prices or permit checking out unavailable items whenever an owner edits a menu item in Catalog after the customer added it to their cart.
  2. *Alternative B — Reference-Only `CartItemEntry(item_id, quantity)` + Live Catalog Query + Checkout `OrderLine.snapshot_of(...)` (Chosen):* `ordering.db` persists only `(customer_id, item_id, quantity)` in `cart_lines`. Viewing the cart (`get_cart`) and placing an order (`place_order`) query Catalog synchronously via `CatalogGateway` to evaluate `BR-10` (open hours), `BR-17` (live price & availability), and `BR-11` (`minimumBasket`). At checkout, `OrderLine.snapshot_of` copies `(item_id, item_name, unit_price, quantity, line_total)` into immutable frozen dataclasses saved atomically alongside clearing the cart (`save_order_and_clear_cart`).
- **Consequences:** Single source of truth for live menus (`Catalog`), guaranteed historical immutability for placed orders (`Ordering`), and single-transaction checkout atomicity (`BR-7`, `BR-18`).

### Decision 4 — Structural `Protocol` Gateways + Bounded Retry Only on Idempotent `GET` Calls
- **Context:** Ordering communicates synchronously with Catalog (`GET`) and Delivery (`POST`), while its pure Python domain must remain free of `httpx`, `fastapi`, `pydantic`, and `sqlite3` imports and remain fast to unit-test without running HTTP servers.
- **Alternatives Considered:**
  1. *Alternative A — Call `httpx` Directly Inside `OrderingService` and Retry All Failures Uniformly (Rejected):* Couples domain logic to network transport (violating SOLID DIP), slows unit tests, and retrying non-idempotent `POST /assignments` on timeout risks duplicate dispatch or `409 Conflict` errors if Delivery processed the first call.
  2. *Alternative B — Domain-Owned `CatalogGateway` / `DeliveryGateway` `Protocol`s + `Httpx*Gateway` Anti-Corruption Adapters with `GET`-Only Bounded Retry (Chosen):* `services/ordering/domain/ports.py` defines narrow `typing.Protocol` interfaces; `services/ordering/dal/gateways.py` isolates all `httpx` calls, `camelCase` JSON parsing, and error mapping (`400/404/409/503`). `HttpxCatalogGateway` retries idempotent `GET` calls up to 2 times (`0.1s`, `0.2s` backoff) on transport/`5xx` errors, whereas `HttpxDeliveryGateway` enforces a strict `3.0s` timeout with zero blind retries on `POST /assignments`.
- **Consequences:** Pure domain unit tests run in milliseconds using in-memory `FakeCatalogGateway` and `FakeDeliveryGateway` (covering `503` no-half-save), while `httpx.MockTransport` tests verify retry, timeout, and error-translation behavior deterministically.

---

## 2. Design Changes During Coding (`i3-design` → Final Code)

All service boundaries, business-rule homes, REST endpoints (`i3-api-contract.md`), and three-tier dependency rules stayed 100% faithful to our Phase 1 `i3-design` tag. The following small Pythonic refinements made during Phase 2–3 coding were synced back into the DCD/DSD diagrams in Phase 4:

| Component | Phase 1 Design (`i3-design`) | Final Code (`main`) | Reason |
|---|---|---|---|
| **Ordering Models** (`models.py`) | Separate `Money` frozen dataclass wrapper | `Decimal` + `quantize_money(value)` helper (`ROUND_HALF_UP`) | Matched `SqliteOrderRepository` and FastAPI DTOs cleanly with zero double-wrapping while keeping exact 2-decimal arithmetic (`BR-5`). |
| **Ordering Models** (`models.py`) | `CartLine` / `CartView` | `CartItemEntry` / `CartSummary` | Separated persisted item references (`CartItemEntry`) cleanly from live-priced read views (`CartLineView`, `CartSummary`). |
| **Ordering Gateways** (`models.py`, `ports.py`) | `CatalogRestaurantMenu`, `CourierAssignment`, `get_item(...)` | `CatalogMenuSnapshot`, `AssignmentResult`, `get_item_with_restaurant(...)` + `is_restaurant_open(...)` | Flattened `CatalogItemSnapshot`, unified snapshot naming, and exposed the `/open` endpoint on `CatalogGateway`. |
| **Ordering Service** (`ports.py`, `service.py`) | Direct router → `OrderingService` (`mark_order_ready/picked_up/delivered`) | `OrderingUseCases` `Protocol` implemented by `OrderingService` (`mark_ready`, `mark_picked_up`, `mark_delivered`) | Added explicit SOLID DIP boundary between FastAPI `routes.py` and `OrderingService` with concise Pythonic verb names. |
| **Ordering Aggregate** (`models.py`) | Private `_id` fields + 16-arg `Order.restore(...)` | `@dataclass Order` with `delivery_address: DeliveryAddress` | Allowed `SqliteOrderRepository` to reconstruct persisted `Order` objects cleanly without a boilerplate factory while all transitions still go through validated domain methods. |
| **Ordering & Delivery Composition Root** (`main.py`, `api/routes.py`) | `*AppFactory` / `*Router` classes | Module-level `create_app()` (`uvicorn --factory`) + `create_*_router()` functions | Followed idiomatic FastAPI + Docker `uvicorn ... --factory` conventions consistently across all three microservices. |
