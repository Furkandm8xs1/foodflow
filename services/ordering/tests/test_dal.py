"""SQLite DAL round-trip, atomicity, and BR-18 restart persistence tests for Ordering.

Owner: Furkan Ali Çetin
Verifies hand-written parameterised sqlite3 repositories without any ORM.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from services.ordering.dal.database import DataAccessError, OrderingDatabase
from services.ordering.dal.repositories import (
    SqliteCartRepository,
    SqliteCustomerRepository,
    SqliteDistrictRepository,
    SqliteOrderRepository,
)
from services.ordering.domain.errors import ConflictError, ValidationError
from services.ordering.domain.models import (
    Cart,
    CartItemEntry,
    Customer,
    DeliveryAddress,
    Order,
    OrderLine,
    OrderStatus,
)

SEED_DISTRICTS = Path("data/districts.json")


def _new_db(tmp_path: Path) -> OrderingDatabase:
    db = OrderingDatabase(tmp_path / "ordering.db", SEED_DISTRICTS)
    db.initialize()
    return db


def test_districts_seed_and_turkish_insensitive_distance_lookup(tmp_path: Path) -> None:
    db = _new_db(tmp_path)
    districts = SqliteDistrictRepository(db)

    assert districts.is_known_district("Kadıköy") is True
    assert districts.canonical_name("kadikoy") == "Kadıköy"
    assert districts.canonical_name("BESIKTAS") == "Beşiktaş"
    assert districts.is_known_district("Atlantis") is False

    # Same district -> 2.0 km (matches demo fee: 15 + 7 * ceil(2.0) = 29.00 TL)
    assert districts.distance_km("Kadıköy", "Kadıköy") == 2.0
    # Bidirectional distances from data/districts.json (Semih review V6)
    assert districts.distance_km("Kadıköy", "Beşiktaş") == 9.5
    assert districts.distance_km("Beşiktaş", "Kadıköy") == 9.5

    with pytest.raises(ValidationError):
        districts.distance_km("Kadıköy", "UnknownDistrict")


def test_customer_crud_and_duplicate_email_conflict(tmp_path: Path) -> None:
    db = _new_db(tmp_path)
    repo = SqliteCustomerRepository(db)

    created = repo.create(
        Customer(
            id=None,
            name="Ali Yılmaz",
            email="Ali@Example.com",
            address=DeliveryAddress(district="Kadıköy", street="Moda Cad. 5"),
        )
    )
    assert created.id == 1
    assert created.email == "ali@example.com"
    assert repo.exists_by_email("ALI@EXAMPLE.COM") is True
    assert repo.find_by_id(1) == created
    assert repo.find_by_email("ali@example.com") == created

    with pytest.raises(ConflictError):
        repo.create(
            Customer(
                id=None,
                name="Another Ali",
                email="ALI@example.com",
                address=DeliveryAddress(district="Beşiktaş", street="Çarşı 1"),
            )
        )


def test_cart_and_order_round_trip_survives_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "ordering.db"
    db1 = OrderingDatabase(db_file, SEED_DISTRICTS)
    db1.initialize()

    customers1 = SqliteCustomerRepository(db1)
    carts1 = SqliteCartRepository(db1)
    orders1 = SqliteOrderRepository(db1)

    customer = customers1.create(
        Customer(
            id=None,
            name="Ayşe Kaya",
            email="ayse@example.com",
            address=DeliveryAddress(district="Kadıköy", street="Bahariye 12"),
        )
    )
    assert customer.id is not None

    cart = Cart(
        customer_id=customer.id,
        restaurant_id="R01",
        restaurant_name="Kebapçı Mehmet",
        restaurant_district="Kadıköy",
        items=[
            CartItemEntry(item_id="R01-01", quantity=2),
            CartItemEntry(item_id="R01-05", quantity=1),
        ],
    )
    carts1.save(cart)
    assert carts1.find_by_customer_id(customer.id) == cart

    first_id = orders1.next_order_id()
    assert first_id == 1001

    order = Order(
        id=first_id,
        status=OrderStatus.PLACED,
        customer_id=customer.id,
        customer_email=customer.email,
        delivery_address=customer.address,
        restaurant_id="R01",
        restaurant_name="Kebapçı Mehmet",
        restaurant_district="Kadıköy",
        lines=[
            OrderLine(
                item_id="R01-01",
                item_name="Lahmacun",
                unit_price=Decimal("150.00"),
                quantity=2,
                line_total=Decimal("300.00"),
            )
        ],
        subtotal=Decimal("300.00"),
        delivery_fee=Decimal("29.00"),
        total=Decimal("329.00"),
    )
    orders1.save_order_and_clear_cart(order, customer.id)
    assert carts1.find_by_customer_id(customer.id) is None

    order.status = OrderStatus.ACCEPTED
    order.prep_minutes = 20
    order.assigned_courier_id = "C01"
    orders1.save(order)

    # Re-open same ordering.db to prove BR-18 restart persistence (Demo Step 7)
    db2 = OrderingDatabase(db_file, SEED_DISTRICTS)
    db2.initialize()
    orders2 = SqliteOrderRepository(db2)
    customers2 = SqliteCustomerRepository(db2)
    carts2 = SqliteCartRepository(db2)

    assert customers2.find_by_email("ayse@example.com") == customer
    assert carts2.find_by_customer_id(customer.id) is None
    assert orders2.next_order_id() == 1002
    assert orders2.find_by_id(1001) == order
    assert orders2.find_by_customer_id(customer.id) == [order]
    assert orders2.find_by_restaurant_id("r01", status=OrderStatus.ACCEPTED) == [order]
    assert orders2.find_by_restaurant_id("r01", status=OrderStatus.PLACED) == []


def test_missing_seed_file_raises_data_access_error(tmp_path: Path) -> None:
    db = OrderingDatabase(tmp_path / "ordering.db", tmp_path / "missing-districts.json")
    with pytest.raises(DataAccessError):
        db.initialize()


def test_corrupted_sqlite_file_raises_data_access_error(tmp_path: Path) -> None:
    bad_db = tmp_path / "corrupted.db"
    bad_db.write_bytes(b"not a valid sqlite database")
    db = OrderingDatabase(bad_db, SEED_DISTRICTS)
    with pytest.raises(DataAccessError):
        db.initialize()
