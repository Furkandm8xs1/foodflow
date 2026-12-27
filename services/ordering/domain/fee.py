"""Distance-based delivery fee calculator for the Ordering service (F15, BR-12).

GRASP Pure Fabrication & SOLID DIP/OCP:
  Keeps road-distance lookups and the BR-12 formula (15.00 TL + 7.00 TL per started km)
  out of Cart and Order, depending solely on the domain-owned DistrictRepository Protocol.
"""

from __future__ import annotations

import math
from decimal import Decimal

from services.ordering.domain.errors import ValidationError
from services.ordering.domain.models import quantize_money
from services.ordering.domain.ports import DistrictRepository


class DeliveryFeeCalculator:
    """Computes BR-12 delivery fees using Ordering's own district distance matrix."""

    BASE_FEE = Decimal("15.00")
    PER_STARTED_KM_FEE = Decimal("7.00")

    def __init__(self, districts: DistrictRepository) -> None:
        # SOLID DIP: depends only on the DistrictRepository Protocol, never on sqlite3.
        self._districts = districts

    def calculate_fee(self, restaurant_district: str, delivery_district: str) -> Decimal:
        """Return 15.00 TL + 7.00 TL * ceil(distance_km) scaled to two decimals (BR-12)."""
        if not restaurant_district.strip() or not delivery_district.strip():
            raise ValidationError(
                "Restaurant and delivery districts are required to calculate the fee.",
                code="INVALID_DISTRICT",
            )
        distance_km = self._districts.distance_km(restaurant_district, delivery_district)
        started_km = self.started_kilometres(distance_km)
        return quantize_money(self.BASE_FEE + self.PER_STARTED_KM_FEE * started_km)

    @staticmethod
    def started_kilometres(distance_km: float) -> int:
        """Round a positive distance in kilometres up to the number of started kilometres (BR-12)."""
        if distance_km <= 0.0:
            raise ValidationError("Distance must be positive.", code="INVALID_DISTANCE")
        return math.ceil(distance_km)
