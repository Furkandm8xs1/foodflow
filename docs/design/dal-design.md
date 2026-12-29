# Data Access Layer & Gateway Design — SQLite Per Service & `httpx` Gateways (D2 / D4 / D6)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-26 (Furkan Ali Çetin):** Migrated the Iteration 2 Java JSON-file DAL (`foodflow.dal` + `data/state/*.json`) to Python 3.12+ **hand-written `sqlite3` repositories** with **one isolated SQLite database per microservice** (`catalog.db`, `ordering.db`, `delivery.db`). Added concrete `httpx` cross-service gateway specifications (`HttpxCatalogGateway`, `HttpxDeliveryGateway`, `HttpxOrderingGateway`) behind domain-owned `Protocol` interfaces, atomic transaction rules preventing half-saves on `503` downstream failures, and explicit prohibition enforcement (no ORM, no Pydantic-as-DB, no `pickle`, no `__dict__`).
> - **2026-12-29 (Furkan Ali Çetin):** Synchronized Section 2 `Protocol` method signatures across Catalog, Ordering, and Delivery with the final `ports.py` implementations and updated Section 4 to reflect `with self._db.transaction() as conn:` deterministic connection closing.

*Owner: Furkan Ali Çetin — reviewed by Team 11 before the `i3-design` tag.*  
*Diagrams: [`diagrams/i3-component-diagram.puml`](diagrams/i3-component-diagram.puml) · [`diagrams/i3-dcd-ordering-dal-api.puml`](diagrams/i3-dcd-ordering-dal-api.puml) · [`diagrams/package-diagram.puml`](diagrams/package-diagram.puml)*

---

## 1. Persistence Isolation: One SQLite Database per Service

No service ever reads or writes another service's database file. Every SQL query is **hand-written and parameterised** (`?` placeholders) using Python's standard `sqlite3` module with `PRAGMA foreign_keys = ON`.

| Service | SQLite File (`DB_PATH`) | Read-Only Seed File(s) (`SEED_DATA_DIR`) | Tables Owned | Log File (`LOG_PATH`) |
|---|---|---|---|---|
| **Catalog (`8001`)** | `runtime/catalog/catalog.db` *(Docker: `/data/catalog.db`)* | `data/restaurants.json` | `restaurants`, `opening_hours`, `menu_items` | `logs/catalog.log` |
| **Ordering (`8002`)** | `runtime/ordering/ordering.db` *(Docker: `/data/ordering.db`)* | `data/districts.json` | `districts`, `district_distances`, `customers`, `carts`, `cart_lines`, `orders`, `order_lines` | `logs/ordering.log` |
| **Delivery (`8003`)** | `runtime/delivery/delivery.db` *(Docker: `/data/delivery.db`)* | `data/couriers.json`, `data/districts.json` | `districts`, `district_distances`, `couriers`, `active_jobs`, `waiting_queue` | `logs/delivery.log` |

Reference JSON files under `data/` are mounted **read-only** in Docker Compose (`./data:/app/data:ro`) and are **never modified** by any service (`git diff data/*.json` always stays empty).

---

## 2. Domain-Owned `Protocol` Interfaces (SOLID DIP & ISP)

Every service defines its own repository and gateway `Protocol`s inside `services/<name>/domain/ports.py`:

