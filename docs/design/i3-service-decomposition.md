# Service Decomposition & Microservices Architecture (D2)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-26 (Furkan Ali Çetin):** Decomposed the Iteration 2 single-process Java monolith (`foodflow.ui`, `foodflow.domain`, `foodflow.dal`) into three independent Python/FastAPI microservices (**Catalog `8001`**, **Ordering `8002`**, **Delivery `8003`**) and a stateless HTTP **Console Client**. Replaced shared in-process repository calls with synchronous REST calls (`httpx` with explicit timeouts) behind domain-owned `Protocol` gateways (SOLID DIP), and replaced the shared `data/state/*.json` directory with one isolated hand-written `sqlite3` database per service.

*Reference diagram: [`diagrams/i3-component-diagram.puml`](diagrams/i3-component-diagram.puml)*

---

## 1. System Overview: Three Services and a Client

FoodFlow Iteration 3 preserves every actor (Customer, Restaurant Owner, Courier), feature (`F1–F18`), business rule (`BR-1..BR-18`), and seed data file (`data/restaurants.json`, `data/couriers.json`, `data/districts.json`) of Iteration 2, while restructuring the runtime into four processes:

| Service / Component (Port) | Data It Owns (Private Storage) | Rules It Owns (I1–I2) | Services It Calls (Sync REST / `httpx`) |
|---|---|---|---|
| **Catalog Service (`8001`)** | `catalog.db` (`sqlite3`): restaurants, opening hours, owner PINs, live menu items (seeded once from `data/restaurants.json` when DB is empty); `logs/catalog.log`. | **F2–F4** browse/filter/menu; **F8** manage menu (add item, price change, availability); **BR-10** open/closed check (incl. overnight hours via injected `Clock`); **BR-17** live menu availability & price authority; owner PIN authentication; **BR-18** own persistence. | **None** (leaf service — zero outbound service calls). |
| **Ordering Service (`8002`)** | `ordering.db` (`sqlite3`): customers, active carts & cart lines, placed/lifecycle orders & immutable order-line snapshots, order-number sequence, own copy of districts & road distances (seeded from `data/districts.json`); `logs/ordering.log`. | **F1, F5–F7, F9–F11, F15–F16** customer/cart/order workflows; **BR-1..BR-9** quantity/single-restaurant/address/totals/order numbers/snapshot/unique email/graceful refusal; **BR-11** minimum basket; **BR-12** distance delivery fee (`15 + 7 * ceil(km)`); **BR-13/BR-14** order state machine (`PLACED → ACCEPTED → READY → PICKED_UP → DELIVERED`, `REJECTED`, `CANCELLED`); **BR-17** price snapshot at checkout; **BR-18** own persistence. | **Catalog (`8001`)** — validate open status, item existence/availability, live prices & minimum basket when adding to cart, viewing cart, and placing orders.<br>**Delivery (`8003`)** — request courier assignment or FIFO queueing when an owner accepts an order (`BR-15`). |
| **Delivery Service (`8003`)** | `delivery.db` (`sqlite3`): couriers (PIN, online status, current district, active order job), active job metadata (`orderId`, `restaurantDistrict`, `customerDistrict`), FIFO waiting queue, own copy of districts & road distances (seeded from `data/couriers.json` & `data/districts.json`); `logs/delivery.log`. | **F12–F14, F16** courier login, online/offline, job inspection, pick-up & deliver; **BR-15** nearest online free courier selection (tie-break by courier ID) + FIFO waiting queue & auto-dispatch; **BR-16** at most one active job per courier, no going offline while busy, courier moves to customer district on delivery; **BR-18** own persistence. | **Ordering (`8002`)** — notify order status transitions on `pickup` (`READY → PICKED_UP`) and `deliver` (`PICKED_UP → DELIVERED`), and notify `assign-courier` when a FIFO waiting order is auto-dispatched to a newly free courier. |
| **Console Client** *(no port)* | **None** (holds only ephemeral CLI session context: active role, logged-in customer/restaurant/courier ID). | **None** (parses commands, invokes the appropriate service over HTTP, formats responses and friendly error messages). | **Catalog (`8001`)**, **Ordering (`8002`)**, **Delivery (`8003`)**. |

---

## 2. Internal Three-Tier Architecture Inside Every Service

Each of the three services maintains the same strict **three-tier architecture** introduced in Iteration 2:

```text
HTTP Request ──▶  api (FastAPI routers + Pydantic DTOs)
                       │
                       ▼
                  domain (Pure Python rules, dataclasses, Enums, Protocols)
                       ▲
                       │ implements (SOLID DIP)
                  dal (Hand-written sqlite3 repositories + httpx gateways)
```

