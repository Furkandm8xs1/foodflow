# Software Design Document (SDD) — Iteration 3 (`i3-design`)

> **Change Log (Iteration 2 → Iteration 3):**
> - **2026-12-26 (Furkan Ali Çetin):** Updated the Software Design Document index from Iteration 2 (`i2-design`, Java monolith) to Iteration 3 (`i3-design`, Python 3.12+ microservices: Catalog `8001`, Ordering `8002`, Delivery `8003`, Console Client). Added D2 Service Decomposition, D3 Frozen API Contract, updated Package Diagram, updated SQLite DAL & Gateway Design, and Ordering DAL/API Python DCD. Legacy Iteration 2 diagram files remain preserved in git history (`iteration-2` tag) and will be retired/replaced as each member merges their Iteration 3 Python DCDs and cross-service DSDs prior to `i3-design`.

---

## 1. D2 — Service Decomposition & Architecture Rationale

- **Service Decomposition (D2):** [`i3-service-decomposition.md`](i3-service-decomposition.md) (`service → data → rules → calls` table + ½-page cohesion/coupling rationale)
- **Component / Context Diagram (D2):** [`diagrams/i3-component-diagram.puml`](diagrams/i3-component-diagram.puml)
- **Three-Tier & Package Architecture Rationale:** [`architecture.md`](architecture.md)
- **Updated Package Diagram:** [`diagrams/package-diagram.puml`](diagrams/package-diagram.puml)
- **SQLite Per-Service DAL & `httpx` Gateway Design:** [`dal-design.md`](dal-design.md)
- **Python Developer & Folder Contract:** [`../guides/i3-python-dev-guide.md`](../guides/i3-python-dev-guide.md)

---

## 2. D3 — API Specification & OpenAPI Documents

- **Frozen REST API Contract (all 3 services + Console Client map):** [`i3-api-contract.md`](i3-api-contract.md)
- **Exported FastAPI OpenAPI Specs (Phase 3 — Ediz):**
  - `openapi/catalog-openapi.json` *(Catalog `8001`)*
  - `openapi/ordering-openapi.json` *(Ordering `8002`)*
  - `openapi/delivery-openapi.json` *(Delivery `8003`)*

---

## 3. D4 — Design Class Diagrams (Python 3.12+ Types, Per Service)

| Service / Slice | Owner | PlantUML Source | Status |
|---|---|---|---|
| **Catalog Service (`8001`)** — full Python DCD ([`i3-dcd-catalog.md`](i3-dcd-catalog.md)) | Mustafa Örnek | [`diagrams/i3-dcd-catalog.puml`](diagrams/i3-dcd-catalog.puml) · [`diagrams/i3-dcd-catalog.png`](diagrams/i3-dcd-catalog.png) | Ready |
| **Ordering Service (`8002`)** — Domain & Gateways DCD | Necip Toksöz | `diagrams/i3-dcd-ordering-domain.puml` | Phase 1 PR (Necip) |
| **Ordering Service (`8002`)** — SQLite DAL, API & Wiring DCD | Furkan Ali Çetin | [`diagrams/i3-dcd-ordering-dal-api.puml`](diagrams/i3-dcd-ordering-dal-api.puml) | Ready |
| **Delivery Service (`8003`)** — full 4-part Python DCD ([`i3-dcd-delivery.md`](i3-dcd-delivery.md)) | Semih | [`i3-dcd-delivery-domain-model.puml`](diagrams/i3-dcd-delivery-domain-model.puml) · [`domain-service`](diagrams/i3-dcd-delivery-domain-service.puml) · [`dal`](diagrams/i3-dcd-delivery-dal.puml) · [`api`](diagrams/i3-dcd-delivery-api.puml) (+ `.png`) | Ready |
| **Order State Machine** — updated for microservices | Necip Toksöz | `diagrams/i3-state-order.puml` | Phase 1 PR (Necip) |

---

## 4. D5 — Cross-Service & Failure Design Sequence Diagrams (DSD)

| Flow | Owner | PlantUML Source | Status |
|---|---|---|---|
| **Place Order** (`Client → Ordering → Catalog`) | Necip Toksöz | `diagrams/i3-dsd-place-order.puml` | Phase 1 PR (Necip) |
| **Accept Order + Courier Assignment** (`Client → Ordering → Delivery`) | Necip Toksöz | `diagrams/i3-dsd-accept-order.puml` | Phase 1 PR (Necip) |
| **Pick Up & Deliver** (`Client → Delivery → Ordering`) | Semih | [`diagrams/i3-dsd-delivery-pickup-deliver.puml`](diagrams/i3-dsd-delivery-pickup-deliver.puml) · [`.png`](diagrams/i3-dsd-delivery-pickup-deliver.png) | Ready |
| **Service-Down Failure** (Ordering stopped during `deliver` → `503`, no half-save) | Semih | [`diagrams/i3-dsd-delivery-service-down.puml`](diagrams/i3-dsd-delivery-service-down.puml) · [`.png`](diagrams/i3-dsd-delivery-service-down.png) | Ready |
