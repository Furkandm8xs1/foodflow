# Use-Case Model — Iteration 3 (D1.2)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-28 (Necip Toksöz):** Updated the Use-Case Model for the Iteration 3 Python 3.12+ microservices architecture without adding new functional features (`F1–F18` and `BR-1..BR-18` remain unchanged).
>   - Relabeled out-of-scope use cases `UC14` and `UC15` from `(I3)` to `(Future)` because Iteration 3 is a language port and microservice decomposition with no new end-user features.
>   - Added an **Owning Service(s)** column to the Brief Use Cases table mapping each use case to `Catalog (8001)`, `Ordering (8002)`, `Delivery (8003)`, and cross-service calls.
>   - Added explicit **downstream service unavailable (`503`) extensions** with zero half-saved state guarantees to all three fully dressed use cases: **UC5** (*Catalog down on Place Order*), **UC10** (*Delivery down on Accept Order — Demo Step 6*), and **UC13** (*Ordering down on Pick Up / Deliver*).
>   - Updated storage and logging references from `data/state/*.json` / `logs/foodflow.log` to per-service SQLite databases (`catalog.db`, `ordering.db`, `delivery.db`) and per-service audit logs (`logs/catalog.log`, `logs/ordering.log`, `logs/delivery.log`), and replaced the duplicated Mermaid diagram with the single-source PlantUML PNG.
> - **Iteration 2:** Expanded the use-case model to 13 active use cases across 3 actors (`Customer`, `Restaurant Owner`, `Courier`) with 3 fully dressed use cases (`UC5`, `UC10`, `UC13`).

---

## 1. Whole-Product UML Use-Case Diagram (Three Actors)

Use cases active in Iteration 3 (`F1–F18`, `BR-1..BR-18`) are marked with **`[Active]`**; out-of-scope future use cases (`UC14`, `UC15`) are unmarked. PlantUML source is stored at [`diagrams/use-cases.puml`](diagrams/use-cases.puml).

![Whole-Product UML Use-Case Diagram](diagrams/use-cases.png)

---

## 2. Brief Use Cases (All Iteration 3 Use Cases)