| Service | Protocol Interface (`domain/ports.py`) | Concrete Implementation (`dal/`) | Core Operations |
|---|---|---|---|
| **Catalog** | `RestaurantRepository` | `SqliteRestaurantRepository` | `list_all()`, `find_by_id(restaurant_id)`, `find_by_item_id(item_id)`, `save_menu_item(restaurant_id, item)` |
| **Ordering** | `CustomerRepository` | `SqliteCustomerRepository` | `find_by_id(customer_id)`, `find_by_email(email)`, `exists_by_email(email)`, `create(customer)` |
| **Ordering** | `CartRepository` | `SqliteCartRepository` | `find_by_customer_id(customer_id)`, `save(cart)`, `clear(customer_id)` |
| **Ordering** | `OrderRepository` | `SqliteOrderRepository` | `find_by_id(order_id)`, `find_by_customer_id(customer_id)`, `find_by_restaurant_id(restaurant_id, status)`, `next_order_id()`, `save(order)`, `save_order_and_clear_cart(order, customer_id)` |
| **Ordering** | `DistrictRepository` | `SqliteDistrictRepository` | `is_known_district(name)`, `canonical_name(name)`, `distance_km(from_district, to_district)` |
| **Ordering** | `CatalogGateway` | `HttpxCatalogGateway` | `get_item_with_restaurant(item_id)`, `get_restaurant_menu(restaurant_id)`, `is_restaurant_open(restaurant_id, at)` |
| **Ordering** | `DeliveryGateway` | `HttpxDeliveryGateway` | `request_assignment(order_id, restaurant_district, customer_district)` |
| **Delivery** | `CourierRepository` | `SqliteCourierRepository` | `find_by_id(courier_id)`, `find_all()`, `find_job_by_order(order_id)`, `save(courier)`, `assign_job(courier, job)`, `complete_job(courier, order_id)` |
| **Delivery** | `WaitingQueueRepository` | `SqliteWaitingQueueRepository` | `enqueue(entry)`, `peek()`, `remove(order_id)`, `contains(order_id)` |
| **Delivery** | `DistrictRepository` | `SqliteDistrictRepository` | `is_known_district(name)`, `distance_km(from_district, to_district)` |
| **Delivery** | `OrderingGateway` | `HttpxOrderingGateway` | `mark_picked_up(order_id, courier_id)`, `mark_delivered(order_id, courier_id)`, `assign_courier(order_id, courier_id)` |

---

## 3. Startup, Seeding & `BR-18` Integrity Rules

Each service's `Database` helper (`services/<name>/dal/database.py`) executes the following deterministic sequence at startup before the FastAPI app serves requests:

1. Ensure parent directory of `DB_PATH` exists and open `sqlite3.connect(db_path)` with `row_factory = sqlite3.Row` and `PRAGMA foreign_keys = ON`.
2. Execute `CREATE TABLE IF NOT EXISTS ...` DDL statements inside a single transaction.
3. Run integrity check (`PRAGMA quick_check`) and verify required seed data:
   - If the reference table (`restaurants` in Catalog; `districts` in Ordering; `couriers`/`districts` in Delivery) is **empty**, parse the corresponding immutable `data/*.json` file explicitly field-by-field and insert all seed rows in a **single atomic SQLite transaction**.
   - If the reference table is **already populated** (subsequent restart), **skip seeding** so all runtime changes (menu price/availability edits, placed/accepted/delivered orders, customer registrations, courier online states & districts, waiting queue entries) survive restarts intact (`BR-18` — Demo Step 7).
   - If a seed file is missing/malformed or the SQLite file is unreadable/corrupted, raise `DataAccessError` and abort service startup cleanly so no service runs with partial state.
4. For Ordering, `SqliteOrderRepository.next_order_id()` returns `max(id) + 1` or `1001` when `orders` is empty, preserving strictly increasing order numbers across restarts (`BR-6`, `BR-18`).
5. For Delivery, fresh seed sets every courier to `online = 0` and `active_order_id = NULL` in their home district (`data/couriers.json`), matching Demo Step 3.

---

## 4. Explicit Row Mapping & Prohibitions Compliance

