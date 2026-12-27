"""Shared pure-Python domain value objects and entities for the Ordering service.

Shared contract between Ordering Domain (Necip Toksöz) and Ordering DAL/API (Furkan Ali Çetin).
GRASP Information Expert & SOLID SRP: every business rule in Ordering (BR-1..BR-8, BR-13,
BR-14, BR-17 snapshot) lives in the domain class that owns its data.
Zero FastAPI, Pydantic, sqlite3, or httpx imports allowed here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum

from services.ordering.domain.errors import ConflictError, NotFoundError, ValidationError

TWO_PLACES = Decimal("0.01")


def quantize_money(value: Decimal | str | int) -> Decimal:
    """Normalize a monetary value to exact 2-decimal Decimal using HALF_UP rounding."""
    return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _require_text(value: str | None, field_name: str) -> str:
    """Validate that a required string is non-empty and return its trimmed value."""
    if value is None or not value.strip():
        raise ValidationError(f"{field_name} must not be empty.", code="BLANK_FIELD")
    return value.strip()


def _require_valid_email(email: str | None) -> str:
    """Validate and canonicalize a customer e-mail address (BR-8)."""
    cleaned = _require_text(email, "E-mail").lower()
    at_index = cleaned.find("@")
    last_at = cleaned.rfind("@")
    has_single_at = 0 < at_index == last_at < len(cleaned) - 1
    has_whitespace = any(ch.isspace() for ch in cleaned)
    if not has_single_at or has_whitespace:
        raise ValidationError(
            f"'{email}' is not a valid e-mail address (it must contain '@' without spaces).",
            code="INVALID_EMAIL",
        )
    return cleaned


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
        """Return True when no further lifecycle transitions are permitted (BR-14)."""
        return self in {OrderStatus.REJECTED, OrderStatus.CANCELLED, OrderStatus.DELIVERED}


@dataclass(frozen=True)
class DeliveryAddress:
    """Immutable delivery destination snapshot (SOLID SRP, BR-4, BR-12)."""

    district: str
    street: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "district", _require_text(self.district, "District"))
        object.__setattr__(self, "street", _require_text(self.street, "Street"))


@dataclass(frozen=True)
class Customer:
    """Registered FoodFlow customer entity (GRASP Information Expert: F1, BR-4, BR-8)."""

    id: int | None
    name: str
    email: str
    address: DeliveryAddress

    @classmethod
    def create(cls, name: str, email: str, district: str, street: str) -> Customer:
        """Validate registration fields and build a new unsaved Customer (BR-4, BR-8)."""
        clean_name = _require_text(name, "Customer name")
        clean_email = _require_valid_email(email)
        address = DeliveryAddress(district=district, street=street)
        return cls(id=None, name=clean_name, email=clean_email, address=address)


@dataclass(frozen=True)
class CartItemEntry:
    """Stored cart line reference (live price/availability fetched from Catalog per BR-17)."""

    MIN_QUANTITY = 1
    MAX_QUANTITY = 20

    item_id: str
    quantity: int

    @classmethod
    def require_valid_quantity(cls, quantity: int) -> int:
        """Validate item quantity is between 1 and 20 (BR-1)."""
        if quantity < cls.MIN_QUANTITY or quantity > cls.MAX_QUANTITY:
            raise ValidationError(
                f"Quantity must be between {cls.MIN_QUANTITY} and {cls.MAX_QUANTITY} (got {quantity}).",
                code="INVALID_QUANTITY",
            )
        return quantity


@dataclass
class Cart:
    """Persistent customer shopping cart (GRASP Information Expert: BR-1, BR-2, BR-3)."""

    customer_id: int
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_district: str | None = None
    items: list[CartItemEntry] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        """Return True when the cart has no items."""
        return len(self.items) == 0

    def add_item(
        self,
        restaurant_id: str,
        restaurant_name: str,
        restaurant_district: str,
        item_id: str,
        quantity: int,
    ) -> None:
        """Add an item to the cart, enforcing single-restaurant (BR-2) and 1..20 qty (BR-1, BR-3)."""
        CartItemEntry.require_valid_quantity(quantity)
        clean_rest_id = _require_text(restaurant_id, "Restaurant ID").upper()
        clean_item_id = _require_text(item_id, "Item ID").upper()

        if not self.is_empty and self.restaurant_id is not None:
            if self.restaurant_id.upper() != clean_rest_id:
                raise ConflictError(
                    f"Your cart has items from {self.restaurant_name or self.restaurant_id}. "
                    f"Clear your cart before ordering from {restaurant_name}.",
                    code="DIFFERENT_RESTAURANT",
                )

        # BR-3: adding the same item merges quantities (still bounded by MAX_QUANTITY).
        for index, existing in enumerate(self.items):
            if existing.item_id.upper() == clean_item_id:
                combined = CartItemEntry.require_valid_quantity(existing.quantity + quantity)
                self.items[index] = CartItemEntry(item_id=existing.item_id, quantity=combined)
                return

        self.items.append(CartItemEntry(item_id=clean_item_id, quantity=quantity))
        self.restaurant_id = clean_rest_id
        self.restaurant_name = _require_text(restaurant_name, "Restaurant name")
        self.restaurant_district = _require_text(restaurant_district, "Restaurant district")

    def change_quantity(self, item_id: str, new_quantity: int) -> None:
        """Update the quantity of an item already in the cart (BR-1)."""
        CartItemEntry.require_valid_quantity(new_quantity)
        wanted = _require_text(item_id, "Item ID").upper()
        for index, existing in enumerate(self.items):
            if existing.item_id.upper() == wanted:
                self.items[index] = CartItemEntry(item_id=existing.item_id, quantity=new_quantity)
                return
        raise NotFoundError(f"Item '{item_id}' is not in your cart.", code="CART_ITEM_NOT_FOUND")

    def remove_item(self, item_id: str) -> None:
        """Remove an item from the cart and clear restaurant binding when empty (BR-2)."""
        wanted = _require_text(item_id, "Item ID").upper()
        for index, existing in enumerate(self.items):
            if existing.item_id.upper() == wanted:
                self.items.pop(index)
                if not self.items:
                    self.clear()
                return
        raise NotFoundError(f"Item '{item_id}' is not in your cart.", code="CART_ITEM_NOT_FOUND")

    def clear(self) -> None:
        """Remove all items and reset the cart's restaurant association."""
        self.items.clear()
        self.restaurant_id = None
        self.restaurant_name = None
        self.restaurant_district = None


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
        """Return an empty cart summary with zero monetary amounts."""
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
    """Immutable price/name snapshot of an ordered item (GRASP Information Expert: BR-7, BR-17)."""

    item_id: str
    item_name: str
    unit_price: Decimal
    quantity: int
    line_total: Decimal

    @classmethod
    def snapshot_of(
        cls,
        item_id: str,
        item_name: str,
        unit_price: Decimal,
        quantity: int,
    ) -> OrderLine:
        """Freeze live item details at checkout so future Catalog edits never alter the order."""
        clean_id = _require_text(item_id, "Item ID").upper()
        clean_name = _require_text(item_name, "Item name")
        price = quantize_money(unit_price)
        if price <= Decimal("0.00"):
            raise ValidationError("Order line unit price must be positive.", code="INVALID_PRICE")
        qty = CartItemEntry.require_valid_quantity(quantity)
        total = quantize_money(price * qty)
        return cls(
            item_id=clean_id,
            item_name=clean_name,
            unit_price=price,
            quantity=qty,
            line_total=total,
        )


