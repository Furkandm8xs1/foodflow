"""Shared pure-Python domain value objects and entities for the Ordering service.

Shared contract between Ordering Domain (Necip Toksöz) and Ordering DAL/API (Furkan Ali Çetin).
Business-rule behavior methods (BR-1..BR-14, BR-17) are added by Necip without changing
these persistence fields. Zero FastAPI, Pydantic, sqlite3, or httpx imports allowed here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum

TWO_PLACES = Decimal("0.01")


def quantize_money(value: Decimal | str | int) -> Decimal:
    """Normalize a monetary value to exact 2-decimal Decimal using HALF_UP rounding."""
    return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


class OrderStatus(StrEnum):
    """Lifecycle states of an order (BR-14)."""

    PLACED = "PLACED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    READY = "READY"
    PICKED_UP = "PICKED_UP"
    DELIVERED = "DELIVERED"

    @property
    def is_terminal(self) -> bool:
        return self in {OrderStatus.REJECTED, OrderStatus.CANCELLED, OrderStatus.DELIVERED}


@dataclass(frozen=True)
class DeliveryAddress:
    """Immutable delivery destination snapshot (BR-4, BR-12)."""

    district: str
    street: str


@dataclass(frozen=True)
class Customer:
    """Registered FoodFlow customer entity (F1, BR-4, BR-8)."""

    id: int | None
    name: str
    email: str
    address: DeliveryAddress


@dataclass(frozen=True)
class CartItemEntry:
    """Stored cart line reference (live price/availability fetched from Catalog per BR-17)."""

    item_id: str
    quantity: int


@dataclass
class Cart:
    """Persistent customer shopping cart (BR-1..BR-3)."""

    customer_id: int
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_district: str | None = None
    items: list[CartItemEntry] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return len(self.items) == 0


@dataclass(frozen=True)
class CartLineView:
    """Enriched cart line populated with live Catalog item details (BR-17)."""

    item_id: str
    item_name: str
    unit_price: Decimal
    quantity: int
    line_total: Decimal
    available: bool


@dataclass(frozen=True)
class CartSummary:
    """Read model returned by cart operations with live subtotal, BR-12 fee, and total."""

    customer_id: int
    restaurant_id: str | None
    restaurant_name: str | None
    restaurant_district: str | None
    minimum_basket: Decimal | None
    lines: list[CartLineView]
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal

    @classmethod
    def empty(cls, customer_id: int) -> CartSummary:
        zero = Decimal("0.00")
        return cls(
            customer_id=customer_id,
            restaurant_id=None,
            restaurant_name=None,
            restaurant_district=None,
            minimum_basket=None,
            lines=[],
            subtotal=zero,
            delivery_fee=zero,
            total=zero,
        )


@dataclass(frozen=True)
class OrderLine:
    """Immutable price/name snapshot of an ordered item (BR-7, BR-17)."""

    item_id: str
    item_name: str
    unit_price: Decimal
    quantity: int
    line_total: Decimal


@dataclass
class Order:
    """Placed cash-on-delivery order with lifecycle state and immutable financial snapshot."""

    id: int
    status: OrderStatus
    customer_id: int
    customer_email: str
    delivery_address: DeliveryAddress
    restaurant_id: str
    restaurant_name: str
    restaurant_district: str
    lines: list[OrderLine]
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal
    prep_minutes: int | None = None
    rejection_reason: str | None = None
    assigned_courier_id: str | None = None


@dataclass(frozen=True)
class CatalogItemSnapshot:
    """Live item & parent restaurant data returned by CatalogGateway (BR-10, BR-17)."""

    restaurant_id: str
    restaurant_name: str
    restaurant_district: str
    minimum_basket: Decimal
    restaurant_open: bool
    item_id: str
    item_name: str
    category: str
    price: Decimal
    available: bool


@dataclass(frozen=True)
class CatalogMenuItem:
    """Single live menu item within a restaurant menu fetched from Catalog."""

    item_id: str
    name: str
    category: str
    price: Decimal
    available: bool


@dataclass(frozen=True)
class CatalogMenuSnapshot:
    """Live restaurant menu & open status returned by CatalogGateway."""

    restaurant_id: str
    restaurant_name: str
    restaurant_district: str
    minimum_basket: Decimal
    restaurant_open: bool
    items: list[CatalogMenuItem]


@dataclass(frozen=True)
class AssignmentResult:
    """Courier assignment or FIFO waiting result returned by DeliveryGateway (BR-15)."""

    order_id: int
    courier_id: str | None
    status: str  # "ASSIGNED" or "WAITING"
