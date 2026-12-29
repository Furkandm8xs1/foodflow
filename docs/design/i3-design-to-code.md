# Design-to-Code Traceability Table (Input for D8 `I3-report.pdf`)

> **Author:** Furkan Ali Çetin (`@Furkandm8xs1`) — **Date:** 2026-12-29  
> **Change Log (Iteration 2 → Iteration 3):** Replaced the Iteration 2 Java monolith traceability table with the complete Iteration 3 Python 3.12+ microservices mapping across **Catalog (`8001`)**, **Ordering (`8002`)**, **Delivery (`8003`)**, **Console Client (`client/`)**, and **Infrastructure / Cross-Service Contract Tests**, verified against the final codebase (`123 pytest tests`).

---

## 1. Design-to-Code Mapping by Service and Tier

### 1.1 Catalog Service (`services/catalog/`, Port `8001` — Owner: Mustafa Örnek)

| Design Artifact / UML Element | Python Module & Classes / Functions | Rules & GRASP / SOLID Role | Automated Tests |
|---|---|---|---|
| **D4** `i3-dcd-catalog.puml` — `Money`, `DayOfWeek`, `OpeningHours`, `MenuItem`, `Restaurant` | `services/catalog/domain/models.py` (`Money`, `DayOfWeek`, `OpeningHours`, `MenuItem`, `Restaurant`) | `F2–F4`, `F8`, `BR-1`, `BR-10` (incl. overnight `11:00-02:00`), `BR-17` live price/availability · **Information Expert, Creator, SRP** | `services/catalog/tests/test_domain.py` (15) |
| **D4** `Clock`, `RestaurantRepository` (`«interface»` `Protocol`) | `services/catalog/domain/ports.py` (`Clock`, `RestaurantRepository`), `domain/errors.py` (`DomainError`, `ValidationError`, `NotFoundError`, `ConflictError`) | **SOLID DIP & ISP; Protected Variations** (zero FastAPI/SQLite imports in `domain/`) | `services/catalog/tests/test_domain.py` |
| **D4** `CatalogService` | `services/catalog/domain/service.py` (`CatalogService`) | **GRASP Controller, Low Coupling** | `services/catalog/tests/test_domain.py` |
| **D4** `CatalogDatabase`, `SqliteRestaurantRepository`, `DataAccessError` | `services/catalog/dal/database.py`, `services/catalog/dal/repository.py` | `BR-18` (`catalog.db`, hand-written parameterised `sqlite3`, no ORM, seeds `data/restaurants.json` once) · **Pure Fabrication, DIP** | `services/catalog/tests/test_dal.py` (7) |
| **D3/D4** `CatalogRouter`, `ErrorMapper`, Pydantic DTOs, `CatalogAppFactory` / `OffsetClock` | `services/catalog/api/routes.py`, `api/schemas.py`, `main.py` (`create_app`, `OffsetClock`) | Thin API tier (`400/404/409`), `FOODFLOW_TIME`, `logs/catalog.log`, `openapi/catalog-openapi.json` · **Composition Root, SRP** | `services/catalog/tests/test_api.py` (11) |

### 1.2 Ordering Service (`services/ordering/`, Port `8002` — Domain: Necip Toksöz · DAL & API: Furkan Ali Çetin)

