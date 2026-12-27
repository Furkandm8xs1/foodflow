# System Sequence Diagrams and Operation Contracts — Iteration 3 (D1)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-27 (Ediz Sivrikaya):** Updated all five SSDs and the operation contracts to the Python microservice system.
>   - `:System` is still a black box. It now means the whole FoodFlow system: the console client plus the Catalog (`8001`), Ordering (`8002`) and Delivery (`8003`) services. The HTTP calls between services are internal, so they are shown in the design sequence diagrams (D5), not in the SSDs.
>   - New `else` branch in SSD 1, 2, 3 and 5: when a service that the operation needs does not answer, the system refuses with a "service unavailable" message and saves nothing (new NFR of the service architecture, see `requirements.md`). SSD 4 (Manage Menu) uses only the Catalog service, so it has no such branch.
>   - SSD 1 now shows the refusals of `registerCustomer` / `loginCustomer` (BR-4, BR-8) and that a customer can cancel only their own order. SSD 3 shows the refusal of a wrong courier PIN. SSD 2 `listRestaurantOrders` takes a status filter.
>   - Added Section 6: which service owns each system operation and which console client command starts it.
>   - Contracts: every contract now names the service that owns the rule. "Persisted" now means "persisted by the owning service in its own database" (BR-18). Every cross-service contract has a new rule for the case where the other service does not answer. Added **CO6 `addItem`** and **CO7 `goOnline` / `goOffline`**, because they also cross a service boundary.
>   - The mermaid copies of the diagrams were replaced by the PlantUML PNGs, so there is only one source for each diagram.
> - **Iteration 2:** First version with five SSDs (Place Order, Process Order, Deliver Order, Manage Menu, Go Online/Offline) and contracts CO1–CO5.

Each System Sequence Diagram (SSD) treats `:System` as a black box. It shows the system events of one actor with conceptual parameters (no Python types), what the system returns, and `loop` / `alt` / `opt` frames for the extensions. PlantUML sources are stored under [`diagrams/`](diagrams/).

---

## 1. SSD 1 — Place Order (`UC5` & `UC6`)

Source: [`diagrams/ssd-place-order.puml`](diagrams/ssd-place-order.puml)

![SSD 1 — Place Order](diagrams/ssd-place-order.png)

---

## 2. SSD 2 — Process Order (`UC10`: Accept / Reject / Ready)

Source: [`diagrams/ssd-process-order.puml`](diagrams/ssd-process-order.puml)

![SSD 2 — Process Order](diagrams/ssd-process-order.png)

---

## 3. SSD 3 — Deliver Order (`UC13`: Pick Up & Deliver)

Source: [`diagrams/ssd-deliver-order.puml`](diagrams/ssd-deliver-order.puml)

![SSD 3 — Deliver Order](diagrams/ssd-deliver-order.png)

---

## 4. SSD 4 — Manage Menu (`UC9`)

Source: [`diagrams/ssd-manage-menu.puml`](diagrams/ssd-manage-menu.puml)

![SSD 4 — Manage Menu](diagrams/ssd-manage-menu.png)

---

## 5. SSD 5 — Go Online / Offline (`UC12`)

Source: [`diagrams/ssd-courier-online.puml`](diagrams/ssd-courier-online.puml)

![SSD 5 — Go Online / Offline](diagrams/ssd-courier-online.png)

---

## 6. System Operations → Owning Service → Console Command

The SSDs do not show the services, but every system operation is owned by exactly one service (Information Expert at service level). The console client only turns a command into one HTTP call; it holds no rules. The endpoints are defined in [`../design/i3-api-contract.md`](../design/i3-api-contract.md).

