# Catalog Service (`8001`) — Python Design Class Diagram & Rationale (D4)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-29 (Mustafa Örnek — Phase 4 Code Sync):** Verified 100% class, attribute, `@property`, and method signature parity between `diagrams/i3-dcd-catalog.puml` and `services/catalog/` (adding helper signatures `DomainError.default_code`, `CatalogDatabase.db_path`, `ErrorMapper.status_for`, and `CatalogRouter.build_api_router`), added the 33-test `pytest` traceability matrix in Section 4, and documented Java → Python porting idioms & Catalog GRASP/SOLID verification in [`i3-pythonic-porting-and-catalog.md`](i3-pythonic-porting-and-catalog.md).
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

---

## 4. Rule → Class → `pytest` Matrix (Catalog Slice of D7)

All 33 Catalog tests live in `services/catalog/tests/` (`test_domain.py`: 15 + `test_dal.py`: 7 + `test_api.py`: 11), plus cross-service contract verification in `tests/test_contracts.py`. Domain tests use `_FixedClock` and in-memory `_FakeRestaurantRepository` (zero SQLite, zero HTTP); DAL tests use temporary `tmp_path` SQLite files; API tests drive all 9 endpoints via FastAPI `TestClient`.

| Rule / Requirement | Home Class & Method | Automated `pytest` Verification |
|---|---|---|
| **`BR-1` & `BR-5`** Positive 2-decimal `Money` (`ROUND_HALF_UP`) | `Money.of`, `Money.positive`, `MenuItem.change_price` | `test_domain.py` → `test_money_quantizes_to_two_decimals_and_rejects_invalid_prices`, `test_menu_item_rejects_non_positive_price_and_preserves_previous_price`; `test_api.py` → `test_add_menu_item_rejects_blank_fields_zero_price_and_unknown_restaurant` |
| **`BR-10`** Opening hours incl. overnight carry-over (`11:00-02:00`) & missing day closed | `OpeningHours.is_open_on_same_day`, `is_open_carry_over_next_day`, `Restaurant.is_open_at`, `DayOfWeek.previous_day` | `test_domain.py` → `test_opening_hours_same_day_boundaries`, `test_opening_hours_overnight_shift_and_invalid_formats`, `test_restaurant_overnight_carry_over_and_missing_day_closed`, `test_day_of_week_previous_day_wraps_monday_to_sunday`, `test_catalog_service_is_restaurant_open_uses_clock_or_explicit_timestamp`; `test_api.py` → `test_check_open_endpoint_supports_overnight_query_and_rejects_bad_timestamp` |
| **`F2` / `F3`** Case- & Turkish-diacritic-insensitive restaurant browse/filter | `Restaurant.matches_filter`, `CatalogService.list_restaurants` | `test_domain.py` → `test_restaurant_filter_ignores_case_and_turkish_diacritics`; `test_api.py` → `test_list_and_filter_restaurants_with_open_flag_and_camel_case`, `test_get_restaurant_detail_and_404_for_unknown` |
| **`F4` & `BR-17` (live side)** Menu lookup, price update, availability toggle & `GET /items/{itemId}` | `Restaurant.add_menu_item`, `Restaurant.update_menu_item`, `CatalogService.get_item_with_restaurant` | `test_domain.py` → `test_add_menu_item_generates_sequential_id_and_preserves_state_on_error`, `test_update_menu_item_enforces_positive_price_and_keeps_old_state_on_refusal`, `test_catalog_service_get_item_with_restaurant_returns_parent_and_404_when_missing`, `test_catalog_service_add_menu_item_persists_valid_item_and_skips_save_on_invalid_price`; `test_api.py` → `test_get_item_with_restaurant_matches_ordering_gateway_contract`, `test_get_restaurant_menu_returns_items_and_404_for_unknown_restaurant` |
| **`F8` / `BR-9`** Owner PIN authentication & `400/404` uniform error envelope (`422 → 400`) | `Restaurant.verify_owner_pin`, `CatalogService.authenticate_owner`, `ErrorMapper` | `test_domain.py` → `test_verify_owner_pin_trims_whitespace_and_rejects_wrong_or_none_pin`, `test_catalog_service_coordinates_use_cases_without_saving_on_refusal`; `test_api.py` → `test_owner_login_success_bad_pin_404_and_malformed_body_400`, `test_patch_menu_item_rejects_non_boolean_available_and_unknown_item_404` |
| **`BR-18` & `F18`** Hand-written `sqlite3` round-trip, seed immutability, damaged-DB detection, `FOODFLOW_TIME` & `logs/catalog.log` | `CatalogDatabase`, `SqliteRestaurantRepository`, `OffsetClock`, `CatalogAppFactory` | `test_dal.py` → `test_seed_loads_all_reference_restaurants_and_never_modifies_seed_file`, `test_menu_additions_and_updates_survive_database_restart`, `test_missing_or_corrupted_seed_file_raises_data_access_error`, `test_corrupted_sqlite_file_or_damaged_row_raises_data_access_error`, `test_corrupted_availability_flag_in_sqlite_raises_data_access_error`; `test_api.py` → `test_demo_step3_live_menu_edits_persist_across_app_restart_and_write_logs`, `test_foodflow_time_env_variable_seeds_offset_clock` |

For the Java → Python idiomatic porting table and Catalog GRASP/SOLID verification, see [`i3-pythonic-porting-and-catalog.md`](i3-pythonic-porting-and-catalog.md).
