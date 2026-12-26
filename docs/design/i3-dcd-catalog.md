# Catalog Service (`8001`) — Python Design Class Diagram & Rationale (D4)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-26 (Mustafa Örnek):** Extracted the Restaurant, OpeningHours, and MenuItem bounded context from the Iteration 2 Java monolith (`foodflow.domain.model`) into the standalone **Catalog Microservice (`services.catalog`, port `8001`)**. Replaced Java getters, `BigDecimal` helpers, and JSON overlay files with idiomatic Python 3.12+ constructs (`@dataclass(frozen=True)` for `Money` and `OpeningHours`, `StrEnum` for `DayOfWeek`, `@property` accessors, `typing.Protocol` interfaces `Clock` and `RestaurantRepository`, and a hand-written parameterised `sqlite3` persistence layer owning `catalog.db`).

---

## 1. Diagram Artifacts

- **PlantUML Source:** [`diagrams/i3-dcd-catalog.puml`](diagrams/i3-dcd-catalog.puml)
- **Exported PNG (100% zoom readable):** [`diagrams/i3-dcd-catalog.png`](diagrams/i3-dcd-catalog.png)
- **Frozen REST API Contract (D3):** [`i3-api-contract.md`](i3-api-contract.md) (Section 2 — 9 Catalog endpoints)

---

## 2. Three-Tier Responsibilities Inside `services/catalog/`

Catalog owns **restaurants, menus, opening hours, and owner PINs** (`catalog.db`, seeded once from `data/restaurants.json`) and is the single authoritative home for **`F2`, `F3`, `F4`, `F8`, `BR-10`, and the live menu side of `BR-17`** (`BR-18` for its own data):

| Tier & Module | Classes / Protocols | Rules Owned | GRASP & SOLID Justification |
|---|---|---|---|
| **Domain Ports**<br>`services.catalog.domain.ports` | `Clock` (`«interface»` `Protocol`), `RestaurantRepository` (`«interface»` `Protocol`) | `BR-10`, `BR-18` | **SOLID DIP & ISP; GRASP Protected Variations:** Domain defines narrow `Protocol` contracts so `domain` has zero imports from `fastapi`, `pydantic`, or `sqlite3`, and unit tests inject `FixedClock` + an in-memory fake repository. |
| **Domain Models**<br>`services.catalog.domain.models` | `Money` (`@dataclass(frozen=True)`), `DayOfWeek` (`StrEnum`), `OpeningHours` (`@dataclass(frozen=True)`), `MenuItem`, `Restaurant` | `F8`, `BR-1` (positive price), `BR-10` (incl. overnight `11:00-02:00`), `BR-17` (live price & availability) | **GRASP Information Expert & Creator; SOLID SRP:** `Money` enforces 2-decimal `Decimal` (`ROUND_HALF_UP`) invariants; `OpeningHours` evaluates same-day and overnight carry-over windows; `MenuItem` guards positive prices and live availability; `Restaurant` verifies `owner_pin`, evaluates `is_open_at(moment)`, filters by cuisine/district (case- and Turkish-diacritic-insensitive), and creates sequential item IDs (`R01-07`) in `add_menu_item`. |
| **Domain Coordinator**<br>`services.catalog.domain.service` | `CatalogService` (`«Controller»`), `DomainError`, `ValidationError`, `NotFoundError`, `ConflictError` | `F2`, `F3`, `F4`, `F8`, `BR-10`, `BR-17` | **GRASP Controller & Low Coupling; SOLID SRP:** Coordinates `RestaurantRepository` and `Clock` for each Catalog use case, raising typed `DomainError` subclasses without knowing about HTTP status codes or SQLite connections. |
| **DAL Tier**<br>`services.catalog.dal` | `CatalogDatabase` (`«Pure Fabrication»`), `SqliteRestaurantRepository`, `DataAccessError` | `BR-18` (Catalog data) | **GRASP Pure Fabrication & High Cohesion; SOLID SRP & DIP:** Hand-written `sqlite3` schema (`restaurants`, `opening_hours`, `menu_items`) using parameterised SQL (`?` placeholders) and atomic transactions — no ORM, no `pickle`, no `__dict__` dumps. Seeds `data/restaurants.json` only when `restaurants` is empty so runtime edits survive restarts. |
| **API Tier & Root**<br>`services.catalog.api`<br>`services.catalog.main` | `CatalogRouter`, Pydantic DTOs (`schemas.py`), `ErrorMapper`, `OffsetClock`, `CatalogAppFactory.create_app` | Thin transport & `FOODFLOW_TIME` wiring | **Composition Root (DI); SOLID SRP:** `CatalogRouter` parses `camelCase` DTOs, calls one `CatalogService` method, logs every request and refusal to `logs/catalog.log`, and maps `ValidationError → 400`, `NotFoundError → 404`, `ConflictError → 409`. |

---

## 3. Key Python & Microservice Design Decisions (Catalog Slice)

### Decision 1 — Java-to-Python Idiomatic Porting (`Money`, `OpeningHours`, `@property`, `Protocol`)
- **Alternative A (Line-by-Line Java Translation — Rejected):** Writing `get_id()`, `get_price()`, `set_available()`, and abstract base classes everywhere reproduces Java boilerplate ("Java written in Python", flagged in Section 8 of the brief).
- **Alternative B (Idiomatic Python 3.12+ Domain — Chosen):** Value objects (`Money`, `OpeningHours`) use `@dataclass(frozen=True)` for structural equality and immutability; mutable entities (`Restaurant`, `MenuItem`) expose read-only `@property` attributes while keeping state mutations behind rule-enforcing domain methods (`change_price`, `set_available`, `add_menu_item`, `update_menu_item`); `Clock` and `RestaurantRepository` use structural `typing.Protocol` (`«interface»`).

### Decision 2 — Single-Round-Trip Item & Restaurant Lookup (`GET /items/{itemId}`) for Cross-Service `BR-10` & `BR-17`
- **Alternative A (Multiple HTTP Calls per Cart Action — Rejected):** Requiring `Ordering` (`8002`) to list all restaurants to discover which restaurant owns `R01-01`, then call `/restaurants/R01/open` and `/restaurants/R01/menu`, causes three sequential HTTP calls per `add` command.
- **Alternative B (`GET /items/{itemId}` alongside `/restaurants/{id}/open` & `/restaurants/{id}/menu` — Chosen):** Exposing `GET /items/{itemId}` returns the live `MenuItem` (`price`, `available`) together with its parent `Restaurant` metadata (`restaurantId`, `restaurantName`, `restaurantDistrict`, `minimumBasket`, and `open` evaluated at Catalog's `Clock`) in one cohesive read call, while `Ordering` snapshots those values into `OrderLine` at checkout (`BR-7`, `BR-17`).