| System operation (SSD) | Console command | Owning service | Other service it asks |
|---|---|---|---|
| `registerCustomer(name, email, district, street)` | `register` | Ordering | — |
| `loginCustomer(email)` | `login customer EMAIL` | Ordering | — |
| `listRestaurants(cuisine, district)` | `restaurants` | Catalog | — |
| `viewMenu(restaurantId)` | `menu ID` | Catalog | — |
| `addItem(itemId, quantity)` | `add ITEM QTY` | Ordering | Catalog (open? available? price?) |
| `placeOrder()` | `order` | Ordering | Catalog (open? available? price?) |
| `cancelOrder(orderNumber)` | `cancel N` | Ordering | — |
| `loginOwner(restaurantId, ownerPin)` | `login owner ID PIN` | Catalog | — |
| `listRestaurantOrders(status)` | `orders` (as owner) | Ordering | — |
| `acceptOrder(orderNumber, prepMinutes)` | `accept N MIN` | Ordering | Delivery (assign a courier) |
| `rejectOrder(orderNumber, reason)` | `reject N REASON` | Ordering | — |
| `markOrderReady(orderNumber)` | `ready N` | Ordering | — |
| `addMenuItem(name, category, price)` | `additem` | Catalog | — |
| `changeItemPrice(itemId, newPrice)` | `price ITEM PRICE` | Catalog | — |
| `setItemAvailability(itemId, available)` | `available ITEM` / `unavailable ITEM` | Catalog | — |
| `loginCourier(courierId, pin)` | `login courier ID PIN` | Delivery | — |
| `goOnline()` / `goOffline()` | `online` / `offline` | Delivery | Ordering (only when a waiting order is assigned) |
| `viewCurrentJob()` | `job` | Delivery | — |
| `pickUpOrder(orderNumber)` | `pickup N` | Delivery | Ordering (change order status) |
| `deliverOrder(orderNumber)` | `deliver N` | Delivery | Ordering (change order status) |

---

## 7. Conceptual Operation Contracts (Core Operations)

*(Parameters are untyped per conceptual modelling convention; Python types belong in the per-service Design Class Diagrams, D4.)*

**Rule for every contract that asks another service (NFR of the service architecture):** if the other service does not answer in time, the operation is refused with a "service unavailable" message, **no** postcondition below becomes true, and the refusal is logged by the calling service.

### CO1: `placeOrder()`
- **Cross References:** `UC5: Place Order`
- **Owning service:** Ordering (asks Catalog for the live restaurant and item data)
- **Preconditions:**
  - A `Customer` is identified with a valid `DeliveryAddress` in a known `District` (`BR-4`).
  - `Cart` is non-empty and associated with one `Restaurant` (`BR-2`, `BR-4`).
  - `Restaurant` is open at the current clock instant (`BR-10`).
  - Every `MenuItem` referenced by a `CartLine` in `Cart` currently has `available = true` (`BR-17`).
  - `Cart.subtotal >= Restaurant.minimumBasket` (`BR-11`).
- **Postconditions:**
  - A new `Order` `o` was created with the next increasing `number` (`BR-6`) and `o.status = PLACED` (`BR-6`, `BR-14`).
  - For each `CartLine` in `Cart`, an immutable `OrderLine` snapshot was created copying `itemId`, `itemName`, `unitPrice`, `quantity`, and `lineTotal` (`BR-7`, `BR-17`).
  - `o.deliveryFee` was set to `15.00 + 7.00 × ceil(distanceKm)` between `Restaurant.district` and `DeliveryAddress.district` (`BR-12`), and `o.total = o.subtotal + o.deliveryFee` (`BR-5`).
  - `Cart` lines and restaurant association were cleared (`BR-7`).
  - `o` was persisted by Ordering in its own database (`BR-18`) and the operation was logged (`F18`).

### CO2: `acceptOrder(orderNumber, prepMinutes)`
- **Cross References:** `UC10: Process Order`
- **Owning service:** Ordering (order status); Delivery (courier assignment, `BR-15`)
- **Preconditions:**
  - A `RestaurantOwner` is authenticated for `Restaurant` `r`.
  - `Order` `o` with `orderNumber` exists, belongs to `r`, and has `o.status = PLACED` (`BR-13`, `BR-14`).
  - `5 <= prepMinutes <= 90` (`BR-13`).
- **Postconditions:**
  - `o.status` became `ACCEPTED` and `o.preparationMinutes` became `prepMinutes` (`BR-13`, `BR-14`).
  - If at least one `Courier` had `online = true` and no active job, `o` was associated with the free online `Courier` `c` minimizing road distance from `c.currentDistrict` to `r.district` (ties broken by lowest `c.id`), and `o` became `c`'s active job (`BR-15`, `BR-16`).
  - Otherwise, `o` was appended to the FIFO waiting order queue (`BR-15`).
  - Delivery persisted the courier / queue change and Ordering persisted the order (`BR-18`); both logged it (`F18`).
  - **If Delivery does not answer:** `o.status` stays `PLACED`, no courier and no queue entry were changed.

### CO3: `rejectOrder(orderNumber, reason)` & `cancelOrder(orderNumber)`
- **Cross References:** `UC10: Process Order`, `UC6: Cancel Order`
- **Owning service:** Ordering
- **Preconditions:**
  - `Order` `o` exists and has `o.status = PLACED` (`BR-13`, `BR-14`).
  - For `rejectOrder`: caller is the authenticated owner of `o`'s restaurant and `reason` is non-blank (`BR-13`).
  - For `cancelOrder`: caller is the `Customer` who placed `o` (`BR-13`).
