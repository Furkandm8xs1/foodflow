"""Pydantic DTOs of the Delivery API (camelCase JSON, per the frozen contract).

DTOs exist ONLY at the API boundary: they are never persisted and never used
inside the domain.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from services.delivery.domain.models import (
    AssignmentResult,
    Courier,
    CourierStatus,
    DeliveryJob,
    DeliveryOutcome,
)


class _ApiModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class ErrorResponse(_ApiModel):
    detail: str
    code: str


class LoginRequest(_ApiModel):
    courier_id: str = Field(alias="courierId")
    pin: str


class AssignmentRequest(_ApiModel):
    order_id: int = Field(alias="orderId")
    restaurant_district: str = Field(alias="restaurantDistrict")
    customer_district: str | None = Field(default=None, alias="customerDistrict")


class CourierResponse(_ApiModel):
    id: str
    name: str
    current_district: str = Field(alias="currentDistrict")
    online: bool
    active_order_id: int | None = Field(alias="activeOrderId")

    @classmethod
    def from_domain(cls, courier: Courier) -> CourierResponse:
        return cls(
            id=courier.id,
            name=courier.name,
            current_district=courier.current_district,
            online=courier.online,
            active_order_id=courier.active_order_id,
        )


class CourierStatusResponse(CourierResponse):
    assigned_order_id: int | None = Field(alias="assignedOrderId")

    @classmethod
    def from_status(cls, status: CourierStatus) -> CourierStatusResponse:
        courier = status.courier
        return cls(
            id=courier.id,
            name=courier.name,
            current_district=courier.current_district,
            online=courier.online,
            active_order_id=courier.active_order_id,
            assigned_order_id=status.assigned_order_id,
        )


class AssignmentResponse(_ApiModel):
    order_id: int = Field(alias="orderId")
    courier_id: str | None = Field(alias="courierId")
    status: str

    @classmethod
    def from_domain(cls, result: AssignmentResult) -> AssignmentResponse:
        return cls(order_id=result.order_id, courier_id=result.courier_id, status=str(result.status))


class JobResponse(_ApiModel):
    courier_id: str = Field(alias="courierId")
    active_order_id: int | None = Field(alias="activeOrderId")
    restaurant_district: str | None = Field(alias="restaurantDistrict")
    customer_district: str | None = Field(alias="customerDistrict")

    @classmethod
    def from_job(cls, courier_id: str, job: DeliveryJob | None) -> JobResponse:
        if job is None:
            return cls(
                courier_id=courier_id,
                active_order_id=None,
                restaurant_district=None,
                customer_district=None,
            )
        return cls(
            courier_id=job.courier_id,
            active_order_id=job.order_id,
            restaurant_district=job.restaurant_district,
            customer_district=job.customer_district,
        )


class PickupResponse(_ApiModel):
    courier_id: str = Field(alias="courierId")
    order_id: int = Field(alias="orderId")
    status: str


class DeliverResponse(_ApiModel):
    courier_id: str = Field(alias="courierId")
    order_id: int = Field(alias="orderId")
    status: str
    current_district: str = Field(alias="currentDistrict")
    next_assigned_order_id: int | None = Field(alias="nextAssignedOrderId")

    @classmethod
    def from_outcome(cls, outcome: DeliveryOutcome) -> DeliverResponse:
        return cls(
            courier_id=outcome.courier.id,
            order_id=outcome.order_id,
            status="DELIVERED",
            current_district=outcome.courier.current_district,
            next_assigned_order_id=outcome.next_assigned_order_id,
        )


class HealthResponse(_ApiModel):
    status: str
    service: str
    time: str