@dataclass
class Order:
    """Placed cash-on-delivery order with lifecycle state machine (GRASP Information Expert: BR-13, BR-14)."""

    MIN_PREP_MINUTES = 5
    MAX_PREP_MINUTES = 90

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

    @classmethod
    def place(
        cls,
        *,
        order_id: int,
        customer: Customer,
        restaurant_id: str,
        restaurant_name: str,
        restaurant_district: str,
        lines: list[OrderLine],
        delivery_fee: Decimal,
    ) -> Order:
        """Create a new PLACED order with snapshotted lines and fixed delivery fee (BR-5, BR-6, BR-7, BR-12)."""
        if customer.id is None:
            raise ValidationError("Customer must be registered before placing an order.")
        if not lines:
            raise ConflictError("Your cart is empty. Add items before ordering.", code="EMPTY_CART")
        fee = quantize_money(delivery_fee)
        if fee < Decimal("0.00"):
            raise ValidationError("Delivery fee must not be negative.", code="INVALID_FEE")

        subtotal = quantize_money(sum((line.line_total for line in lines), Decimal("0.00")))
        total = quantize_money(subtotal + fee)
        return cls(
            id=order_id,
            status=OrderStatus.PLACED,
            customer_id=customer.id,
            customer_email=customer.email,
            delivery_address=customer.address,
            restaurant_id=_require_text(restaurant_id, "Restaurant ID").upper(),
            restaurant_name=_require_text(restaurant_name, "Restaurant name"),
            restaurant_district=_require_text(restaurant_district, "Restaurant district"),
            lines=list(lines),
            subtotal=subtotal,
            delivery_fee=fee,
            total=total,
        )

    def belongs_to_restaurant(self, restaurant_id: str) -> bool:
        """Return True if this order belongs to the given restaurant ID (case-insensitive)."""
        return self.restaurant_id.upper() == restaurant_id.strip().upper()

    def belongs_to_customer(
        self,
        *,
        customer_id: int | None = None,
        customer_email: str | None = None,
    ) -> bool:
        """Return True if the supplied customer ID or e-mail matches the order owner."""
        if customer_id is not None and self.customer_id != customer_id:
            return False
        if customer_email is not None and self.customer_email.lower() != customer_email.strip().lower():
            return False
        return customer_id is not None or customer_email is not None

    def is_assigned_to_courier(self, courier_id: str) -> bool:
        """Return True if this order is currently assigned to the given courier ID."""
        if self.assigned_courier_id is None or not courier_id.strip():
            return False
        return self.assigned_courier_id.upper() == courier_id.strip().upper()

    def _require_restaurant_match(self, restaurant_id: str | None) -> None:
        if restaurant_id is not None and not self.belongs_to_restaurant(restaurant_id):
            raise ValidationError(
                f"Order #{self.id} does not belong to restaurant {restaurant_id.strip().upper()}.",
                code="WRONG_RESTAURANT",
            )

    def validate_accept(self, prep_minutes: int, restaurant_id: str | None = None) -> None:
        """Validate BR-13/BR-14 accept rules in memory BEFORE calling Delivery (prevents half-save)."""
        self._require_restaurant_match(restaurant_id)
        if self.status != OrderStatus.PLACED:
            raise ConflictError(
                f"Only PLACED orders can be accepted (current status: {self.status}).",
                code="INVALID_TRANSITION",
            )
        if prep_minutes < self.MIN_PREP_MINUTES or prep_minutes > self.MAX_PREP_MINUTES:
            raise ValidationError(
                f"Preparation time must be between {self.MIN_PREP_MINUTES} and {self.MAX_PREP_MINUTES} minutes.",
                code="INVALID_PREP_MINUTES",
            )

    def accept(
        self,
        prep_minutes: int,
        assigned_courier_id: str | None = None,
        restaurant_id: str | None = None,
    ) -> None:
        """Transition PLACED -> ACCEPTED with validated prep time and optional courier (BR-13, BR-14)."""
        self.validate_accept(prep_minutes, restaurant_id=restaurant_id)
        self.prep_minutes = prep_minutes
        self.status = OrderStatus.ACCEPTED
        if assigned_courier_id is not None and assigned_courier_id.strip():
            self.assigned_courier_id = assigned_courier_id.strip().upper()

    def reject(self, reason: str, restaurant_id: str | None = None) -> None:
        """Transition PLACED -> REJECTED with a mandatory non-blank reason (BR-13, BR-14)."""
        self._require_restaurant_match(restaurant_id)
        if self.status != OrderStatus.PLACED:
            raise ConflictError(
                f"Only PLACED orders can be rejected (current status: {self.status}).",
                code="INVALID_TRANSITION",
            )
        self.rejection_reason = _require_text(reason, "Rejection reason")
        self.status = OrderStatus.REJECTED

    def cancel(
        self,
        *,
        customer_id: int | None = None,
        customer_email: str | None = None,
    ) -> None:
        """Transition PLACED -> CANCELLED for the owning customer only (BR-13, BR-14)."""
        if customer_id is not None or customer_email is not None:
            if not self.belongs_to_customer(customer_id=customer_id, customer_email=customer_email):
                raise ValidationError(
                    f"Order #{self.id} can only be cancelled by the customer who placed it.",
                    code="NOT_ORDER_OWNER",
                )
        if self.status != OrderStatus.PLACED:
            raise ConflictError(
                f"Only PLACED orders can be cancelled (current status: {self.status}).",
                code="INVALID_TRANSITION",
            )
        self.status = OrderStatus.CANCELLED

    def mark_ready(self, restaurant_id: str | None = None) -> None:
        """Transition ACCEPTED -> READY for courier pickup (BR-14)."""
        self._require_restaurant_match(restaurant_id)
        if self.status != OrderStatus.ACCEPTED:
            raise ConflictError(
                f"Only ACCEPTED orders can be marked READY (current status: {self.status}).",
                code="INVALID_TRANSITION",
            )
        self.status = OrderStatus.READY

    def assign_courier(self, courier_id: str) -> None:
        """Record a courier assigned by Delivery on FIFO auto-dispatch (BR-15)."""
        clean_courier = _require_text(courier_id, "Courier ID").upper()
        if self.status not in {OrderStatus.ACCEPTED, OrderStatus.READY}:
            raise ConflictError(
                f"Courier can only be assigned to an ACCEPTED or READY order (current: {self.status}).",
                code="INVALID_TRANSITION",
            )
        if self.assigned_courier_id is not None:
            raise ConflictError(
                f"Order #{self.id} is already assigned to courier {self.assigned_courier_id}.",
                code="ALREADY_ASSIGNED",
            )
        self.assigned_courier_id = clean_courier

    def mark_picked_up(self, courier_id: str) -> None:
        """Transition READY -> PICKED_UP for the assigned courier only (BR-14, BR-16)."""
        clean_courier = _require_text(courier_id, "Courier ID").upper()
        if not self.is_assigned_to_courier(clean_courier):
            raise ValidationError(
                f"Order #{self.id} is not assigned to courier {clean_courier}.",
                code="WRONG_COURIER",
            )
        if self.status != OrderStatus.READY:
            raise ConflictError(
                f"Order #{self.id} must be READY before pickup (current status: {self.status}).",
                code="INVALID_TRANSITION",
            )
        self.status = OrderStatus.PICKED_UP

    def mark_delivered(self, courier_id: str) -> None:
        """Transition PICKED_UP -> DELIVERED for the assigned courier only (BR-14, BR-16)."""
        clean_courier = _require_text(courier_id, "Courier ID").upper()
        if not self.is_assigned_to_courier(clean_courier):
            raise ValidationError(
                f"Order #{self.id} is not assigned to courier {clean_courier}.",
                code="WRONG_COURIER",
            )
        if self.status != OrderStatus.PICKED_UP:
            raise ConflictError(
                f"Order #{self.id} must be PICKED_UP before delivery (current status: {self.status}).",
                code="INVALID_TRANSITION",
            )
        self.status = OrderStatus.DELIVERED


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
