"""Thin FastAPI router and exception handlers for the Catalog service (Port 8001)."""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, FastAPI, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from services.catalog.api.schemas import (
    CreateMenuItemRequest,
    ErrorResponse,
    HealthResponse,
    ItemWithRestaurantResponse,
    MenuItemResponse,
    OwnerLoginRequest,
    OwnerLoginResponse,
    RestaurantDetailResponse,
    RestaurantMenuResponse,
    RestaurantOpenResponse,
    RestaurantSummaryResponse,
    UpdateMenuItemRequest,
)
from services.catalog.domain.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ValidationError,
)
from services.catalog.domain.service import CatalogService


class ErrorMapper:
    """Translates domain refusals into standardized HTTP 400 / 404 / 409 JSON responses."""

    # GRASP Pure Fabrication: keeps HTTP status mapping out of domain classes.
    @staticmethod
    def status_for(exc: DomainError) -> int:
        if isinstance(exc, NotFoundError):
            return status.HTTP_404_NOT_FOUND
        if isinstance(exc, ConflictError):
            return status.HTTP_409_CONFLICT
        if isinstance(exc, ValidationError):
            return status.HTTP_400_BAD_REQUEST
        return status.HTTP_400_BAD_REQUEST

    def map_domain_error(self, exc: DomainError) -> JSONResponse:
        http_status = self.status_for(exc)
        payload = ErrorResponse(detail=exc.message, code=exc.code).model_dump(by_alias=True)
        return JSONResponse(status_code=http_status, content=payload)


def register_exception_handlers(app: FastAPI, logger: logging.Logger) -> None:
    mapper = ErrorMapper()

    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        response = mapper.map_domain_error(exc)
        logger.warning(
            "REFUSAL %s %s -> %d [%s]: %s",
            request.method,
            request.url.path,
            response.status_code,
            exc.code,
            exc.message,
        )
        return response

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


