"""FastAPI TestClient tests covering all 9 Catalog endpoints, error codes, and logging."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from services.catalog.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]
SEED_DIR = REPO_ROOT / "data"


class _FixedClock:
    def __init__(self, moment: datetime) -> None:
        self._moment = moment

    def now(self) -> datetime:
        return self._moment


def _build_client(
    tmp_path: Path,
    moment: datetime = datetime(2026, 11, 20, 21, 30),
) -> tuple[TestClient, Path, Path]:
    db_path = tmp_path / "catalog.db"
    log_path = tmp_path / "catalog.log"
    app = create_app(
        db_path=db_path,
        seed_data_dir=SEED_DIR,
        log_path=log_path,
        clock=_FixedClock(moment),
    )
    return TestClient(app), db_path, log_path


def test_health_and_openapi_expose_all_frozen_catalog_paths(tmp_path: Path) -> None:
    client, _, _ = _build_client(tmp_path)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {
        "status": "ok",
        "service": "catalog",
        "time": "2026-11-20T21:30",
    }

    openapi_paths = set(client.get("/openapi.json").json()["paths"].keys())
    expected_paths = {
        "/health",
        "/restaurants",
        "/restaurants/{restaurant_id}",
        "/restaurants/{restaurant_id}/menu",
        "/restaurants/{restaurant_id}/open",
        "/items/{item_id}",
        "/owners/login",
        "/restaurants/{restaurant_id}/menu/{item_id}",
    }
    assert expected_paths.issubset(openapi_paths)


def test_list_and_filter_restaurants_with_open_flag_and_camel_case(tmp_path: Path) -> None:
    # Monday 13:00 -> R01, R02, R03 open; R04 closed (Monday omitted in restaurants.json)
    client, _, _ = _build_client(tmp_path, moment=datetime(2026, 11, 23, 13, 0))

    all_resp = client.get("/restaurants")
    assert all_resp.status_code == 200
    by_id = {r["id"]: r for r in all_resp.json()}
    assert by_id["R01"]["minimumBasket"] == "150.00"
    assert by_id["R01"]["open"] is True
    assert by_id["R04"]["open"] is False

    filtered = client.get("/restaurants", params={"district": "kadikoy", "cuisine": "turkish"})
    assert filtered.status_code == 200
    assert [r["id"] for r in filtered.json()] == ["R01"]


def test_get_restaurant_detail_and_404_for_unknown(tmp_path: Path) -> None:
    client, _, _ = _build_client(tmp_path)

    ok = client.get("/restaurants/r01")
    assert ok.status_code == 200
    body = ok.json()
    assert body["id"] == "R01"
    assert body["minimumBasket"] == "150.00"
    assert body["openingHours"]["FRIDAY"] == "10:00-23:30"

    missing = client.get("/restaurants/R99")
    assert missing.status_code == 404
    assert missing.json()["code"] == "RESTAURANT_NOT_FOUND"


def test_check_open_endpoint_supports_overnight_query_and_rejects_bad_timestamp(
    tmp_path: Path,
) -> None:
    client, _, _ = _build_client(tmp_path)

    # R03 has FRIDAY: 11:00-02:00 -> open at Saturday 01:30, closed at Saturday 02:30
    sat_early = client.get("/restaurants/R03/open", params={"at": "2026-11-21T01:30"})
    assert sat_early.status_code == 200
    assert sat_early.json() == {
        "restaurantId": "R03",
        "open": True,
        "at": "2026-11-21T01:30",
    }

    sat_after = client.get("/restaurants/R03/open", params={"at": "2026-11-21T02:30"})
    assert sat_after.status_code == 200
    assert sat_after.json()["open"] is False

    bad_at = client.get("/restaurants/R03/open", params={"at": "invalid-date"})
    assert bad_at.status_code == 400
    assert bad_at.json()["code"] == "INVALID_DATETIME"


def test_get_item_with_restaurant_matches_ordering_gateway_contract(tmp_path: Path) -> None:
    client, _, _ = _build_client(tmp_path)

    resp = client.get("/items/r01-01")
    assert resp.status_code == 200
    assert resp.json() == {
        "restaurantId": "R01",
        "restaurantName": "Kebapçı Mehmet",
        "restaurantDistrict": "Kadıköy",
        "minimumBasket": "150.00",
        "open": True,
        "item": {
            "id": "R01-01",
            "name": "Lahmacun",
            "category": "Main",
            "price": "140.00",
            "available": True,
        },
    }

    not_found = client.get("/items/R01-99")
    assert not_found.status_code == 404
    assert not_found.json()["code"] == "ITEM_NOT_FOUND"


def test_owner_login_success_bad_pin_404_and_malformed_body_400(tmp_path: Path) -> None:
    client, _, _ = _build_client(tmp_path)

    ok = client.post("/owners/login", json={"restaurantId": "R01", "pin": "1120"})
    assert ok.status_code == 200
    assert ok.json() == {"restaurantId": "R01", "name": "Kebapçı Mehmet"}

    bad_pin = client.post("/owners/login", json={"restaurantId": "R01", "pin": "0000"})
    assert bad_pin.status_code == 400
    assert bad_pin.json()["code"] == "INVALID_PIN"

    unknown = client.post("/owners/login", json={"restaurantId": "R99", "pin": "1120"})
    assert unknown.status_code == 404

    # V5 contract: missing required JSON field returns 400 INVALID_REQUEST (not 422)
    malformed = client.post("/owners/login", json={"restaurantId": "R01"})
    assert malformed.status_code == 400
    assert malformed.json()["code"] == "INVALID_REQUEST"


def test_demo_step3_live_menu_edits_persist_across_app_restart_and_write_logs(
    tmp_path: Path,
) -> None:
    client, db_path, log_path = _build_client(tmp_path)

    # Change R01-01 price to 150.00 and mark R01-04 unavailable (Demo Step 3)
    patch_price = client.patch("/restaurants/R01/menu/R01-01", json={"price": "150.00"})
    assert patch_price.status_code == 200
    assert patch_price.json()["price"] == "150.00"

    patch_avail = client.patch("/restaurants/R01/menu/R01-04", json={"available": False})
    assert patch_avail.status_code == 200
    assert patch_avail.json()["available"] is False

    # Add a new item (F8)
    created = client.post(
        "/restaurants/R01/menu",
        json={"name": "Baklava", "category": "Dessert", "price": 130.0},
    )
    assert created.status_code == 201
    assert created.json() == {
        "id": "R01-07",
        "name": "Baklava",
        "category": "Dessert",
        "price": "130.00",
        "available": True,
    }

    # Refusals leave persisted state untouched
    neg_price = client.patch("/restaurants/R01/menu/R01-01", json={"price": "-10.00"})
    assert neg_price.status_code == 400
    empty_patch = client.patch("/restaurants/R01/menu/R01-01", json={})
    assert empty_patch.status_code == 400
    assert empty_patch.json()["code"] == "EMPTY_MENU_UPDATE"

    # Restart a brand-new FastAPI app against the same catalog.db (Demo Step 7)
    restarted_app = create_app(
        db_path=db_path,
        seed_data_dir=SEED_DIR,
        log_path=log_path,
        clock=_FixedClock(datetime(2026, 11, 20, 21, 30)),
    )
    restarted_client = TestClient(restarted_app)
    menu = restarted_client.get("/restaurants/R01/menu").json()
    items_by_id = {it["id"]: it for it in menu["items"]}
    assert items_by_id["R01-01"]["price"] == "150.00"
    assert items_by_id["R01-04"]["available"] is False
    assert items_by_id["R01-07"]["name"] == "Baklava"

    log_content = log_path.read_text(encoding="utf-8")
    assert "| catalog |" in log_content
    assert "REQUEST" in log_content
    assert "REFUSAL" in log_content


def test_get_restaurant_menu_returns_items_and_404_for_unknown_restaurant(tmp_path: Path) -> None:
    client, _, _ = _build_client(tmp_path)

    ok = client.get("/restaurants/R02/menu")
    assert ok.status_code == 200
    payload = ok.json()
    assert payload["restaurantId"] == "R02"
    assert payload["minimumBasket"] == "200.00"
    assert len(payload["items"]) == 6
    kola = next(i for i in payload["items"] if i["id"] == "R02-06")
    assert kola["available"] is False

    missing = client.get("/restaurants/R99/menu")
    assert missing.status_code == 404


def test_add_menu_item_rejects_blank_fields_zero_price_and_unknown_restaurant(
    tmp_path: Path,
) -> None:
    client, _, _ = _build_client(tmp_path)

    blank_name = client.post(
        "/restaurants/R01/menu",
        json={"name": "   ", "category": "Dessert", "price": "90.00"},
    )
    assert blank_name.status_code == 400

    zero_price = client.post(
        "/restaurants/R01/menu",
        json={"name": "Sütlaç", "category": "Dessert", "price": "0.00"},
    )
    assert zero_price.status_code == 400
    assert zero_price.json()["code"] == "INVALID_PRICE"

    unknown_rest = client.post(
        "/restaurants/R99/menu",
        json={"name": "Sütlaç", "category": "Dessert", "price": "90.00"},
    )
    assert unknown_rest.status_code == 404


def test_patch_menu_item_rejects_non_boolean_available_and_unknown_item_404(
    tmp_path: Path,
) -> None:
    client, _, _ = _build_client(tmp_path)

    bad_bool = client.patch("/restaurants/R01/menu/R01-01", json={"available": "yes"})
    assert bad_bool.status_code == 400
    assert bad_bool.json()["code"] == "INVALID_REQUEST"

    unknown_item = client.patch("/restaurants/R01/menu/R01-99", json={"available": False})
    assert unknown_item.status_code == 404
    assert unknown_item.json()["code"] == "ITEM_NOT_FOUND"


def test_foodflow_time_env_variable_seeds_offset_clock(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("FOODFLOW_TIME", "2026-11-20T21:30")
    app = create_app(
        db_path=tmp_path / "env.db",
        seed_data_dir=SEED_DIR,
        log_path=tmp_path / "env.log",
    )
    resp = TestClient(app).get("/health")
    assert resp.status_code == 200
    assert resp.json()["time"].startswith("2026-11-20T21:3")