1. **API Tier (`services/<name>/api/`):** Thin FastAPI routers and Pydantic request/response models only. Contains **zero business rules** and **zero SQL**. Parses HTTP requests, delegates to a single domain service/use-case method, and translates domain/gateway exceptions into HTTP status codes (`400`, `404`, `409`, `503`).
2. **Domain Tier (`services/<name>/domain/`):** Plain Python 3.12+ classes owning all business rules (GRASP Information Expert). Imports **no FastAPI, no Pydantic, no `sqlite3`, and no `httpx`**. Defines `Protocol` interfaces for its own repositories (e.g., `OrderRepository`) and for any remote service it calls (e.g., `CatalogGateway`, `DeliveryGateway`, `OrderingGateway`), enabling deterministic unit testing with in-memory fakes (**SOLID DIP**).
3. **DAL & Gateway Tier (`services/<name>/dal/`):**
   - **SQLite Repositories:** Hand-written parameterised SQL using Python's built-in `sqlite3` module (no ORM, no `pickle`, no `__dict__` dumps). Each service owns an exclusive `.db` file and seeds it from the immutable `data/*.json` reference files on first start when empty.
   - **HTTP Gateways:** Small `httpx` client classes implementing the domain's gateway `Protocol` with an explicit timeout (`HTTP_TIMEOUT_SECONDS`, default `3.0s`).

---

## 3. Cross-Service Calls, Failure Safety, Time & Logging

### 3.1 Synchronous Cross-Service Flows
- **Ordering → Catalog** (`GET /items/{itemId}`, `GET /restaurants/{id}/menu`, `GET /restaurants/{id}/open`): called on cart add, cart view (live price refresh per `BR-17`), and order placement (`BR-10`, `BR-11`, `BR-17`).
- **Ordering → Delivery** (`POST /assignments`): called during `acceptOrder` (`BR-15`).
- **Delivery → Ordering** (`POST /orders/{id}/picked-up`, `POST /orders/{id}/delivered`, `POST /orders/{id}/assign-courier`): called after Delivery checks `BR-16` / `BR-15` so Ordering remains the sole authority over `OrderStatus` (`BR-14`).

### 3.2 Failure Isolation (Never Crash, Never Half-Save)
Whenever a called service does not answer (connection refused, timeout, or `5xx`):
1. The caller validates its own invariants in memory **first**, **before** calling the remote service and **before** committing to its own SQLite database.
2. If the remote `httpx` call fails, the gateway raises `ServiceUnavailableError` and the local SQLite transaction is **not committed** (data remains unchanged).
3. The API tier logs the refusal and returns **`503 Service Unavailable`** with a clear human-readable message. For example, stopping **Delivery** and calling `accept` on a `PLACED` order returns `503` and leaves the order `PLACED` in `ordering.db`.

### 3.3 Deterministic Time (`FOODFLOW_TIME`) & Per-Service Logs
- Every service reads `FOODFLOW_TIME` (ISO-8601, e.g. `2026-11-20T21:30`) at startup to initialize an injected `Clock` object (defaulting to the system clock when unset). Domain logic and tests never call `datetime.now()` directly.
- Each service writes structured request and refusal records via Python's `logging` module to its own log file (`logs/catalog.log`, `logs/ordering.log`, `logs/delivery.log`), making three-process traces immediately inspectable.

---

## 4. Architectural Rationale — Why the Boundaries Sit Where They Do

The three service boundaries follow **domain cohesion, data ownership, and independent rates of change** rather than arbitrary technical layers (**GRASP High Cohesion & Low Coupling**):

1. **Cohesion inside each service (Information Expert per bounded context):**
   - **Catalog (`8001`)** groups everything that describes *what restaurants offer and when they are open*: menus, live prices, item availability (`BR-17`), opening hours (`BR-10`), and owner PINs (`F8`). Restaurant owners frequently update prices and availability without touching active orders or couriers. Making Catalog a leaf service with zero outbound HTTP calls keeps browsing fast, self-contained, and resilient even if Ordering or Delivery is temporarily down.
   - **Ordering (`8002`)** owns the complete transactional lifecycle of a customer purchase: customer identity, active shopping carts, order creation with immutable price snapshots (`BR-7`, `BR-17`), delivery fee calculation (`BR-12`), and the `OrderStatus` state machine (`BR-13`, `BR-14`). Every rule that governs order validity or status transitions lives in one place (`Order` inside Ordering), preventing conflicting state transitions across processes.
   - **Delivery (`8003`)** owns fleet logistics: courier authentication, online/offline availability, single-job enforcement (`BR-16`), current courier district tracking, nearest-courier matching (`BR-15`), and the FIFO waiting queue. Dispatch algorithms and courier locations change rapidly during operations and are cleanly decoupled from menu management and cart calculations.
2. **Low coupling between services (narrow contracts, zero shared storage):**
   - No service reads another service's SQLite file or tables. Interactions cross boundaries only at well-defined business events: checking live menu/openness during cart & checkout, requesting courier assignment on order acceptance, and reporting pick-up/delivery/auto-dispatch back to Ordering.
   - All cross-service dependencies are inverted behind narrow `Protocol` interfaces (`CatalogGateway`, `DeliveryGateway`, `OrderingGateway` — **SOLID DIP / ISP** & **GRASP Protected Variations**), insulating domain logic from HTTP transport details and allowing isolated unit testing with fakes.
3. **Why `districts.json` is replicated in Ordering and Delivery:**
   - Both **Ordering** (calculating `BR-12` delivery fees) and **Delivery** (calculating `BR-15` courier-to-restaurant distances) need the static district road-distance matrix. Replicating this small, read-only reference dataset into both `ordering.db` and `delivery.db` avoids introducing a chatty fourth "Geo Service" and eliminates a runtime dependency between Ordering and Delivery during checkout—preserving low coupling and high availability while strictly honoring database-per-service ownership.
