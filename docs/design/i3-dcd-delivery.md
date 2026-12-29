# Delivery Service (`8003`) — Python Design Class Diagrams, Sequence Diagrams & API Validation (D3 / D4 / D5)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-26 (Semih):** Extracted the courier bounded context of the Iteration 2 Java monolith (`foodflow.domain.model.Courier`, `foodflow.domain.services.CourierDispatcher`, `foodflow.domain.controllers.CourierController`, the courier part of `foodflow.dal`, and the waiting queue that lived inside `OrderRepository`) into the standalone **Delivery Microservice (`services.delivery`, port `8003`)**.
>   - `Courier` no longer hides its PIN in the participant "e-mail" slot and no longer exposes a setter-style `setAvailable(boolean)`; it is an encapsulated entity with `go_online()`, `go_offline()`, `assign()` and `complete_delivery()` that enforce `BR-16`.
>   - `CourierDispatcher` no longer persists anything: it only **selects** (`BR-15`). The use-case coordination moved to `DeliveryService` (GRASP Controller), which now calls Ordering through a domain-owned `OrderingGateway` Protocol instead of an in-process `Order` object.
>   - The FIFO waiting queue became its own port (`WaitingQueueRepository`) backed by the `waiting_queue` table of `delivery.db`.
>   - Persistence moved from shared JSON state files to a hand-written `sqlite3` DAL owning `delivery.db` (own copy of `couriers.json` / `districts.json` seed data).
>   - Added the cross-service failure behaviour required by the brief (timeouts, `503`, no half-save).
> - **2026-12-28 (Semih):** Synchronised the diagrams and this document with the implemented code (`services/delivery/`, PR #53) and the updated API contract (review findings V1–V5 were accepted by the contract owner on 2026-12-27; V6 is in the dev guide). Details in Section 8. In short:
>   - API tier: `DeliveryRouter` (class) became the module function `create_delivery_router(service)`; `DeliveryAppFactory` (static class) became the module functions `create_app(...)`, `make_clock(...)`, `configure_logger(...)` in `main.py` (team convention and the Dockerfile's `uvicorn ... --factory`); `ErrorMapper` / `RequestLogger` receive a logger; new `ErrorMapper.map_invalid_request` (FastAPI `422` → `400 INVALID_REQUEST`, V5) and DTO `ErrorResponse`.
>   - Errors: `DomainError.default_code` with the team-wide machine codes `VALIDATION_ERROR`, `NOT_FOUND`, `CONFLICT`, `SERVICE_UNAVAILABLE`.
>   - DAL: `DeliveryDatabase.transaction()` (context manager) and `_read_json`, `SqliteCourierRepository._update_courier_row`, `HttpxOrderingGateway.close()`.
>   - Section 6 now lists the real tests (56) instead of the planned ones; Section 5 records the status of V1–V8; new Section 8 lists every design-to-code deviation; GRASP/SOLID evidence is in [`i3-grasp-solid-verification.md`](i3-grasp-solid-verification.md).

---

## 1. Diagram Artifacts

| Deliverable | Source (`.puml`) | Export (`.png`) |
|---|---|---|
| **D4** DCD Part 1a — domain models & errors | [`diagrams/i3-dcd-delivery-domain-model.puml`](diagrams/i3-dcd-delivery-domain-model.puml) | [`.png`](diagrams/i3-dcd-delivery-domain-model.png) |
| **D4** DCD Part 1b — service, dispatcher & ports | [`diagrams/i3-dcd-delivery-domain-service.puml`](diagrams/i3-dcd-delivery-domain-service.puml) | [`.png`](diagrams/i3-dcd-delivery-domain-service.png) |
| **D4** DCD Part 2 — DAL & gateway | [`diagrams/i3-dcd-delivery-dal.puml`](diagrams/i3-dcd-delivery-dal.puml) | [`.png`](diagrams/i3-dcd-delivery-dal.png) |
| **D4** DCD Part 3 — API tier & composition root | [`diagrams/i3-dcd-delivery-api.puml`](diagrams/i3-dcd-delivery-api.puml) | [`.png`](diagrams/i3-dcd-delivery-api.png) |
| **D5** DSD — Pick Up & Deliver | [`diagrams/i3-dsd-delivery-pickup-deliver.puml`](diagrams/i3-dsd-delivery-pickup-deliver.puml) | [`.png`](diagrams/i3-dsd-delivery-pickup-deliver.png) |
| **D5** DSD — Failure: Ordering does not answer | [`diagrams/i3-dsd-delivery-service-down.puml`](diagrams/i3-dsd-delivery-service-down.puml) | [`.png`](diagrams/i3-dsd-delivery-service-down.png) |
| **D3** Frozen REST contract (Delivery = Section 4) | [`i3-api-contract.md`](i3-api-contract.md) | — |

> The *Accept Order → courier assignment* flow (Ordering calls `POST /assignments`) is drawn by Necip in the Ordering DSDs; this document only describes Delivery's side of it (Section 3.1).

---

## 2. Three-Tier Responsibilities Inside `services/delivery/`

Delivery owns **couriers, their online state / district / single job, the FIFO waiting queue and its own copy of the district distances** (`delivery.db`, seeded once from `data/couriers.json` and `data/districts.json`) and is the single home of **`F12`, `F13`, `F14`, `F16` (courier part), `BR-15`, `BR-16`** and `BR-18` for its own data.

| Tier & Module | Classes / Protocols | Rules Owned | GRASP & SOLID Justification |
|---|---|---|---|
| **Domain Ports**<br>`domain/ports.py` | `Clock`, `CourierRepository`, `WaitingQueueRepository`, `DistrictRepository`, `OrderingGateway` (all `«interface»` `Protocol`) | — | **SOLID DIP & ISP; GRASP Protected Variations:** the domain *owns* the interfaces and speaks domain words; `domain` imports no `fastapi`, `pydantic`, `sqlite3` or `httpx`, and tests inject fakes. |
| **Domain Models**<br>`domain/models.py` | `Courier` (entity), `DeliveryJob`, `WaitingEntry`, `DeliveredOrder`, `AssignmentResult`, `CourierStatus`, `DeliveryOutcome` (frozen dataclasses), `AssignmentStatus` (`StrEnum`) | `BR-16` (in `Courier`) | **GRASP Information Expert:** the courier knows its own job, so it refuses `go_online` / `go_offline` / `assign` while it holds one. Values are frozen dataclasses (no rules, structural equality). |
| **Domain Selection**<br>`domain/dispatcher.py` | `CourierDispatcher` | `BR-15` (nearest free online courier, tie → lowest id) | **GRASP Pure Fabrication & Low Coupling:** needs all couriers + all distances, which no single entity owns; it selects only, never writes, never calls another service. |
| **Domain Coordinator**<br>`domain/service.py`, `domain/errors.py` | `DeliveryService` (`«Controller»`), `DomainError`, `ValidationError`, `NotFoundError`, `ConflictError`, `ServiceUnavailableError` | `F12`–`F14`, `F16`, `BR-15` (FIFO queue), `BR-16` (ownership of the job) | **GRASP Controller; SOLID SRP:** one method per use case, always *validate locally → call Ordering → write*; raises typed exceptions without knowing HTTP. |
| **DAL & Gateway Tier**<br>`dal/` | `DeliveryDatabase` (`«Pure Fabrication»`), `SqliteCourierRepository`, `SqliteWaitingQueueRepository`, `SqliteDistrictRepository`, `HttpxOrderingGateway` (`«Adapter»`), `DataAccessError` | `BR-18` (Delivery data) | **SOLID DIP / LSP, GRASP Indirection:** hand-written parameterised `sqlite3` (no ORM, no `pickle`, no `__dict__` dump); the gateway translates `httpx` failures into domain exceptions (anti-corruption layer). |
| **API Tier & Root**<br>`api/`, `main.py` | `create_delivery_router()` (module function), Pydantic DTOs (`schemas.py`), `ErrorMapper`, `RequestLogger`, `SystemClock`, `OffsetClock`, composition root `main.py` (`create_app`, `make_clock`, `configure_logger`) | thin transport & `FOODFLOW_TIME` wiring | **Composition Root (DI); SOLID SRP:** a route = parse → one service call → convert; one place maps exceptions to `400/404/409/503`; every request and refusal is logged to `logs/delivery.log` (`F18`). |

> **Plan vocabulary → diagram names:** the iteration plan's "`WaitingQueue`" is the pair `WaitingQueueRepository` (port) + `WaitingEntry` (value); "`OrderingGateway`" is the port in `domain/ports.py` and `HttpxOrderingGateway` its adapter.

---

## 3. Use-Case Algorithms (what `DeliveryService` does, step by step)

**Rule of thumb in every method:** (1) check local rules in memory, (2) call Ordering, (3) write locally. A failure in step 2 therefore leaves `delivery.db` unchanged.

### 3.1 `assign_order(order_id, restaurant_district, customer_district=None)` — called by Ordering on *accept* (`BR-15`)
1. Unknown `restaurant_district` (or `customer_district` when given) → `ValidationError` (`400`).
2. The order already has an active job **or** is already in the waiting queue → `ConflictError` (`409`).
3. `_serve_waiting_orders()` — give older waiting orders to any free courier first (FIFO is never overtaken; see decision 3).
4. `dispatcher.find_nearest_available(restaurant_district)`.
5. No courier → `queue.enqueue(WaitingEntry)` → `AssignmentResult(order_id, None, WAITING)`.
6. Courier found → create `DeliveryJob`, `courier.assign(order_id)`, `couriers.assign_job(courier, job)` (**one SQLite transaction**) → `AssignmentResult(order_id, courier.id, ASSIGNED)`.

### 3.2 `go_online(courier_id)` / `go_offline(courier_id)` (`F12`, `BR-15`, `BR-16`)
- `go_offline`: `courier.go_offline()` (`ConflictError` `409` while it holds a job, `BR-16`) → `couriers.save(courier)`.
- `go_online`: `courier.go_online()` (in memory only; `409` while it holds a job) → `_next_waiting_entry()`.
  - Queue empty → `couriers.save(courier)`; `CourierStatus(courier, None)`.
  - Queue not empty → `ordering.assign_courier(order_id, courier.id)` **first**; only on success `courier.assign(...)`, `couriers.assign_job(...)`, `queue.remove(...)`; `CourierStatus(courier, order_id)`. If Ordering does not answer → `ServiceUnavailableError` (`503`), the courier stays **offline**.

### 3.3 `pick_up(courier_id, order_id)` (`F14`, `BR-14`, `BR-16`)
1. `_require_courier` (`404` if unknown).
2. `_require_own_job` — the order must be this courier's job, otherwise `ConflictError` (`409`, `"order #1002 is assigned to C01"` or `"order #N is not assigned to a courier"`).
3. `ordering.mark_picked_up(order_id, courier.id)` — Ordering enforces `READY` (`BR-14`); its refusals are translated to domain exceptions.
4. Nothing changes locally (the courier keeps the job until delivery) → returns the `DeliveryJob`.

### 3.4 `deliver(courier_id, order_id)` (`F14`, `BR-14`, `BR-15`, `BR-16`)
1. `_require_courier`, `_require_own_job` (as above).
2. `ordering.mark_delivered(order_id, courier.id)` → `DeliveredOrder(customer_district)`. Failure → `503`/refusal, **nothing written**.
3. `courier.complete_delivery(customer_district)` and `couriers.complete_job(courier, order_id)` (**one transaction**: courier row + `active_jobs` row).
4. `_dispatch_waiting_to(courier)` — best effort: if the queue is not empty, `ordering.assign_courier` → assign → dequeue. If Ordering does not answer here, the delivery **stays successful** (`200`, `nextAssignedOrderId: null`), the entry stays queued.

---

## 4. Key Design Decisions (with Alternatives)

### Decision 1 — Who assigns couriers? (`BR-15`, the brief's required question)
Assigning needs **all couriers, their districts and jobs, the restaurant's district and the waiting orders**.
- **Alternative A — `Order` assigns itself (Rejected):** `Order` would have to know every courier (`High Coupling`, `Low Cohesion`) and would live in the wrong service.
- **Alternative B — Ordering picks a courier by asking Delivery for the whole fleet (Rejected):** chatty, leaks Delivery's data across the boundary, breaks "a rule lives in exactly one service".
- **Alternative C — `Courier` / a static helper chooses (Rejected):** one courier cannot know the others.
- **Alternative D — `CourierDispatcher` selects, `DeliveryService` coordinates (Chosen):** selection is a pure `Pure Fabrication` (easy to unit-test with fakes); persistence and the remote call stay in the Controller; Ordering only sends `{orderId, restaurantDistrict}` and receives `{courierId | null}`.

### Decision 2 — No half-saved operations across services
- **Alternative A — Write locally first, then call the other service and undo on failure (Saga/compensation):** more code and a window with inconsistent data.
- **Alternative B — Call the other service first, then write locally (Chosen for `pick_up`, `deliver`, queue sync):** a failed call changes nothing; only one party ever commits last.
- **Residual risk (documented):** for `POST /assignments` the order is reversed by the contract (Delivery commits, then Ordering commits `ACCEPTED`). If Ordering's own local commit fails after Delivery answered `200`, Delivery holds a job for an order Ordering still shows as `PLACED`. A compensating call or an outbox event would close it; both are optional bonus items and are **not** planned.

### Decision 3 — Keep FIFO true even after a failed queue sync (`BR-15`)
Invariant **I-Q:** *the waiting queue is non-empty ⇒ there is no free online courier.*
- `go_online` keeps I-Q by refusing (`503`) when it cannot sync with Ordering (the courier stays offline).
- `deliver` cannot refuse after Ordering already marked the order `DELIVERED`, so I-Q can break (courier free, queue non-empty).
- **Alternative A — ignore it (Rejected):** a new order could overtake an older waiting one → violates "assigned in the order in which they were accepted".
- **Alternative B — answer `503` and keep the courier busy (Rejected):** the courier would hold a job for an order that is already `DELIVERED`.
- **Alternative C — `_serve_waiting_orders()` at the start of `assign_order` / `go_online` / `deliver` (Chosen):** every entry point first gives the oldest waiting orders to free couriers (by id); ~10 lines, no background thread.

### Decision 4 — `Courier` is an encapsulated entity, not a plain mutable dataclass
- **Alternative A — Java style getters/setters (Rejected):** "Java written in Python" (brief, common mistakes).
- **Alternative B — `@dataclass` with public fields (Rejected):** any caller could write `courier.online = False` and bypass `BR-16`.
- **Alternative C — private fields + read-only `@property` + rule-enforcing methods (Chosen):** same convention as Catalog's `Restaurant`; values that carry no rules (`DeliveryJob`, `WaitingEntry`, results) are `@dataclass(frozen=True)`.

### Decision 5 — Atomic local writes live inside repository methods
`assign_job(courier, job)` and `complete_job(courier, order_id)` update the `couriers` row and the `active_jobs` row in **one SQLite transaction**; the queue is a separate port, so "assign, then dequeue" are two commits.
- **Alternative A — a generic unit-of-work / transaction port (Rejected for I3):** one more abstraction to explain; not needed.
- **Alternative B — ordered writes with self-healing (Chosen):** assign first, dequeue second; a crash in between leaves a queue entry that already has a job, and `_next_waiting_entry()` drops such stale heads (also entries Ordering answers `409` for).

---

## 5. D3 — Validation of the Delivery API (Section 4 of `i3-api-contract.md`)

I checked every Delivery endpoint against the brief (`F12–F16`, `BR-14..BR-16`, demo steps 3–7), the Ordering endpoints it calls, and the `delivery.db` schema. **Everything the brief's sketch requires is present.** The findings below are **proposals for Furkan's frozen contract** (to be changed through a reviewed PR; the contract file itself is not edited here).

| # | Finding | Where | Proposed change | Impact |
|---|---|---|---|---|
| **V1** | **Wrong failure rule for the queue step of *Deliver*.** The contract says any downstream failure returns `503` and the courier keeps the job. That is right for the `/delivered` call (step 2) but wrong for the FIFO `assign-courier` call (step 4): by then Ordering already set `DELIVERED`, so the courier **must** be freed. | §5, *Deliver Order* row | Split: step 2 failure → `503`, no change. Step 4 failure → `200` with `nextAssignedOrderId: null`, entry stays queued, warning logged, repaired by the next event (decision 3). | **Must fix** (affects tests + demo step 6 wording) |
| **V2** | **`404 (courier/order)` cannot be produced for orders.** Delivery has no order table, so it cannot tell "unknown order" from "order nobody holds". | §4.1, `pickup` & `deliver` rows | `404` only for an unknown courier. For an order that is not this courier's job: `409` with the holder's name, e.g. `"order #1002 is assigned to C01"` (exactly the demo-step-5 message) or `"order #N is not assigned to a courier"`. | Should fix |
| **V3** | **`customerDistrict` has two sources** (optional field of `POST /assignments`, and the `/delivered` response of Ordering). | §4.1 `POST /assignments` | State once: **Ordering's `/delivered` response is authoritative** for moving the courier (`BR-15`); the optional request field is stored only so `GET /couriers/{id}/job` can show it. | Clarify |
| **V4** | **`online` → `503` semantics** are only implied. | §4.1 `online` row | Add: "if the waiting queue is not empty and Ordering does not answer, the courier stays **offline** (keeps the FIFO invariant)". (The `409` for both `online` and `offline` while holding a job is already in the contract and mirrors I2's `setAvailable`.) | Clarify |
| **V5** | **FastAPI answers `422`** for malformed bodies/paths, but the contract and the console client know only `400/404/409/503`. | §1 error table (all services) | Register a `RequestValidationError` handler that returns `400` with the same `{"detail": "..."}` body in all three services. | Team-wide decision (Furkan/Ediz) |
| **V6** | **Same-district distance storage** is not specified for `district_distances`. | dev guide §4.3 | Seed rows `(a, a, sameDistrictKm = 2.0)` and **both directions** of every pair, so `SqliteDistrictRepository.distance_km` is one `SELECT`. | Clarify |
| **V7** | **`POST /assignments` idempotency:** Ordering's gateway retries only `GET`s, so a duplicate `POST` should not happen; if it does, Delivery answers `409` (already assigned/queued) — already in the contract. | §4.1 | No change; keep the statement in the Delivery tests. | OK |
| **V8** | `GET /couriers/{id}/job` returns districts only; order details (items, customer street) are not Delivery's data. | §4.1 | No change; the client reads them from Ordering `GET /orders/{id}` (exists). | OK |

**Status on 2026-12-28.** The contract owner took over V1–V5 in `i3-api-contract.md` (change log entry of 2026-12-27, "from Semih's D3 review V1–V5"): `422` → `400 INVALID_REQUEST` (V5); `404` only for an unknown courier and `409` for a wrong or unassigned order (V2); Ordering's `/delivered` answer is authoritative for `customerDistrict` (V3); `online` with Ordering down → `503` and the courier stays offline (V4); a failed queue step after `/delivered` → `200` with `nextAssignedOrderId: null` (V1). V6 (both directions and same-district rows) is in the dev guide §4.3. V7 and V8 needed no change. The implementation follows the updated contract and has a test for each finding (Section 6).

---

## 6. Rule → Class → Test Matrix (Delivery slice of D7)

All tests are in `services/delivery/tests/`: **56 tests** = `test_courier.py` 15 + `test_domain.py` 17 + `test_dal.py` 8 + `test_gateway.py` 7 + `test_api.py` 9 (the brief's minimum is 10 for the whole project). `test_domain.py` uses **fake ports** (no database, no HTTP); `test_dal.py` uses a real temporary SQLite file; `test_gateway.py` uses `httpx.MockTransport`; `test_api.py` uses FastAPI `TestClient` with a fake Ordering gateway.

| Rule | Home class | Test (file → test name) |
|---|---|---|
| `BR-15` nearest free online courier | `CourierDispatcher.find_nearest_available` | `test_domain.py` → `test_dispatcher_picks_the_nearest_online_free_courier`, `test_dispatcher_breaks_a_distance_tie_with_the_lowest_id`, `test_dispatcher_ignores_offline_and_busy_couriers`, `test_assign_order_gives_the_job_to_the_nearest_courier` |
| `BR-15` FIFO waiting queue | `DeliveryService.assign_order`, `_dispatch_waiting_to`, `_serve_waiting_orders` | `test_domain.py` → `test_assign_order_without_a_free_courier_queues_the_order`, `test_a_new_order_never_overtakes_the_waiting_queue`, `test_go_online_takes_the_oldest_waiting_order`, `test_deliver_hands_the_next_waiting_order_to_the_free_courier`, `test_go_online_drops_a_stale_queue_entry_and_tries_the_next`; `test_dal.py` → `test_waiting_queue_is_fifo_and_rejects_duplicates`; `test_api.py` → `test_order_without_a_free_courier_waits_then_goes_to_the_next_courier_that_comes_online` |
| `BR-16` one job, no offline while busy | `Courier` | `test_courier.py` → `test_busy_courier_cannot_take_a_second_order`, `test_busy_courier_cannot_go_offline`, `test_offline_courier_cannot_be_assigned`, `test_complete_delivery_without_job_is_refused` |
| `BR-16` only the assigned courier | `DeliveryService._require_own_job` | `test_domain.py` → `test_pick_up_by_the_wrong_courier_is_a_conflict_that_names_the_owner`; `test_api.py` → `test_wrong_courier_gets_409_and_busy_courier_cannot_go_offline` |
| No half-save (fake `OrderingGateway`) | `DeliveryService.deliver`, `go_online` | `test_domain.py` → `test_deliver_with_ordering_down_writes_nothing`, `test_go_online_with_ordering_down_keeps_courier_offline_and_queue_intact`, `test_deliver_succeeds_even_if_the_queue_sync_fails` (V1); `test_api.py` → `test_ordering_down_gives_503_and_keeps_the_job` |
| Atomic two-table writes | `SqliteCourierRepository.assign_job` / `complete_job` | `test_dal.py` → `test_a_failed_assign_job_rolls_back_the_courier_row`, `test_complete_job_frees_the_courier_and_removes_the_job` |
| `BR-18` persistence & damaged state | `DeliveryDatabase`, `Sqlite*Repository` | `test_dal.py` → `test_couriers_are_seeded_offline_and_without_jobs`, `test_job_survives_a_restart_round_trip`, `test_seeding_runs_only_once_so_runtime_changes_are_kept`, `test_districts_are_seeded_in_both_directions_with_a_same_district_distance` (V6), `test_corrupt_database_file_is_reported` |
| Gateway error translation (anti-corruption) | `HttpxOrderingGateway` | `test_gateway.py` → `test_mark_delivered_sends_courier_id_and_reads_customer_district`, `test_ordering_refusals_become_domain_errors` (400/404/409/500), `test_unreachable_ordering_becomes_service_unavailable`, `test_timeout_becomes_service_unavailable` |
| API codes, JSON shape, logging | `create_delivery_router`, `ErrorMapper`, `RequestLogger` | `test_api.py` → `test_full_delivery_flow_over_http` (`200`), `test_wrong_courier_gets_409_...` (`409`), `test_ordering_down_gives_503_and_keeps_the_job` (`503`), `test_missing_field_is_400_invalid_request_not_422` (V5), `test_login_accepts_lowercase_id_and_rejects_a_bad_pin` (`400`/`404`), `test_refusals_and_requests_are_written_to_the_log_file` (`F18`), `test_openapi_lists_all_delivery_endpoints` |
| Team-wide machine codes | `DomainError.default_code` | `test_courier.py` → `test_refusals_carry_the_team_wide_machine_codes` |

---

## 7. Design-to-Code Traceability: Java (I2) → Python (I3)

| Iteration 2 (Java) | Iteration 3 (Python) | What changed and why |
|---|---|---|
| `Courier extends PlatformParticipant` (PIN stored in the e-mail slot, `setAvailable(boolean)`) | `Courier` (private fields, properties, `go_online`/`go_offline`/`assign`/`complete_delivery`, real `pin`) | no inheritance needed; intention-revealing methods instead of a boolean setter |
| `CourierDispatcher` (selects **and** persists) | `CourierDispatcher` (selects) + `DeliveryService._dispatch_waiting_to` | persistence and the remote call moved to the Controller; dispatcher is pure |
| `CourierController` (`loginCourier`, `pickUpOrder`, `deliverOrder`, `setAvailability`) | `DeliveryService` + `create_delivery_router()` | controller split into domain coordinator and thin HTTP tier; `Order.pickUp/deliver` are now calls to Ordering |
| `OrderRepository.enqueueWaitingOrder / dequeueWaitingOrder` | `WaitingQueueRepository` + `waiting_queue` table | the queue belongs to Delivery |
| `CourierRepository` (`findById`, `findAll`, `save`) | `CourierRepository` + `find_job_by_order`, `assign_job`, `complete_job` | atomic multi-row writes |
| `DistrictRepository.distanceKm` | `DistrictRepository.distance_km`, `is_known_district` | own copy of the distances |
| `JsonCourierRepository` + `CourierJsonMapper` | `SqliteCourierRepository` + `DeliveryDatabase` | explicit columns, parameterised SQL |
| `AuditLogger` (`logs/foodflow.log`) | `logging` + `RequestLogger` + `ErrorMapper` (`logs/delivery.log`, `configure_logger`) | one log per service |
| `java.time.Clock` / `--time=` | `Clock` Protocol, `OffsetClock`, `make_clock`, `FOODFLOW_TIME` | same idea, env var |

---

## 8. Design-to-Code Deviations (what changed between the diagrams of PR #46 and the implemented code)

Rule of this project: code must not drift from the DCDs (iteration plan, risk R6). Everything below is already drawn in the updated `.puml` files of this PR.

| # | Diagram of PR #46 | Implemented code (`services/delivery/`) | Why |
|---|---|---|---|
| D-1 | class `DeliveryRouter` with `_service` and `__init__(service)` | module function `create_delivery_router(service) -> APIRouter` in `api/routes.py`; the routes are closures over `service` | Same convention as Catalog and Ordering; a router needs no state of its own. |
| D-2 | class `DeliveryAppFactory` with static `build_app()`, `create_app(service)`, `make_clock()` | module functions `create_app(db_path, seed_data_dir, log_path, clock, ordering_gateway, service)`, `make_clock`, `configure_logger` in `main.py` | The Dockerfile starts `uvicorn services.delivery.main:create_app --factory`, so `create_app` must be callable without arguments; the optional keyword parameters let tests inject a fake gateway, a clock or a whole service. `build_app` was not needed. |
| D-3 | `ErrorMapper` and `RequestLogger` without constructor | both take the service logger (`__init__(logger)`) | They write to `logs/delivery.log` (`F18`). |
| D-4 | `ErrorMapper.map_domain_error` only; body `{"detail": ...}` | plus `map_invalid_request` (FastAPI `422` → `400`, code `INVALID_REQUEST`); body `{"detail": ..., "code": ...}`; DTO `ErrorResponse` | Finding V5 and the contract's error envelope. |
| D-5 | `DomainError(message, code)` | adds the class attribute `default_code` (`VALIDATION_ERROR`, `NOT_FOUND`, `CONFLICT`, `SERVICE_UNAVAILABLE`) | The first draft derived the code from the class name; Catalog and Ordering already used these four codes, and the client relies on them. |
| D-6 | `DeliveryDatabase`: `connect`, `initialize`, `_create_schema`, `_seed_*` | adds `transaction()` (context manager: commit, rollback, always close) and `_read_json` | One place guarantees "all or nothing" and a closed connection for every repository method. |
| D-7 | `SqliteCourierRepository` | adds the static helper `_update_courier_row` | `save`, `assign_job` and `complete_job` share the same `UPDATE`. |
| D-8 | `HttpxOrderingGateway` | adds `close()` | Releases the `httpx.Client`. |

**Held unchanged:** all business rules; the three tiers and the domain-owned ports; `DeliveryService` / `CourierDispatcher` responsibilities and method signatures; the algorithms of Section 3; the five design decisions of Section 4; the `delivery.db` schema. Not verified automatically: the *Service-Down* DSD Part C against a crash between two local writes (the repair path `find_job_by_order` → drop stale queue entry is covered by the code but has no dedicated test).

GRASP / SOLID evidence for these classes: [`i3-grasp-solid-verification.md`](i3-grasp-solid-verification.md).
