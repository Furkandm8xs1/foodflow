# Iteration 3 Python Microservices Developer Guide & Engineering Contract

*Owner: Furkan Ali Çetin (Infrastructure & Architecture Lead) — shared team standard for Team 11.*

This guide ensures all 5 team members write idiomatic Python 3.12+ code in the **exact agreed folders**, with **consistent SQLite schemas, environment variables, Docker wiring, logging, and pytest structure**, and zero violations of Iteration 3 rules.

---

## 1. Local Environment Setup (Python 3.12+)

Every developer **must** use **Python 3.12 or newer** inside a repository-local virtual environment (`.venv`). Never install project packages into the macOS system Python (`3.9.6`).

```bash
# 1. Verify a Python 3.12+ binary (macOS Homebrew example: python3.14 or python3.12)
python3.12 --version   # or /opt/homebrew/bin/python3.14 --version

# 2. Create and activate the virtual environment at the repo root
python3.12 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies (added by Furkan in the Phase 2 scaffolding PR)
pip install -e ".[dev]"
```

**Core dependencies (`pyproject.toml`):**
- Runtime: `fastapi`, `uvicorn[standard]`, `httpx`, `pydantic>=2.0`
- Dev/Test: `pytest`
- Standard library only for persistence & time: `sqlite3`, `json`, `decimal`, `datetime`, `logging`, `dataclasses`, `enum`, `typing.Protocol`

---

## 2. Exact Folder Layout & Where Each Teammate Writes Code

```text
services/
├── catalog/                     # Port 8001 — Mustafa
│   ├── __init__.py
│   ├── main.py                  # Composition root: Clock, SQLite init/seed, logging, create_app()
│   ├── Dockerfile
│   ├── api/
│   │   ├── schemas.py           # Pydantic request/response DTOs (camelCase JSON)
│   │   └── routes.py            # Thin FastAPI APIRouter (no business rules!)
│   ├── domain/
│   │   ├── models.py            # Money, OpeningHours, MenuItem, Restaurant
│   │   ├── errors.py            # DomainError, NotFoundError, ConflictError, ValidationError
│   │   ├── ports.py             # Clock(Protocol), RestaurantRepository(Protocol)
│   │   └── service.py           # CatalogService (application/domain coordinator)
│   ├── dal/
│   │   ├── database.py          # sqlite3 connection, schema creation, seed from restaurants.json
│   │   └── repository.py        # SqliteRestaurantRepository (parameterised SQL only)
│   └── tests/
│       ├── test_domain.py       # BR-10 (incl. overnight), F8, BR-17 with FixedClock + fake repo
│       ├── test_dal.py          # SQLite round-trip + seed + restart persistence
│       └── test_api.py          # FastAPI TestClient endpoints & error codes
│
├── ordering/                    # Port 8002 — Domain: Necip | DAL & API: Furkan
│   ├── __init__.py
│   ├── main.py                  # Composition root (Furkan)
│   ├── Dockerfile               # (Furkan)
│   ├── api/
│   │   ├── schemas.py           # Pydantic DTOs (Furkan)
│   │   └── routes.py            # Thin FastAPI APIRouter (Furkan)
│   ├── domain/
│   │   ├── models.py            # Customer, DeliveryAddress, Cart, CartLine, Order, OrderLine, OrderStatus (Necip)
│   │   ├── errors.py            # DomainError, ValidationError, NotFoundError, ConflictError, ServiceUnavailableError (Necip)
│   │   ├── ports.py             # Clock, CustomerRepository, CartRepository, OrderRepository, DistrictRepository, CatalogGateway, DeliveryGateway Protocols (Necip)
│   │   ├── fee.py               # DeliveryFeeCalculator (BR-12) (Necip)
│   │   └── service.py           # OrderingService (BR-1..14, BR-17, validate-before-remote-call) (Necip)
│   ├── dal/
│   │   ├── database.py          # sqlite3 schema + seed from districts.json (Furkan)
│   │   ├── repositories.py      # SqliteCustomer/Cart/Order/District repositories (Furkan)
│   │   └── gateways.py          # HttpxCatalogGateway (with GET retry) + HttpxDeliveryGateway (Necip)
│   └── tests/
│       ├── test_domain.py       # BR-1..14, BR-17 + fake CatalogGateway/DeliveryGateway tests (Necip)
│       ├── test_dal.py          # SQLite round-trip + order sequence persistence (Furkan)
│       └── test_api.py          # FastAPI TestClient + 503 no-half-save test (Furkan)
│
└── delivery/                    # Port 8003 — Semih
    ├── __init__.py
    ├── main.py                  # Composition root
    ├── Dockerfile
    ├── api/
    │   ├── schemas.py           # Pydantic DTOs
    │   └── routes.py            # Thin FastAPI APIRouter
    ├── domain/
    │   ├── models.py            # Courier, DeliveryJob, WaitingEntry
    │   ├── errors.py            # DomainError, ValidationError, NotFoundError, ConflictError, ServiceUnavailableError
    │   ├── ports.py             # Clock, CourierRepository, WaitingQueueRepository, DistrictRepository, OrderingGateway Protocols
    │   ├── dispatcher.py        # CourierDispatcher (BR-15 nearest + ID tie-break + FIFO)
    │   └── service.py           # DeliveryService (BR-15, BR-16, remote call before local commit)
    ├── dal/
    │   ├── database.py          # sqlite3 schema + seed from couriers.json & districts.json
    │   ├── repositories.py      # SqliteCourierRepository, SqliteWaitingQueueRepository, SqliteDistrictRepository
    │   └── gateways.py          # HttpxOrderingGateway (picked-up, delivered, assign-courier)
    └── tests/
        ├── test_domain.py       # BR-15, BR-16 + fake OrderingGateway tests
        ├── test_dal.py          # SQLite round-trip + waiting queue persistence
        └── test_api.py          # FastAPI TestClient + 503 failure test

client/                          # Console Client — Ediz
├── __init__.py
├── api_client.py                # httpx calls to Catalog/Ordering/Delivery (no rules!)
├── cli.py                       # Interactive command loop, role prompt, friendly errors
└── tests/
    └── test_cli.py              # Command parsing & friendly error rendering tests

tests/                           # Cross-service contract tests — Furkan
└── test_contracts.py            # Verifies Ordering gateway models against Catalog & Delivery FastAPI apps
```

