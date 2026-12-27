"""HttpxOrderingGateway tests with httpx.MockTransport (no real network)."""

from __future__ import annotations

import json

import httpx
import pytest

from services.delivery.dal.gateways import HttpxOrderingGateway
from services.delivery.domain.errors import (
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)


def gateway(handler) -> HttpxOrderingGateway:
    return HttpxOrderingGateway("http://ordering", transport=httpx.MockTransport(handler))


def test_mark_delivered_sends_courier_id_and_reads_customer_district():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"], seen["body"] = request.url.path, json.loads(request.content)
        return httpx.Response(200, json={"id": 1001, "customerDistrict": "Şişli"})

    delivered = gateway(handler).mark_delivered(1001, "C01")
    assert seen == {"path": "/orders/1001/delivered", "body": {"courierId": "C01"}}
    assert delivered.customer_district == "Şişli"


@pytest.mark.parametrize(
    ("status", "error"),
    [(400, ValidationError), (404, NotFoundError), (409, ConflictError), (500, ServiceUnavailableError)],
)
def test_ordering_refusals_become_domain_errors(status, error):
    gw = gateway(lambda r: httpx.Response(status, json={"detail": "nope", "code": "X"}))
    with pytest.raises(error):
        gw.mark_picked_up(1001, "C01")


def test_unreachable_ordering_becomes_service_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    with pytest.raises(ServiceUnavailableError):
        gateway(handler).assign_courier(1001, "C01")


def test_timeout_becomes_service_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow")

    with pytest.raises(ServiceUnavailableError):
        gateway(handler).mark_delivered(1001, "C01")