| ID | Use Case | Primary Actor | Owning Service(s) | Brief Description & Governed Rules |
|---|---|---|---|---|
| **UC1** | Identify Customer | Customer | Ordering (`8002`) | Customer registers with a name, unique e-mail containing `@` (`BR-8`), and a delivery address in a known district (`BR-4`), or logs in with an existing e-mail. New customers are persisted immediately in `ordering.db` (`F1`, `F17`, `BR-18`). |
| **UC2** | Browse & Filter Restaurants | Customer | Catalog (`8001`) | Customer lists all restaurants or filters by cuisine and/or district (case- and Turkish-diacritic-insensitive), viewing each restaurant's ID, name, cuisine, district, minimum basket, and live `OPEN` / `CLOSED` status at the service's `Clock` (`F2`, `F3`, `F9`, `BR-10`). |
| **UC3** | View Menu | Customer | Catalog (`8001`) | Customer selects a restaurant and views its menu grouped by category with two-decimal `TL` prices and `[AVAILABLE]` / `[UNAVAILABLE]` indicators (`F4`, `BR-1`, `BR-5`, `BR-17`). |
| **UC4** | Manage Cart | Customer | Ordering (`8002`) → Catalog (`8001`) | Identified customer adds available items (`1–20` units, `BR-1`) from a single currently open restaurant (`BR-2`, `BR-10`, `BR-17`), merges duplicate items (`BR-3`), changes quantities, removes items, clears the cart, and views live subtotal, distance-based delivery fee, and total (`F5`, `BR-5`, `BR-12`). Refuses closed restaurants, unavailable items, or `503` when Catalog is unreachable. |
| **UC5** | Place Order | Customer | Ordering (`8002`) → Catalog (`8001`) | Identified customer places a cash-on-delivery order from an open restaurant once the cart meets `minimumBasket` and all items remain available, fixing snapshot lines and distance-based delivery fee (`F6`, `F9`, `F10`, `F15`, `F17`, `BR-4..BR-7`, `BR-10..BR-12`, `BR-14`, `BR-17`, `BR-18`). **Fully dressed below.** |
| **UC6** | Cancel Order | Customer | Ordering (`8002`) | Identified customer cancels one of their own orders while its status is still `PLACED`, transitioning it to terminal `CANCELLED` and persisting the change in `ordering.db` (`F11`, `F17`, `BR-13`, `BR-14`, `BR-18`). Refused if the order is already `ACCEPTED`, `READY`, `PICKED_UP`, `DELIVERED`, `REJECTED`, or `CANCELLED`. |
| **UC7** | Track Customer Orders | Customer | Ordering (`8002`) | Identified customer lists all of their persisted orders with order number, restaurant, status (`PLACED` .. `DELIVERED` / `REJECTED` / `CANCELLED`), total, prep time or rejection reason, and assigned courier if any (`F7`, `F16`, `BR-6`, `BR-14`, `BR-18`). |
| **UC8** | Identify Restaurant Owner | Restaurant Owner | Catalog (`8001`) | Restaurant owner switches into an owner session by verifying a valid restaurant ID and matching `ownerPin` against Catalog (`F8`, `F11`, `BR-9`). Wrong IDs or PINs are refused and logged to `logs/catalog.log` (`F18`). |
| **UC9** | Manage Menu | Restaurant Owner | Catalog (`8001`) | Authenticated owner adds a new menu item (name, category, positive price, `BR-1`), changes an existing item's price (`BR-1`), or marks an item available/unavailable (`BR-17`), persisting the updated menu in `catalog.db` (`F8`, `F17`, `BR-18`) without altering already placed orders in `ordering.db` (`BR-7`). |
| **UC10** | Process Order | Restaurant Owner | Ordering (`8002`) → Delivery (`8003`) | Authenticated owner lists incoming/open orders, accepts a `PLACED` order with a `5–90` min prep time (`BR-13`, requesting automatic courier assignment or queueing from Delivery per `BR-15`) or rejects it with a reason (`BR-13`), and later marks an `ACCEPTED` order `READY` (`F11`, `F13`, `F16`, `F17`, `BR-13..BR-16`, `BR-18`). **Fully dressed below.** |
| **UC11** | Identify Courier | Courier | Delivery (`8003`) | Courier switches into a courier session by verifying a valid courier ID (`C01..C06`) and matching `pin` against Delivery (`F12`, `F14`, `BR-9`). |
| **UC12** | Go Online / Offline | Courier | Delivery (`8003`) → Ordering (`8002`) | Authenticated courier goes `online` (immediately receiving the oldest waiting `ACCEPTED`/`READY` order if `waiting_queue` is non-empty and notifying Ordering, `BR-15`) or goes `offline` (refused if the courier currently holds an active undelivered job, `BR-16`), persisting state in `delivery.db` (`F12`, `F13`, `F17`, `BR-18`). |
| **UC13** | Deliver Order | Courier | Delivery (`8003`) → Ordering (`8002`) | Authenticated courier views their assigned job, picks up a `READY` order (`PICKED_UP`), and delivers it (`DELIVERED`), updating Ordering first, then moving the courier's current district to the delivery district in `delivery.db` and auto-assigning the next waiting order if any (`F13`, `F14`, `F16`, `F17`, `BR-14..BR-16`, `BR-18`). **Fully dressed below.** |

---

## 3. Fully Dressed Use Case 1: Place Order (UC5)

