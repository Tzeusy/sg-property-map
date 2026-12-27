"""Tests for the expressway proximity accessibility signal."""

from __future__ import annotations

import numpy as np
import pytest

from main.services.heatmap_accessibility import (
    _EXPRESSWAY_RADIUS_M,
    _EXPRESSWAY_SIGNAL_KEY,
    _vec_point_to_segment_distances_m,
    _vec_proximity_signals,
)

# ---------------------------------------------------------------------------
# 4.1 — _vec_point_to_segment_distances_m
# ---------------------------------------------------------------------------


class TestVecPointToSegmentDistances:
    """Verify perpendicular projection, endpoint clamping, and accuracy."""

    def test_perpendicular_projection_to_midpoint(self) -> None:
        """Property directly perpendicular to the midpoint of a segment."""
        # Segment runs east-west at lat=1.3, lon from 103.8 to 103.9
        # Property is directly north of the midpoint at lat=1.31, lon=103.85
        prop_lats = np.array([1.31])
        prop_lons = np.array([103.85])
        seg_lat1 = np.array([1.3])
        seg_lon1 = np.array([103.8])
        seg_lat2 = np.array([1.3])
        seg_lon2 = np.array([103.9])

        dists = _vec_point_to_segment_distances_m(
            prop_lats, prop_lons, seg_lat1, seg_lon1, seg_lat2, seg_lon2,
        )
        assert dists.shape == (1,)
        # ~1.11km north — should be roughly haversine(1.31, 103.85 → 1.3, 103.85)
        assert 1000 < dists[0] < 1200

    def test_endpoint_clamping_beyond_segment(self) -> None:
        """Property beyond the end of the segment — should clamp to nearest endpoint."""
        # Short segment from (1.3, 103.8) to (1.3, 103.81)
        # Property at (1.3, 103.85) — well beyond the segment end
        prop_lats = np.array([1.3])
        prop_lons = np.array([103.85])
        seg_lat1 = np.array([1.3])
        seg_lon1 = np.array([103.8])
        seg_lat2 = np.array([1.3])
        seg_lon2 = np.array([103.81])

        dists = _vec_point_to_segment_distances_m(
            prop_lats, prop_lons, seg_lat1, seg_lon1, seg_lat2, seg_lon2,
        )
        # Distance should be to the closer endpoint (103.81), not the projected point
        # ~4.4km from (1.3, 103.81) to (1.3, 103.85)
        assert 4000 < dists[0] < 5000

    def test_on_segment_zero_distance(self) -> None:
        """Property exactly on the segment line should have ~0 distance."""
        prop_lats = np.array([1.3])
        prop_lons = np.array([103.85])
        seg_lat1 = np.array([1.3])
        seg_lon1 = np.array([103.8])
        seg_lat2 = np.array([1.3])
        seg_lon2 = np.array([103.9])

        dists = _vec_point_to_segment_distances_m(
            prop_lats, prop_lons, seg_lat1, seg_lon1, seg_lat2, seg_lon2,
        )
        assert dists[0] < 1.0  # Within 1 metre

    def test_multiple_segments_picks_nearest(self) -> None:
        """Multiple segments — returns minimum distance across all."""
        prop_lats = np.array([1.3])
        prop_lons = np.array([103.85])
        # Segment 1: far away (lat=1.4)
        # Segment 2: nearby (lat=1.3, includes the property)
        seg_lat1 = np.array([1.4, 1.3])
        seg_lon1 = np.array([103.8, 103.8])
        seg_lat2 = np.array([1.4, 1.3])
        seg_lon2 = np.array([103.9, 103.9])

        dists = _vec_point_to_segment_distances_m(
            prop_lats, prop_lons, seg_lat1, seg_lon1, seg_lat2, seg_lon2,
        )
        assert dists[0] < 1.0  # Nearest segment is within 1m

    def test_empty_properties(self) -> None:
        """No properties — returns empty array."""
        dists = _vec_point_to_segment_distances_m(
            np.empty(0), np.empty(0),
            np.array([1.3]), np.array([103.8]),
            np.array([1.3]), np.array([103.9]),
        )
        assert len(dists) == 0

    def test_empty_segments(self) -> None:
        """No segments — returns inf for all properties."""
        dists = _vec_point_to_segment_distances_m(
            np.array([1.3]), np.array([103.85]),
            np.empty(0), np.empty(0),
            np.empty(0), np.empty(0),
        )
        assert len(dists) == 1
        assert np.isinf(dists[0])

    def test_degenerate_zero_length_segment(self) -> None:
        """Zero-length segment (A==B) — should use distance to the point."""
        prop_lats = np.array([1.31])
        prop_lons = np.array([103.85])
        seg_lat1 = np.array([1.3])
        seg_lon1 = np.array([103.85])
        seg_lat2 = np.array([1.3])
        seg_lon2 = np.array([103.85])

        dists = _vec_point_to_segment_distances_m(
            prop_lats, prop_lons, seg_lat1, seg_lon1, seg_lat2, seg_lon2,
        )
        assert 1000 < dists[0] < 1200  # ~1.11km north


