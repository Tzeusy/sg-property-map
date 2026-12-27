"""Source adapters for geodata baseline ingestion.

Adapters normalize source payloads for core amenity families and transit
(topology) datasets while enforcing required-field validation.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, ClassVar

GEO_DATASET_KEYS: tuple[str, ...] = (
    "train_station",
    "train_station_exit",
    "bus_stop",
    "bus_route",
    "bus_service",
    "hawker_centre",
    "shopping_mall",
    "sports_facility",
    "supermarket",
    "school",
    "preschool",
    "childcare",
    "hospital",
    "park",
    "police_station",
    "transit_topology",
)


class SchemaValidationError(ValueError):
    """Raised when a source payload is missing required fields."""

    def __init__(
        self,
        *,
        dataset_key: str,
        missing_fields: dict[str, list[str]],
        schema_fields: dict[str, list[str]],
        message: str | None = None,
    ) -> None:
        details = message or f"{dataset_key} missing required fields: {missing_fields}"
        super().__init__(details)
        self.dataset_key = dataset_key
        self.missing_fields = missing_fields
        self.schema_fields = schema_fields


@dataclass(slots=True, frozen=True)
class ParsedDataset:
    """Normalized adapter output used by baseline ingestion jobs."""

    dataset_key: str
    normalized_payload: dict[str, Any] | list[dict[str, Any]]
    schema_fields: dict[str, list[str]]
    required_fields: dict[str, list[str]]
    record_count: int


class TabularAmenityAdapter:
    """Normalize list-based amenity datasets with alias-based field mapping.

    When *dedup_by_external_id* is ``True``, rows that share the same
    ``external_id`` after normalization are merged into a single record: the
    lat/lon are averaged across all contributing rows, and the first row's
    name and lifecycle_state are used.  This is needed for shapefiles where a
    single logical entity (e.g. a station) is represented by multiple polygon
    footprints under the same name.
    """

    def __init__(
        self,
        *,
        dataset_key: str,
        identity_aliases: Sequence[str],
        name_aliases: Sequence[str],
        lat_aliases: Sequence[str] = ("lat", "latitude"),
        lon_aliases: Sequence[str] = ("lon", "longitude"),
        lifecycle_aliases: Sequence[str] = ("lifecycle_state", "status"),
        dedup_by_external_id: bool = False,
    ) -> None:
        self.dataset_key = dataset_key
        self._field_aliases: dict[str, tuple[str, ...]] = {
            "external_id": tuple(identity_aliases),
            "name": tuple(name_aliases),
            "lat": tuple(lat_aliases),
            "lon": tuple(lon_aliases),
        }
        self._lifecycle_aliases = tuple(lifecycle_aliases)
        self._dedup_by_external_id = dedup_by_external_id

    def parse(self, payload: Any) -> ParsedDataset:
        rows = _as_row_list(payload, dataset_key=self.dataset_key)
        schema_keys = sorted(_collect_schema_keys(rows))
        missing_fields = self._missing_schema_fields(schema_keys)
        if missing_fields:
            raise SchemaValidationError(
                dataset_key=self.dataset_key,
                missing_fields={"records": missing_fields},
                schema_fields={"records": schema_keys},
            )

        normalized_rows: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            normalized_rows.append(
                self._normalize_row(index=index, row=row, schema_keys=schema_keys)
            )

        if self._dedup_by_external_id:
            normalized_rows = _dedup_rows_by_external_id(normalized_rows)

        return ParsedDataset(
            dataset_key=self.dataset_key,
            normalized_payload=normalized_rows,
            schema_fields={"records": schema_keys},
            required_fields={"records": sorted(self._field_aliases.keys())},
            record_count=len(normalized_rows),
        )

    def _normalize_row(
        self,
        *,
        index: int,
        row: Mapping[str, Any],
        schema_keys: list[str],
    ) -> dict[str, Any]:
        mapped: dict[str, Any] = {}
        missing: list[str] = []

        for canonical, aliases in self._field_aliases.items():
            value = _extract_first(row, aliases)
            if _is_blank(value):
                missing.append(canonical)
                continue
            mapped[canonical] = value

        if missing:
            raise SchemaValidationError(
                dataset_key=self.dataset_key,
                missing_fields={f"row[{index}]": missing},
                schema_fields={"records": schema_keys},
                message=(
                    f"{self.dataset_key} row[{index}] has blank required values for: "
                    f"{', '.join(missing)}"
                ),
            )

        lifecycle = _extract_first(row, self._lifecycle_aliases)
        normalized = {
            "external_id": str(mapped["external_id"]).strip(),
            "name": str(mapped["name"]).strip(),
            "lat": _to_float(
                mapped["lat"],
                dataset_key=self.dataset_key,
                row_index=index,
                field="lat",
            ),
            "lon": _to_float(
                mapped["lon"],
                dataset_key=self.dataset_key,
                row_index=index,
                field="lon",
            ),
            "lifecycle_state": (
                str(lifecycle).strip() if not _is_blank(lifecycle) else "operational"
            ),
        }

        used_aliases = {
            alias
            for aliases in [*self._field_aliases.values(), self._lifecycle_aliases]
            for alias in aliases
        }
        normalized["attributes"] = {
            key: value for key, value in row.items() if key not in used_aliases
        }
        return normalized

    def _missing_schema_fields(self, schema_keys: list[str]) -> list[str]:
        missing: list[str] = []
        for canonical, aliases in self._field_aliases.items():
            if not any(alias in schema_keys for alias in aliases):
                missing.append(canonical)
        return missing


class RelationalTabularAdapter:
    """Normalize list-based relational datasets that lack spatial coordinates.

    Unlike :class:`TabularAmenityAdapter`, this adapter does **not** require
    ``lat``/``lon`` fields.  It is intended for datasets where coordinates are
    encoded in related tables (e.g. bus routes and bus services reference bus
    stop codes rather than carrying their own geometry).

    Required fields are limited to those specified via *composite_key_fields*
    and *name_aliases*.  When *composite_key_fields* contains more than one
    field name, the ``external_id`` is derived by joining their values with
    ``"|"``.  All other source fields are passed through in the ``attributes``
    dict.
    """

    def __init__(
        self,
        *,
        dataset_key: str,
        composite_key_fields: Sequence[str],
        name_aliases: Sequence[str],
        lifecycle_aliases: Sequence[str] = ("lifecycle_state", "status"),
    ) -> None:
        self.dataset_key = dataset_key
        self._composite_key_fields: tuple[str, ...] = tuple(composite_key_fields)
        self._name_aliases: tuple[str, ...] = tuple(name_aliases)
        self._lifecycle_aliases = tuple(lifecycle_aliases)

    def parse(self, payload: Any) -> ParsedDataset:
        rows = _as_row_list(payload, dataset_key=self.dataset_key)
        schema_keys = sorted(_collect_schema_keys(rows))
        missing_fields = self._missing_schema_fields(schema_keys)
        if missing_fields:
            raise SchemaValidationError(
                dataset_key=self.dataset_key,
                missing_fields={"records": missing_fields},
                schema_fields={"records": schema_keys},
            )

        normalized_rows: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            normalized_rows.append(
                self._normalize_row(index=index, row=row, schema_keys=schema_keys)
            )

        required = sorted({"external_id", "name"})
        return ParsedDataset(
            dataset_key=self.dataset_key,
            normalized_payload=normalized_rows,
            schema_fields={"records": schema_keys},
            required_fields={"records": required},
            record_count=len(normalized_rows),
        )

    def _normalize_row(
        self,
        *,
        index: int,
        row: Mapping[str, Any],
        schema_keys: list[str],
    ) -> dict[str, Any]:
        # Build composite external_id from all key fields.
        key_parts: list[str] = []
        missing_key: list[str] = []
        for field in self._composite_key_fields:
            value = row.get(field)
            if _is_blank(value):
                missing_key.append(field)
                continue
            key_parts.append(str(value).strip())

        if missing_key:
            raise SchemaValidationError(
                dataset_key=self.dataset_key,
                missing_fields={f"row[{index}]": missing_key},
                schema_fields={"records": schema_keys},
                message=(
                    f"{self.dataset_key} row[{index}] has blank required key field(s): "
                    f"{', '.join(missing_key)}"
                ),
            )

        name_value = _extract_first(row, self._name_aliases)
        if _is_blank(name_value):
            raise SchemaValidationError(
                dataset_key=self.dataset_key,
                missing_fields={f"row[{index}]": ["name"]},
                schema_fields={"records": schema_keys},
                message=(
                    f"{self.dataset_key} row[{index}] has blank required values for: name"
                ),
            )

        lifecycle = _extract_first(row, self._lifecycle_aliases)
        normalized: dict[str, Any] = {
            "external_id": "|".join(key_parts),
            "name": str(name_value).strip(),
            "lifecycle_state": (
                str(lifecycle).strip() if not _is_blank(lifecycle) else "operational"
            ),
        }

        used_fields = set(self._composite_key_fields) | set(self._lifecycle_aliases)
        normalized["attributes"] = {
            key: value for key, value in row.items() if key not in used_fields
        }
        return normalized

    def _missing_schema_fields(self, schema_keys: list[str]) -> list[str]:
        missing: list[str] = []
        schema_set = set(schema_keys)
        for field in self._composite_key_fields:
            if field not in schema_set:
                missing.append(field)
        if not any(alias in schema_set for alias in self._name_aliases):
            missing.append("name")
        return missing


class TransitTopologyAdapter:
    """Normalize transit topology payloads (lines, stations, segments, links)."""

    dataset_key = "transit_topology"

    _COMPONENT_SPECS: ClassVar[dict[str, dict[str, tuple[str, ...]]]] = {
        "lines": {
            "line_code": ("line_code", "code"),
            "line_name": ("line_name", "name"),
        },
        "stations": {
            "station_code": ("station_code", "code"),
            "station_name": ("station_name", "name"),
            "lat": ("lat", "latitude"),
            "lon": ("lon", "longitude"),
        },
        "segments": {
            "line_code": ("line_code", "code"),
            "sequence": ("sequence", "order"),
            "path": ("path", "coordinates"),
        },
        "station_lines": {
            "station_code": ("station_code", "station"),
            "line_code": ("line_code", "line"),
        },
    }

    _LIFECYCLE_ALIASES: ClassVar[tuple[str, ...]] = ("lifecycle_state", "status")

    def parse(self, payload: Any) -> ParsedDataset:
        if not isinstance(payload, Mapping):
            msg = "transit_topology payload must be a JSON object"
            raise SchemaValidationError(
                dataset_key=self.dataset_key,
                missing_fields={"payload": [msg]},
                schema_fields={},
                message=msg,
            )

        normalized: dict[str, list[dict[str, Any]]] = {}
        schema_fields: dict[str, list[str]] = {}
        required_fields: dict[str, list[str]] = {}

        for component, required_map in self._COMPONENT_SPECS.items():
            raw_rows = payload.get(component)
            rows = _as_row_list(raw_rows, dataset_key=f"{self.dataset_key}.{component}")
            component_schema = sorted(_collect_schema_keys(rows))
            schema_fields[component] = component_schema

            missing = [
                key
                for key, aliases in required_map.items()
                if not any(alias in component_schema for alias in aliases)
            ]
            if missing:
                raise SchemaValidationError(
                    dataset_key=self.dataset_key,
                    missing_fields={component: missing},
                    schema_fields=schema_fields,
                )

            required_fields[component] = sorted(required_map.keys())
            normalized_rows: list[dict[str, Any]] = []
            for index, row in enumerate(rows):
                normalized_rows.append(
                    self._normalize_component_row(
                        component=component,
                        index=index,
                        row=row,
                        required_map=required_map,
                        schema_fields=schema_fields,
                    )
                )

            normalized[component] = normalized_rows

        record_count = sum(len(values) for values in normalized.values())
        return ParsedDataset(
            dataset_key=self.dataset_key,
            normalized_payload=normalized,
            schema_fields=schema_fields,
            required_fields=required_fields,
            record_count=record_count,
        )

    def _normalize_component_row(
        self,
        *,
        component: str,
        index: int,
        row: Mapping[str, Any],
        required_map: dict[str, tuple[str, ...]],
        schema_fields: dict[str, list[str]],
    ) -> dict[str, Any]:
        missing: list[str] = []
        values: dict[str, Any] = {}
        for canonical, aliases in required_map.items():
            value = _extract_first(row, aliases)
            if _is_blank(value):
                missing.append(canonical)
                continue
            values[canonical] = value

        if missing:
            raise SchemaValidationError(
                dataset_key=self.dataset_key,
                missing_fields={f"{component}[{index}]": missing},
                schema_fields=schema_fields,
                message=(
                    f"{self.dataset_key}.{component}[{index}] has blank required values for: "
                    f"{', '.join(missing)}"
                ),
            )

        normalized: dict[str, Any] = {
            key: str(value).strip() if key not in {"sequence", "path", "lat", "lon"} else value
            for key, value in values.items()
        }

        if "lat" in normalized:
            normalized["lat"] = _to_float(
                normalized["lat"],
                dataset_key=self.dataset_key,
                row_index=index,
                field=f"{component}.lat",
            )
        if "lon" in normalized:
            normalized["lon"] = _to_float(
                normalized["lon"],
                dataset_key=self.dataset_key,
                row_index=index,
                field=f"{component}.lon",
            )
        if "sequence" in normalized:
            normalized["sequence"] = int(normalized["sequence"])
        if "path" in normalized:
            normalized["path"] = _normalize_path(
                normalized["path"],
                dataset_key=self.dataset_key,
                row_index=index,
            )

        lifecycle = _extract_first(row, self._LIFECYCLE_ALIASES)
        normalized["lifecycle_state"] = (
            str(lifecycle).strip() if not _is_blank(lifecycle) else "operational"
        )

        used_aliases = {
            alias
            for aliases in [*required_map.values(), self._LIFECYCLE_ALIASES]
            for alias in aliases
        }
        normalized["attributes"] = {
            key: value for key, value in row.items() if key not in used_aliases
        }
        return normalized


class TrainStationExitAdapter:
    """Normalize train station exit Point records.

    Each exit is identified by the composite key ``stn_name|exit_code`` and
    carries explicit ``lat``/``lon`` from the reprojected Point geometry.
    The ``stn_name`` field is preserved in ``attributes`` so callers can link
    exits back to parent stations by name.
    """

    dataset_key = "train_station_exit"

    _REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = ("stn_name", "exit_code", "lat", "lon")
    _LIFECYCLE_ALIASES: ClassVar[tuple[str, ...]] = ("lifecycle_state", "status")

    def parse(self, payload: Any) -> ParsedDataset:
        rows = _as_row_list(payload, dataset_key=self.dataset_key)
        schema_keys = sorted(_collect_schema_keys(rows))
        missing = [f for f in self._REQUIRED_FIELDS if f not in schema_keys]
        if missing:
            raise SchemaValidationError(
                dataset_key=self.dataset_key,
                missing_fields={"records": missing},
                schema_fields={"records": schema_keys},
            )

        # Deduplicate by composite stn_name|exit_code key, keeping the first
        # occurrence.  The LTA source shapefile occasionally contains duplicate
        # exit records for the same station exit at slightly different
        # coordinates; deduplication ensures a stable, idempotent external_id
        # for each physical exit door.
        seen_keys: set[str] = set()
        normalized_rows: list[dict[str, Any]] = []
        for index, row in enumerate(rows):
            normalized = self._normalize_row(index=index, row=row, schema_keys=schema_keys)
            composite_key = normalized["external_id"]
            if composite_key in seen_keys:
                continue
            seen_keys.add(composite_key)
            normalized_rows.append(normalized)

        return ParsedDataset(
            dataset_key=self.dataset_key,
            normalized_payload=normalized_rows,
            schema_fields={"records": schema_keys},
            required_fields={"records": list(self._REQUIRED_FIELDS)},
            record_count=len(normalized_rows),
        )

    def _normalize_row(
        self,
        *,
        index: int,
        row: Mapping[str, Any],
        schema_keys: list[str],
    ) -> dict[str, Any]:
        missing: list[str] = []
        for field in self._REQUIRED_FIELDS:
            value = row.get(field)
            if _is_blank(value):
                missing.append(field)

        if missing:
            raise SchemaValidationError(
                dataset_key=self.dataset_key,
                missing_fields={f"row[{index}]": missing},
                schema_fields={"records": schema_keys},
                message=(
                    f"{self.dataset_key} row[{index}] has blank required values for: "
                    f"{', '.join(missing)}"
                ),
            )

        stn_name = str(row["stn_name"]).strip()
        exit_code = str(row["exit_code"]).strip()
        lifecycle = _extract_first(row, self._LIFECYCLE_ALIASES)

        normalized: dict[str, Any] = {
            "external_id": f"{stn_name}|{exit_code}",
            "name": exit_code,
            "lat": _to_float(
                row["lat"],
                dataset_key=self.dataset_key,
                row_index=index,
                field="lat",
            ),
            "lon": _to_float(
                row["lon"],
                dataset_key=self.dataset_key,
                row_index=index,
                field="lon",
            ),
            "lifecycle_state": (
                str(lifecycle).strip() if not _is_blank(lifecycle) else "operational"
            ),
        }
        used_fields = set(self._REQUIRED_FIELDS) | set(self._LIFECYCLE_ALIASES)
        normalized["attributes"] = {
            key: value for key, value in row.items() if key not in used_fields
        }
        # Always expose stn_name in attributes for parent station linkage.
        normalized["attributes"]["stn_name"] = stn_name
        return normalized


AnyGeoAdapter = (
    TabularAmenityAdapter
    | RelationalTabularAdapter
    | TransitTopologyAdapter
    | TrainStationExitAdapter
)


def get_adapter(adapter_name: str) -> AnyGeoAdapter:
    """Return a configured adapter by name."""
    registry = _build_adapter_registry()
    if adapter_name not in registry:
        known = ", ".join(sorted(registry))
        msg = f"Unknown geodata adapter '{adapter_name}'. Known adapters: {known}"
        raise ValueError(msg)
    return registry[adapter_name]


def _build_adapter_registry() -> dict[str, AnyGeoAdapter]:
    return {
        "bus_route": RelationalTabularAdapter(
            dataset_key="bus_route",
            # LTA DataMall §2.3: ServiceNo + Direction + StopSequence form the
            # composite identity key.  ServiceNo is used as the human-readable
            # name.  Loop services may append 'G' or 'W' to ServiceNo (e.g.
            # 225G, 225W) which are handled naturally as distinct service_no
            # values.
            composite_key_fields=("ServiceNo", "Direction", "StopSequence"),
            name_aliases=("ServiceNo",),
        ),
        "bus_service": RelationalTabularAdapter(
            dataset_key="bus_service",
            # LTA DataMall §2.2: ServiceNo + Direction form the composite
            # identity key.  ServiceNo is used as the human-readable name.
            composite_key_fields=("ServiceNo", "Direction"),
            name_aliases=("ServiceNo",),
        ),
        "bus_stop": TabularAmenityAdapter(
            dataset_key="bus_stop",
            # LTA DataMall BusStops endpoint returns PascalCase: BusStopCode,
            # Description, Latitude, Longitude.  Fixture files use lowercase
            # (bus_stop_code, description, latitude, longitude).  Both forms
            # are included so the adapter works with either source.
            identity_aliases=("BusStopCode", "bus_stop_code", "bus_stop_id", "code"),
            name_aliases=("Description", "description", "name"),
            lat_aliases=("Latitude", "lat", "latitude"),
            lon_aliases=("Longitude", "lon", "longitude"),
        ),
        "hawker_centre": TabularAmenityAdapter(
            dataset_key="hawker_centre",
            identity_aliases=("hawker_id", "id", "name"),
            name_aliases=("name", "hawker_name"),
        ),
        "shopping_mall": TabularAmenityAdapter(
            dataset_key="shopping_mall",
            # OneMap Themes rows carry NAME + ADDRESSPOSTALCODE + Lat/Lng.
            # Keep fixture aliases as fallbacks.
            identity_aliases=(
                "ADDRESSPOSTALCODE",
                "addresspostalcode",
                "mall_id",
                "id",
                "name",
                "NAME",
            ),
            name_aliases=("NAME", "name", "mall_name"),
            lat_aliases=("Lat", "LAT", "lat", "latitude", "LATITUDE"),
            lon_aliases=("Lng", "LNG", "lon", "longitude", "LONGITUDE"),
        ),
        "sports_facility": TabularAmenityAdapter(
            dataset_key="sports_facility",
            # data.gov.sg sports facilities rows are normalized in source_config
            # to include `external_id` + cleaned `name`, while retaining raw
            # fields such as VenueName/SportsFacility/PostalCode.
            identity_aliases=(
                "external_id",
                "venue_id",
                "VenueName",
                "venue_name",
                "name",
            ),
            name_aliases=(
                "name",
                "VenueName",
                "venue_name",
                "SportsFacility",
                "sports_facility",
            ),
            lat_aliases=("lat", "latitude", "Latitude", "LAT"),
            lon_aliases=("lon", "longitude", "Longitude", "LON"),
        ),
        "supermarket": TabularAmenityAdapter(
            dataset_key="supermarket",
            # data.gov.sg supermarkets GeoJSON exposes Name/Description only;
            # "description" is preferred as external_id because it is more
            # location-specific and stable than chain-level names.
            identity_aliases=("store_id", "id", "description", "name"),
            name_aliases=("store_name", "name"),
        ),
        "school": TabularAmenityAdapter(
            dataset_key="school",
            identity_aliases=("school_code", "school_name", "id", "external_id", "name"),
            name_aliases=("school_name", "name", "school"),
            lat_aliases=("lat", "latitude", "Latitude", "LAT"),
            lon_aliases=("lon", "longitude", "Longitude", "LON"),
        ),
        "preschool": TabularAmenityAdapter(
            dataset_key="preschool",
            identity_aliases=(
                "centre_code",
                "school_code",
                "id",
                "external_id",
                "name",
                "preschool_name",
            ),
            name_aliases=("preschool_name", "centre_name", "school_name", "name"),
            lat_aliases=("lat", "latitude", "Latitude", "LAT"),
            lon_aliases=("lon", "longitude", "Longitude", "LON"),
        ),
        "childcare": TabularAmenityAdapter(
            dataset_key="childcare",
            identity_aliases=(
                "centre_code",
                "childcare_code",
                "id",
                "external_id",
                "name",
                "childcare_name",
            ),
            name_aliases=("childcare_name", "centre_name", "name"),
            lat_aliases=("lat", "latitude", "Latitude", "LAT"),
            lon_aliases=("lon", "longitude", "Longitude", "LON"),
        ),
        "hospital": TabularAmenityAdapter(
            dataset_key="hospital",
            identity_aliases=("id", "external_id", "hospital_id", "name", "hospital_name"),
            name_aliases=("name", "hospital_name"),
            lat_aliases=("lat", "latitude", "Latitude", "LAT"),
            lon_aliases=("lon", "longitude", "Longitude", "LON"),
        ),
        "park": TabularAmenityAdapter(
            dataset_key="park",
            identity_aliases=("park_id", "id", "external_id", "park_name", "name"),
            name_aliases=("park_name", "name"),
            lat_aliases=("lat", "latitude", "Latitude", "LAT"),
            lon_aliases=("lon", "longitude", "Longitude", "LON", "lng", "Lng", "LNG"),
        ),
        "police_station": TabularAmenityAdapter(
            dataset_key="police_station",
            # data.gov.sg police-station rows are normalized in source_config
            # with deterministic external_id/name while preserving raw fields.
            # The SPF GeoJSON uses "BLDG" for station names (lowercased to "bldg"
            # after GeoJSON property key normalization).
            identity_aliases=(
                "external_id",
                "id",
                "station_id",
                "station_code",
                "postcode",
                "postal_code",
                "name",
            ),
            name_aliases=(
                "name",
                "station_name",
                "bldg",
                "police_station_name",
                "description",
            ),
            lat_aliases=("lat", "latitude", "Latitude", "LAT"),
            lon_aliases=("lon", "longitude", "Longitude", "LON", "lng", "Lng", "LNG"),
        ),
        "train_station": TabularAmenityAdapter(
            dataset_key="train_station",
            # stn_code is the primary identity key (e.g. "NS27", "CE2") produced
            # by the station-code enrichment step applied to shapefile payloads.
            # station_code covers the one-per-code fixture fallback format.
            # stn_nam_de is kept as a final fallback for unmatched shapefile rows
            # (depots, sub-stations) that have no entry in station_code_lookup.json.
            identity_aliases=("stn_code", "station_code", "stn_nam_de", "code"),
            # station_name carries the canonical lookup name (e.g. "Dhoby Ghaut"),
            # stn_nam_de is the raw shapefile name ("DHOBY GHAUT MRT STATION"),
            # name covers plain-name fixture rows.
            name_aliases=("station_name", "name", "stn_nam_de"),
            # dedup_by_external_id is no longer needed: shapefile enrichment already
            # deduplicates multi-polygon stations and expands to per-code rows before
            # reaching the adapter.  Keeping it True is harmless and provides a safety
            # net in case any duplicate stn_code values slip through.
            dedup_by_external_id=True,
        ),
        "train_station_exit": TrainStationExitAdapter(),
        "transit_topology": TransitTopologyAdapter(),
    }


def _as_row_list(payload: Any, *, dataset_key: str) -> list[Mapping[str, Any]]:
    if not isinstance(payload, list):
        msg = f"{dataset_key} payload must be a JSON array"
        raise SchemaValidationError(
            dataset_key=dataset_key,
            missing_fields={"payload": [msg]},
            schema_fields={},
            message=msg,
        )

    rows: list[Mapping[str, Any]] = []
    for index, item in enumerate(payload):
        if not isinstance(item, Mapping):
            msg = f"{dataset_key}[{index}] must be an object"
            raise SchemaValidationError(
                dataset_key=dataset_key,
                missing_fields={f"row[{index}]": ["object"]},
                schema_fields={},
                message=msg,
            )
        rows.append(item)
    return rows


def _collect_schema_keys(rows: Iterable[Mapping[str, Any]]) -> set[str]:
    keys: set[str] = set()
    for row in rows:
        keys.update(str(key) for key in row)
    return keys


def _extract_first(row: Mapping[str, Any], aliases: Sequence[str]) -> Any:
    for alias in aliases:
        if alias in row:
            return row[alias]
    return None


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _to_float(value: Any, *, dataset_key: str, row_index: int, field: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        msg = f"{dataset_key} row[{row_index}] has non-numeric value for {field}: {value!r}"
        raise SchemaValidationError(
            dataset_key=dataset_key,
            missing_fields={f"row[{row_index}]": [field]},
            schema_fields={},
            message=msg,
        ) from None


def _normalize_path(value: Any, *, dataset_key: str, row_index: int) -> list[list[float]]:
    if not isinstance(value, list):
        msg = f"{dataset_key}.segments[{row_index}] path must be a list"
        raise SchemaValidationError(
            dataset_key=dataset_key,
            missing_fields={f"segments[{row_index}]": ["path"]},
            schema_fields={},
            message=msg,
        )

    normalized: list[list[float]] = []
    for point_index, point in enumerate(value):
        if not isinstance(point, Sequence) or len(point) != 2:
            msg = (
                f"{dataset_key}.segments[{row_index}] path[{point_index}] must be "
                "a [lon, lat] pair"
            )
            raise SchemaValidationError(
                dataset_key=dataset_key,
                missing_fields={f"segments[{row_index}]": ["path"]},
                schema_fields={},
                message=msg,
            )
        lon = _to_float(
            point[0],
            dataset_key=dataset_key,
            row_index=row_index,
            field=f"segments.path[{point_index}].lon",
        )
        lat = _to_float(
            point[1],
            dataset_key=dataset_key,
            row_index=row_index,
            field=f"segments.path[{point_index}].lat",
        )
        normalized.append([lon, lat])
    return normalized


def _dedup_rows_by_external_id(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge normalized rows that share the same ``external_id``.

    When multiple rows map to the same ``external_id`` (e.g. a station with
    several polygon footprints in a shapefile), their ``lat``/``lon`` are
    averaged and the first row's other fields (name, lifecycle_state,
    attributes) are preserved.  The result has one row per unique
    ``external_id``, preserving insertion order of first occurrence.
    """
    seen: dict[str, dict[str, Any]] = {}
    lat_sums: dict[str, float] = {}
    lon_sums: dict[str, float] = {}
    counts: dict[str, int] = {}

    for row in rows:
        eid = row["external_id"]
        if eid not in seen:
            seen[eid] = dict(row)
            lat_sums[eid] = row["lat"]
            lon_sums[eid] = row["lon"]
            counts[eid] = 1
        else:
            lat_sums[eid] += row["lat"]
            lon_sums[eid] += row["lon"]
            counts[eid] += 1

    deduped: list[dict[str, Any]] = []
    for eid, representative in seen.items():
        n = counts[eid]
        merged = dict(representative)
        merged["lat"] = round(lat_sums[eid] / n, 6)
        merged["lon"] = round(lon_sums[eid] / n, 6)
        deduped.append(merged)

    return deduped
