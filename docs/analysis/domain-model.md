# Conceptual Domain Model — Iteration 3 (D1.4)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-28 (Necip Toksöz):** Updated the Conceptual Domain Model to group real-world FoodFlow concepts by the three Iteration 3 bounded contexts (**Catalog**, **Ordering**, and **Delivery**) while staying strictly conceptual (**no operations, no Python/Java types, and no software/API/DAL/gateway classes**).
>   - Added `WaitingQueueEntry` in the Delivery Context to make the FIFO waiting queue (`BR-15`) explicit as a domain concept alongside `Courier`.
>   - Grouped `District` and `DistrictDistance` as shared geographic reference concepts seeded independently into `ordering.db` and `delivery.db` (no shared database).
>   - Removed `lineTotal` from conceptual `CartLine` (keeping `quantity`) to reflect that a persisted cart holds item references and quantities while live prices are evaluated from `MenuItem` (`BR-17`).
>   - Replaced the duplicated Mermaid diagram with the single-source PlantUML PNG (`diagrams/domain-model.png`).
> - **Iteration 2:** Expanded the conceptual model to three actor specializations (`Customer`, `RestaurantOwner`, `Courier`), `OpeningHours`, `District`/`DistrictDistance`, and `OrderStatus`.

---

## 1. Conceptual Domain Class Diagram

This conceptual domain model captures the real-world concepts, domain attributes, named associations, multiplicities, and generalization relationships of FoodFlow in Iteration 3. It intentionally contains **no operations, no programming-language types, and no software/UI/HTTP/DAL classes** — software boundaries and REST gateways belong in the Design Class Diagrams (D4).

PlantUML source is stored at [`diagrams/domain-model.puml`](diagrams/domain-model.puml).

![Conceptual Domain Model](diagrams/domain-model.png)

---

## 2. Conceptual Model Notes & Business Rule Alignment

1. **Generalization (`PlatformParticipant` → `Customer`, `RestaurantOwner`, `Courier`):**
   - Models the three human roles interacting with FoodFlow as specializations of a single conceptual participant supertype while keeping their distinct authentication and domain attributes (`email` for `Customer`, `ownerPin` for `RestaurantOwner`, `id`/`pin`/`onlineStatus` for `Courier`).
2. **Bounded Contexts & Service Ownership (New in Iteration 3):**
   - **Catalog Context (`Port 8001`):** Owns `RestaurantOwner`, `Restaurant`, `OpeningHours`, and `MenuItem`.
   - **Ordering Context (`Port 8002`):** Owns `Customer`, `DeliveryAddress`, `Cart`, `CartLine`, `Order`, `OrderLine`, and `OrderStatus`.
   - **Delivery Context (`Port 8003`):** Owns `Courier` and `WaitingQueueEntry`.
   - Cross-context associations shown conceptually above (such as `CartLine → MenuItem` or `Order → Courier`) are implemented in D4 as **ID references resolved synchronously over REST** so no service ever shares another service's SQLite database.
3. **District & Distance Network (`BR-12`, `BR-15`):**
   - `Restaurant`, `DeliveryAddress`, and `Courier` are each associated with `1` `District`.
   - `DistrictDistance` captures the symmetric road distance (`distanceKm`) between pairs of distinct `District`s, while `District.sameDistrictKm` (`2.0 km`) applies within the same district. Because both Ordering (`BR-12` delivery fees) and Delivery (`BR-15` nearest courier) need distances, each service seeds its own independent copy of `data/districts.json`.
4. **Opening Hours (`0..7`, `BR-10`):**
   - A `Restaurant` has `0..7` `OpeningHours` entries (at most one per day of the week). A day with `0` entries means the restaurant is closed all day; an entry where `closeTime` is earlier than `openTime` (`11:00–02:00`) spans past midnight into the following day.
5. **Live Menu vs. Immutable Order Snapshot (`BR-7`, `BR-17`):**
   - `CartLine` points conceptually to a live `MenuItem` (`refers to`), so owner price changes and `available` toggles in Catalog immediately affect carts and future checkouts (`BR-17`).
   - `OrderLine` intentionally has **no association to `MenuItem`**. It is an independent snapshot copying `itemId`, `itemName`, `unitPrice`, `quantity`, and `lineTotal` at placement time (`BR-7`, `BR-17`).
6. **Order Lifecycle, Single Active Courier Job & FIFO Queue (`BR-13..BR-16`):**
   - `Order` transitions strictly through `OrderStatus` values (`BR-14`).
   - An `Order` is assigned to `0..1` `Courier` (`0` while `PLACED`, `REJECTED`, `CANCELLED`, or represented by a `WaitingQueueEntry` in the FIFO queue; `1` once dispatched).
   - Conversely, a `Courier` holds `0..1` `active job` (undelivered `Order`), enforcing `BR-16` ("at most one active job").
