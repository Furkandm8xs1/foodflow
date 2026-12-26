"""Infrastructure smoke tests verifying Python 3.12+, folder layout, and seed JSON files."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_python_version_is_3_12_or_newer() -> None:
    assert sys.version_info >= (3, 12)


def test_service_directory_structure_exists() -> None:
    for service in ("catalog", "ordering", "delivery"):
        for tier in ("api", "domain", "dal", "tests"):
            assert (ROOT / "services" / service / tier / "__init__.py").is_file()
        assert (ROOT / "services" / service / "Dockerfile").is_file()
    assert (ROOT / "client" / "__init__.py").is_file()


def test_seed_data_files_are_valid_json() -> None:
    for filename, root_key in (
        ("restaurants.json", "restaurants"),
        ("couriers.json", "couriers"),
        ("districts.json", "districts"),
    ):
        payload = json.loads((ROOT / "data" / filename).read_text(encoding="utf-8"))
        assert root_key in payload and len(payload[root_key]) > 0
