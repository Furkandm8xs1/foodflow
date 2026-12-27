"""Thin FastAPI router and centralized exception mapping for Ordering (Port 8002).

Owner: Furkan Ali Çetin
SOLID SRP & DIP:
  - Parses camelCase Pydantic request DTOs, invokes exactly one OrderingUseCases method,
    and serializes responses. Zero business rules and zero SQL live here.
  - Maps DomainError -> 400/404/409/503 and RequestValidationError -> 400 (contract V5),
    logging every incoming request and every refusal to logs/ordering.log.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Body, FastAPI, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from services.ordering.api.schemas import (
    AcceptOrderRequest,
    AddCartItemRequest,
    CancelOrderRequest,
    CartResponse,
    CourierActionRequest,
    CustomerLoginRequest,
    CustomerResponse,
    ErrorResponse,
    OrderResponse,
    OwnerActionRequest,
    RegisterCustomerRequest,
    RejectOrderRequest,
    UpdateCartItemRequest,
)
from services.ordering.domain.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from services.ordering.domain.models import OrderStatus
from services.ordering.domain.ports import OrderingUseCases


def register_exception_handlers(app: FastAPI, logger: logging.Logger) -> None:
    """Map domain/gateway and request validation errors to HTTP 400/404/409/503."""

    def _status_for(exc: DomainError) -> int:
        if isinstance(exc, NotFoundError):
            return status.HTTP_404_NOT_FOUND
        if isinstance(exc, ConflictError):
            return status.HTTP_409_CONFLICT
        if isinstance(exc, ServiceUnavailableError):
            return status.HTTP_503_SERVICE_UNAVAILABLE
        if isinstance(exc, ValidationError):
            return status.HTTP_400_BAD_REQUEST
        return status.HTTP_400_BAD_REQUEST

    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        http_status = _status_for(exc)
        logger.warning(
            "REFUSAL %s %s -> %d [%s]: %s",
            request.method,
            request.url.path,
            http_status,
            exc.code,
            exc.message,
        )
        body = ErrorResponse(detail=exc.message, code=exc.code).model_dump(by_alias=True)
        return JSONResponse(status_code=http_status, content=body)

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        first_err = exc.errors()[0] if exc.errors() else {"msg": "Invalid request payload."}
        loc = ".".join(str(part) for part in first_err.get("loc", ()) if part != "body")
        detail = f"{loc}: {first_err.get('msg')}" if loc else str(first_err.get("msg"))
        logger.warning(
            "REFUSAL %s %s -> 400 [INVALID_REQUEST]: %s",
            request.method,
            request.url.path,
            detail,
        )
        body = ErrorResponse(detail=detail, code="INVALID_REQUEST").model_dump(by_alias=True)
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content=body)


def create_ordering_router(service: OrderingUseCases, logger: logging.Logger) -> APIRouter:
    """Create the thin Ordering APIRouter implementing docs/design/i3-api-contract.md Section 3."""
    router = APIRouter()

    @router.post(
        "/customers",
        response_model=CustomerResponse,
        response_model_by_alias=True,
        status_code=status.HTTP_201_CREATED,
    )
    def register_customer(body: RegisterCustomerRequest) -> CustomerResponse:
        logger.info("REQUEST POST /customers email=%s district=%s", body.email, body.district)
        return CustomerResponse.from_domain(
            service.register_customer(body.name, body.email, body.district, body.street)
        )

    @router.post(
        "/customers/login",
        response_model=CustomerResponse,
        response_model_by_alias=True,
    )
    def login_customer(body: CustomerLoginRequest) -> CustomerResponse:
        logger.info("REQUEST POST /customers/login email=%s", body.email)
        return CustomerResponse.from_domain(service.login_customer(body.email))

    @router.post(
        "/customers/{customer_id}/cart/items",
        response_model=CartResponse,
        response_model_by_alias=True,
    )
    def add_cart_item(customer_id: int, body: AddCartItemRequest) -> CartResponse:
        logger.info(
            "REQUEST POST /customers/%d/cart/items itemId=%s qty=%d",
            customer_id,
            body.item_id,
            body.quantity,
        )
        return CartResponse.from_domain(
            service.add_cart_item(customer_id, body.item_id, body.quantity)
        )

    @router.get(
        "/customers/{customer_id}/cart",
        response_model=CartResponse,
        response_model_by_alias=True,
    )
    def get_cart(customer_id: int) -> CartResponse:
        logger.info("REQUEST GET /customers/%d/cart", customer_id)
        return CartResponse.from_domain(service.get_cart(customer_id))

    @router.patch(
        "/customers/{customer_id}/cart/items/{item_id}",
        response_model=CartResponse,
        response_model_by_alias=True,
    )
    def update_cart_item(
        customer_id: int,
        item_id: str,
        body: UpdateCartItemRequest,
    ) -> CartResponse:
        logger.info(
            "REQUEST PATCH /customers/%d/cart/items/%s qty=%d",
            customer_id,
            item_id,
            body.quantity,
        )
        return CartResponse.from_domain(
            service.update_cart_item(customer_id, item_id, body.quantity)
        )

    @router.delete(
        "/customers/{customer_id}/cart/items/{item_id}",
        response_model=CartResponse,
        response_model_by_alias=True,
    )
    def remove_cart_item(customer_id: int, item_id: str) -> CartResponse:
        logger.info("REQUEST DELETE /customers/%d/cart/items/%s", customer_id, item_id)
        return CartResponse.from_domain(service.remove_cart_item(customer_id, item_id))

    @router.delete(
        "/customers/{customer_id}/cart",
        response_model=CartResponse,
        response_model_by_alias=True,
    )
    def clear_cart(customer_id: int) -> CartResponse:
        logger.info("REQUEST DELETE /customers/%d/cart", customer_id)
        return CartResponse.from_domain(service.clear_cart(customer_id))

    @router.post(
        "/customers/{customer_id}/orders",
        response_model=OrderResponse,
        response_model_by_alias=True,
        status_code=status.HTTP_201_CREATED,
    )
    def place_order(customer_id: int) -> OrderResponse:
        logger.info("REQUEST POST /customers/%d/orders", customer_id)
        return OrderResponse.from_domain(service.place_order(customer_id))

    @router.get(
        "/customers/{customer_id}/orders",
        response_model=list[OrderResponse],
        response_model_by_alias=True,
    )
    def list_customer_orders(customer_id: int) -> list[OrderResponse]:
        logger.info("REQUEST GET /customers/%d/orders", customer_id)
        return [OrderResponse.from_domain(o) for o in service.list_customer_orders(customer_id)]

    @router.get(
        "/orders/{order_id}",
        response_model=OrderResponse,
        response_model_by_alias=True,
    )
    def get_order(order_id: int) -> OrderResponse:
        logger.info("REQUEST GET /orders/%d", order_id)
        return OrderResponse.from_domain(service.get_order(order_id))

    @router.post(
        "/orders/{order_id}/cancel",
        response_model=OrderResponse,
        response_model_by_alias=True,
    )
    def cancel_order(
        order_id: int,
        body: CancelOrderRequest | None = Body(default=None),
    ) -> OrderResponse:
        logger.info("REQUEST POST /orders/%d/cancel", order_id)
        return OrderResponse.from_domain(
            service.cancel_order(
                order_id,
                customer_id=body.customer_id if body is not None else None,
                customer_email=body.customer_email if body is not None else None,
            )
        )

    @router.get(
        "/restaurants/{restaurant_id}/orders",
        response_model=list[OrderResponse],
        response_model_by_alias=True,
    )
    def list_restaurant_orders(
        restaurant_id: str,
        status_filter: str | None = Query(default=None, alias="status"),
    ) -> list[OrderResponse]:
        logger.info(
            "REQUEST GET /restaurants/%s/orders status=%s",
            restaurant_id,
            status_filter or "ALL",
        )
        parsed_status: OrderStatus | None = None
        if status_filter is not None and status_filter.strip():
            try:
                parsed_status = OrderStatus(status_filter.strip().upper())
            except ValueError as exc:
                raise ValidationError(
                    f"Unknown order status filter '{status_filter}'.",
                    code="INVALID_STATUS",
                ) from exc
        orders = service.list_restaurant_orders(restaurant_id, status=parsed_status)
        return [OrderResponse.from_domain(o) for o in orders]

    @router.post(
        "/orders/{order_id}/accept",
        response_model=OrderResponse,
        response_model_by_alias=True,
    )
    def accept_order(order_id: int, body: AcceptOrderRequest) -> OrderResponse:
        logger.info(
            "REQUEST POST /orders/%d/accept prepMinutes=%d restaurantId=%s",
            order_id,
            body.prep_minutes,
            body.restaurant_id,
        )
        return OrderResponse.from_domain(
            service.accept_order(order_id, body.prep_minutes, restaurant_id=body.restaurant_id)
        )

    @router.post(
        "/orders/{order_id}/reject",
        response_model=OrderResponse,
        response_model_by_alias=True,
    )
    def reject_order(order_id: int, body: RejectOrderRequest) -> OrderResponse:
        logger.info("REQUEST POST /orders/%d/reject restaurantId=%s", order_id, body.restaurant_id)
        return OrderResponse.from_domain(
            service.reject_order(order_id, body.reason, restaurant_id=body.restaurant_id)
        )

    @router.post(
        "/orders/{order_id}/ready",
        response_model=OrderResponse,
        response_model_by_alias=True,
    )
    def mark_ready(
        order_id: int,
        body: OwnerActionRequest | None = Body(default=None),
    ) -> OrderResponse:
        restaurant_id = body.restaurant_id if body is not None else None
        logger.info("REQUEST POST /orders/%d/ready restaurantId=%s", order_id, restaurant_id)
        return OrderResponse.from_domain(service.mark_ready(order_id, restaurant_id=restaurant_id))

    @router.post(
        "/orders/{order_id}/picked-up",
        response_model=OrderResponse,
        response_model_by_alias=True,
    )
    def mark_picked_up(order_id: int, body: CourierActionRequest) -> OrderResponse:
        logger.info("REQUEST POST /orders/%d/picked-up courierId=%s", order_id, body.courier_id)
        return OrderResponse.from_domain(service.mark_picked_up(order_id, body.courier_id))

    @router.post(
        "/orders/{order_id}/delivered",
        response_model=OrderResponse,
        response_model_by_alias=True,
    )
    def mark_delivered(order_id: int, body: CourierActionRequest) -> OrderResponse:
        logger.info("REQUEST POST /orders/%d/delivered courierId=%s", order_id, body.courier_id)
        return OrderResponse.from_domain(service.mark_delivered(order_id, body.courier_id))

    @router.post(
        "/orders/{order_id}/assign-courier",
        response_model=OrderResponse,
        response_model_by_alias=True,
    )
    def assign_courier(order_id: int, body: CourierActionRequest) -> OrderResponse:
        logger.info(
            "REQUEST POST /orders/%d/assign-courier courierId=%s",
            order_id,
            body.courier_id,
        )
        return OrderResponse.from_domain(service.assign_courier(order_id, body.courier_id))

    return router
