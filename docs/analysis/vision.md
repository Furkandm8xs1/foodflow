# Vision and Scope — Iteration 3 (D1.1)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-28 (Necip Toksöz):** Updated Vision and Scope from the Iteration 2 Java three-tier console monolith (`data/state/*.json`, `logs/foodflow.log`, `--time`) to the Iteration 3 **Python 3.12+ microservice architecture**: three independent FastAPI services (**Catalog `8001`**, **Ordering `8002`**, **Delivery `8003`**), database-per-service hand-written `sqlite3` persistence (`catalog.db`, `ordering.db`, `delivery.db`), a thin stateless HTTP Console Client (`client/`), `FOODFLOW_TIME` virtual clock, per-service audit logs (`logs/catalog.log`, `logs/ordering.log`, `logs/delivery.log`), Docker Compose / `run.sh` deployment, and `503` service-down resilience with zero half-saved state. All three actors, features (`F1–F18`), and business rules (`BR-1..BR-18`) remain unchanged.
> - **Iteration 2:** Extended Iteration 1 into a three-actor (`Customer`, `Restaurant Owner`, `Courier`) three-tier Java console monolith with persistent state.

---

## 1. Problem Statement
Ordering food from local restaurants often forces customers to call restaurants individually or switch between disconnected apps with inconsistent menus, opaque delivery fees, and no visibility into order preparation or courier progress. Meanwhile, restaurant owners lack a unified way to publish real-time menu availability, enforce opening hours and minimum basket thresholds, and coordinate hand-offs to couriers, while couriers have to be dispatched manually without considering district distances or current workload.

**FoodFlow** solves this as a unified food-ordering and delivery platform where **customers** browse open restaurants and place orders with transparent distance-based fees, **restaurant owners** manage live menus and order preparation, and **couriers** go online to receive automatic nearest-courier dispatches and complete deliveries—delivered in Iteration 3 as three cleanly decoupled **Python 3.12+ microservices** backed by isolated SQLite databases and accessed through a stateless HTTP console client.

---

## 2. Stakeholders, Actors, and Goals

| Stakeholder / Actor | Type | Primary Goals in FoodFlow |
|---|---|---|
| **Customer** | Active Actor (I1–I3) | Register once; see which restaurants are currently open; browse accurate menus and availability; see honest distance-based delivery fees; place or cancel `PLACED` orders; track order status and assigned courier across service restarts. |
| **Restaurant Owner** | Active Actor (I2–I3) | Authenticate with restaurant ID and PIN; add menu items, update prices, and toggle item availability without affecting past orders; accept `PLACED` orders with a preparation time (`5–90` min), reject orders with a reason, and mark prepared orders `READY`. |
| **Courier** | Active Actor (I2–I3) | Authenticate with courier ID and PIN; switch online/offline when free; automatically receive the nearest accepted order (or oldest waiting order); pick up `READY` orders and deliver them accurately. |
| **Platform Operator** | Stakeholder | Run all three services reproducibly via Docker Compose or `run.sh`, keep `data/*.json` seed files immutable, inspect per-service logs (`logs/catalog.log`, `logs/ordering.log`, `logs/delivery.log`), and verify that a stopped downstream service never corrupts or half-saves another service's database. |
| **Course Staff** | Evaluator | Verify a design-first workflow (`i3-design` before service code), strict three-tier layering inside each service (`api → domain ← dal`), database-per-service hand-written `sqlite3` without ORMs, idiomatic Python 3.12+ domain design, `503` fault tolerance, `pytest` coverage (domain, DAL, fake-gateway, API, contract), and full team comprehension. |

---

## 3. Iteration 3 Scope

Iteration 3 preserves **100% of Iteration 2 functional scope** (`F1–F18`, `BR-1..BR-18`, same three actors and seed files) while porting the entire platform from Java to **Python 3.12+** and decomposing the monolith into **three independently runnable FastAPI microservices** plus a thin **HTTP Console Client**:

1. **Catalog Service (`8001`, `catalog.db`) — Restaurants, Opening Hours & Live Menu (`F2–F4`, `F8–F9`, `BR-10`, live `BR-17`):**
   - Owns restaurant data, owner PIN authentication (`POST /owners/login`), opening-hours checks including overnight intervals (`11:00–02:00`, `BR-10`), and live menu management (add item, update price, toggle availability, `BR-17`).
   - Seeds `catalog.db` once from read-only `data/restaurants.json` when the database is empty.
