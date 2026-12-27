# API Specification & Cross-Service Contract (D3)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-26 (Furkan Ali Çetin):** Created the frozen REST API contract for all three FoodFlow Iteration 3 microservices (**Catalog `8001`**, **Ordering `8002`**, **Delivery `8003`**), extending the brief's minimal endpoint list to cover every Iteration 2 feature (`F1–F18`) and business rule (`BR-1..BR-18`). Standardized JSON casing (`camelCase`), money format, HTTP status codes (`400/404/409/503`), error envelope, cross-service failure rules, and Console Client command mapping. Exported OpenAPI documents will be placed under `docs/design/openapi/` once FastAPI apps are wired in Phase 3.
> - **2026-12-26 (Mustafa Örnek):** Validated all 9 Catalog Service (`8001`) endpoints against `F2–F4`, `F8`, `BR-1`, `BR-10`, `BR-17`, and `Ordering → Catalog` gateway requirements, and added canonical Catalog JSON payloads in Section 2.2.
> - **2026-12-27 (Furkan Ali Çetin, from Semih's D3 review V1–V5):** Standardized FastAPI `RequestValidationError` → `400` (`INVALID_REQUEST`) across all services; clarified Delivery `online` (`503` keeps courier offline), `pickup`/`deliver` (`404` courier-only, `409` wrong/unassigned order), `customerDistrict` authority on `/delivered`, and split Deliver failure handling between step 2 (`503`) and best-effort FIFO step 4 (`200`, `nextAssignedOrderId: null`).

---

## 1. Global API & Transport Conventions

Every service **must** adhere to these shared conventions so all 5 team members can build and test in parallel without integration drift.

| Convention | Contract Rule |
|---|---|
| **Base URLs (Local)** | Catalog: `http://localhost:8001` · Ordering: `http://localhost:8002` · Delivery: `http://localhost:8003` |
| **Base URLs (Docker Compose)** | Catalog: `http://catalog:8001` · Ordering: `http://ordering:8002` · Delivery: `http://delivery:8003` |
| **JSON Field Naming** | **`camelCase`** in all HTTP request/response payloads (matches the Iteration 3 brief and `data/*.json`: `prepMinutes`, `orderId`, `restaurantDistrict`, `courierId`, `itemId`, `minimumBasket`). Python domain/DAL code uses idiomatic **`snake_case`**; Pydantic DTOs in `api/` perform the mapping via `alias` / explicit conversion. |
| **Money Values** | Serialized as **2-decimal strings** in JSON (e.g., `"29.00"`, `"150.00"`), parsed into `Decimal` (`ROUND_HALF_UP`, `0.01`) in Python domain, and stored as `TEXT` in SQLite. Request bodies also accept numeric decimals (e.g., `150.0` or `"150.00"`) and normalize to 2-decimal `Decimal`. |
| **IDs & Normalization** | Restaurant IDs (`R01`), item IDs (`R01-01`), courier IDs (`C01`), and customer emails are matched **case-insensitively** and returned in canonical form (`R01`, `R01-01`, `C01`, lowercase email). Customer IDs are positive integers (`1`, `2`, …); order IDs are sequential integers starting at `1001` (`BR-6`). |
| **Timestamps** | ISO-8601 local date-time string without offset (e.g., `2026-11-20T21:30`), driven by each service's `FOODFLOW_TIME`-seeded `Clock`. |
| **Error Envelope** | Every non-2xx response returns JSON: `{"detail": "<clear user-facing refusal>", "code": "<MACHINE_CODE>"}`. All three services also register a FastAPI `RequestValidationError` handler returning **`400`** (`code: "INVALID_REQUEST"`) instead of FastAPI's default `422`, and log every refusal. |
| **HTTP Status Mapping** | **`400`** invalid input / domain validation error (bad quantity, `prepMinutes` outside `5..90`, unknown district, bad PIN, blank rejection reason, below minimum basket)<br>**`404`** unknown resource (restaurant, item, customer, order, courier)<br>**`409`** state/rule conflict (duplicate email, restaurant closed, item unavailable, cart from another restaurant, empty cart, invalid order transition, courier busy/not assigned/cannot go offline)<br>**`503`** downstream service unreachable or timed out (**caller leaves its own DB completely unchanged**). |
| **Timeouts & Retries** | Every outbound `httpx` call uses `timeout=float(os.getenv("HTTP_TIMEOUT_SECONDS", "3.0"))`. **Optional bonus:** `Ordering → Catalog` read-only `GET` calls retry up to **2 times** with short backoff (`0.1s`, `0.2s`) on transport error/timeout. Non-idempotent `POST` calls (`POST /assignments`, `picked-up`, `delivered`) are **never** blindly retried without idempotency keys. |
| **OpenAPI Export** | FastAPI auto-generates `/openapi.json` per service. In Phase 3, export to `docs/design/openapi/catalog-openapi.json`, `ordering-openapi.json`, and `delivery-openapi.json`. |

---

## 2. Catalog Service API (`8001`) — Owner: Mustafa Örnek

### 2.1 Endpoint Table

| Method | Path | Query / Request Body | Success Response | Error Codes | Rules |
|---|---|---|---|---|---|
| `GET` | `/health` | — | `200` `{"status": "ok", "service": "catalog", "time": "..."}` | — | Ops / Docker healthcheck |
| `GET` | `/restaurants` | `?cuisine=&district=` (optional, case & Turkish-diacritic insensitive) | `200` `[{"id", "name", "cuisine", "district", "minimumBasket", "open"}]` | — | F2, F3, BR-10 |
| `GET` | `/restaurants/{id}` | — | `200` `{"id", "name", "cuisine", "district", "minimumBasket", "open", "openingHours"}` | `404` | F2, BR-10, BR-11 |
| `GET` | `/restaurants/{id}/menu` | — | `200` `{"restaurantId", "restaurantName", "district", "minimumBasket", "open", "items": [{"id", "name", "category", "price", "available"}]}` | `404` | F4, BR-10, BR-17 |
| `GET` | `/restaurants/{id}/open` | `?at=2026-11-20T21:30` (optional; defaults to service `Clock`) | `200` `{"restaurantId", "open": true, "at": "2026-11-20T21:30"}` | `400`, `404` | BR-10 (incl. overnight hours) |
| `GET` | `/items/{itemId}` | — | `200` `{"restaurantId", "restaurantName", "restaurantDistrict", "minimumBasket", "open", "item": {"id", "name", "category", "price", "available"}}` | `404` | F5, BR-10, BR-17 (used by Ordering) |
| `POST` | `/owners/login` | `{"restaurantId": "R01", "pin": "1120"}` | `200` `{"restaurantId": "R01", "name": "Kebapçı Mehmet"}` | `400` (bad PIN), `404` (unknown restaurant) | F8, Owner auth |
| `POST` | `/restaurants/{id}/menu` | `{"name": "Baklava", "category": "Dessert", "price": "130.00"}` | `201` `{"id": "R01-07", "name": "Baklava", "category": "Dessert", "price": "130.00", "available": true}` | `400` (blank/price ≤ 0), `404` | F8, BR-1, BR-18 |
| `PATCH` | `/restaurants/{id}/menu/{itemId}` | `{"price": "150.00"}` and/or `{"available": false}` (at least one required) | `200` `{"id": "R01-01", "name": "Lahmacun", "category": "Main", "price": "150.00", "available": true}` | `400` (price ≤ 0 or empty body), `404` | F8, BR-1, BR-17, BR-18 |

> **Design Note:** `GET /items/{itemId}` allows `Ordering` (when handling `add R01-01 2`) to resolve the item's parent restaurant, live price, availability, minimum basket, and `open` flag in a single round-trip while still exposing `GET /restaurants/{id}/open?at=...` and `GET /restaurants/{id}/menu` as required by the brief.

### 2.2 Canonical Catalog Payloads

**`GET /items/R01-01` (`ItemWithRestaurantResponse` — consumed by `Ordering → Catalog`):**
```json
{
  "restaurantId": "R01",
  "restaurantName": "Kebapçı Mehmet",
  "restaurantDistrict": "Kadıköy",
  "minimumBasket": "150.00",
  "open": true,
  "item": {
    "id": "R01-01",
    "name": "Lahmacun",
    "category": "Main",
    "price": "150.00",
    "available": true
  }
}
```

**`GET /restaurants/R01/menu` (`RestaurantMenuResponse`):**
```json
{
  "restaurantId": "R01",
  "restaurantName": "Kebapçı Mehmet",
  "district": "Kadıköy",
  "minimumBasket": "150.00",
  "open": true,
  "items": [
    {
      "id": "R01-01",
      "name": "Lahmacun",
      "category": "Main",
      "price": "150.00",
      "available": true
    }
  ]
}
```

---

## 3. Ordering Service API (`8002`) — Domain: Necip Toksöz · DAL & API: Furkan Ali Çetin

### 3.1 Endpoint Table

| Method | Path | Query / Request Body | Success Response | Error Codes | Rules & Outbound Calls |
|---|---|---|---|---|---|
| `GET` | `/health` | — | `200` `{"status": "ok", "service": "ordering", "time": "..."}` | — | Ops / Docker healthcheck |
| `POST` | `/customers` | `{"name", "email", "district", "street"}` | `201` `{"id": 1, "name", "email", "district", "street"}` | `400` (invalid email/district/blank), `409` (duplicate email) | F1, BR-4, BR-8, BR-18 |
| `POST` | `/customers/login` | `{"email": "ali@example.com"}` | `200` `{"id": 1, "name", "email", "district", "street"}` | `400`, `404` | F1 |
| `POST` | `/customers/{id}/cart/items` | `{"itemId": "R01-01", "quantity": 2}` | `200` `CartResponse` | `400` (qty ≤ 0), `404` (customer/item), `409` (closed, unavailable, different restaurant), `503` (Catalog down) | F5, BR-1..3, BR-10, BR-12, BR-17 → **Calls Catalog** |
| `GET` | `/customers/{id}/cart` | — | `200` `CartResponse` (live prices refreshed when non-empty) | `404` (customer), `503` (Catalog down) | F6, BR-5, BR-12, BR-17 → **Calls Catalog** |
| `PATCH` | `/customers/{id}/cart/items/{itemId}` | `{"quantity": 3}` | `200` `CartResponse` | `400` (qty ≤ 0), `404` (customer/item not in cart), `503` (Catalog down) | F6, BR-1 → **Calls Catalog** |
| `DELETE` | `/customers/{id}/cart/items/{itemId}` | — | `200` `CartResponse` | `404` (customer/item not in cart), `503` (if non-empty & Catalog down) | F6, BR-2 |
| `DELETE` | `/customers/{id}/cart` | — | `200` Empty `CartResponse` | `404` (customer) | F6 |
| `POST` | `/customers/{id}/orders` | *(empty body)* | `201` `OrderResponse` (`status: "PLACED"`) | `400` (below minimum basket `BR-11`), `404` (customer), `409` (empty cart, restaurant closed, item unavailable), `503` (Catalog down) | F7, BR-4..7, BR-10..12, BR-17, BR-18 → **Calls Catalog** |
| `GET` | `/customers/{id}/orders` | — | `200` `[OrderResponse, ...]` | `404` (customer) | F7, F16, BR-18 |
| `GET` | `/orders/{id}` | — | `200` `OrderResponse` | `404` | F16 |
| `POST` | `/orders/{id}/cancel` | `{"customerId": 1}` *(or `{"customerEmail": "..."}`)* | `200` `OrderResponse` (`status: "CANCELLED"`) | `400` (not owner), `404` (order), `409` (not `PLACED`) | F11, BR-13, BR-14 |
| `GET` | `/restaurants/{id}/orders` | `?status=PLACED` (optional; omit for all orders of restaurant) | `200` `[OrderResponse, ...]` | `400` (invalid status) | F9, F16 |
| `POST` | `/orders/{id}/accept` | `{"prepMinutes": 20, "restaurantId": "R01"}` *(`restaurantId` optional for direct API tests; validated when supplied)* | `200` `OrderResponse` (`status: "ACCEPTED"`, `assignedCourierId: "C01" \| null`) | `400` (`prepMinutes` not in `5..90` or wrong restaurant), `404`, `409` (not `PLACED`), `503` (**Delivery down → order stays `PLACED`**) | F10, BR-13..15 → **Calls Delivery `POST /assignments`** |
| `POST` | `/orders/{id}/reject` | `{"reason": "Out of ingredients", "restaurantId": "R01"}` | `200` `OrderResponse` (`status: "REJECTED"`) | `400` (blank reason / wrong restaurant), `404`, `409` (not `PLACED`) | F10, BR-13, BR-14 |
| `POST` | `/orders/{id}/ready` | `{"restaurantId": "R01"}` *(optional for direct API calls)* | `200` `OrderResponse` (`status: "READY"`) | `400`, `404`, `409` (not `ACCEPTED`) | F10, BR-14 |
| `POST` | `/orders/{id}/picked-up` | `{"courierId": "C01"}` *(called by Delivery)* | `200` `OrderResponse` (`status: "PICKED_UP"`) | `400` (wrong courier), `404`, `409` (not `READY`) | F14, BR-14, BR-16 |
| `POST` | `/orders/{id}/delivered` | `{"courierId": "C01"}` *(called by Delivery)* | `200` `OrderResponse` (`status: "DELIVERED"`, includes `customerDistrict`) | `400` (wrong courier), `404`, `409` (not `PICKED_UP`) | F14, BR-14, BR-16 |
| `POST` | `/orders/{id}/assign-courier` | `{"courierId": "C01"}` *(called by Delivery on FIFO auto-dispatch)* | `200` `OrderResponse` (`assignedCourierId: "C01"`) | `404`, `409` (not `ACCEPTED`/`READY` or already assigned) | BR-15 (waiting queue sync) |

### 3.2 Canonical Ordering Payloads

**`CartResponse`:**
```json
{
  "customerId": 1,
  "restaurantId": "R01",
  "restaurantName": "Kebapçı Mehmet",
  "restaurantDistrict": "Kadıköy",
  "minimumBasket": "150.00",
  "lines": [
    {
      "itemId": "R01-01",
      "itemName": "Lahmacun",
      "unitPrice": "150.00",
      "quantity": 1,
      "lineTotal": "150.00",
      "available": true
    }
  ],
  "subtotal": "150.00",
  "deliveryFee": "29.00",
  "total": "179.00"
}
```
*(When the cart is empty: `restaurantId`, `restaurantName`, `restaurantDistrict`, `minimumBasket` are `null`, `lines` is `[]`, and `subtotal`, `deliveryFee`, `total` are `"0.00"`.)*

**`OrderResponse`:**
```json
{
  "id": 1001,
  "status": "ACCEPTED",
  "customerId": 1,
  "customerEmail": "ali@example.com",
  "customerDistrict": "Kadıköy",
  "deliveryStreet": "Moda Caddesi 5",
  "restaurantId": "R01",
  "restaurantName": "Kebapçı Mehmet",
  "restaurantDistrict": "Kadıköy",
  "lines": [
    {
      "itemId": "R01-01",
      "itemName": "Lahmacun",
      "unitPrice": "150.00",
      "quantity": 2,
      "lineTotal": "300.00"
    }
  ],
  "subtotal": "300.00",
  "deliveryFee": "29.00",
  "total": "329.00",
  "prepMinutes": 20,
  "rejectionReason": null,
  "assignedCourierId": "C01"
}
```

---

## 4. Delivery Service API (`8003`) — Owner: Semih

### 4.1 Endpoint Table

| Method | Path | Request Body | Success Response | Error Codes | Rules & Outbound Calls |
|---|---|---|---|---|---|
| `GET` | `/health` | — | `200` `{"status": "ok", "service": "delivery", "time": "..."}` | — | Ops / Docker healthcheck |
| `GET` | `/couriers` | — | `200` `[CourierResponse, ...]` | — | F12, F16 (`couriers` command) |
| `POST` | `/couriers/login` | `{"courierId": "C01", "pin": "1111"}` | `200` `CourierResponse` | `400` (bad PIN), `404` | F12, Courier auth |
| `POST` | `/couriers/{id}/online` | *(empty)* | `200` `CourierStatusResponse` (includes `assignedOrderId` if dequeued from waiting queue) | `404`, `409` (busy with active job), `503` (Ordering down during FIFO sync → courier stays **offline**) | F12, BR-15, BR-16 → **Calls Ordering `assign-courier` if queue non-empty** |
| `POST` | `/couriers/{id}/offline` | *(empty)* | `200` `CourierStatusResponse` | `404`, `409` (holding active job — BR-16) | F12, BR-16 |
| `POST` | `/assignments` | `{"orderId": 1001, "restaurantDistrict": "Kadıköy", "customerDistrict": "Kadıköy"}` *(`customerDistrict` optional, stored for `GET /couriers/{id}/job`; Ordering's `/delivered` response is authoritative for moving the courier)* | `200` `{"orderId": 1001, "courierId": "C01", "status": "ASSIGNED"}` **or** `{"orderId": 1001, "courierId": null, "status": "WAITING"}` | `400` (unknown district), `409` (order already assigned/queued) | BR-15 (nearest online free courier, tie-break by ID, else FIFO queue) |
| `GET` | `/couriers/{id}/job` | — | `200` `{"courierId": "C01", "activeOrderId": 1001, "restaurantDistrict": "Kadıköy", "customerDistrict": "Kadıköy"}` *(or `activeOrderId: null`)* | `404` | F16 |
| `POST` | `/couriers/{id}/pickup/{orderId}` | *(empty)* | `200` `{"courierId": "C01", "orderId": 1001, "status": "PICKED_UP"}` | `404` (unknown courier only), `409` (not assigned to this courier `BR-16`, unassigned order, or order not `READY` `BR-14`), `503` (Ordering down) | F14, BR-14, BR-16 → **Calls Ordering `POST /orders/{orderId}/picked-up`** |
| `POST` | `/couriers/{id}/deliver/{orderId}` | *(empty)* | `200` `{"courierId": "C01", "orderId": 1001, "status": "DELIVERED", "currentDistrict": "Kadıköy", "nextAssignedOrderId": null}` | `404` (unknown courier only), `409` (not assigned to this courier `BR-16`, unassigned order, or order not `PICKED_UP` `BR-14`), `503` (Ordering down on `/delivered` → courier job unchanged) | F14, BR-14..16 → **Calls Ordering `POST /orders/{orderId}/delivered`**, frees courier & moves to authoritative `customerDistrict`, then best-effort FIFO queue dispatch |

### 4.2 Canonical Delivery Payloads

**`CourierResponse` / `CourierStatusResponse`:**
```json
{
  "id": "C01",
  "name": "Ahmet Kaya",
  "currentDistrict": "Kadıköy",
  "online": true,
  "activeOrderId": null
}
```
> **First-Start Seed Rule (BR-18 / Demo Step 3):** When `delivery.db` is initialized from `data/couriers.json`, all couriers (`C01..C06`) start **`online = false`** (`activeOrderId = null`) in their home district.

---

## 5. Cross-Service Transaction & Failure Rules (Mandatory)

| Cross-Service Flow | Order of Operations (Atomicity Rule) | Behavior on Downstream `503` / Timeout |
|---|---|---|
| **Add to Cart / Place Order** (`Ordering → Catalog`) | 1. Validate customer & local cart state.<br>2. Call Catalog (`GET /items/{itemId}` or `GET /restaurants/{id}/menu`) to verify open (`BR-10`), availability & live price (`BR-17`), and minimum basket (`BR-11`).<br>3. Commit cart/order to `ordering.db`. | Return `503`. Cart is unchanged; no order is created. |
| **Accept Order** (`Ordering → Delivery`) | 1. Load order from `ordering.db`; verify `PLACED`, restaurant match, and `5 <= prepMinutes <= 90` **in memory**.<br>2. Call `POST /assignments` on Delivery.<br>3. Only on `200`, update order to `ACCEPTED` (+ `assignedCourierId`) and commit `ordering.db`. | Return `503` (`"Delivery service is unavailable..."`). Order stays **`PLACED`** in `ordering.db` (Demo Step 6). |
| **Pick Up Order** (`Delivery → Ordering`) | 1. Verify courier exists and `courier.active_order_id == order_id` (`BR-16`).<br>2. Call `POST /orders/{id}/picked-up` on Ordering.<br>3. Propagate Ordering's `400/404/409` refusal or return `200`. | Return `503`. Delivery DB unchanged; order remains `READY`. |
| **Deliver Order** (`Delivery → Ordering`) | 1. Verify courier exists (`404`) and `courier.active_order_id == order_id` (`409`, `BR-16`).<br>2. Call `POST /orders/{id}/delivered` on Ordering.<br>3. Only on `200`, update courier (`current_district = customerDistrict`, `active_order_id = None`) and commit `delivery.db`.<br>4. Best-effort FIFO waiting-queue dispatch: if queue non-empty, call Ordering `POST /orders/{nextId}/assign-courier` before committing dequeue. | **Step 2 failure:** Return `503`; courier still holds the active job in `delivery.db`.<br>**Step 4 failure:** Return `200` with `nextAssignedOrderId: null`, keep entry queued, log warning (repaired by next dispatch/online event). |

---

## 6. Console Client Command → Service Endpoint Map (Owner: Ediz Sivrikaya)

The Console Client (`client/`) holds **no business logic** and maps each Iteration 2 command directly to its owning service:

| Role | CLI Command | Target Service & Endpoint |
|---|---|---|
| Anyone | `restaurants [--cuisine X] [--district Y]` | Catalog `GET /restaurants?cuisine=X&district=Y` |
| Anyone | `menu <restaurantId>` | Catalog `GET /restaurants/{id}/menu` |
| Anyone | `couriers` | Delivery `GET /couriers` |
| Anyone | `register --name ... --email ... --district ... --street ...` | Ordering `POST /customers` |
| Anyone | `login customer <email>` | Ordering `POST /customers/login` |
| Anyone | `login owner <restaurantId> <pin>` | Catalog `POST /owners/login` |
| Anyone | `login courier <courierId> <pin>` | Delivery `POST /couriers/login` |
| Customer | `add <itemId> <qty>` | Ordering `POST /customers/{id}/cart/items` |
| Customer | `qty <itemId> <qty>` | Ordering `PATCH /customers/{id}/cart/items/{itemId}` |
| Customer | `remove <itemId>` | Ordering `DELETE /customers/{id}/cart/items/{itemId}` |
| Customer | `clear` | Ordering `DELETE /customers/{id}/cart` |
| Customer | `cart` | Ordering `GET /customers/{id}/cart` |
| Customer | `order` | Ordering `POST /customers/{id}/orders` |
| Customer | `cancel <orderId>` | Ordering `POST /orders/{id}/cancel` |
| Customer | `orders` | Ordering `GET /customers/{id}/orders` |
| Owner | `orders [PLACED]` | Ordering `GET /restaurants/{id}/orders?status=...` |
| Owner | `accept <orderId> <prepMinutes>` | Ordering `POST /orders/{id}/accept` |
| Owner | `reject <orderId> <reason...>` | Ordering `POST /orders/{id}/reject` |
| Owner | `ready <orderId>` | Ordering `POST /orders/{id}/ready` |
| Owner | `additem --name ... --category ... --price ...` | Catalog `POST /restaurants/{id}/menu` |
| Owner | `price <itemId> <newPrice>` | Catalog `PATCH /restaurants/{id}/menu/{itemId}` |
| Owner | `available <itemId>` / `unavailable <itemId>` | Catalog `PATCH /restaurants/{id}/menu/{itemId}` |
| Courier | `online` / `offline` | Delivery `POST /couriers/{id}/online` \| `/offline` |
| Courier | `job` | Delivery `GET /couriers/{id}/job` |
| Courier | `pickup <orderId>` | Delivery `POST /couriers/{id}/pickup/{orderId}` |
| Courier | `deliver <orderId>` | Delivery `POST /couriers/{id}/deliver/{orderId}` |