class CatalogRouter:
    """Thin FastAPI endpoint adapter delegating every call to CatalogService (SOLID SRP)."""

    def __init__(self, service: CatalogService, logger: logging.Logger) -> None:
        self._service = service
        self._logger = logger

    def health(self) -> HealthResponse:
        now_text = self._service.current_time().isoformat(timespec="minutes")
        self._logger.info("REQUEST GET /health -> 200 (time=%s)", now_text)
        return HealthResponse(status="ok", service="catalog", time=now_text)

    def list_restaurants(
        self,
        cuisine: str | None = Query(default=None),
        district: str | None = Query(default=None),
    ) -> list[RestaurantSummaryResponse]:
        self._logger.info(
            "REQUEST GET /restaurants (cuisine=%s, district=%s)",
            cuisine,
            district,
        )
        pairs = self._service.list_restaurants(cuisine=cuisine, district=district)
        return [
            RestaurantSummaryResponse.from_domain(restaurant, is_open)
            for restaurant, is_open in pairs
        ]

    def get_restaurant(self, restaurant_id: str) -> RestaurantDetailResponse:
        self._logger.info("REQUEST GET /restaurants/%s", restaurant_id)
        restaurant, is_open = self._service.get_restaurant(restaurant_id)
        return RestaurantDetailResponse.from_domain(restaurant, is_open)

    def get_menu(self, restaurant_id: str) -> RestaurantMenuResponse:
        self._logger.info("REQUEST GET /restaurants/%s/menu", restaurant_id)
        restaurant, is_open = self._service.get_restaurant(restaurant_id)
        return RestaurantMenuResponse.from_domain(restaurant, is_open)

    def check_open(
        self,
        restaurant_id: str,
        at: str | None = Query(default=None),
    ) -> RestaurantOpenResponse:
        self._logger.info("REQUEST GET /restaurants/%s/open (at=%s)", restaurant_id, at)
        parsed_at = _parse_optional_iso_datetime(at)
        restaurant, is_open, moment = self._service.is_restaurant_open(
            restaurant_id,
            at=parsed_at,
        )
        return RestaurantOpenResponse(
            restaurant_id=restaurant.id,
            open=is_open,
            at=moment.isoformat(timespec="minutes"),
        )

    def get_item(self, item_id: str) -> ItemWithRestaurantResponse:
        self._logger.info("REQUEST GET /items/%s", item_id)
        restaurant, item, is_open = self._service.get_item_with_restaurant(item_id)
        return ItemWithRestaurantResponse.from_domain(restaurant, item, is_open)

    def login_owner(self, body: OwnerLoginRequest) -> OwnerLoginResponse:
        self._logger.info("REQUEST POST /owners/login (restaurantId=%s)", body.restaurant_id)
        restaurant = self._service.authenticate_owner(body.restaurant_id, body.pin)
        return OwnerLoginResponse(restaurant_id=restaurant.id, name=restaurant.name)

    def add_menu_item(
        self,
        restaurant_id: str,
        body: CreateMenuItemRequest,
    ) -> MenuItemResponse:
        self._logger.info(
            "REQUEST POST /restaurants/%s/menu (name=%s, category=%s)",
            restaurant_id,
            body.name,
            body.category,
        )
        price_arg = _to_price_input(body.price)
        created = self._service.add_menu_item(
            restaurant_id=restaurant_id,
            name=body.name,
            category=body.category,
            price_value=price_arg,
        )
        return MenuItemResponse.from_domain(created)

    def update_menu_item(
        self,
        restaurant_id: str,
        item_id: str,
        body: UpdateMenuItemRequest,
    ) -> MenuItemResponse:
        self._logger.info(
            "REQUEST PATCH /restaurants/%s/menu/%s (price=%s, available=%s)",
            restaurant_id,
            item_id,
            body.price,
            body.available,
        )
        price_arg = _to_price_input(body.price) if body.price is not None else None
        updated = self._service.update_menu_item(
            restaurant_id=restaurant_id,
            item_id=item_id,
            price_value=price_arg,
            available=body.available,
        )
        return MenuItemResponse.from_domain(updated)

    def build_api_router(self) -> APIRouter:
        router = APIRouter()
        router.add_api_route(
            "/health",
            self.health,
            methods=["GET"],
            response_model=HealthResponse,
            response_model_by_alias=True,
        )
        router.add_api_route(
            "/restaurants",
            self.list_restaurants,
            methods=["GET"],
            response_model=list[RestaurantSummaryResponse],
            response_model_by_alias=True,
        )
        router.add_api_route(
            "/restaurants/{restaurant_id}",
            self.get_restaurant,
            methods=["GET"],
            response_model=RestaurantDetailResponse,
            response_model_by_alias=True,
        )
        router.add_api_route(
            "/restaurants/{restaurant_id}/menu",
            self.get_menu,
            methods=["GET"],
            response_model=RestaurantMenuResponse,
            response_model_by_alias=True,
        )
        router.add_api_route(
            "/restaurants/{restaurant_id}/open",
            self.check_open,
            methods=["GET"],
            response_model=RestaurantOpenResponse,
            response_model_by_alias=True,
        )
        router.add_api_route(
            "/items/{item_id}",
            self.get_item,
            methods=["GET"],
            response_model=ItemWithRestaurantResponse,
            response_model_by_alias=True,
        )
        router.add_api_route(
            "/owners/login",
            self.login_owner,
            methods=["POST"],
            response_model=OwnerLoginResponse,
            response_model_by_alias=True,
        )
        router.add_api_route(
            "/restaurants/{restaurant_id}/menu",
            self.add_menu_item,
            methods=["POST"],
            response_model=MenuItemResponse,
            response_model_by_alias=True,
            status_code=status.HTTP_201_CREATED,
        )
        router.add_api_route(
            "/restaurants/{restaurant_id}/menu/{item_id}",
            self.update_menu_item,
            methods=["PATCH"],
            response_model=MenuItemResponse,
            response_model_by_alias=True,
        )
        return router


def create_catalog_router(service: CatalogService, logger: logging.Logger) -> APIRouter:
    return CatalogRouter(service=service, logger=logger).build_api_router()


def _parse_optional_iso_datetime(raw: str | None) -> datetime | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        raise ValidationError("Query parameter 'at' must not be blank.", code="INVALID_DATETIME")
    try:
        return datetime.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValidationError(
            f"Invalid ISO-8601 date-time '{raw}' (expected YYYY-MM-DDTHH:MM).",
            code="INVALID_DATETIME",
        ) from exc


def _to_price_input(value: Decimal | str | int | float) -> Decimal | str:
    if isinstance(value, bool):
        raise ValidationError("Price must be a valid positive number.", code="INVALID_PRICE")
    if isinstance(value, Decimal):
        return value
    return str(value)