- **Scope:** FoodFlow Platform (Python 3.12+ Microservices & HTTP Console Client — `Ordering :8002` calling `Catalog :8001`)
- **Level:** User goal
- **Primary Actor:** Customer
- **Stakeholders and Interests:**
  - *Customer:* Wants transparent distance-based delivery fees, clear validation messages when a restaurant is closed or minimum basket is not met, an immutable receipt, and durable order history across service restarts.
  - *Restaurant Owner:* Wants orders accepted only during opening hours, only for currently available items, and only when the subtotal meets `minimumBasket`.
  - *Platform Operator:* Requires every placed order and refusal to be persisted atomically in `ordering.db` (`BR-18`), logged in `logs/ordering.log` (`F18`), and never half-saved when `Catalog` is unreachable.
- **Preconditions:**
  - `Catalog (8001)` and `Ordering (8002)` have started cleanly with valid SQLite databases (`catalog.db`, `ordering.db`, `BR-18`).
  - The customer is logged in (`UC1`) and has populated a cart with one or more items from a single restaurant (`UC4`, `BR-1`, `BR-2`, `BR-3`).
- **Success Guarantee (Postconditions):**
  - A new `Order` is created in `ordering.db` with the next unique, strictly increasing order number (`1001, 1002, ...`, `BR-6`) and initial status `PLACED` (`BR-6`, `BR-14`).
  - Every cart item is copied into an immutable `OrderLine` snapshot (`item_id`, `item_name`, `unit_price`, `quantity`, `line_total`) from Catalog's live menu so future Catalog edits cannot alter it (`BR-7`, `BR-17`).
  - The distance-based delivery fee (`15.00 TL + 7.00 TL × ceil(distanceKm)`, `BR-12`) and `total = subtotal + delivery_fee` (`BR-5`) are fixed on the order.
  - The customer's cart is cleared in the same SQLite transaction as saving the order (`BR-7`, `BR-18`), and the operation is logged to `logs/ordering.log` (`F18`).
- **Trigger:** The customer enters the `order` command in the Console Client (`POST /customers/{id}/orders` on Ordering).

### Main Success Scenario
1. The customer requests to place an order for their current cart.
2. Ordering verifies that the customer exists (`BR-4`) and that their persisted cart in `ordering.db` is non-empty (`BR-4`).
3. Ordering queries Catalog (`GET /restaurants/{restaurantId}/menu`) for the restaurant's live opening status (`BR-10`), `minimumBasket` (`BR-11`), and live menu items (`BR-17`).
4. Ordering confirms the restaurant is currently open (`BR-10`), verifies every cart item is still marked `available` (`BR-17`), builds immutable `OrderLine` snapshots from live Catalog prices, and verifies `subtotal >= minimumBasket` (`BR-11`).
5. Ordering looks up the road distance (`km`) in its own `districts` table (`ordering.db`) between the restaurant's district and the customer's delivery district (`sameDistrictKm = 2.0` if identical) and calculates `deliveryFee = 15.00 + 7.00 × ceil(km)` and `total = subtotal + deliveryFee` (`BR-5`, `BR-12`).
6. Ordering allocates the next increasing order number (`BR-6`), creates the `Order` with status `PLACED` (`BR-6`, `BR-14`), and atomically saves the order, its `OrderLine` snapshots, and the empty cart in one SQLite transaction (`BR-7`, `BR-18`).
7. Ordering writes an `OK` entry to `logs/ordering.log` (`F18`) and returns `201 Created`; the Console Client prints the formatted cash-on-delivery receipt.

### Extensions (Business Rule Violations & Failure Flows)
- **2a. No customer is currently identified in the Console Client session (`BR-4`, `BR-9`):**
  1. The client refuses the command locally before calling Ordering and prompts the user to register or log in (`UC1`).
- **2b. The customer's cart is empty (`BR-4`, `BR-9`):**
  1. Ordering refuses with `409 Conflict`, logs the refusal to `logs/ordering.log` (`F18`), and consumes no order number.
