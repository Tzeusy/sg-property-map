"""Tests for the shortlist config loader."""

from __future__ import annotations

from main.config.shortlist import AreaMapping, Development, DevelopmentRegistry


def _make_registry() -> DevelopmentRegistry:
    """Create a test registry with known developments."""
    return DevelopmentRegistry([
        Development(
            canonical="One Shenton",
            aliases=["One Shenton Way", "1 Shenton"],
            lat=1.2789,
            lon=103.8478,
        ),
        Development(
            canonical="V on Shenton",
            aliases=["V On Shenton"],
            lat=1.2775,
            lon=103.8455,
        ),
        Development(
            canonical="Marina One",
            aliases=["Marina One Residences"],
            lat=1.2770,
            lon=103.8530,
        ),
    ])


def test_exact_match_canonical() -> None:
    reg = _make_registry()
    dev = reg.match("One Shenton")
    assert dev is not None
    assert dev.canonical == "One Shenton"


def test_exact_match_case_insensitive() -> None:
    reg = _make_registry()
    dev = reg.match("one shenton")
    assert dev is not None
    assert dev.canonical == "One Shenton"


def test_exact_match_alias() -> None:
    reg = _make_registry()
    dev = reg.match("1 Shenton")
    assert dev is not None
    assert dev.canonical == "One Shenton"


def test_fuzzy_match() -> None:
    reg = _make_registry()
    dev = reg.match("One Shenton Way Condo")
    # Should fuzzy match to One Shenton
    assert dev is not None
    assert dev.canonical == "One Shenton"


def test_no_match() -> None:
    reg = _make_registry()
    dev = reg.match("Totally Unknown Development")
    assert dev is None


def test_canonical_names() -> None:
    reg = _make_registry()
    assert reg.canonical_names == ["One Shenton", "V on Shenton", "Marina One"]


def test_development_coordinates() -> None:
    reg = _make_registry()
    dev = reg.match("Marina One")
    assert dev is not None
    assert dev.lat == 1.2770
    assert dev.lon == 103.8530


def test_development_all_names() -> None:
    dev = Development(canonical="Test", aliases=["T1", "T2"])
    assert dev.all_names == ["Test", "T1", "T2"]


def test_empty_registry() -> None:
    reg = DevelopmentRegistry([])
    assert reg.match("anything") is None
    assert reg.canonical_names == []


def test_load_registry_from_yaml() -> None:
    """Verify the actual shortlist.yaml loads all configured target areas."""
    from main.config.shortlist import load_registry

    reg = load_registry()
    names = reg.canonical_names
    assert len(names) == 5
    assert "One Shenton" in names
    assert "V on Shenton" in names
    assert "One Bernam" in names
    assert "Marina One Residences" in names
    assert "Marina View Residences" in names


def test_loaded_registry_coordinates() -> None:
    """Verify all loaded developments have lat/lon coordinates."""
    from main.config.shortlist import load_registry

    reg = load_registry()
    for dev in reg.developments:
        assert dev.lat is not None, f"{dev.canonical} missing lat"
        assert dev.lon is not None, f"{dev.canonical} missing lon"
        assert 1.27 <= dev.lat <= 1.29, f"{dev.canonical} lat out of range"
        assert 103.84 <= dev.lon <= 103.86, f"{dev.canonical} lon out of range"


def test_loaded_registry_alias_matching() -> None:
    """Verify aliases from YAML resolve correctly."""
    from main.config.shortlist import load_registry

    reg = load_registry()
    # Alias matches
    marina_one = reg.match("Marina One")
    assert marina_one is not None
    assert marina_one.canonical == "Marina One Residences"
    marina_view = reg.match("W Residences Marina View")
    assert marina_view is not None
    assert marina_view.canonical == "Marina View Residences"
    vos = reg.match("VOS")
    assert vos is not None
    assert vos.canonical == "V on Shenton"


# ---------------------------------------------------------------------------
# district_for tests
# ---------------------------------------------------------------------------


def _make_registry_with_districts() -> DevelopmentRegistry:
    """Create a test registry with district info."""
    return DevelopmentRegistry([
        Development(
            canonical="One Shenton",
            aliases=["1 Shenton"],
            lat=1.2793,
            lon=103.8506,
            district=1,
        ),
        Development(
            canonical="Queens Peak",
            aliases=[],
            lat=1.2830,
            lon=103.8145,
            district=3,
        ),
        Development(
            canonical="No District Dev",
            aliases=["NDDev"],
            lat=1.3000,
            lon=103.8000,
            district=None,
        ),
    ])


