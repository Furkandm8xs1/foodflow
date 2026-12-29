# GRASP & SOLID Verification — Delivery Service (`8003`) (D4 / D7)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-28 (Semih):** Checked every principle claimed in the Delivery DCD notes ([`i3-dcd-delivery.md`](i3-dcd-delivery.md), Section 2) against the implemented code in `services/delivery/` and recorded the evidence and the honest weak spots. Mechanical architecture rules were additionally re-run for all three services (Section 4). The class-level GRASP/SOLID reading covers **Delivery only**; Catalog and Ordering are reviewed by their owners.

Legend: **OK** = claim holds in the code; **Partial** = holds with a stated limit.

## 1. GRASP

| Principle | Claimed in the DCD | Where it is in the code | Evidence | Result |
|---|---|---|---|---|
| **Controller** | `DeliveryService` receives every system operation from the API tier. | `domain/service.py` → `DeliveryService` (`go_online`, `go_offline`, `assign_order`, `pick_up`, `deliver`, `login`, `get_job`, `list_couriers`) | Every route in `api/routes.py` is *parse → one `service.*` call → DTO*; no route contains a rule. `test_api.py` drives all use cases only through HTTP. | OK |
| **Information Expert** | The courier knows its own job, so `Courier` enforces `BR-16`. | `domain/models.py` → `Courier.go_online / go_offline / assign / complete_delivery / _refuse_if_busy` | Private fields + read-only properties (no setters), so no caller can bypass `BR-16`. `test_courier.py`: `test_busy_courier_cannot_take_a_second_order`, `test_busy_courier_cannot_go_offline`. | OK |
| **Pure Fabrication** | `CourierDispatcher`, `DeliveryDatabase`, `ErrorMapper`, `RequestLogger` are invented classes, not domain concepts. | `domain/dispatcher.py`, `dal/database.py`, `api/routes.py` | `CourierDispatcher` needs *all* couriers and *all* distances, which no entity owns; it only selects (no write, no remote call). `test_domain.py`: three dispatcher tests. | OK |
| **Low Coupling** | The dispatcher selects only; the domain knows no HTTP, SQL or FastAPI. | whole `domain/` package | `domain/` imports no `fastapi`, `pydantic`, `sqlite3`, `httpx` (grep, Section 4). `services/delivery` imports nothing from `services.ordering` / `services.catalog`. | OK |
| **High Cohesion** | One reason to change per class. | all classes | `Courier` = courier rules; `CourierDispatcher` = BR-15 selection; `DeliveryService` = use-case order *check → remote call → write*; repositories = SQL only; gateway = HTTP only. `DeliveryService` is the largest class (9 public methods); it stays cohesive because every method is one use case, but new use cases should go into a new service class. | OK (watch size) |
| **Indirection** | Repositories and the gateway sit between the domain and the outside world. | `dal/repositories.py`, `dal/gateways.py` | The domain talks to `Protocol` ports only; the concrete classes are named in `main.py` only (grep, Section 4). | OK |
| **Protected Variations** | A change of storage or of the Ordering transport must not reach the domain. | `domain/ports.py` ↔ `dal/` | The tests replace SQLite and HTTP by fakes (`test_domain.py`) and by `httpx.MockTransport` (`test_gateway.py`) without touching the domain. `HttpxOrderingGateway` translates every `httpx` failure and every Ordering `4xx/5xx` into a domain error. | OK |
| **Creator** | `DeliveryService` creates the value objects it coordinates (`DeliveryJob`, `WaitingEntry`, `AssignmentResult`, …). | `domain/service.py` | It holds the data needed to build them (order id, districts, courier). | OK |

## 2. SOLID