- **3a. Catalog Service (`8001`) is stopped, unreachable, or times out after bounded `GET` retries (`503 Service Unavailable`):**
  1. Ordering catches the gateway failure, returns `503 Service Unavailable` with a friendly message, and logs the refusal to `logs/ordering.log` (`F18`).
  2. No order is created, no order number is consumed, and the customer's cart remains intact in `ordering.db` (`BR-18`).
- **4a. The restaurant is closed at Catalog's current `Clock` time (`BR-10`, `BR-9`):**
  1. Whether today is missing from `openingHours` or the current time falls outside both today's interval and yesterday's overnight carry-over (`end < start`), Ordering refuses with `409 Conflict` and logs the refusal (`F18`).
  2. The cart and order-number sequence remain unchanged.
- **4b. An item in the cart was marked `unavailable` in Catalog after being added (`BR-17`, `BR-9`):**
  1. Ordering refuses with `409 Conflict`, names the unavailable item, instructs the customer to remove it from the cart, and logs the refusal (`F18`).
  2. No order is created and remaining cart lines stay intact.
- **4c. Cart subtotal is strictly less than the restaurant's `minimumBasket` (`BR-11`, `BR-9`):**
  1. Ordering refuses with `400 Validation Error`, displays the current subtotal alongside the required `minimumBasket` in `TL`, and logs the refusal (`F18`).
  2. The cart remains unchanged so the customer can add more items (`UC4`).
- **4d. An item's price was changed in Catalog while in the cart (`BR-17`, `BR-5`):**
  1. Because Ordering persists only item IDs and quantities in `cart_lines`, step 4 evaluates against Catalog's live price before snapshotting; if the updated subtotal still satisfies `minimumBasket` (`BR-11`), checkout proceeds using the live price.
- **7a. Customer later cancels the placed order before owner action (`UC6`, `BR-13`, `BR-14`):**
  1. While status is `PLACED`, the customer issues `cancel <orderId>` (`POST /orders/{id}/cancel`); Ordering transitions the order to `CANCELLED`, persists it in `ordering.db` (`BR-18`), and logs the cancellation (`F18`).
  2. If the order is no longer `PLACED` (e.g., already `ACCEPTED`), Ordering refuses with `409 Conflict`.
- **7b. SQLite persistence failure when committing the order (`BR-18`):**
  1. Ordering rolls back the transaction, reports the error clearly, logs the failure (`F18`), and returns no false receipt.
- **\*a. Invalid command arguments or syntax at any step (`BR-9`):**
  1. The Console Client displays a clear one-line error message without crashing and keeps the prompt running.

---

## 4. Fully Dressed Use Case 2: Process Order (UC10 — Accept / Reject / Ready)

- **Scope:** FoodFlow Platform (Python 3.12+ Microservices & HTTP Console Client — `Ordering :8002` calling `Delivery :8003`)
- **Level:** User goal
- **Primary Actor:** Restaurant Owner
- **Secondary Actors / Collaborators:** Courier (receives automatic assignment from `Delivery :8003` upon acceptance, `BR-15`)
- **Stakeholders and Interests:**
  - *Restaurant Owner:* Wants to review incoming `PLACED` orders for their own restaurant only, set realistic preparation times (`5–90` min) or reject unfulfillable orders with a clear reason, and signal couriers when food is `READY`.
  - *Customer:* Wants accurate preparation estimates, clear rejection reasons, and automatic courier dispatch once accepted.
  - *Courier:* Wants fair, deterministic assignment to the nearest free online courier (`BR-15`, `BR-16`).
- **Preconditions:**
  - The restaurant owner has authenticated against `Catalog (8001)` (`UC8`, valid `restaurantId` and `ownerPin`).
