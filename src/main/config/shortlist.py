"""Shortlisted development registry loaded from config/shortlist.yaml.

Provides canonical name lookups, alias resolution, and fuzzy matching
for mapping portal listing names to known developments.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rapidfuzz import fuzz

from main.config.settings import get_settings

# Minimum fuzzy match score (0-100) to consider a match.
_FUZZY_THRESHOLD = 80


@dataclass(frozen=True)
class Development:
    """A shortlisted development with its canonical name, aliases, and coordinates."""

    canonical: str
    aliases: list[str] = field(default_factory=list)
    address: str | None = None
    lat: float | None = None
    lon: float | None = None
    district: int | None = None

    @property
    def all_names(self) -> list[str]:
        """All known names: canonical + aliases."""
        return [self.canonical, *self.aliases]


@dataclass(frozen=True)
class AreaMapping:
    """An area-level name (street, neighbourhood) mapped to a district."""

    name: str
    district: int


class DevelopmentRegistry:
    """Registry of shortlisted developments loaded from YAML config."""

    def __init__(
        self,
        developments: list[Development],
        areas: list[AreaMapping] | None = None,
    ) -> None:
        self._developments = developments
        # Build lookup index: lowercase name -> Development
        self._name_index: dict[str, Development] = {}
        for dev in developments:
            for name in dev.all_names:
                self._name_index[name.lower()] = dev
        # Area-level district mappings (not tied to a specific development).
        self._area_districts: dict[str, int] = {}
        for area in areas or []:
            self._area_districts[area.name.strip().lower()] = area.district

    @property
    def developments(self) -> list[Development]:
        return list(self._developments)

    @property
    def canonical_names(self) -> list[str]:
        return [d.canonical for d in self._developments]

    def district_for(self, name: str) -> int | None:
        """Return the district number for a development or area name.

        Resolution order:
        1. Exact (case-insensitive) match against development canonical names
           and aliases.
        2. Exact (case-insensitive) match against area-level names configured
           in the ``areas`` section of shortlist.yaml.

        Returns None if no match is found or the matched entry has no district.

        Args:
            name: A development or area name to look up.

        Returns:
            The Singapore district number, or None if not found.
        """
        key = name.strip().lower()
        dev = self._name_index.get(key)
        if dev is not None:
            return dev.district
        return self._area_districts.get(key)

    def match(self, name: str) -> Development | None:
        """Match a name to a development.

        Tries exact (case-insensitive) match first, then fuzzy.
        Returns None if no match above threshold.
        """
        lower = name.lower().strip()

        # Exact match against canonical + aliases
        if lower in self._name_index:
            return self._name_index[lower]

        # Fuzzy match
        best_score = 0.0
        best_dev: Development | None = None
        for dev in self._developments:
            for known in dev.all_names:
                score = fuzz.ratio(lower, known.lower())
                if score > best_score:
                    best_score = score
                    best_dev = dev

        if best_score >= _FUZZY_THRESHOLD and best_dev is not None:
            return best_dev

        return None


def load_registry() -> DevelopmentRegistry:
    """Load the development registry from the shortlist YAML config."""
    config = get_settings().shortlist_config
    raw_devs = config.get("developments", [])

    developments: list[Development] = []
    for entry in raw_devs:
        coords = entry.get("coordinates", [])
        developments.append(
            Development(
                canonical=entry["canonical"],
                aliases=entry.get("aliases", []),
                address=entry.get("address"),
                lat=coords[0] if len(coords) >= 2 else None,
                lon=coords[1] if len(coords) >= 2 else None,
                district=entry.get("district"),
            )
        )

    # Load area-level district mappings (street / neighbourhood names).
    areas: list[AreaMapping] = []
    for entry in config.get("areas", []):
        areas.append(
            AreaMapping(name=entry["name"], district=entry["district"])
        )

    return DevelopmentRegistry(developments, areas=areas)
