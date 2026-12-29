# Software Design Document (SDD) — Iteration 3 (`i3-design` → Final)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-26 (Furkan Ali Çetin):** Updated the Software Design Document index from Iteration 2 (`i2-design`, Java monolith) to Iteration 3 (`i3-design`, Python 3.12+ microservices: Catalog `8001`, Ordering `8002`, Delivery `8003`, Console Client). Added D2 Service Decomposition, D3 Frozen API Contract, updated Package Diagram, updated SQLite DAL & Gateway Design, and Ordering DAL/API Python DCD.
> - **2026-12-29 (Furkan Ali Çetin):** Linked all exported PNG diagrams (including `i3-component-diagram.png`, `package-diagram.png`, `i3-dcd-ordering-dal-api.png`, Necip's Ordering DCDs/DSDs/Order State Machine, and Ediz's exported OpenAPI JSON documents) so every artifact matches the final Python codebase.

---

## 1. D2 — Service Decomposition & Architecture Rationale

- **Service Decomposition (D2):** [`i3-service-decomposition.md`](i3-service-decomposition.md) (`service → data → rules → calls` table + ½-page cohesion/coupling rationale)
- **Component / Context Diagram (D2):** [`diagrams/i3-component-diagram.puml`](diagrams/i3-component-diagram.puml) · [`diagrams/i3-component-diagram.png`](diagrams/i3-component-diagram.png)
- **Three-Tier & Package Architecture Rationale:** [`architecture.md`](architecture.md)
- **Updated Package Diagram:** [`diagrams/package-diagram.puml`](diagrams/package-diagram.puml) · [`diagrams/package-diagram.png`](diagrams/package-diagram.png)
- **SQLite Per-Service DAL & `httpx` Gateway Design:** [`dal-design.md`](dal-design.md)
- **Design Decisions & Changes During Coding (D8 Report Input):** [`i3-design-decisions.md`](i3-design-decisions.md)
- **Java-to-Python Porting & Catalog GRASP/SOLID Verification (D8 Report Input):** [`i3-pythonic-porting-and-catalog.md`](i3-pythonic-porting-and-catalog.md)
- **Delivery GRASP/SOLID & Mechanical Architecture Verification:** [`i3-grasp-solid-verification.md`](i3-grasp-solid-verification.md)
- **Design-to-Code Traceability Table (D8 Report Input):** [`i3-design-to-code.md`](i3-design-to-code.md)
- **Python Developer & Folder Contract:** [`../guides/i3-python-dev-guide.md`](../guides/i3-python-dev-guide.md)

---

## 2. D3 — API Specification & OpenAPI Documents

- **Frozen REST API Contract (all 3 services + Console Client map):** [`i3-api-contract.md`](i3-api-contract.md)
- **Exported FastAPI OpenAPI Specs (Ready):**
  - [`openapi/catalog-openapi.json`](openapi/catalog-openapi.json) *(Catalog `8001`)*
  - [`openapi/ordering-openapi.json`](openapi/ordering-openapi.json) *(Ordering `8002`)*
  - [`openapi/delivery-openapi.json`](openapi/delivery-openapi.json) *(Delivery `8003`)*

---

## 3. D4 — Design Class Diagrams (Python 3.12+ Types, Per Service)

| Service / Slice | Owner | PlantUML Source & Exported PNG | Status |
|---|---|---|---|
| **Catalog Service (`8001`)** — full Python DCD ([`i3-dcd-catalog.md`](i3-dcd-catalog.md)) | Mustafa Örnek | [`diagrams/i3-dcd-catalog.puml`](diagrams/i3-dcd-catalog.puml) · [`.png`](diagrams/i3-dcd-catalog.png) | Ready |
| **Ordering Service (`8002`)** — Domain & Gateways DCD ([`i3-dcd-ordering.md`](i3-dcd-ordering.md)) | Necip Toksöz | [`i3-dcd-ordering-domain-model.puml`](diagrams/i3-dcd-ordering-domain-model.puml) · [`.png`](diagrams/i3-dcd-ordering-domain-model.png) · [`domain-service.puml`](diagrams/i3-dcd-ordering-domain-service.puml) · [`.png`](diagrams/i3-dcd-ordering-domain-service.png) | Ready |
| **Ordering Service (`8002`)** — SQLite DAL, API & Wiring DCD | Furkan Ali Çetin | [`diagrams/i3-dcd-ordering-dal-api.puml`](diagrams/i3-dcd-ordering-dal-api.puml) · [`.png`](diagrams/i3-dcd-ordering-dal-api.png) | Ready |
| **Delivery Service (`8003`)** — full 4-part Python DCD ([`i3-dcd-delivery.md`](i3-dcd-delivery.md)) | Semih | [`i3-dcd-delivery-domain-model.puml`](diagrams/i3-dcd-delivery-domain-model.puml) · [`domain-service`](diagrams/i3-dcd-delivery-domain-service.puml) · [`dal`](diagrams/i3-dcd-delivery-dal.puml) · [`api`](diagrams/i3-dcd-delivery-api.puml) (+ `.png`) | Ready |
| **Order State Machine** — updated for microservices | Necip Toksöz | [`diagrams/i3-order-state-machine.puml`](diagrams/i3-order-state-machine.puml) · [`.png`](diagrams/i3-order-state-machine.png) | Ready |

---

## 4. D5 — Cross-Service & Failure Design Sequence Diagrams (DSD)

| Flow | Owner | PlantUML Source & Exported PNG | Status |
|---|---|---|---|
| **Place Order** (`Client → Ordering → Catalog`) | Necip Toksöz | [`diagrams/i3-dsd-ordering-place-order.puml`](diagrams/i3-dsd-ordering-place-order.puml) · [`.png`](diagrams/i3-dsd-ordering-place-order.png) | Ready |
| **Accept Order + Courier Assignment** (`Client → Ordering → Delivery`) | Necip Toksöz | [`diagrams/i3-dsd-ordering-accept-order.puml`](diagrams/i3-dsd-ordering-accept-order.puml) · [`.png`](diagrams/i3-dsd-ordering-accept-order.png) | Ready |
| **Pick Up & Deliver** (`Client → Delivery → Ordering`) | Semih | [`diagrams/i3-dsd-delivery-pickup-deliver.puml`](diagrams/i3-dsd-delivery-pickup-deliver.puml) · [`.png`](diagrams/i3-dsd-delivery-pickup-deliver.png) | Ready |
| **Service-Down Failure** (Ordering stopped during `deliver` → `503`, no half-save) | Semih | [`diagrams/i3-dsd-delivery-service-down.puml`](diagrams/i3-dsd-delivery-service-down.puml) · [`.png`](diagrams/i3-dsd-delivery-service-down.png) | Ready |