- **Success Guarantee (Postconditions):**
  - Accepted orders transition `PLACED → ACCEPTED` in `ordering.db` with a recorded preparation time (`5–90` min, `BR-13`, `BR-14`) **only after** `Delivery (8003)` confirms either immediate assignment (`ASSIGNED` to the nearest free online courier, `BR-15`, `BR-16`) or FIFO queuing (`WAITING` in `delivery.db`, `BR-15`).
  - Rejected orders transition `PLACED → REJECTED` in `ordering.db` with a non-blank rejection reason (`BR-13`, `BR-14`).
  - Prepared orders transition `ACCEPTED → READY` in `ordering.db` (`BR-14`), enabling pickup by the assigned courier (`BR-16`).
  - All transitions and refusals are persisted (`BR-18`) and logged (`logs/ordering.log`, `logs/delivery.log`, `F18`).
- **Trigger:** Authenticated restaurant owner runs `orders`, `accept`, `reject`, or `ready` in the Console Client.

### Main Success Scenario (Accept → Dispatch → Mark Ready)
1. The restaurant owner requests the list of orders for their restaurant (`GET /restaurants/{id}/orders` on Ordering, `F11`, `F16`).
2. Ordering returns the restaurant's orders with order numbers, items, totals, statuses, and assigned couriers.
3. The owner selects a `PLACED` order of their restaurant and submits `accept <orderId> <prepMinutes>` (`POST /orders/{id}/accept`).
4. Ordering validates **in memory** that the order exists, belongs to this restaurant, has status `PLACED` (`BR-13`, `BR-14`), and has `5 <= prepMinutes <= 90` (`BR-13`) — without modifying `ordering.db` yet.
5. Ordering calls Delivery (`POST /assignments` with `orderId`, `restaurantDistrict`, `customerDistrict`). Delivery finds the nearest free online courier measured by road distance from the courier's current district to the restaurant's district (tie-breaking by lowest courier ID, `BR-15`, `BR-16`), records the courier's active job in `delivery.db`, and returns `200` (`ASSIGNED`, `courierId`).
6. Ordering transitions the order to `ACCEPTED` with `prepMinutes` and `assignedCourierId`, commits the update to `ordering.db` (`BR-18`), logs the operation to `logs/ordering.log` (`F18`), and confirms acceptance and the assigned courier.
7. Once food preparation finishes, the owner submits `ready <orderId>` (`POST /orders/{id}/ready`).
8. Ordering verifies the order belongs to this restaurant and is currently `ACCEPTED` (`BR-14`), transitions it to `READY`, commits to `ordering.db` (`BR-18`), logs the event (`F18`), and confirms the order is `READY` for courier pickup.

### Extensions (Business Rule Violations & Failure Flows)
- **1a. User is not logged in as a restaurant owner or enters wrong `restaurantId` / `ownerPin` (`BR-9`):**
  1. Catalog refuses login (`400`/`404`), logs the failed attempt (`logs/catalog.log`, `F18`), and leaves session state unchanged.
- **3a. Owner chooses to reject a `PLACED` order instead of accepting (`BR-13`, `BR-14`):**
  1. Owner submits `reject <orderId> <reason>` (`POST /orders/{id}/reject`).
  2. Ordering verifies ownership, `status == PLACED`, and non-blank reason (`BR-13`), transitions the order to terminal `REJECTED`, commits to `ordering.db` (`BR-18`), logs the event (`F18`), and confirms rejection without calling Delivery (use case ends).
- **3a1. Rejection reason is missing or blank (`BR-13`, `BR-9`):**
  1. Ordering refuses with `400 Validation Error`, logs the refusal (`F18`), and keeps the order `PLACED`.
- **4a. Order ID does not exist or belongs to a different restaurant (`BR-9`):**
  1. Ordering refuses (`404`/`400`), logs the refusal (`F18`), never calls Delivery, and leaves the order untouched.
- **4b. Order is not in `PLACED` status (e.g., already `CANCELLED`, `ACCEPTED`, `READY`, `REJECTED`, or `DELIVERED` — `BR-13`, `BR-14`):**
  1. Ordering refuses with `409 Conflict`, logs the refusal (`F18`), never calls Delivery, and makes no changes.
