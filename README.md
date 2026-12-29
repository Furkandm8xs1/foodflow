# FoodFlow

FoodFlow is a food-ordering system built for the CSE3063 term project (Team 11). Iteration 3 is the final version. It rewrites the Iteration 2 Java console application in **Python 3.12** as **three FastAPI microservices** and an HTTP-only **console client**.

One console serves three roles: **customer**, **restaurant owner** and **courier**. An order goes from the customer's cart, through the owner's acceptance and a nearest-courier assignment, to delivery. Each service keeps its own data in its own SQLite file, so the data survives a restart.

## Services

| Service | Port | Owns (data) | Owns (rules) |
| --- | --- | --- | --- |
| Catalog | `8001` | Restaurants, menus, opening hours, owner PINs | F8 manage menu, BR-10 open/closed, item availability and live prices (BR-17) |
| Ordering | `8002` | Customers, carts, orders and their status, districts and distances for the fee | BR-1..BR-9, BR-11 minimum basket, BR-12 delivery fee, BR-13/BR-14 order status, BR-17 price snapshot, BR-18 |
| Delivery | `8003` | Couriers (online state, district, job), waiting queue, its own copy of districts | BR-15 nearest courier + FIFO waiting queue, BR-16 one job per courier, pick-up and delivery |
| Console client | - | Nothing | None. It reads a command, calls the right service and prints the result or a friendly error. |

No service reads another service's database; it asks the other service through its REST API (synchronous `httpx` calls, each with a timeout):

- Ordering → Catalog when an item is added to a cart and when an order is placed (is the restaurant open, does the item exist, is it available, what is its price).
- Ordering → Delivery when an owner accepts an order ("assign a courier for order N from district D").
- Delivery → Ordering when a courier picks up or delivers an order.

If the other service does not answer, the caller changes nothing and returns `503` with a friendly message. For example, if Delivery is down when an owner accepts an order, the order stays `PLACED`.

Each service has three tiers: `api/` (thin FastAPI routers and Pydantic DTOs) → `domain/` (rules, Protocols for repositories and gateways) ← `dal/` (hand-written `sqlite3` repositories and `httpx` gateways, no ORM).

## Requirements

- Python **3.12** or newer
- pip (the packages are in [`requirements.txt`](requirements.txt): FastAPI, uvicorn, httpx, pydantic, pytest)
- Docker and Docker Compose v2 (optional)

## Set-up

From the project root:

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

On Windows use `.venv\Scripts\pip` and `.venv\Scripts\python` instead of `.venv/bin/...`.

## Run the tests

```bash
.venv/bin/python -m pytest
```

This runs all 123 tests: Catalog 33, Ordering 16, Delivery 56, client 12, 3 cross-service contract tests and 3 infrastructure tests. You can also run one service at a time, for example `.venv/bin/python -m pytest services/delivery`. The tests use a fixed clock, temporary SQLite files and fake gateways; the contract tests in `tests/test_contracts.py` connect the real `httpx` gateways to the real FastAPI apps in the same process. No test needs a running service.

## Start the services

One script starts all three services (Catalog on 8001, Ordering on 8002, Delivery on 8003). Press `Ctrl+C` to stop all of them.

```bash
./run.sh
```

To start with the demo time (Friday 20 November 2026, 21:30; the clock keeps ticking from there):

```bash
FOODFLOW_TIME=2026-11-20T21:30 ./run.sh
```

The databases are written to `runtime/catalog/catalog.db`, `runtime/ordering/ordering.db` and `runtime/delivery/delivery.db`, and the logs to `logs/catalog.log`, `logs/ordering.log` and `logs/delivery.log`. Both folders are gitignored. On first start each service fills its database from the read-only files in [`data/`](data/) (`restaurants.json`, `districts.json`, `couriers.json`); these files are never changed. To start again from a clean state, stop the services and delete the `runtime/` folder.

