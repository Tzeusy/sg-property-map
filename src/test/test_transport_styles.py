"""Tests for backend transport style contract metadata."""

from __future__ import annotations

from main.config.transport_styles import (
    canonical_train_line_code,
    get_transport_style_catalog,
    resolve_train_line_style,
)


def test_canonical_train_line_code_handles_alias_and_case() -> None:
    """Known line aliases normalize to the canonical line code."""
    assert canonical_train_line_code("north south line") == "NSL"
    assert canonical_train_line_code("  ewl  ") == "EWL"
    assert canonical_train_line_code("unknown-line") is None


def test_resolve_train_line_style_returns_canonical_color_and_token() -> None:
    """Canonical style metadata is resolved for known line identities."""
    nsl_style = resolve_train_line_style("NSL")
    assert nsl_style is not None
    assert nsl_style.color_hex == "#D42E12"
    assert nsl_style.identity_token == "transport.train_line.nsl"

    tel_style = resolve_train_line_style("thomson east coast line")
    assert tel_style is not None
    assert tel_style.line_code == "TEL"
    assert tel_style.color_hex == "#9D5B25"


def test_transport_style_catalog_contract_is_stable() -> None:
    """Contract test protecting map-client-facing style token stability."""
    catalog = get_transport_style_catalog()

    expected_line_contract = {
        "BPL": ("#7C8792", "transport.train_line.bpl"),
        "CCL": ("#FA9E0D", "transport.train_line.ccl"),
        "DTL": ("#005EC4", "transport.train_line.dtl"),
        "EWL": ("#009645", "transport.train_line.ewl"),
        "NEL": ("#9900AA", "transport.train_line.nel"),
        "NSL": ("#D42E12", "transport.train_line.nsl"),
        "PGL": ("#7C8792", "transport.train_line.pgl"),
        "SKL": ("#7C8792", "transport.train_line.skl"),
        "TEL": ("#9D5B25", "transport.train_line.tel"),
    }
    actual_line_contract = {
        line.line_code: (line.color_hex, line.identity_token) for line in catalog.train_lines
    }
    assert actual_line_contract == expected_line_contract

    assert catalog.version == "transport_style_v1"
    assert catalog.render_state_tokens == {
        "closed": "transport.render_state.closed",
        "operational": "transport.render_state.operational",
        "planned": "transport.render_state.planned",
        "under_construction": "transport.render_state.under_construction",
    }
    assert catalog.station_marker_tokens == {
        "interchange": "transport.station.interchange",
        "regular": "transport.station.regular",
    }