- **4c. Preparation time is `< 5` or `> 90` minutes, or not an integer (`BR-13`, `BR-9`):**
  1. Ordering refuses with `400 Validation Error`, logs the refusal (`F18`), never calls Delivery, and keeps the order `PLACED`.
- **5a. Two or more free online couriers are at the exact same shortest distance to the restaurant (`BR-15`):**
  1. Delivery deterministically selects the courier with the lexicographically lowest courier ID (e.g., `C01` over `C06`) and continues at step 6.
- **5b. No online courier is currently free (all couriers are offline or busy — `BR-15`, `BR-16`):**
  1. Delivery records the order in `waiting_queue` in `delivery.db` in acceptance order (`BR-15`) and returns `200` with `status: "WAITING"` and `courierId: null`.
  2. Ordering transitions the order to `ACCEPTED` with `assignedCourierId = null`, commits to `ordering.db` (`BR-18`), and informs the owner that the order is waiting for the next free courier.
  3. Step 7 (`ACCEPTED → READY`) remains allowed even while waiting (`BR-14`).
- **5c. Delivery Service (`8003`) is stopped, unreachable, or times out (`503 Service Unavailable` — Demo Step 6):**
  1. `HttpxDeliveryGateway` fails fast on timeout/connection error (no blind retry on `POST /assignments`) and raises `ServiceUnavailableError`.
  2. Ordering **skips** `order.accept()` and `orders.save()`, leaving the order strictly `PLACED` in `ordering.db` (zero half-saved state, `BR-18`).
  3. Ordering logs the refusal to `logs/ordering.log` (`F18`) and returns `503 Service Unavailable`; the owner simply retries once Delivery is back up.
- **8a. Owner tries to mark an order `READY` when its status is not `ACCEPTED` (`BR-14`):**
  1. Ordering refuses with `409 Conflict`, logs the refusal (`F18`), and leaves the order unchanged.

---

## 5. Fully Dressed Use Case 3: Deliver Order (UC13 — Pick Up & Deliver)

- **Scope:** FoodFlow Platform (Python 3.12+ Microservices & HTTP Console Client — `Delivery :8003` calling `Ordering :8002`)
- **Level:** User goal
- **Primary Actor:** Courier
- **Preconditions:**
  - The courier has authenticated against `Delivery (8003)` (`UC11`, valid `courierId` and `pin`), is `online` (`UC12`), and holds an active assigned job in `delivery.db` (`BR-15`, `BR-16`).
- **Success Guarantee (Postconditions):**
  - The assigned order transitions `READY → PICKED_UP` upon pickup and `PICKED_UP → DELIVERED` upon delivery in `ordering.db` (`BR-14`).
  - Upon `DELIVERED`, Delivery updates the courier's current district to the order's delivery district (`BR-15`) and clears the courier's active job atomically in `delivery.db` (`BR-16`, `BR-18`).
  - If `waiting_queue` is non-empty, Delivery immediately dequeues the oldest waiting order, notifies Ordering (`POST /orders/{id}/assign-courier`), and assigns it to this newly freed courier (`BR-15`, `BR-16`).
  - All state updates and refusals are persisted (`BR-18`) and logged (`logs/delivery.log`, `logs/ordering.log`, `F18`).
- **Trigger:** Authenticated courier runs `job`, `pickup`, or `deliver` in the Console Client.