- **No ORM:** Zero imports of `sqlalchemy`, `sqlmodel`, `peewee`, `django`, `tortoise`, or `pony`.
- **No Pydantic in DAL or Domain:** Pydantic models live exclusively in `services/<name>/api/schemas.py`. DAL repositories explicitly extract named columns (`row["subtotal"]`, `Decimal(row["unit_price"])`, `OrderStatus(row["status"])`) and explicitly bind parameters on `INSERT`/`UPDATE`.
- **No `pickle` or `__dict__`:** Money values are stored as canonical 2-decimal `TEXT` (`"29.00"`), booleans as `INTEGER` (`0`/`1`), enums as string names (`"ACCEPTED"`), and `None` as SQL `NULL`.
- **Atomicity & Transactions:** Multi-table writes (such as `save_order_and_clear_cart` inserting an `Order` plus its `order_lines` and deleting the customer's `carts`/`cart_lines` on checkout) execute inside **one SQLite transaction** (`with self._db.transaction() as conn:`), which commits on success, rolls back on error, and unconditionally closes the `sqlite3.Connection`.

---

## 5. Cross-Service Transaction & `503` No-Half-Save Strategy

Because SQLite transactions cannot span two separate microservices, every cross-service write follows a strict **Validate → Remote Call → Commit Local Transaction** order:

1. **Ordering `accept_order` → Delivery `POST /assignments`:**
   - Ordering loads the order and checks `belongs_to_restaurant`, `status == PLACED`, and `5 <= prep_minutes <= 90` in memory **without writing to `ordering.db`**.
   - Ordering calls `DeliveryGateway.request_assignment(...)` with explicit timeout (`HTTP_TIMEOUT_SECONDS=3.0`).
   - If Delivery is stopped or times out, `HttpxDeliveryGateway` raises `ServiceUnavailableError` → Ordering does **not** write to `ordering.db` → Order stays `PLACED` and API returns **`503`**.
   - Only after Delivery responds `200` does Ordering transition the order to `ACCEPTED` (+ `assigned_courier_id`) and commit `ordering.db`.
2. **Delivery `deliver_order` → Ordering `POST /orders/{id}/delivered`:**
   - Delivery validates `courier` exists and `active_order_id == order_id` (`BR-16`) in memory.
   - Delivery calls `OrderingGateway.mark_delivered(...)`.
   - If Ordering refuses (`409` not `PICKED_UP`) or is down (`503`), Delivery leaves `delivery.db` untouched (courier retains active job).
   - Only after Ordering confirms `200 DELIVERED` does Delivery update the courier's district, clear `active_order_id`, delete `active_jobs`, and commit `delivery.db`.
3. **Bounded Retry (Optional Bonus):** `HttpxCatalogGateway` retries only **idempotent read-only `GET`** requests up to 2 times (`0.1s`, `0.2s` backoff) on transient transport errors/timeouts. Mutating `POST` calls across services are **never** blindly retried.

---

## 6. Key DAL Design Decisions (Iteration 3)

### Decision I3-A — Hand-written `sqlite3` per service vs. Iteration 2 JSON files
- **Alternative (rejected) — One JSON state file per service:** Simpler initial boilerplate, but rewriting entire JSON files on every cart/order mutation lacks multi-table transactions (e.g., saving an order and clearing the cart atomically) and requires custom file locking under concurrent HTTP requests to FastAPI.
- **Chosen — Hand-written `sqlite3` with parameterised SQL (one `.db` file per service):** Uses Python's standard library (zero external DB daemon needed), gives ACID transactions across related tables (`orders` + `order_lines` + `carts`), enforces `FOREIGN KEY` and `UNIQUE` constraints (`BR-8` unique email, `BR-16` single active job), and satisfies the course requirement with zero ORM.

### Decision I3-B — Replicated `districts` table in Ordering & Delivery vs. Shared DB / 4th Service
- **Rejected — Shared SQLite file:** Explicitly forbidden by microservices principles and the Iteration 3 brief (*"Three services that share one database file — that is one program in three processes"*).
- **Rejected — 4th "Geo Service":** Violates the brief's *"Keep it simple: three services"* scope and adds an extra network failure point during checkout.
- **Chosen — Immutable `districts.json` seeded independently into `ordering.db` and `delivery.db`:** Preserves strict database-per-service isolation and zero unnecessary runtime coupling.
