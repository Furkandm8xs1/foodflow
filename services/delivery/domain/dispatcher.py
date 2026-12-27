"""CourierDispatcher - the ONLY place that knows BR-15's selection rule.

GRASP Pure Fabrication / Low Coupling: it only SELECTS a courier. It never
writes anything and never calls another service.
"""

from __future__ import annotations

from services.delivery.domain.models import Courier
from services.delivery.domain.ports import CourierRepository, DistrictRepository


class CourierDispatcher:
    def __init__(self, couriers: CourierRepository, districts: DistrictRepository) -> None:
        self._couriers = couriers
        self._districts = districts

    def available_couriers(self) -> list[Courier]:
        return [courier for courier in self._couriers.find_all() if courier.is_available]

    def find_nearest_available(self, restaurant_district: str) -> Courier | None:
        """Nearest online courier without a job; tie -> lowest id (BR-15)."""
        candidates = self.available_couriers()
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda c: (
                self._districts.distance_km(c.current_district, restaurant_district),
                c.id,
            ),
        )
