"""Probe food-retail geodata source payload shapes and counts.

This script captures sanitized source evidence for:
- hawker_centre (data.gov.sg)
- supermarket (data.gov.sg + OSM Overpass candidate fallback)
- shopping_mall (OSM Overpass candidate)

The output is a JSON summary plus compact schema/sample extracts.
Secret values are never printed or written to disk.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import time
from collections.abc import Callable
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from typing import Any

import httpx

DATA_GOV_BASE_URL = "https://api-open.data.gov.sg/v1/public/api/datasets"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}
MAX_ATTEMPTS = 5
BASE_DELAY_SECONDS = 1.0
BACKOFF_MULTIPLIER = 2.0
BACKOFF_CAP_SECONDS = 60.0

SINGAPORE_BBOX = (1.20, 103.60, 1.48, 104.05)
DEFAULT_SAMPLE_SIZE = 3
OVERPASS_SAMPLE_SIZE = 5
OVERPASS_QUERY_TIMEOUT_SECONDS = 60
DOWNLOAD_POLL_SLEEP_SECONDS = 1.0


class ProbeError(RuntimeError):
    """Raised when a probe cannot complete after bounded retries."""


def _request_with_backoff(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
    data: str | None = None,
) -> httpx.Response:
    delay = BASE_DELAY_SECONDS
    last_error: Exception | None = None
    response: httpx.Response | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
                content=data,
            )
            if response.status_code not in TRANSIENT_STATUSES:
                response.raise_for_status()
                return response
        except httpx.HTTPError as exc:
            last_error = exc

        should_retry = (
            attempt < MAX_ATTEMPTS
            and response is not None
            and response.status_code in TRANSIENT_STATUSES
        ) or (attempt < MAX_ATTEMPTS and last_error is not None)
        if not should_retry:
            break

        sleep_seconds = min(delay, BACKOFF_CAP_SECONDS) + random.uniform(0.0, 0.4)
        time.sleep(sleep_seconds)
        delay *= BACKOFF_MULTIPLIER

    if response is not None:
        try:
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProbeError(f"{method} {url} failed: {exc}") from exc
    if last_error is not None:
        raise ProbeError(f"{method} {url} failed: {last_error}") from last_error
    raise ProbeError(f"{method} {url} failed without response")


def _parse_text_payload(text: str) -> tuple[dict[str, Any], dict[str, Any]]:
    content = text.lstrip()
    if content.startswith("{") or content.startswith("["):
        parsed = json.loads(text)
        if isinstance(parsed, dict) and isinstance(parsed.get("features"), list):
            features = parsed["features"]
            sample = features[:DEFAULT_SAMPLE_SIZE]
            schema = {
                "format": "geojson",
                "row_count": len(features),
                "top_level_keys": sorted(parsed.keys()),
                "feature_keys": sorted(sample[0].keys()) if sample else [],
                "property_keys": sorted(sample[0].get("properties", {}).keys()) if sample else [],
                "geometry_type_sample": (
                    sample[0].get("geometry", {}).get("type") if sample else None
                ),
            }
            return schema, {"features": sample}

        if isinstance(parsed, list):
            sample_rows = parsed[:DEFAULT_SAMPLE_SIZE]
            schema = {
                "format": "json_array",
                "row_count": len(parsed),
                "row_keys": (
                    sorted(sample_rows[0].keys())
                    if sample_rows and isinstance(sample_rows[0], dict)
                    else []
                ),
            }
            return schema, {"rows": sample_rows}

        if isinstance(parsed, dict):
            schema = {
                "format": "json_object",
                "top_level_keys": sorted(parsed.keys()),
            }
            return schema, {"sample": parsed}

    # CSV fallback.
    reader = csv.DictReader(StringIO(text))
    rows = list(reader)
    schema = {
        "format": "csv",
        "row_count": len(rows),
        "columns": list(reader.fieldnames or []),
    }
    return schema, {"rows": rows[:DEFAULT_SAMPLE_SIZE]}


def _data_gov_probe(dataset_id: str, label: str, api_key: str | None) -> dict[str, Any]:
    headers = {"x-api-key": api_key} if api_key else None
    with httpx.Client(timeout=90.0) as client:
        init_url = f"{DATA_GOV_BASE_URL}/{dataset_id}/initiate-download"
        init_resp = _request_with_backoff(client, "GET", init_url, headers=headers)
        init_body = init_resp.json()
        download_url = (init_body.get("data") or {}).get("url")

        if not download_url:
            poll_url = f"{DATA_GOV_BASE_URL}/{dataset_id}/poll-download"
            for _ in range(MAX_ATTEMPTS):
                time.sleep(DOWNLOAD_POLL_SLEEP_SECONDS)
                poll_resp = _request_with_backoff(client, "GET", poll_url, headers=headers)
                poll_body = poll_resp.json()
                download_url = (poll_body.get("data") or {}).get("url")
                if download_url:
                    break

        if not download_url:
            raise ProbeError(f"data.gov.sg download URL unavailable for {dataset_id}")

        payload_resp = _request_with_backoff(client, "GET", download_url)
        schema, sample = _parse_text_payload(payload_resp.text)
        return {
            "label": label,
            "source": "data_gov_sg_api",
            "dataset_id": dataset_id,
            "http_status": payload_resp.status_code,
            "schema": schema,
            "sample": sample,
        }


def _overpass_probe(shop_type: str, label: str) -> dict[str, Any]:
    min_lat, min_lon, max_lat, max_lon = SINGAPORE_BBOX
    query = (
        f"[out:json][timeout:{OVERPASS_QUERY_TIMEOUT_SECONDS}];"
        f"(nwr[\"shop\"=\"{shop_type}\"]({min_lat},{min_lon},{max_lat},{max_lon}););"
        "out center;"
    )
    with httpx.Client(timeout=90.0) as client:
        resp = _request_with_backoff(
            client,
            "POST",
            OVERPASS_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data=f"data={query}",
        )
        body = resp.json()
        elements = body.get("elements", [])
        element_type_counts: dict[str, int] = {}
        tag_keys: set[str] = set()
        samples: list[dict[str, Any]] = []
        for row in elements[:OVERPASS_SAMPLE_SIZE]:
            row_type = str(row.get("type", "unknown"))
            element_type_counts[row_type] = element_type_counts.get(row_type, 0) + 1
            tags = row.get("tags", {}) if isinstance(row.get("tags"), dict) else {}
            tag_keys.update(str(key) for key in tags)
            lat = row.get("lat")
            lon = row.get("lon")
            center = row.get("center")
            if lat is None and isinstance(center, dict):
                lat = center.get("lat")
            if lon is None and isinstance(center, dict):
                lon = center.get("lon")
            samples.append(
                {
                    "id": row.get("id"),
                    "type": row_type,
                    "lat": lat,
                    "lon": lon,
                    "tags": {
                        key: tags.get(key)
                        for key in ("name", "shop", "brand", "operator", "website")
                        if key in tags
                    },
                }
            )

        return {
            "label": label,
            "source": "osm_overpass",
            "schema": {
                "format": "overpass_json",
                "row_count": len(elements),
                "top_level_keys": sorted(body.keys()),
                "element_type_counts": element_type_counts,
                "sample_tag_keys": sorted(tag_keys)[:50],
            },
            "sample": {"elements": samples},
        }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Probe food-retail source payload shapes/counts for geodata source research.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help=(
            "Directory to write probe summary and schema/sample extracts. "
            "Defaults to docs/geodata/source-research/probes/<YYYY-MM-DD>-food-retail."
        ),
    )
    args = parser.parse_args()

    started_at_dt = datetime.now(UTC)
    output_dir = args.output_dir or Path(
        f"docs/geodata/source-research/probes/{started_at_dt.strftime('%Y-%m-%d')}-food-retail",
    )
    api_key = os.getenv("DATA_GOV_SG_API_KEY")

    started_at = started_at_dt.isoformat()
    probes: dict[str, dict[str, Any]] = {}
    probe_errors: dict[str, str] = {}

    actions: list[tuple[str, Callable[[], dict[str, Any]]]] = [
        (
            "hawker_centre_data_gov",
            lambda: _data_gov_probe(
                "d_4a086da0a5553be1d89383cd90d07ecd",
                "hawker_centre",
                api_key,
            ),
        ),
        (
            "supermarket_data_gov",
            lambda: _data_gov_probe(
                "d_cac2c32f01960a3ad7202a99c27268a0",
                "supermarket",
                api_key,
            ),
        ),
        (
            "shopping_mall_overpass",
            lambda: _overpass_probe("mall", "shopping_mall"),
        ),
        (
            "supermarket_overpass",
            lambda: _overpass_probe("supermarket", "supermarket"),
        ),
    ]

    for key, run_probe in actions:
        try:
            probes[key] = run_probe()
        except Exception as exc:
            probe_errors[key] = str(exc)

    summary = {
        "captured_at_utc": started_at,
        "api_key_present": bool(api_key),
        "retry_policy": {
            "transient_statuses": sorted(TRANSIENT_STATUSES),
            "max_attempts": MAX_ATTEMPTS,
            "base_delay_seconds": BASE_DELAY_SECONDS,
            "multiplier": BACKOFF_MULTIPLIER,
            "cap_seconds": BACKOFF_CAP_SECONDS,
        },
        "probes": probes,
        "errors": probe_errors,
    }

    _write_json(output_dir / "probe_summary.json", summary)

    if "shopping_mall_overpass" in probes:
        _write_json(
            output_dir / "shopping_mall_overpass_schema_sample.json",
            probes["shopping_mall_overpass"],
        )
    if "supermarket_overpass" in probes:
        _write_json(
            output_dir / "supermarket_overpass_schema_sample.json",
            probes["supermarket_overpass"],
        )
    if "supermarket_data_gov" in probes:
        _write_json(
            output_dir / "supermarket_data_gov_schema_sample.json",
            probes["supermarket_data_gov"],
        )

    print(json.dumps({"output_dir": str(output_dir), "errors": probe_errors}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
