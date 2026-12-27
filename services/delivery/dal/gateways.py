"""HttpxOrderingGateway - adapter / anti-corruption layer towards Ordering (8002).

The domain never sees httpx, status codes or JSON: everything is translated
into domain errors here. One httpx.Client, always a timeout, NO retry (these
POSTs are not idempotent).
"""

from __future__ import annotations

import httpx

from services.delivery.domain.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from services.delivery.domain.models import DeliveredOrder


class HttpxOrderingGateway:
    def __init__(
        self,
        base_url: str,
        timeout: float = 3.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)

    def assign_courier(self, order_id: int, courier_id: str) -> None:
        self._post(f"/orders/{order_id}/assign-courier", {"courierId": courier_id})

    def mark_picked_up(self, order_id: int, courier_id: str) -> None:
        self._post(f"/orders/{order_id}/picked-up", {"courierId": courier_id})

    def mark_delivered(self, order_id: int, courier_id: str) -> DeliveredOrder:
        data = self._post(f"/orders/{order_id}/delivered", {"courierId": courier_id})
        district = data.get("customerDistrict")
        if not isinstance(district, str) or not district:
            raise ServiceUnavailableError("Ordering service sent an unexpected /delivered answer")
        return DeliveredOrder(order_id=order_id, customer_district=district)

    def close(self) -> None:
        self._http.close()

    def _post(self, path: str, body: dict[str, str | int]) -> dict[str, object]:
        try:
            response = self._http.post(path, json=body)
        except httpx.TransportError as exc:  # connect error, timeout, reset ...
            raise ServiceUnavailableError(
                "Ordering service is unavailable, please try again later"
            ) from exc
        if response.status_code >= 400:
            raise self._translate_refusal(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise ServiceUnavailableError("Ordering service sent an unreadable answer") from exc
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _translate_refusal(response: httpx.Response) -> DomainError:
        try:
            payload = response.json()
            message = str(payload.get("detail", "Ordering refused the request"))
        except (ValueError, AttributeError):
            message = "Ordering refused the request"
        status = response.status_code
        if status == 400:
            return ValidationError(message)
        if status == 404:
            return NotFoundError(message)
        if status == 409:
            return ConflictError(message)
        return ServiceUnavailableError(f"Ordering service failed ({status})")