> **Important:** Each service is a self-contained vertical slice. Do **not** import from `services.catalog` inside `services.ordering` or `services.delivery` (except in `tests/test_contracts.py` which explicitly tests API contract compatibility across services).

---

## 3. Environment Variables Contract (Local & Docker Compose)

Every service reads its runtime configuration exclusively from environment variables with sensible local defaults:

| Variable | Services | Local Default (`run.sh`) | Docker Compose Value |
|---|---|---|---|
| `FOODFLOW_TIME` | All 3 | *(unset = system clock; demo sets `2026-11-20T21:30`)* | `${FOODFLOW_TIME:-}` passed to all 3 containers |
| `SEED_DATA_DIR` | All 3 | `./data` | `/app/data` (read-only mount `./data:/app/data:ro`) |
| `DB_PATH` | Catalog / Ordering / Delivery | `./runtime/catalog/catalog.db` (etc.) | `/data/catalog.db` · `/data/ordering.db` · `/data/delivery.db` (separate per-service volume/mount) |
| `LOG_PATH` | Catalog / Ordering / Delivery | `./logs/catalog.log` · `ordering.log` · `delivery.log` | `/logs/catalog.log` · `/logs/ordering.log` · `/logs/delivery.log` |
| `CATALOG_URL` | Ordering, Client | `http://localhost:8001` | `http://catalog:8001` (for Ordering container); Client on host uses `localhost:8001` |
| `ORDERING_URL` | Delivery, Client | `http://localhost:8002` | `http://ordering:8002` (for Delivery container); Client on host uses `localhost:8002` |
| `DELIVERY_URL` | Ordering, Client | `http://localhost:8003` | `http://delivery:8003` (for Ordering container); Client on host uses `localhost:8003` |
| `HTTP_TIMEOUT_SECONDS` | Ordering, Delivery, Client | `3.0` | `3.0` |

### Running with Docker Compose (Demo Target)
```bash
# Start all three services with the deterministic demo clock:
FOODFLOW_TIME=2026-11-20T21:30 docker compose up --build -d

# Demo Step 6 — stop Delivery to test 503 refusal & no half-save, then restart it:
docker compose stop delivery
docker compose start delivery

# Demo Step 7 — stop and restart all services (data persists in separate SQLite DBs):
docker compose down
FOODFLOW_TIME=2026-11-20T21:30 docker compose up -d
```

---

## 4. Hand-Written SQLite (`sqlite3`) Schema Contract (No ORM!)

Each service creates its tables via `CREATE TABLE IF NOT EXISTS ...` on startup, runs parameterised SQL (`?` placeholders — never string interpolation), enables `PRAGMA foreign_keys = ON`, and seeds from `SEED_DATA_DIR/*.json` **only if the reference table is empty** so restarts preserve all runtime mutations (`BR-18`).