### Main Success Scenario
1. The courier views their current active job (`GET /couriers/{id}/job` on Delivery, `F16`), seeing the order number, restaurant district, and customer delivery district.
2. The courier arrives at the restaurant and submits `pickup <orderId>` (`POST /couriers/{id}/pickup`).
3. Delivery verifies in `delivery.db` that this courier exists and holds `orderId` as their active job (`BR-16`), then calls Ordering (`POST /orders/{id}/picked-up`).
4. Ordering verifies the order is assigned to this courier (`BR-16`) and currently `READY` (`BR-14`), transitions it to `PICKED_UP` in `ordering.db` (`BR-18`), and returns `200`; Delivery logs the pickup to `logs/delivery.log` (`F18`) and confirms pickup.
5. Upon reaching the customer's address, the courier submits `deliver <orderId>` (`POST /couriers/{id}/deliver`).
6. Delivery verifies this courier holds `orderId` as their active job (`BR-16`), then calls Ordering (`POST /orders/{id}/delivered`).
7. Ordering verifies the order is assigned to this courier (`BR-16`) and currently `PICKED_UP` (`BR-14`), transitions it to terminal `DELIVERED` in `ordering.db` (`BR-18`), and returns `200`.
8. Only after Ordering confirms `200`, Delivery atomically updates the courier's current district to the delivery district (`BR-15`), clears their active job (`BR-16`), checks `waiting_queue` (`BR-15`), commits `delivery.db` (`BR-18`), logs the delivery (`F18`), and confirms completion.

### Extensions (Business Rule Violations & Failure Flows)
- **1a. Courier has no active job assigned (`F16`):**
  1. Delivery reports no active job (`activeJob: null`); the client informs the courier accordingly.
- **3a. Order number does not exist or is not this courier's active job (`BR-9`, `BR-16`):**
  1. Delivery refuses (`400`/`409`), logs the refusal to `logs/delivery.log` (`F18`), and leaves both databases unchanged.
- **3b. Order is not in `READY` status when `pickup` is requested (e.g., still `ACCEPTED` in kitchen, or already `PICKED_UP` / `DELIVERED` — `BR-14`, `BR-16`):**
  1. Ordering refuses `POST /orders/{id}/picked-up` with `409 Conflict`; Delivery propagates the refusal, logs it (`F18`), and leaves state unchanged.
- **4a. Ordering Service (`8002`) is stopped, unreachable, or times out during `pickup` (`503 Service Unavailable`):**
  1. Delivery catches the gateway failure, returns `503 Service Unavailable`, logs the refusal (`logs/delivery.log`, `F18`), and keeps the courier's active job unchanged in `delivery.db`.
- **6a. Another courier (not the assigned courier) attempts `deliver` (`BR-16`):**
  1. Delivery refuses the request, logs the refusal (`F18`), and leaves the order in `PICKED_UP`.
- **6b. Assigned courier attempts `deliver` before `pickup` (status is still `ACCEPTED` or `READY`, or already `DELIVERED` — `BR-14`, `BR-16`):**
  1. Ordering refuses `POST /orders/{id}/delivered` with `409 Conflict`; Delivery propagates the refusal, logs it (`F18`), and leaves courier location and active job unchanged in `delivery.db`.
- **7a. Ordering Service (`8002`) is stopped, unreachable, or times out during `deliver` (`503 Service Unavailable`):**
  1. Because Delivery calls Ordering **before** freeing the courier locally, Delivery catches the gateway failure, returns `503 Service Unavailable`, logs the refusal (`F18`), and keeps the courier's current district, active job, and `waiting_queue` untouched in `delivery.db` (zero half-saved state, `BR-18`).
- **8a. Waiting order queue is non-empty when the courier finishes delivery (`BR-15`, `BR-16`):**
  1. Immediately after committing the completed delivery and moving the courier to the delivery district, Delivery peeks the **oldest** waiting order in `waiting_queue`, notifies Ordering (`POST /orders/{nextId}/assign-courier`), and—upon `200`—atomically assigns that job to the courier and dequeues it in `delivery.db`.
  2. If Ordering is unreachable during this follow-up dispatch callback, the completed delivery itself still succeeds (`200`, `nextAssignedOrderId: null`) and the queued order stays safely in `waiting_queue`.
- **\*a. Courier attempts `offline` while holding an active job (`BR-16`):**
  1. Delivery refuses `POST /couriers/{id}/offline` with `409 Conflict`, logs the refusal (`F18`), and keeps the courier `online`.
