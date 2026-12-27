"""Hand-written sqlite3 DAL round-trip, seed immutability, and BR-18 corruption tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.catalog.dal.database import CatalogDatabase, DataAccessError
from services.catalog.dal.repository import SqliteRestaurantRepository
from services.catalog.domain.models import DayOfWeek, Money

REPO_ROOT = Path(__file__).resolve().parents[3]
SEED_FILE = REPO_ROOT / "data" / "restaurants.json"


def test_seed_loads_all_reference_restaurants_and_never_modifies_seed_file(
    tmp_path: Path,
) -> None:
    before_bytes = SEED_FILE.read_bytes()
    db = CatalogDatabase(tmp_path / "catalog.db", SEED_FILE)
    db.initialize()
    repo = SqliteRestaurantRepository(db)

    restaurants = repo.list_all()
    assert [r.id for r in restaurants] == ["R01", "R02", "R03", "R04", "R05", "R06"]

    r02 = repo.find_by_id("r02")
    assert r02 is not None
    kola = r02.find_item("R02-06")
    assert kola is not None and kola.available is False

    r03 = repo.find_by_id("R03")
    assert r03 is not None
    assert r03.opening_hours[DayOfWeek.FRIDAY].is_overnight

    r04 = repo.find_by_id("R04")
    assert r04 is not None
    assert DayOfWeek.MONDAY not in r04.opening_hours

    assert SEED_FILE.read_bytes() == before_bytes


def test_menu_additions_and_updates_survive_database_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "catalog.db"
    db1 = CatalogDatabase(db_file, SEED_FILE)
    db1.initialize()
    repo1 = SqliteRestaurantRepository(db1)

    r01 = repo1.find_by_id("R01")
    assert r01 is not None
    created = r01.add_menu_item("Baklava", "Dessert", Money.of("130.00"))
    assert created.id == "R01-07"
    repo1.save_menu_item("R01", created)

    updated = r01.update_menu_item("R01-01", price=Money.of("150.00"), available=None)
    repo1.save_menu_item("R01", updated)
    unavailable = r01.update_menu_item("R01-04", price=None, available=False)
    repo1.save_menu_item("R01", unavailable)

    # Simulate full process restart against the same catalog.db file (BR-18)
    db2 = CatalogDatabase(db_file, SEED_FILE)
    db2.initialize()
    repo2 = SqliteRestaurantRepository(db2)

    restored_r01 = repo2.find_by_id("R01")
    assert restored_r01 is not None
    assert len(restored_r01.menu) == 7

    pair_01 = repo2.find_by_item_id("r01-01")
    assert pair_01 is not None
    assert pair_01[1].price.format_decimal() == "150.00"

    pair_04 = repo2.find_by_item_id("R01-04")
    assert pair_04 is not None
    assert pair_04[1].available is False

    pair_07 = repo2.find_by_item_id("R01-07")
    assert pair_07 is not None
    assert pair_07[1].name == "Baklava"
    assert pair_07[1].price.format_decimal() == "130.00"


def test_find_unknown_restaurant_or_item_returns_none(tmp_path: Path) -> None:
    db = CatalogDatabase(tmp_path / "catalog.db", SEED_FILE)
    db.initialize()
    repo = SqliteRestaurantRepository(db)

    assert repo.find_by_id("R99") is None
    assert repo.find_by_id("   ") is None
    assert repo.find_by_item_id("R01-99") is None
    assert repo.find_by_item_id("") is None


def test_missing_or_corrupted_seed_file_raises_data_access_error(tmp_path: Path) -> None:
    missing_db = CatalogDatabase(tmp_path / "a.db", tmp_path / "missing.json")
    with pytest.raises(DataAccessError):
        missing_db.initialize()

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(DataAccessError):
        CatalogDatabase(tmp_path / "b.db", bad_json).initialize()

    invalid_price_seed = tmp_path / "invalid_price.json"
    invalid_price_seed.write_text(
        json.dumps(
            {
                "restaurants": [
                    {
                        "id": "R01",
                        "name": "Test",
                        "cuisine": "Turkish",
                        "district": "Kadıköy",
                        "minimumBasket": 100.0,
                        "ownerPin": "1111",
                        "openingHours": {"FRIDAY": "10:00-22:00"},
                        "menu": [
                            {
                                "id": "R01-01",
                                "name": "Bad Item",
                                "category": "Main",
                                "price": -5.0,
                                "available": True,
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(DataAccessError):
        CatalogDatabase(tmp_path / "c.db", invalid_price_seed).initialize()


def test_corrupted_sqlite_file_or_damaged_row_raises_data_access_error(tmp_path: Path) -> None:
    damaged_file = tmp_path / "damaged.db"
    damaged_file.write_bytes(b"THIS IS NOT AN SQLITE3 FILE")
    with pytest.raises(DataAccessError):
        CatalogDatabase(damaged_file, SEED_FILE).initialize()

    valid_file = tmp_path / "tampered.db"
    db = CatalogDatabase(valid_file, SEED_FILE)
    db.initialize()
    conn = db.connect()
    try:
        with conn:
            conn.execute("UPDATE menu_items SET price = 'corrupted' WHERE id = 'R01-01'")
    finally:
        conn.close()

    repo = SqliteRestaurantRepository(db)
    with pytest.raises(DataAccessError):
        repo.find_by_id("R01")


def test_corrupted_availability_flag_in_sqlite_raises_data_access_error(tmp_path: Path) -> None:
    db_file = tmp_path / "bad_avail.db"
    db = CatalogDatabase(db_file, SEED_FILE)
    db.initialize()
    conn = db.connect()
    try:
        with conn:
            conn.execute("UPDATE menu_items SET available = 9 WHERE id = 'R01-01'")
    finally:
        conn.close()

    repo = SqliteRestaurantRepository(db)
    with pytest.raises(DataAccessError):
        repo.find_by_item_id("R01-01")


def test_seed_rejects_duplicate_restaurant_id_and_non_boolean_availability(tmp_path: Path) -> None:
    dup_seed = tmp_path / "dup_rest.json"
    entry = {
        "id": "R01",
        "name": "Test",
        "cuisine": "Turkish",
        "district": "Kadıköy",
        "minimumBasket": 100.0,
        "ownerPin": "1111",
        "openingHours": {"FRIDAY": "10:00-22:00"},
        "menu": [],
    }
    dup_seed.write_text(json.dumps({"restaurants": [entry, entry]}), encoding="utf-8")
    with pytest.raises(DataAccessError):
        CatalogDatabase(tmp_path / "dup.db", dup_seed).initialize()

    bad_bool_seed = tmp_path / "bad_bool.json"
    bad_entry = dict(entry)
    bad_entry["menu"] = [
        {
            "id": "R01-01",
            "name": "Lahmacun",
            "category": "Main",
            "price": 140.0,
            "available": "yes",
        }
    ]
    bad_bool_seed.write_text(json.dumps({"restaurants": [bad_entry]}), encoding="utf-8")
    with pytest.raises(DataAccessError):
        CatalogDatabase(tmp_path / "badbool.db", bad_bool_seed).initialize()