### 4.1 `catalog.db` (Catalog Service — Mustafa)
- `restaurants(id TEXT PRIMARY KEY, name TEXT NOT NULL, cuisine TEXT NOT NULL, district TEXT NOT NULL, minimum_basket TEXT NOT NULL, owner_pin TEXT NOT NULL)`
- `opening_hours(restaurant_id TEXT NOT NULL, day_of_week TEXT NOT NULL, open_time TEXT NOT NULL, close_time TEXT NOT NULL, PRIMARY KEY (restaurant_id, day_of_week), FOREIGN KEY (restaurant_id) REFERENCES restaurants(id))`
- `menu_items(id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL, price TEXT NOT NULL, available INTEGER NOT NULL, FOREIGN KEY (restaurant_id) REFERENCES restaurants(id))`

### 4.2 `ordering.db` (Ordering Service — Furkan)
- `districts(name TEXT PRIMARY KEY)`
- `district_distances(district_a TEXT NOT NULL, district_b TEXT NOT NULL, distance_km REAL NOT NULL, PRIMARY KEY (district_a, district_b))`
  *(Seed both self-pairs `(a, a, sameDistrictKm = 2.0)` and both directions `(a, b, km)` & `(b, a, km)` so `distance_km` is a single parameterised `SELECT`.)*
- `customers(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, district TEXT NOT NULL, street TEXT NOT NULL)`
- `carts(customer_id INTEGER PRIMARY KEY, restaurant_id TEXT NOT NULL, restaurant_name TEXT NOT NULL, restaurant_district TEXT NOT NULL, FOREIGN KEY (customer_id) REFERENCES customers(id))`
- `cart_lines(customer_id INTEGER NOT NULL, line_index INTEGER NOT NULL, item_id TEXT NOT NULL, quantity INTEGER NOT NULL, PRIMARY KEY (customer_id, item_id), FOREIGN KEY (customer_id) REFERENCES carts(customer_id) ON DELETE CASCADE)`
- `orders(id INTEGER PRIMARY KEY, status TEXT NOT NULL, customer_id INTEGER NOT NULL, customer_email TEXT NOT NULL, customer_district TEXT NOT NULL, delivery_street TEXT NOT NULL, restaurant_id TEXT NOT NULL, restaurant_name TEXT NOT NULL, restaurant_district TEXT NOT NULL, subtotal TEXT NOT NULL, delivery_fee TEXT NOT NULL, total TEXT NOT NULL, prep_minutes INTEGER, rejection_reason TEXT, assigned_courier_id TEXT, FOREIGN KEY (customer_id) REFERENCES customers(id))`
  *(Order IDs start at `1001`: compute `max(id) + 1` or `1001` when empty, matching `BR-6`.)*
- `order_lines(order_id INTEGER NOT NULL, line_index INTEGER NOT NULL, item_id TEXT NOT NULL, item_name TEXT NOT NULL, unit_price TEXT NOT NULL, quantity INTEGER NOT NULL, line_total TEXT NOT NULL, PRIMARY KEY (order_id, line_index), FOREIGN KEY (order_id) REFERENCES orders(id))`

### 4.3 `delivery.db` (Delivery Service — Semih)
- `districts(name TEXT PRIMARY KEY)`
- `district_distances(district_a TEXT NOT NULL, district_b TEXT NOT NULL, distance_km REAL NOT NULL, PRIMARY KEY (district_a, district_b))` *(same bidirectional + self-pair seeding as Ordering)*
- `couriers(id TEXT PRIMARY KEY, name TEXT NOT NULL, pin TEXT NOT NULL, current_district TEXT NOT NULL, online INTEGER NOT NULL, active_order_id INTEGER)`
  *(Seeded from `data/couriers.json` with `online = 0`, `active_order_id = NULL`.)*
- `active_jobs(order_id INTEGER PRIMARY KEY, courier_id TEXT NOT NULL UNIQUE, restaurant_district TEXT NOT NULL, customer_district TEXT, FOREIGN KEY (courier_id) REFERENCES couriers(id))`
- `waiting_queue(seq INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL UNIQUE, restaurant_district TEXT NOT NULL, customer_district TEXT)`

---

## 5. Pythonic Style, Clock, Logging & Prohibitions Checklist