Each service answers `GET /health`, and FastAPI serves its API documentation at `/docs` (for example http://127.0.0.1:8001/docs).

### Start one service by hand

This is useful for the "stop one service" demo step. Run each command in its own terminal:

```bash
DB_PATH=runtime/catalog/catalog.db LOG_PATH=logs/catalog.log .venv/bin/python -m uvicorn services.catalog.main:create_app --factory --port 8001
```

```bash
DB_PATH=runtime/ordering/ordering.db LOG_PATH=logs/ordering.log .venv/bin/python -m uvicorn services.ordering.main:create_app --factory --port 8002
```

```bash
DB_PATH=runtime/delivery/delivery.db LOG_PATH=logs/delivery.log .venv/bin/python -m uvicorn services.delivery.main:create_app --factory --port 8003
```

### Run with Docker (optional)

```bash
FOODFLOW_TIME=2026-11-20T21:30 docker compose up --build
```

Docker uses the same ports and keeps the data in `runtime/` and the logs in `logs/`. To stop only Delivery: `docker compose stop delivery`.

### Settings (environment variables)

| Variable | Default | Used by |
| --- | --- | --- |
| `FOODFLOW_TIME` | system time | All services. Start time of the clock, e.g. `2026-11-20T21:30`. |
| `DB_PATH` | `runtime/<service>/<service>.db` | Each service. Its own SQLite file. |
| `LOG_PATH` | `logs/<service>.log` | Each service. Its own log file. |
| `SEED_DATA_DIR` | `data` | Each service. Folder with the read-only JSON files. |
| `CATALOG_URL`, `ORDERING_URL`, `DELIVERY_URL` | `http://127.0.0.1:8001` / `8002` / `8003` | Services and the console client. |
| `HTTP_TIMEOUT_SECONDS` | `3.0` | Every service-to-service call and the client. |

## Start the console client

Start the services first, then in another terminal:

```bash
.venv/bin/python -m client.cli
```

Type `help` to see all commands. The prompt shows who is logged in, for example `customer ayse@example.com >`, `owner R01 >` or `courier C01 >`. A wrong command or a refused operation prints one `Sorry: ...` line and the client keeps running; if a service is stopped, the client says which one is not available.

| Role | Command | What it does | Service |
| --- | --- | --- | --- |
| Everyone | `restaurants [--cuisine NAME] [--district NAME]` | Lists restaurants with `OPEN`/`CLOSED` at the current time. | Catalog |
| Everyone | `menu RESTAURANT_ID` | Shows a menu grouped by category, marks unavailable items. | Catalog |
| Everyone | `couriers` | Lists couriers with their district and state. | Delivery |
| Everyone | `register --name NAME --email EMAIL --district DISTRICT --street STREET` | Registers a customer and logs them in. | Ordering |
| Everyone | `login customer EMAIL` | Logs in as a customer. | Ordering |
| Everyone | `login owner RESTAURANT_ID PIN` | Logs in as a restaurant owner. | Catalog |
| Everyone | `login courier COURIER_ID PIN` | Logs in as a courier. | Delivery |
| Everyone | `logout`, `help`, `exit` | Ends the role session, prints help, or exits. | - |
| Customer | `add ITEM_ID QTY`, `qty ITEM_ID QTY`, `remove ITEM_ID`, `clear`, `cart` | Manages the cart and shows subtotal, delivery fee and total. | Ordering |
| Customer | `order`, `orders`, `cancel ORDER_NUMBER` | Places an order, lists orders, cancels a `PLACED` order. | Ordering |
| Owner | `orders` | Lists the restaurant's orders. | Ordering |
| Owner | `accept ORDER_NUMBER PREP_MIN` | Accepts a `PLACED` order (5..90 min); Delivery assigns a courier or queues it. | Ordering |
| Owner | `reject ORDER_NUMBER --reason TEXT` | Rejects a `PLACED` order with a reason. | Ordering |
| Owner | `ready ORDER_NUMBER` | Marks an `ACCEPTED` order `READY`. | Ordering |
| Owner | `additem --name NAME --category CAT --price PRICE` | Adds a menu item. | Catalog |
| Owner | `price ITEM_ID NEW_PRICE` | Changes the live price (placed orders keep their price). | Catalog |
| Owner | `available ITEM_ID`, `unavailable ITEM_ID` | Marks an item available or unavailable. | Catalog |
| Courier | `online`, `offline`, `job` | Goes online or offline (refused with an active job), shows the current job. | Delivery |
| Courier | `pickup ORDER_NUMBER`, `deliver ORDER_NUMBER` | Picks up a `READY` order, delivers a `PICKED_UP` order. | Delivery |

The full command → endpoint map is in [section 6 of the API contract](docs/design/i3-api-contract.md).

Test logins: owner `R01` PIN `1120`; couriers `C01`..`C06` with PINs `1111`..`6666`. Order numbers start at `1001`.

## Demo script

The demo follows section 6 of the Iteration 3 brief. A recorded run of steps 2–7, including the log lines of the three services, is in [`docs/sample-run.txt`](docs/sample-run.txt).

1. Show the service decomposition, the API table and one cross-service sequence diagram (see the documentation links below).
2. Run the tests: `.venv/bin/python -m pytest services/catalog`, then `services/ordering`, `services/delivery`.
3. Start all services with `FOODFLOW_TIME=2026-11-20T21:30 ./run.sh`, then start the client.
   - `login owner R01 1120`, `price R01-01 150.00`, `unavailable R01-04`, `logout`
   - `login courier C01 1111`, `online`, `logout`, then `login courier C06 6666`, `online`, `logout`
4. Customer in Kadıköy:
   - `register --name Ayse Demir --email ayse@example.com --district Kadıköy --street Moda Cd 12`
   - `add R01-04 1` is refused (unavailable); `add R01-05 2`, `order` is refused (below the 150.00 TL minimum)
   - `add R01-01 2`, `order`: the delivery fee is 29.00 TL; `logout`
5. Owner and couriers:
   - `login owner R01 1120`, `accept 1001 20` (Delivery assigns C01), `ready 1001`, `logout`
   - `login courier C06 6666`, `pickup 1001` is refused (the order is C01's), `logout`
   - `login courier C01 1111`, `pickup 1001`, `deliver 1001`
   - Show `logs/catalog.log`, `logs/ordering.log` and `logs/delivery.log`.
6. Place a second order as the customer, stop the Delivery service, then `accept 1002 15` as owner R01: the client prints a friendly refusal and `orders` shows `#1002` still `PLACED`, with no courier taken. Start Delivery again.
7. Stop all services (`Ctrl+C`) and start them again with `./run.sh`: the menu changes, couriers, customer and orders are all still there.

## Repository layout

```text
services/
├── catalog/        # Catalog service (8001): api/, domain/, dal/, tests/, main.py, Dockerfile
├── ordering/       # Ordering service (8002): api/, domain/, dal/, tests/, main.py, Dockerfile
└── delivery/       # Delivery service (8003): api/, domain/, dal/, tests/, main.py, Dockerfile
client/             # HTTP-only console client: cli.py, api_client.py, formatter.py, tests/
tests/              # Cross-service contract tests (bonus) and infrastructure tests
data/               # Read-only seed data (restaurants.json, districts.json, couriers.json)
runtime/            # SQLite files, one per service (gitignored)
logs/               # One log file per service (gitignored)
docs/               # Analysis, design, API contract, OpenAPI exports, sample run, AI usage log
run.sh              # Starts the three services
docker-compose.yml  # Optional: the three services in Docker
requirements.txt, pyproject.toml
```

## Documentation

- **All analysis and design artifacts in one file (D1–D5, state machine, package diagram):** [`docs/Analysis-Design.pdf`](docs/Analysis-Design.pdf)
- **Analysis (D1):** [`docs/analysis/README.md`](docs/analysis/README.md), including the updated [SSDs and operation contracts](docs/analysis/ssds-and-contracts.md)
- **Service decomposition (D2):** [`docs/design/i3-service-decomposition.md`](docs/design/i3-service-decomposition.md)
- **API contract (D3):** [`docs/design/i3-api-contract.md`](docs/design/i3-api-contract.md) and the exported OpenAPI documents in [`docs/design/openapi/`](docs/design/openapi/)
- **Python DCDs (D4):** [Catalog](docs/design/i3-dcd-catalog.md), [Ordering](docs/design/i3-dcd-ordering.md), [Delivery](docs/design/i3-dcd-delivery.md)
- **Sequence diagrams (D5) and other diagrams:** [`docs/design/diagrams/`](docs/design/diagrams/)
- **Design overview:** [`docs/design/README.md`](docs/design/README.md)
- **Design-to-code traceability (D8):** [`docs/design/i3-design-to-code.md`](docs/design/i3-design-to-code.md)
- **Java-to-Python porting & Catalog verification (D8):** [`docs/design/i3-pythonic-porting-and-catalog.md`](docs/design/i3-pythonic-porting-and-catalog.md)
- **Design decisions and GRASP/SOLID check:** [`i3-design-decisions.md`](docs/design/i3-design-decisions.md), [`i3-grasp-solid-verification.md`](docs/design/i3-grasp-solid-verification.md)
- **Final report (D8):** [`docs/I3-report.pdf`](docs/I3-report.pdf)
- **Iteration plan and roles:** [`docs/iteration-plan.md`](docs/iteration-plan.md)
- **Sample run:** [`docs/sample-run.txt`](docs/sample-run.txt)
- **AI usage log:** [`docs/ai-usage-log.md`](docs/ai-usage-log.md)
