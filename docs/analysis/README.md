# Requirements Analysis Document (RAD) & Analysis Models — Iteration 3 (D1)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-29 (Mustafa Örnek):** Updated the analysis index from the Iteration 2 Java monolith to the Iteration 3 Python 3.12+ microservices architecture (**Catalog `8001`**, **Ordering `8002`**, **Delivery `8003`**, and **HTTP Console Client**), reflecting the updated 46-term Glossary, service-owned features & `503` use-case extensions, microservice `FURPS+` non-functional requirements, bounded-context conceptual Domain Model, and updated SSDs/operation contracts.

This directory contains the complete Iteration 3 updated Analysis deliverables (**D1**) for **FoodFlow (Team 11)**, synchronized with the final Python 3.12+ microservices codebase.

## Contents

1. **Vision, Use Cases, Glossary & FURPS+ Requirements**
   - [`vision.md`](vision.md): Problem statement, stakeholders and active actors (*Customer*, *Restaurant Owner*, *Courier*), Iteration 3 three-service + console-client scope (`F1–F18`, `BR-1..BR-18`), database-per-service SQLite persistence (`catalog.db`, `ordering.db`, `delivery.db`), `FOODFLOW_TIME` clock assumptions, and `503` no-half-save guarantees.
   - [`use-cases.md`](use-cases.md) & [`diagrams/use-cases.puml`](diagrams/use-cases.puml) (`.png`): Whole-product 3-actor UML use-case model, brief specifications for all 13 active use cases (`UC1–UC13`) with owning service mappings, and **fully dressed specifications** with numbered business-rule and `503` service-down failure extensions for:
     - `UC5: Place Order` (`Ordering :8002 → Catalog :8001`)
     - `UC10: Process Order (Accept / Reject / Ready)` (`Ordering :8002 → Delivery :8003`)
     - `UC13: Deliver Order (Pick Up & Deliver)` (`Delivery :8003 → Ordering :8002`)
   - [`glossary.md`](glossary.md): 46 domain and microservice terms across Iterations 1–3 with definitions, `Owning Service` mappings, aliases, and `BR-1 .. BR-18` cross-references.
   - [`requirements.md`](requirements.md): Traceability matrices mapping `F1–F18` (with owning services) and `BR-1 .. BR-18` to `UC1–UC13`, plus checkable microservice `FURPS+` non-functional requirements (per-service SQLite isolation, damaged-state protection, no-half-save `503` resilience, HTTP timeouts & bounded `GET` retries, `logs/<service>.log`, `FOODFLOW_TIME` `Clock` injection, one-command startup, and 3-tier hand-written DAL constraints).

2. **System Sequence Diagrams (SSDs) & Conceptual Operation Contracts**
   - [`ssds-and-contracts.md`](ssds-and-contracts.md): Black-box `:FoodFlow` system sequence diagrams (with `loop` / `alt` / `opt` extension frames, target service annotations, and `503` unavailable-service extensions) and untyped conceptual operation contracts for:
     - [`diagrams/ssd-place-order.puml`](diagrams/ssd-place-order.puml) (`.png`) — *Place Order* (& *Cancel Order*)
     - [`diagrams/ssd-process-order.puml`](diagrams/ssd-process-order.puml) (`.png`) — *Process Order (Accept / Reject / Ready)*
     - [`diagrams/ssd-deliver-order.puml`](diagrams/ssd-deliver-order.puml) (`.png`) — *Deliver Order (Pick Up & Deliver)*
     - [`diagrams/ssd-manage-menu.puml`](diagrams/ssd-manage-menu.puml) (`.png`) — *Manage Menu*
     - [`diagrams/ssd-courier-online.puml`](diagrams/ssd-courier-online.puml) (`.png`) — *Go Online / Offline*

3. **Conceptual Domain Model**
   - [`domain-model.md`](domain-model.md) & [`diagrams/domain-model.puml`](diagrams/domain-model.puml) (`.png`): Conceptual domain class diagram grouped by the three microservice bounded contexts (*Catalog*, *Ordering*, *Delivery*) showing cross-context conceptual identity references (strictly conceptual: no operations, no Python/Java implementation types, and no software/API/DAL/gateway classes).