### Required Patterns (Checked in PR Reviews)
- **Type Hints Everywhere:** Every function/method parameter, return type, and dataclass field is typed (`list[OrderLine]`, `str | None`, `Decimal`).
- **Idiomatic Python (Not "Java in Python"):**
  - `@dataclass(frozen=True)` for immutable value objects (`Money`, `OpeningHours`, `OrderLine`, `DeliveryAddress`).
  - `Enum` for `OrderStatus`.
  - `@property` instead of `get_...()` boilerplate.
  - `Protocol` in `domain/ports.py` for every repository, gateway, and `Clock`.
  - Cohesive modules (`models.py`, `service.py`, `errors.py`) instead of one-class-per-file habit.
- **GRASP & SOLID Comments:** Document key responsibilities in comments/docstrings using the exact names from DCDs (`# GRASP Information Expert (BR-13)`, `# SOLID DIP: domain owns CatalogGateway`).
- **Clock Pattern:** If `FOODFLOW_TIME` is set (e.g., `2026-11-20T21:30`), record startup delta (`offset = target_dt - datetime.now()`) so `clock.now()` starts at `FOODFLOW_TIME` and advances smoothly; in tests, inject `FixedClock(datetime(2026, 11, 20, 21, 30))`.
- **Logging Format:** One file handler per service (`logs/<service>.log`) using standard `logging`:
  `%(asctime)s | %(levelname)s | <service> | %(message)s` — log **every incoming API request** and **every domain/HTTP refusal** (`400`, `404`, `409`, `503`).

### Strictly Forbidden (Automatic PR Rejection)
- ❌ Any ORM (`SQLAlchemy`, `SQLModel`, `Django ORM`, `Peewee`, `Tortoise`, `Pony`).
- ❌ Storing Pydantic models directly in the DB, or importing FastAPI/Pydantic/`sqlite3`/`httpx` inside `domain/`.
- ❌ `pickle`, `shelve`, or dumping objects with `__dict__`.
- ❌ Reading another service's SQLite database or files.
- ❌ Business rules inside FastAPI routers (`api/`) or `client/`.
- ❌ Using `datetime.now()` directly inside `domain/` or tests.

---

## 6. Minimum `pytest` Coverage Matrix (Target: 25+ Meaningful Tests; Brief Minimum: 10)

| Service / Area | Owner | Mandatory Tests |
|---|---|---|
| `services/catalog/tests/` | Mustafa | `BR-10` open/closed (incl. overnight `11:00-02:00` with `FixedClock`), `F8`/`BR-17` price & availability, SQLite DAL round-trip, ≥2 `TestClient` API tests. |
| `services/ordering/tests/` | Necip & Furkan | `BR-1..14`, `BR-17` price snapshot, **domain test with fake `CatalogGateway` & fake `DeliveryGateway`** (incl. `503` no-half-save), SQLite DAL round-trip & order-number restore, ≥2 `TestClient` API tests. |
| `services/delivery/tests/` | Semih | `BR-15` nearest courier + tie-break + FIFO queue, `BR-16` single job & wrong-courier pick-up refusal, **domain test with fake `OrderingGateway`**, SQLite DAL round-trip, ≥2 `TestClient` API tests. |
| `client/tests/` | Ediz | Command parsing, role switching, friendly `400/404/409/503` rendering with mocked `httpx`. |
| `tests/test_contracts.py` | Furkan | Contract test verifying Ordering's `HttpxCatalogGateway` / `HttpxDeliveryGateway` against real Catalog & Delivery FastAPI apps via `httpx.ASGITransport`. |

---

## 7. Team Git & PR Workflow

1. **Always branch from latest `main`:**
   - Phase 1 Design PRs: `docs/i3-dcd-catalog`, `docs/i3-dcd-dsd-ordering`, `docs/i3-dcd-dsd-delivery`, `docs/i3-analysis-ssds`
   - Phase 2–3 Code PRs *(only after `i3-design` tag)*: `feat/i3-scaffolding`, `feat/i3-catalog`, `feat/i3-ordering-domain`, `feat/i3-ordering-dal-api`, `feat/i3-delivery`, `feat/i3-client`
2. **Wait for 1+ teammate review** before merging any PR into `main`.
3. **Keep diagrams synced:** If any class, method, or endpoint changes during coding, update the matching `.puml`/`.png` and `docs/design/i3-api-contract.md` in the **same PR**.
4. **Update `docs/ai-usage-log.md`** with any AI-assisted work in your PR.
5. **Never commit runtime artifacts:** Do not commit `.venv/`, `__pycache__/`, `runtime/`, `logs/`, `*.db`, or `docs/peer-evaluation.pdf`.
