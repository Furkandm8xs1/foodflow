"""Pydantic request and response DTOs for the Ordering FastAPI tier.

Owner: Furkan Ali Çetin
Strictly API-only (never stored in SQLite or imported by domain).
All JSON keys follow the frozen camelCase contract in docs/design/i3-api-contract.md.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from services.ordering.domain.models import (
    CartLineView,
    CartSummary,
    Customer,
    Order,
    OrderLine,
    quantize_money,
)


def _money_str(value: Decimal) -> str:
    return f"{quantize_money(value):.2f}"


class _ApiModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class ErrorResponse(_ApiModel):
    detail: str
    code: str


class RegisterCustomerRequest(_ApiModel):
    name: str
    email: str
    district: str
    street: str


class CustomerLoginRequest(_ApiModel):
    email: str


class CustomerResponse(_ApiModel):
    id: int
    name: str
    email: str
    district: str
    street: str

    @classmethod
    def from_domain(cls, customer: Customer) -> CustomerResponse:
        if customer.id is None:
            raise ValueError("CustomerResponse requires a persisted customer with an id.")
        return cls(
            id=customer.id,
            name=customer.name,
            email=customer.email,
            district=customer.address.district,
            street=customer.address.street,
        )


class AddCartItemRequest(_ApiModel):
    item_id: str = Field(alias="itemId")
    quantity: int


class UpdateCartItemRequest(_ApiModel):
    quantity: int


class CartLineResponse(_ApiModel):
    item_id: str = Field(serialization_alias="itemId")
    item_name: str = Field(serialization_alias="itemName")
    unit_price: str = Field(serialization_alias="unitPrice")
    quantity: int
    line_total: str = Field(serialization_alias="lineTotal")
    available: bool

    @classmethod
    def from_domain(cls, line: CartLineView) -> CartLineResponse:
        return cls(
            item_id=line.item_id,
            item_name=line.item_name,
            unit_price=_money_str(line.unit_price),
            quantity=line.quantity,
            line_total=_money_str(line.line_total),
            available=line.available,
        )


class CartResponse(_ApiModel):
    customer_id: int = Field(serialization_alias="customerId")
    restaurant_id: str | None = Field(serialization_alias="restaurantId")
    restaurant_name: str | None = Field(serialization_alias="restaurantName")
    restaurant_district: str | None = Field(serialization_alias="restaurantDistrict")
    minimum_basket: str | None = Field(serialization_alias="minimumBasket")
    lines: list[CartLineResponse]
    subtotal: str
    delivery_fee: str = Field(serialization_alias="deliveryFee")
    total: str

    @classmethod
    def from_domain(cls, summary: CartSummary) -> CartResponse:
        return cls(
            customer_id=summary.customer_id,
            restaurant_id=summary.restaurant_id,
            restaurant_name=summary.restaurant_name,
            restaurant_district=summary.restaurant_district,
            minimum_basket=(
                _money_str(summary.minimum_basket) if summary.minimum_basket is not None else None
            ),
            lines=[CartLineResponse.from_domain(line) for line in summary.lines],
            subtotal=_money_str(summary.subtotal),
            delivery_fee=_money_str(summary.delivery_fee),
            total=_money_str(summary.total),
        )


class CancelOrderRequest(_ApiModel):
    customer_id: int | None = Field(default=None, alias="customerId")
    customer_email: str | None = Field(default=None, alias="customerEmail")


class AcceptOrderRequest(_ApiModel):
    prep_minutes: int = Field(alias="prepMinutes")
    restaurant_id: str | None = Field(default=None, alias="restaurantId")


class RejectOrderRequest(_ApiModel):
    reason: str
    restaurant_id: str | None = Field(default=None, alias="restaurantId")


class OwnerActionRequest(_ApiModel):
    restaurant_id: str | None = Field(default=None, alias="restaurantId")


class CourierActionRequest(_ApiModel):
    courier_id: str = Field(alias="courierId")


class OrderLineResponse(_ApiModel):
    item_id: str = Field(serialization_alias="itemId")
    item_name: str = Field(serialization_alias="itemName")
    unit_price: str = Field(serialization_alias="unitPrice")
    quantity: int
    line_total: str = Field(serialization_alias="lineTotal")

    @classmethod
    def from_domain(cls, line: OrderLine) -> OrderLineResponse:
        return cls(
            item_id=line.item_id,
            item_name=line.item_name,
            unit_price=_money_str(line.unit_price),
            quantity=line.quantity,
            line_total=_money_str(line.line_total),
        )


class OrderResponse(_ApiModel):
    id: int
    status: str
    customer_id: int = Field(serialization_alias="customerId")
    customer_email: str = Field(serialization_alias="customerEmail")
    customer_district: str = Field(serialization_alias="customerDistrict")
    delivery_street: str = Field(serialization_alias="deliveryStreet")
    restaurant_id: str = Field(serialization_alias="restaurantId")
    restaurant_name: str = Field(serialization_alias="restaurantName")
    restaurant_district: str = Field(serialization_alias="restaurantDistrict")
    lines: list[OrderLineResponse]
    subtotal: str
    delivery_fee: str = Field(serialization_alias="deliveryFee")
    total: str
    prep_minutes: int | None = Field(serialization_alias="prepMinutes")
    rejection_reason: str | None = Field(serialization_alias="rejectionReason")
    assigned_courier_id: str | None = Field(serialization_alias="assignedCourierId")

    @classmethod
    def from_domain(cls, order: Order) -> OrderResponse:
        return cls(
            id=order.id,
            status=order.status.value,
            customer_id=order.customer_id,
            customer_email=order.customer_email,
            customer_district=order.delivery_address.district,
            delivery_street=order.delivery_address.street,
            restaurant_id=order.restaurant_id,
            restaurant_name=order.restaurant_name,
            restaurant_district=order.restaurant_district,
            lines=[OrderLineResponse.from_domain(line) for line in order.lines],
            subtotal=_money_str(order.subtotal),
            delivery_fee=_money_str(order.delivery_fee),
            total=_money_str(order.total),
            prep_minutes=order.prep_minutes,
            rejection_reason=order.rejection_reason,
            assigned_courier_id=order.assigned_courier_id,
        )
