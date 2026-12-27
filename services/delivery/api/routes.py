"""Thin FastAPI tier of the Delivery service.

Every route = parse (Pydantic) -> ONE DeliveryService call -> convert to a DTO.
No business rule and no SQL here. Domain errors become HTTP answers in ONE
place (ErrorMapper); every request and every refusal is logged (F18).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from services.delivery.api.schemas import (
    AssignmentRequest,
    AssignmentResponse,
    CourierResponse,
    CourierStatusResponse,
    DeliverResponse,
    ErrorResponse,
    HealthResponse,
    JobResponse,
    LoginRequest,
    PickupResponse,
)
from services.delivery.domain.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from services.delivery.domain.service import DeliveryService


class ErrorMapper:
    """Pure Fabrication: the one place that knows domain error -> HTTP status."""

    STATUS_BY_ERROR: dict[type[DomainError], int] = {
        ValidationError: status.HTTP_400_BAD_REQUEST,
        NotFoundError: status.HTTP_404_NOT_FOUND,
        ConflictError: status.HTTP_409_CONFLICT,
        ServiceUnavailableError: status.HTTP_503_SERVICE_UNAVAILABLE,
    }

    def __init__(self, logger: logging.Logger) -> None:
        self._log = logger

    def map_domain_error(self, request: Request, exc: DomainError) -> JSONResponse:
        http_status = self.STATUS_BY_ERROR.get(type(exc), status.HTTP_400_BAD_REQUEST)
        self._log.warning(
            "REFUSAL %s %s -> %d [%s]: %s",
            request.method, request.url.path, http_status, exc.code, exc.message,
        )
        body = ErrorResponse(detail=exc.message, code=exc.code).model_dump()
        return JSONResponse(status_code=http_status, content=body)

    def map_invalid_request(self, request: Request, exc: RequestValidationError) -> JSONResponse:
        """FastAPI's own 422 becomes 400 INVALID_REQUEST team-wide (V5)."""
        first = exc.errors()[0] if exc.errors() else {"msg": "Invalid request"}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        detail = f"{where}: {first.get('msg')}" if where else str(first.get("msg"))
        self._log.warning(
            "REFUSAL %s %s -> 400 [INVALID_REQUEST]: %s", request.method, request.url.path, detail
        )
        body = ErrorResponse(detail=detail, code="INVALID_REQUEST").model_dump()
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content=body)


class RequestLogger:
    """Pure Fabrication: one log line per request (method, path, status)."""

    def __init__(self, logger: logging.Logger) -> None:
        self._log = logger

    async def log_request(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        self._log.info("REQUEST %s %s -> %d", request.method, request.url.path, response.status_code)
        return response


def register_error_handling(app: FastAPI, logger: logging.Logger) -> None:
    mapper = ErrorMapper(logger)
    app.add_exception_handler(DomainError, mapper.map_domain_error)
    app.add_exception_handler(RequestValidationError, mapper.map_invalid_request)
    app.middleware("http")(RequestLogger(logger).log_request)


_ERRORS = {
    400: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}


def create_delivery_router(service: DeliveryService) -> APIRouter:
    router = APIRouter()

    @router.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            service="delivery",
            time=service.current_time().isoformat(timespec="minutes"),
        )

    @router.get("/couriers", response_model=list[CourierResponse])
    def list_couriers() -> list[CourierResponse]:
        return [CourierResponse.from_domain(c) for c in service.list_couriers()]

    @router.post("/couriers/login", response_model=CourierResponse, responses=_ERRORS)
    def login(body: LoginRequest) -> CourierResponse:
        return CourierResponse.from_domain(service.login(body.courier_id, body.pin))

    @router.post(
        "/couriers/{courier_id}/online", response_model=CourierStatusResponse, responses=_ERRORS
    )
    def go_online(courier_id: str) -> CourierStatusResponse:
        return CourierStatusResponse.from_status(service.go_online(courier_id))

    @router.post(
        "/couriers/{courier_id}/offline", response_model=CourierStatusResponse, responses=_ERRORS
    )
    def go_offline(courier_id: str) -> CourierStatusResponse:
        return CourierStatusResponse.from_status(service.go_offline(courier_id))

    @router.post("/assignments", response_model=AssignmentResponse, responses=_ERRORS)
    def create_assignment(body: AssignmentRequest) -> AssignmentResponse:
        result = service.assign_order(
            body.order_id, body.restaurant_district, body.customer_district
        )
        return AssignmentResponse.from_domain(result)

    @router.get("/couriers/{courier_id}/job", response_model=JobResponse, responses=_ERRORS)
    def get_job(courier_id: str) -> JobResponse:
        return JobResponse.from_job(courier_id.strip().upper(), service.get_job(courier_id))

    @router.post(
        "/couriers/{courier_id}/pickup/{order_id}", response_model=PickupResponse, responses=_ERRORS
    )
    def pick_up(courier_id: str, order_id: int) -> PickupResponse:
        job = service.pick_up(courier_id, order_id)
        return PickupResponse(courier_id=job.courier_id, order_id=job.order_id, status="PICKED_UP")

    @router.post(
        "/couriers/{courier_id}/deliver/{order_id}", response_model=DeliverResponse, responses=_ERRORS
    )
    def deliver(courier_id: str, order_id: int) -> DeliverResponse:
        return DeliverResponse.from_outcome(service.deliver(courier_id, order_id))

    return router