def test_district_for_canonical_name() -> None:
    """district_for returns the correct district for a canonical name."""
    reg = _make_registry_with_districts()
    assert reg.district_for("One Shenton") == 1


def test_district_for_alias() -> None:
    """district_for resolves via aliases too."""
    reg = _make_registry_with_districts()
    assert reg.district_for("1 Shenton") == 1


def test_district_for_case_insensitive() -> None:
    """district_for lookup is case-insensitive."""
    reg = _make_registry_with_districts()
    assert reg.district_for("one shenton") == 1
    assert reg.district_for("ONE SHENTON") == 1


def test_district_for_no_district_configured() -> None:
    """district_for returns None when district field is absent."""
    reg = _make_registry_with_districts()
    assert reg.district_for("No District Dev") is None
    assert reg.district_for("NDDev") is None


def test_district_for_unknown_name() -> None:
    """district_for returns None for completely unknown names."""
    reg = _make_registry_with_districts()
    assert reg.district_for("Totally Unknown") is None


def test_loaded_registry_districts() -> None:
    """Verify all shortlist developments have district configured."""
    from main.config.shortlist import load_registry

    reg = load_registry()
    for dev in reg.developments:
        assert dev.district is not None, f"{dev.canonical} missing district"
        assert 1 <= dev.district <= 28, f"{dev.canonical} district {dev.district} out of range"


# ---------------------------------------------------------------------------
# AreaMapping tests (area-level district resolution)
# ---------------------------------------------------------------------------


def _make_registry_with_areas() -> DevelopmentRegistry:
    """Create a test registry with area-level district mappings."""
    return DevelopmentRegistry(
        developments=[
            Development(
                canonical="One Shenton",
                aliases=["1 Shenton"],
                lat=1.2793,
                lon=103.8506,
                district=1,
            ),
        ],
        areas=[
            AreaMapping(name="Shenton Way", district=1),
            AreaMapping(name="Orchard Road", district=9),
        ],
    )


def test_area_mapping_resolves_district() -> None:
    """Area-level terms resolve to the correct district."""
    reg = _make_registry_with_areas()
    assert reg.district_for("Shenton Way") == 1
    assert reg.district_for("Orchard Road") == 9


def test_area_mapping_case_insensitive() -> None:
    """Area mapping lookup is case-insensitive."""
    reg = _make_registry_with_areas()
    assert reg.district_for("shenton way") == 1
    assert reg.district_for("SHENTON WAY") == 1
    assert reg.district_for("Shenton Way") == 1


def test_area_mapping_strips_whitespace() -> None:
    """Area mapping lookup strips leading/trailing whitespace."""
    reg = _make_registry_with_areas()
    assert reg.district_for("  Shenton Way  ") == 1


def test_area_mapping_does_not_override_development() -> None:
    """Development names take precedence over area names when both exist."""
    # "One Shenton" is in the developments index (district 1).
    reg = _make_registry_with_areas()
    assert reg.district_for("One Shenton") == 1


def test_area_mapping_unknown_area_returns_none() -> None:
    """district_for returns None for area names not in the registry."""
    reg = _make_registry_with_areas()
    assert reg.district_for("Toa Payoh") is None


def test_area_mapping_no_areas_defaults_to_none() -> None:
    """Registry with no area mappings returns None for unknown names."""
    reg = DevelopmentRegistry(
        developments=[],
        areas=None,
    )
    assert reg.district_for("Shenton Way") is None


def test_loaded_registry_includes_shenton_way_area() -> None:
    """The live shortlist.yaml includes 'Shenton Way' as an area mapping."""
    from main.config.shortlist import load_registry

    reg = load_registry()
    # "Shenton Way" is an area-level term (not a development) that maps to District 1.
    # This is the fix for the zero-listing failure where EdgeProp received
    # "Shenton Way" as a search term and could not resolve it to a district.
    district = reg.district_for("Shenton Way")
    assert district == 1, (
        "Expected 'Shenton Way' to resolve to district 1 via the areas mapping. "
        "This ensures EdgeProp does not skip area-level search terms."
    )
