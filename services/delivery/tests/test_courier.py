"""Domain tests for Courier (BR-15 availability, BR-16 one job at a time).
Each test follows Arrange - Act - Assert."""

import pytest

from services.delivery.domain.errors import ConflictError, ValidationError
from services.delivery.domain.models import Courier


def make_courier(**overrides) -> Courier:
    values = dict(courier_id="C01", name="Ali", pin="1234", current_district="Kadikoy")
    values.update(overrides)
    return Courier(**values)


def test_new_courier_is_offline_and_not_available():
    courier = make_courier()
    assert courier.online is False
    assert courier.is_available is False


def test_online_courier_without_job_is_available():
    courier = make_courier()
    courier.go_online()
    assert courier.is_available is True


def test_assign_gives_the_courier_a_job():
    courier = make_courier(online=True)
    courier.assign(1001)
    assert courier.active_order_id == 1001
    assert courier.is_available is False


def test_offline_courier_cannot_be_assigned():
    courier = make_courier()
    with pytest.raises(ConflictError):
        courier.assign(1001)


def test_busy_courier_cannot_take_a_second_order():  # BR-16
    courier = make_courier(online=True, active_order_id=1001)
    with pytest.raises(ConflictError):
        courier.assign(1002)
    assert courier.active_order_id == 1001  # unchanged


def test_busy_courier_cannot_go_offline():  # BR-16
    courier = make_courier(online=True, active_order_id=1001)
    with pytest.raises(ConflictError):
        courier.go_offline()
    assert courier.online is True


def test_complete_delivery_moves_courier_and_frees_it():
    courier = make_courier(online=True, active_order_id=1001)
    courier.complete_delivery("Besiktas")
    assert courier.current_district == "Besiktas"
    assert courier.active_order_id is None
    assert courier.is_available is True


def test_complete_delivery_without_job_is_refused():
    courier = make_courier(online=True)
    with pytest.raises(ConflictError):
        courier.complete_delivery("Besiktas")


def test_verify_pin():
    courier = make_courier()
    assert courier.verify_pin("1234") is True
    assert courier.verify_pin("0000") is False


@pytest.mark.parametrize("field", ["courier_id", "name", "pin", "current_district"])
def test_blank_fields_are_rejected(field):
    with pytest.raises(ValidationError):
        make_courier(**{field: "  "})


def test_courier_with_job_must_be_online():
    with pytest.raises(ValidationError):
        make_courier(online=False, active_order_id=1001)


def test_refusals_carry_the_team_wide_machine_codes():
    courier = make_courier()
    with pytest.raises(ConflictError) as conflict:
        courier.assign(1001)
    assert conflict.value.code == "CONFLICT"
    with pytest.raises(ValidationError) as invalid:
        make_courier(name="")
    assert invalid.value.code == "VALIDATION_ERROR"
