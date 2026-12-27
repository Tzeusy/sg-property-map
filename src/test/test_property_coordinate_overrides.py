from __future__ import annotations

from pathlib import Path

import pytest

from main.services.property_coordinate_overrides import (
    load_property_coordinate_overrides,
    resolve_property_coordinate_override,
)


def test_load_property_coordinate_overrides_and_resolve(tmp_path: Path) -> None:
    override_path = tmp_path / "property_coordinate_overrides.yaml"
    override_path.write_text(
        "\n".join(
            [
                "overrides:",
                "  The Sail @ Marina Bay:",
                "    lat: 1.281019",
                "    lon: 103.852639",
            ]
        )
    )

    overrides = load_property_coordinate_overrides(path=override_path)
    assert overrides
    resolved = resolve_property_coordinate_override(
        "THE SAIL @ MARINA BAY",
        path=override_path,
    )
    assert resolved == pytest.approx((1.281019, 103.852639))


def test_load_property_coordinate_overrides_rejects_invalid_schema(tmp_path: Path) -> None:
    override_path = tmp_path / "property_coordinate_overrides.yaml"
    override_path.write_text("overrides: []")

    with pytest.raises(ValueError, match="must define an 'overrides' mapping"):
        load_property_coordinate_overrides(path=override_path)