| Design Artifact / UML Element | Python Module & Classes / Functions | Rules & GRASP / SOLID Role | Automated Tests |
|---|---|---|---|
| **D4** `i3-dcd-ordering-domain-model.puml` & `i3-order-state-machine.puml` — `OrderStatus`, `DeliveryAddress`, `Customer`, `Cart`, `OrderLine`, `Order` | `services/ordering/domain/models.py` (`OrderStatus`, `DeliveryAddress`, `Customer`, `Cart`, `CartItemEntry`, `CartLineView`, `CartSummary`, `OrderLine`, `Order`, gateway snapshots) | `BR-1..BR-9`, `BR-11`, `BR-13/BR-14` state transitions, `BR-17` price snapshot · **Information Expert, Creator, SRP** | `services/ordering/tests/test_domain.py` (8) |
| **D4** `DeliveryFeeCalculator` | `services/ordering/domain/fee.py` (`DeliveryFeeCalculator`) | `F15`, `BR-12` (`15.00 + 7.00 × ceil(km)`) · **Pure Fabrication, OCP** | `services/ordering/tests/test_domain.py` |
| **D4** `i3-dcd-ordering-domain-service.puml` — `OrderingService`, `Protocol` ports | `services/ordering/domain/ports.py` (`Clock`, 4 repo protocols, `CatalogGateway`, `DeliveryGateway`, `OrderingUseCases`), `domain/errors.py`, `domain/service.py` (`OrderingService`) | Validate-before-remote-call-before-commit (no half-save on `503`) · **GRASP Controller, SOLID DIP & ISP** | `services/ordering/tests/test_domain.py` (incl. fake gateways) |
| **D4** `i3-dcd-ordering-dal-api.puml` — `OrderingDatabase`, 4 `Sqlite*Repository` classes | `services/ordering/dal/database.py` (`OrderingDatabase`, `DataAccessError`), `dal/repositories.py` (`SqliteCustomer/Cart/Order/DistrictRepository`) | `BR-6` (`next_order_id` from `1001`), `BR-8`, `BR-18` (`ordering.db`, atomic `save_order_and_clear_cart`, `transaction()` closing connections, seeds `data/districts.json`) · **Pure Fabrication, DIP** | `services/ordering/tests/test_dal.py` (5) |
| **D4** `HttpxCatalogGateway`, `HttpxDeliveryGateway` | `services/ordering/dal/gateways.py` | Sync REST (`httpx`, `3.0s` timeout), bounded GET retry on Catalog (bonus), no blind POST retry on Delivery · **Adapter, Protected Variations** | `services/ordering/tests/test_domain.py`, `tests/test_contracts.py` (3) |
| **D3/D4** `OrderingRouter`, `ErrorMapper`, Pydantic DTOs, `create_app` / `OffsetClock` | `services/ordering/api/routes.py` (`create_ordering_router`, `register_exception_handlers`), `api/schemas.py`, `main.py` | Thin 18-endpoint API tier (`400/404/409/503`, `RequestValidationError → 400`), `FOODFLOW_TIME`, `logs/ordering.log`, `openapi/ordering-openapi.json` | `services/ordering/tests/test_api.py` (3) |

### 1.3 Delivery Service (`services/delivery/`, Port `8003` — Owner: Semih)

| Design Artifact / UML Element | Python Module & Classes / Functions | Rules & GRASP / SOLID Role | Automated Tests |
|---|---|---|---|
| **D4** `i3-dcd-delivery-domain-model.puml` — `Courier`, `DeliveryJob`, `WaitingEntry`, `DeliveredOrder`, `AssignmentStatus` | `services/delivery/domain/models.py`, `domain/errors.py` | `BR-16` single active job, no offline while busy, district move on deliver · **Information Expert, Encapsulation** | `services/delivery/tests/test_courier.py` (15) |
| **D4** `i3-dcd-delivery-domain-service.puml` — `CourierDispatcher`, `DeliveryService`, `Protocol` ports | `services/delivery/domain/dispatcher.py`, `domain/service.py`, `domain/ports.py` | `F12–F14`, `BR-15` nearest online free courier (ID tie-break) + FIFO waiting queue, `BR-16` · **Pure Fabrication, Controller, DIP** | `services/delivery/tests/test_domain.py` (17, incl. fake `OrderingGateway`) |
| **D4** `i3-dcd-delivery-dal.puml` — `DeliveryDatabase`, 3 `Sqlite*Repository` classes, `HttpxOrderingGateway` | `services/delivery/dal/database.py`, `dal/repositories.py`, `dal/gateways.py` | `BR-18` (`delivery.db`, seeds `couriers.json` offline + own `districts.json` copy), `httpx` timeout adapter to Ordering · **DIP, Adapter** | `services/delivery/tests/test_dal.py` (8), `test_gateway.py` (7) |
| **D3/D4** `i3-dcd-delivery-api.puml` — `create_delivery_router`, `ErrorMapper`, `RequestLogger`, `create_app` | `services/delivery/api/routes.py`, `api/schemas.py`, `main.py` | Thin API tier (`400/404/409/503`), `FOODFLOW_TIME`, `logs/delivery.log`, `openapi/delivery-openapi.json` | `services/delivery/tests/test_api.py` (9) |

### 1.4 Console Client & Infrastructure (`client/`, `tests/`, Docker, CI)