2. **Ordering Service (`8002`, `ordering.db`) — Customers, Carts, Fees & Order Lifecycle (`F1`, `F5–F7`, `F10–F11`, `F15–F16`, `BR-1..BR-9`, `BR-11..BR-14`, snapshot `BR-17`):**
   - Owns customer registration/login (`BR-4`, `BR-8`), persistent reference-only carts (`BR-1..BR-3`), distance-based delivery fee calculation (`15.00 TL + 7.00 TL × ceil(distanceKm)`, `BR-12`) using its own seeded copy of `data/districts.json`, immutable `OrderLine` snapshots (`BR-7`, `BR-17`), and the full `OrderStatus` state machine (`BR-13`, `BR-14`).
   - Queries Catalog (`8001`) synchronously via `CatalogGateway` (with bounded read-only `GET` retry) for live openness, prices, and availability, and calls Delivery (`8003`) via `DeliveryGateway` on `accept` **before** committing `ACCEPTED` to `ordering.db`.
3. **Delivery Service (`8003`, `delivery.db`) — Couriers, Nearest Dispatch & FIFO Waiting Queue (`F12–F14`, `F16`, `BR-15`, `BR-16`):**
   - Owns courier authentication (`POST /couriers/login`), online/offline availability, nearest-free-online-courier dispatch (tie-broken by lowest courier ID) using its own seeded copy of `data/districts.json`, single-active-job enforcement (`BR-16`), and the persisted FIFO waiting queue (`BR-15`).
   - Notifies Ordering (`8002`) synchronously via `OrderingGateway` on `pickup`, `deliver`, and FIFO auto-dispatch so local state in `delivery.db` is never mutated when Ordering refuses or is unavailable.
4. **Stateless HTTP Console Client (`client/`):**
   - Replaces the in-process console UI with a thin CLI that holds only session state (active role, logged-in ID/PIN), translates commands into `httpx` requests to ports `8001`, `8002`, and `8003`, formats receipts/tables, and prints friendly `400 / 404 / 409 / 503` refusals with **zero business rules and zero local storage**.
5. **Isolated SQLite Persistence, Deterministic Time & Fault Tolerance (`F17`, `F18`, `BR-18`):**
   - Every service uses hand-written parameterised `sqlite3` (no ORM, no cross-service database access), logs every request and refusal to its own file (`logs/catalog.log`, `logs/ordering.log`, `logs/delivery.log`), and reads `FOODFLOW_TIME=YYYY-MM-DDTHH:MM` via an injected `Clock` `Protocol`.
   - Stopping any downstream service (e.g., Delivery `8003` during `accept`) produces a clean `503 Service Unavailable` refusal without crashing callers or leaving half-saved state.

---

## 4. Out of Scope in Iteration 3 (Deferred to Future Versions)
- Online card/wallet payments (cash on delivery remains the sole payment method).
- Promotional codes, discounts, customer ratings/reviews (`UC14`, `UC15`), and push notifications.
- Automatic background timer transitions for order preparation (the restaurant owner explicitly marks orders `READY`).
- Graphical or web user interfaces (the Console Client remains the sole user interface).
- Asynchronous message brokers or event buses (inter-service communication is intentionally synchronous REST/HTTP with strict timeouts in Iteration 3).

---

## 5. Assumptions and Reference Data
- Reference data (`data/restaurants.json`, `data/districts.json`, `data/couriers.json`) is UTF-8 encoded, read-only, and never mutated at run time; each service seeds its own SQLite database (`runtime/catalog/catalog.db`, `runtime/ordering/ordering.db`, `runtime/delivery/delivery.db`) only when its tables are empty.
- Missing database files on first run trigger a clean seed initialization; corrupted/damaged SQLite files or tampered rows fail loudly with a clear error instead of starting partially (`BR-18`).
- System time defaults to the real clock and can be anchored across all three services via `FOODFLOW_TIME=YYYY-MM-DDTHH:MM` for deterministic demos and `pytest` suites.