# ---------------------------------------------------------------------------
# 4.2 — Expressway signal values at known distances
# ---------------------------------------------------------------------------


class TestExpresswaySignalValues:
    """Verify proximity formula applied correctly to expressway distances."""

    def test_signal_at_zero_distance(self) -> None:
        """Property on the expressway should have signal = 1.0."""
        dists = np.array([0.0])
        signals = _vec_proximity_signals(dists, _EXPRESSWAY_RADIUS_M)
        assert signals[0] == pytest.approx(1.0)

    def test_signal_at_radius(self) -> None:
        """Property at exactly the radius distance should have signal = 0.0."""
        dists = np.array([_EXPRESSWAY_RADIUS_M])
        signals = _vec_proximity_signals(dists, _EXPRESSWAY_RADIUS_M)
        assert signals[0] == pytest.approx(0.0)

    def test_signal_at_half_radius(self) -> None:
        """Property at half the radius should have signal = 0.5."""
        dists = np.array([_EXPRESSWAY_RADIUS_M / 2.0])
        signals = _vec_proximity_signals(dists, _EXPRESSWAY_RADIUS_M)
        assert signals[0] == pytest.approx(0.5)

    def test_signal_beyond_radius(self) -> None:
        """Property beyond radius should have signal = 0.0 (clamped)."""
        dists = np.array([_EXPRESSWAY_RADIUS_M * 2.0])
        signals = _vec_proximity_signals(dists, _EXPRESSWAY_RADIUS_M)
        assert signals[0] == pytest.approx(0.0)

    def test_signal_key_constant(self) -> None:
        """Signal key should be 'expressway'."""
        assert _EXPRESSWAY_SIGNAL_KEY == "expressway"

    def test_radius_is_3000(self) -> None:
        """Default radius should be 3000m."""
        assert _EXPRESSWAY_RADIUS_M == 3000.0


# ---------------------------------------------------------------------------
# 4.3 — Graceful fallback when no expressway data
# ---------------------------------------------------------------------------


class TestExpresswayNoData:
    """Verify 0.0 signal when no expressway segments exist."""

    def test_empty_segments_produce_zero_signals(self) -> None:
        """With no segments, proximity signals should all be 0.0."""
        prop_lats = np.array([1.3, 1.31, 1.32])
        prop_lons = np.array([103.85, 103.86, 103.87])
        dists = _vec_point_to_segment_distances_m(
            prop_lats, prop_lons,
            np.empty(0), np.empty(0), np.empty(0), np.empty(0),
        )
        signals = _vec_proximity_signals(dists, _EXPRESSWAY_RADIUS_M)
        # inf distance → 1 - inf/3000 → clamped to 0
        np.testing.assert_array_equal(signals, np.zeros(3))