| Design Artifact / Component | Python / Config Files | Role & Rules | Automated Tests / Evidence |
|---|---|---|---|
| **D2/D3** Console Client (`client/`) — Owner: Ediz Sivrikaya | `client/api_client.py` (`FoodFlowApi`, `ApiError`, `ServiceUnavailable`), `client/cli.py` (`ConsoleClient`), `client/formatter.py` | Zero business rules, zero DB; Customer / Owner / Courier role switching & friendly `400/404/409/503` output (`BR-9`) | `client/tests/test_cli.py` (12), `docs/sample-run.txt` |
| **D2/D6** Docker Compose, Local Runner & CI — Owner: Furkan Ali Çetin | `docker-compose.yml`, `services/{catalog,ordering,delivery}/Dockerfile`, `run.sh`, `pyproject.toml`, `requirements.txt`, `.github/workflows/ci.yml` | 1-command startup with `FOODFLOW_TIME`, isolated SQLite volumes, CI `pytest` + zero-ORM/pure-domain checks | `tests/test_infra.py` (3), GitHub Actions CI green |
| **Bonus** Cross-Service Contract Tests — Owner: Furkan Ali Çetin | `tests/test_contracts.py` | Wires real `HttpxCatalogGateway`, `HttpxDeliveryGateway`, and `HttpxOrderingGateway` directly to live FastAPI apps across all 3 boundaries | `tests/test_contracts.py` (3) |

---

## 2. D5 Cross-Service Sequence Diagrams → Code & Test Traceability

| D5 Sequence Diagram | Primary Code Path | Verified By |
|---|---|---|
| **Place Order** (`i3-dsd-ordering-place-order.puml`) | `OrderingRouter.place_order` → `OrderingService.place_order` → `HttpxCatalogGateway.get_restaurant_menu` → `CatalogRouter.get_menu` → `DeliveryFeeCalculator` → `SqliteOrderRepository.save_order_and_clear_cart` | `services/ordering/tests/test_domain.py`, `tests/test_contracts.py`, `docs/sample-run.txt` |
| **Accept Order + Courier Assignment** (`i3-dsd-ordering-accept-order.puml`) | `OrderingRouter.accept_order` → `Order.validate_accept` → `HttpxDeliveryGateway.request_assignment` → `DeliveryService.assign_order` → `CourierDispatcher` → `Order.accept` → `SqliteOrderRepository.save` | `services/ordering/tests/test_domain.py`, `services/delivery/tests/test_domain.py`, `tests/test_contracts.py` |
| **Pick Up & Deliver** (`i3-dsd-delivery-pickup-deliver.puml`) | `DeliveryRouter.pick_up/deliver` → `DeliveryService` (`BR-16`) → `HttpxOrderingGateway.mark_picked_up/delivered` → `OrderingService` (`BR-14`) → `SqliteCourierRepository.complete_job` | `services/delivery/tests/test_domain.py`, `tests/test_contracts.py`, `docs/sample-run.txt` |
| **Service-Down Failure (`503`)** (`i3-dsd-delivery-service-down.puml`) | Remote `httpx` transport/timeout error → `ServiceUnavailableError` → `ErrorMapper` returns `503` before any local SQLite commit (no half-save) | `services/delivery/tests/test_domain.py`, `services/ordering/tests/test_domain.py`, `services/ordering/tests/test_api.py`, `docs/sample-run.txt` |

---

## 3. Automated Test Coverage Summary (D7 — Brief Minimum: 10 Tests)

| Test Suite | Count | D7 Categories Covered |
|---|---|---|
| `services/catalog/tests/` (`test_domain`, `test_dal`, `test_api`) | **33** | Domain rules (`BR-10`, `F8`, `BR-17`), SQLite DAL round-trip, `TestClient` API |
| `services/ordering/tests/` (`test_domain`, `test_dal`, `test_api`) | **16** | Domain rules (`BR-1..14`, `BR-17`), fake `Catalog`/`Delivery` gateways (`503`), SQLite DAL round-trip, `TestClient` API |
| `services/delivery/tests/` (`test_courier`, `test_domain`, `test_dal`, `test_gateway`, `test_api`) | **56** | Domain rules (`BR-15`, `BR-16`), fake `OrderingGateway` (`503`), SQLite DAL round-trip, `httpx` gateway, `TestClient` API |
| `client/tests/test_cli.py` | **12** | Console client command routing, role switching & friendly error formatting |
| `tests/test_contracts.py` & `tests/test_infra.py` | **6** | **Optional bonus** cross-service contract tests + Python 3.12+ / seed / structure checks |
| **Total** | **123** | **All D7 requirements exceeded; zero `ResourceWarning`s; zero ORM/domain leaks** |
