"""Fallback positions for HDB blocks that no geocoder could place."""

from __future__ import annotations

# Deterministic centroids for HDB towns / planning-area labels used by the
# fallback resolution contract when block-level geocoding is unavailable.
HDB_TOWN_CENTROIDS: dict[str, tuple[float, float]] = {
    "ANG MO KIO": (1.3691, 103.8454),
    "BEDOK": (1.3240, 103.9300),
    "BISHAN": (1.3510, 103.8480),
    "BUKIT BATOK": (1.3496, 103.7528),
    "BUKIT MERAH": (1.2819, 103.8239),
    "BUKIT PANJANG": (1.3795, 103.7647),
    "BUKIT TIMAH": (1.3294, 103.8020),
    "CENTRAL AREA": (1.2867, 103.8535),
    "CHOA CHU KANG": (1.3840, 103.7470),
    "CLEMENTI": (1.3162, 103.7649),
    "GEYLANG": (1.3184, 103.8870),
    "HOUGANG": (1.3677, 103.8911),
    "JURONG EAST": (1.3331, 103.7420),
    "JURONG WEST": (1.3404, 103.7050),
    "KALLANG/WHAMPOA": (1.3200, 103.8660),
    "MARINE PARADE": (1.3030, 103.9050),
    "PASIR RIS": (1.3733, 103.9494),
    "PUNGGOL": (1.4043, 103.9021),
    "QUEENSTOWN": (1.2942, 103.7865),
    "SEMBAWANG": (1.4491, 103.8201),
    "SENGKANG": (1.3910, 103.8957),
    "SERANGOON": (1.3496, 103.8736),
    "TAMPINES": (1.3527, 103.9447),
    "TOA PAYOH": (1.3343, 103.8563),
    "WOODLANDS": (1.4382, 103.7890),
    "YISHUN": (1.4294, 103.8350),
}