| Principle | Claim | Evidence | Result |
|---|---|---|---|
| **S** — Single Responsibility | Each tier and class has one reason to change. | See *High Cohesion*. `ErrorMapper` is the **only** place that knows domain error → HTTP status; `DeliveryDatabase.transaction()` is the single commit/rollback helper that every repository method uses (only `initialize()` commits its seeding with its own `with conn:`). | OK |
| **O** — Open/Closed | New behaviour is added by new classes. | A new storage engine = new classes implementing the ports; no change in `DeliveryService`. A new courier-selection rule would mean a new/replaced `CourierDispatcher`; `DeliveryService` depends on the concrete class `CourierDispatcher` (not on a port), so swapping it means editing `main.py` and the type hint. | Partial |
| **L** — Liskov Substitution | Any implementation of a port can replace another. | `FakeCouriers` in `test_domain.py` returns **copies**, like `SqliteCourierRepository`, so the same service tests are valid for both (a first version returning shared objects hid the rule "unsaved changes are not stored"). `FakeOrdering` / `HttpxOrderingGateway` raise the same domain errors. | OK |
| **I** — Interface Segregation | Small, role-specific ports. | `Clock` (1 method), `WaitingQueueRepository` (4), `DistrictRepository` (2), `CourierRepository` (6), `OrderingGateway` (3). Every method of every port is used by `DeliveryService` or `CourierDispatcher`. `CourierRepository` is the widest because `assign_job` / `complete_job` must write two tables atomically. | OK |
| **D** — Dependency Inversion | The domain owns the interfaces; the dal implements them; one composition root wires them. | `domain/ports.py` (`typing.Protocol`); `dal/*` import the domain, never the reverse; `main.py::create_app` builds `DeliveryDatabase → Sqlite*Repository → HttpxOrderingGateway → CourierDispatcher → DeliveryService`. Tests inject fakes through the same constructor. | OK |

## 3. Weak spots found (kept honestly)

1. **`DeliveryService` → concrete `CourierDispatcher`** (Open/Closed, partly Dependency Inversion). Accepted: the dispatcher is pure domain logic in the *same* tier, not an I/O boundary, so a port would add a layer without a second implementation.
2. **No atomicity across two services.** `deliver` calls Ordering first and then writes locally. If Ordering confirms and the local write fails, Ordering says `DELIVERED` while Delivery still shows the job. This is a limit of synchronous calls without idempotency keys or a saga; the contract forbids blind retries of the non-idempotent `POST`s. Recorded in the FURPS+ file (`docs/analysis/requirements.md`, NFR-R3) as a known limit.
3. **Repair path without its own test.** The branch of `_dispatch_waiting_to` that drops a queue entry which is already assigned (crash between "assign" and "dequeue") is correct by inspection, but no test forces that crash state.
4. **`DeliveryService` uses the standard `logging` module** (`logging.getLogger("foodflow.delivery")`) for two warnings. Standard library only, no handler configuration in the domain; the file handler is attached in `main.py::configure_logger`.

## 4. Mechanical checks (re-run on `main` at commit `fd90f78`)

| Rule (CI step) | Command | Result |
|---|---|---|
| Domain imports no FastAPI / Pydantic / sqlite3 / httpx — **all 3 services** | `grep -rnE "^\s*(import\|from)\s+.*(fastapi\|pydantic\|sqlite3\|httpx)" services/*/domain/` | no match |
| No ORM, no `pickle` — **all services and client** | `grep -rnE "^\s*(import\|from)\s+.*(sqlalchemy\|sqlmodel\|peewee\|pickle\|django\|tortoise\|pony)" services/ client/` | no match |
| Delivery uses nothing from the other services' code | `grep -rn "services\.\(ordering\|catalog\)" services/delivery/` | no match |
| Ports are `typing.Protocol` in all 3 services | `grep -l Protocol services/*/domain/ports.py` | catalog, delivery, ordering |
| Delivery SQL is parameterised, no object dumps | `grep -nE 'execute\(f\|__dict__\|asdict\|json\.dump\|pickle' services/delivery/dal/` | no match |
| Concrete adapters named only in the composition root and the dal | `grep -rlE "Sqlite\w+Repository\|HttpxOrderingGateway\|DeliveryDatabase" services/delivery --include=*.py` (without tests) | `main.py`, `dal/*` |
| All tests | `pytest` | Delivery: 56 passed; whole repository: 120 tests, all passed (run on Python 3.13; the Delivery code also passed 112 tests on a local macOS Python 3.15 before Ordering's domain PR; CI uses Python 3.12) |