- **Postconditions:**
  - For `rejectOrder`: `o.status` became `REJECTED` and `o.rejectionReason` became `reason` (`BR-13`, `BR-14`).
  - For `cancelOrder`: `o.status` became `CANCELLED` (`BR-13`, `BR-14`).
  - Updated `Order` state was persisted by Ordering (`BR-18`) and logged (`F18`).

### CO4: `markOrderReady(orderNumber)` & `pickUpOrder(orderNumber)`
- **Cross References:** `UC10: Process Order`, `UC13: Deliver Order`
- **Owning service:** Ordering for `markOrderReady`; Delivery for `pickUpOrder` (checks `BR-16`, then asks Ordering to change the status)
- **Preconditions:**
  - For `markOrderReady`: caller is the authenticated owner of `o`'s restaurant and `o.status = ACCEPTED` (`BR-14`).
  - For `pickUpOrder`: caller is the `Courier` assigned to `o` and `o.status = READY` (`BR-14`, `BR-16`).
- **Postconditions:**
  - `o.status` became `READY` (for `markOrderReady`) or `PICKED_UP` (for `pickUpOrder`) (`BR-14`).
  - Updated `Order` state was persisted by Ordering (`BR-18`) and logged (`F18`).
  - **If Ordering does not answer (`pickUpOrder`):** `o.status` stays `READY` and the courier keeps the job.

### CO5: `deliverOrder(orderNumber)`
- **Cross References:** `UC13: Deliver Order`
- **Owning service:** Delivery (courier, queue, `BR-15`, `BR-16`); Ordering (order status, `BR-14`)
- **Preconditions:**
  - Caller is the `Courier` `c` assigned to `Order` `o`, and `o.status = PICKED_UP` (`BR-14`, `BR-16`).
- **Postconditions:**
  - `o.status` became `DELIVERED` (`BR-14`).
  - `c.currentDistrict` became `o.deliveryAddress.district` (`BR-15`), and `o` was cleared as `c`'s active job (`BR-16`).
  - If the waiting order queue was non-empty, the oldest waiting `Order` `w` was removed from the queue and assigned as `c`'s new active job (`BR-15`, `BR-16`).
  - Ordering persisted the order, Delivery persisted the courier and queue (`BR-18`); both logged it (`F18`).
  - **If Ordering does not answer:** `o.status` stays `PICKED_UP`, `c` keeps `o` as its active job and its district does not change.

### CO6: `addItem(itemId, quantity)`
- **Cross References:** `UC5: Place Order`
- **Owning service:** Ordering (cart rules); asks Catalog for the restaurant and item data
- **Preconditions:**
  - A `Customer` is identified (`BR-4`).
  - `MenuItem` `m` with `itemId` exists, `m.available = true`, and its `Restaurant` `r` is open at the current clock instant (`BR-10`, `BR-17`).
  - `quantity` is a whole number from 1 to 20 (`BR-1`).
  - `Cart` is empty or already holds items of `r` (`BR-2`).
- **Postconditions:**
  - If `Cart` was empty, `Cart` became associated with `r` (`BR-2`).
  - If `Cart` already had a `CartLine` for `m`, its `quantity` was increased by `quantity`, up to at most 20 (`BR-1`, `BR-3`); otherwise a new `CartLine` with `m` and `quantity` was created.
  - The `CartLine` uses the live price of `m` from Catalog (`BR-17`).
  - The cart was persisted by Ordering (`BR-18`) and the operation was logged (`F18`).
  - **If Catalog does not answer:** `Cart` is unchanged.

### CO7: `goOnline()` & `goOffline()`
- **Cross References:** `UC12: Go Online / Offline`
- **Owning service:** Delivery (asks Ordering only when a waiting order is assigned)
- **Preconditions:**
  - A `Courier` `c` is logged in.
  - For `goOffline`: `c` has no active job (`BR-16`).
- **Postconditions:**
  - For `goOnline`: `c.online` became `true`. If the waiting order queue was non-empty and `c` had no active job, the oldest waiting `Order` `w` was removed from the queue and became `c`'s active job, and `w` was associated with `c` (`BR-15`, `BR-16`).
  - For `goOffline`: `c.online` became `false` (`BR-16`).
  - Delivery persisted `c` and the queue (`BR-18`) and logged the operation (`F18`).
  - **If Ordering does not answer while `w` is assigned:** `c` and the queue are unchanged.
