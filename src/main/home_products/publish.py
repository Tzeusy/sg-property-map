"""Writes an immutable revision, verifies it, and only then makes it active."""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import shutil
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from main.home_products import rules
from main.home_products.blocks import ProjectChanges
from main.home_products.catalog import GROUPS, build_catalog
from main.home_products.naming import differs_by_plural, expand_ids, project_key
from main.home_products.products import (
    NEARBY_AMENITY_KINDS,
    SHARDS,
    Built,
    _type_figures,
    _yearly,
    build,
    expected_by,
    figures,
)
from main.home_products.rules import CLASS_HDB, Tx, half_up
from main.home_products.source import Source

INDEX_LIMIT = 400 * 1024
SHARD_LIMIT = 64 * 1024
FILE_LIMIT = 100 * 1000 * 1000
ANOMALY_HOME_COUNT_FLOOR = 0.85
ANOMALY_UNLINKED_RATE_SPIKE = 0.05
ANOMALY_PSF_RATIO_LOW = 0.6
ANOMALY_PSF_RATIO_HIGH = 1.6


class VerificationError(RuntimeError):
    """The new revision disagrees with itself or breaks a limit; nothing was activated."""


def encode(payload: Any) -> bytes:
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return gzip.compress(text.encode(), 9, mtime=0)


def decode(raw: bytes) -> Any:
    return json.loads(gzip.decompress(raw))


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _sha_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _files(
    source: Source, built: Built, as_of: str, basemap: dict[str, Any] | None = None
) -> dict[str, bytes]:
    files = {f"{name.replace('_', '-')}.json.gz": encode(p) for name, p in built.products.items()}
    files |= {f"tx/{n}.json.gz": encode(shard) for n, shard in enumerate(built.shards)}
    datasets = []
    for entry, pages in build_catalog(source, built, as_of, basemap):
        entry["pages"] = []
        for n, page in enumerate(pages):
            path, raw = f"catalog/{entry['id']}-{n}.json.gz", encode(page)
            files[path] = raw
            entry["pages"].append({"path": path, "bytes": len(raw), "rows": len(page["rows"])})
        datasets.append(entry)
    files["catalog.json.gz"] = encode(
        {
            "version": 1,
            "groups": [{"id": a, "label": b} for a, b in GROUPS],
            "datasets": datasets,
        }
    )
    return files


def _same_home(said: str, linked: str, *, hdb: bool) -> bool:
    if hdb:
        return said == linked
    return project_key(said) == project_key(linked) or differs_by_plural(said, linked)


def _verify_trends(
    files: dict[str, bytes],
    home_count: int,
    tx_by_home: dict[int, tuple[list[Tx], list[Tx]]],
    problems: list[str],
) -> list[int] | None:
    if "home-trends.json.gz" not in files:
        return None
    trends = decode(files["home-trends.json.gz"])
    years = trends.get("years")
    if not isinstance(years, list) or not all(
        isinstance(y, int) and not isinstance(y, bool) for y in years
    ):
        problems.append("home_trends has invalid years list")
        return None
    struct_ok = True
    for key in ("psf", "psf_n", "rent", "rent_n"):
        series = trends.get(key)
        if not isinstance(series, list) or len(series) != len(years):
            problems.append(f"home_trends.{key} length does not match years ({len(years)})")
            struct_ok = False
            continue
        for y_idx, row in enumerate(series):
            if not isinstance(row, list) or len(row) != home_count:
                problems.append(
                    f"home_trends.{key}[{y_idx}] has length "
                    f"{len(row) if isinstance(row, list) else type(row).__name__}, "
                    f"expected {home_count}"
                )
                struct_ok = False
    if struct_ok and tx_by_home:
        checked = sorted(tx_by_home)
        expected = _yearly([tx_by_home[i] for i in checked], years)
        for key in ("psf", "psf_n", "rent", "rent_n"):
            for y_idx in range(len(years)):
                if any(
                    trends[key][y_idx][i] != expected[key][y_idx][pos]
                    for pos, i in enumerate(checked)
                ):
                    problems.append(f"home_trends.{key} disagrees with published transactions")
                    break
    return years


def _verify_flat_types(
    files: dict[str, bytes],
    homes: dict[str, Any],
    ids: list[str],
    end: dict[str, int | None],
    tx_by_home: dict[int, tuple[list[Tx], list[Tx]]],
    trends_years: list[int] | None,
    problems: list[str],
) -> None:
    if "home-flat-types.json.gz" not in files:
        return
    flat = decode(files["home-flat-types.json.gz"])
    types = flat.get("types")
    by_type = flat.get("by_type")
    if not isinstance(types, list) or not isinstance(by_type, dict):
        problems.append("home_flat_types is missing types or by_type")
        return
    if set(types) != set(by_type):
        problems.append("home_flat_types types list does not match by_type keys")
    home_count = len(ids)
    for kind, table in by_type.items():
        if not isinstance(table, dict):
            problems.append(f"home_flat_types[{kind}] is not an object")
            continue
        members = table.get("homes")
        if not isinstance(members, list):
            problems.append(f"home_flat_types[{kind}].homes is missing")
            continue
        if any(
            not isinstance(i, int) or isinstance(i, bool) or not (0 <= i < home_count)
            for i in members
        ):
            problems.append(f"home_flat_types[{kind}].homes contains out-of-range index")
            continue
        if members != sorted(set(members)):
            problems.append(f"home_flat_types[{kind}].homes is not unique and sorted")
        if any(homes["cls"][i] != CLASS_HDB for i in members):
            problems.append(f"home_flat_types[{kind}].homes includes non-HDB home")
        required_cols = (
            "psf",
            "price",
            "sale_n",
            "sale_w",
            "sale_area",
            "rent",
            "rent_n",
            "rent_w",
            "chg",
            "chg_n0",
            "chg_n1",
            "chg_mix",
            "yld",
        )
        scalar_ok = True
        for col in required_cols:
            if col not in table:
                problems.append(f"home_flat_types[{kind}] is missing required column {col}")
                scalar_ok = False
        for col, values in table.items():
            if col in {"homes", "years"}:
                continue
            if not isinstance(values, list) or len(values) != len(members):
                problems.append(
                    f"home_flat_types[{kind}].{col} length differs from homes ({len(members)})"
                )
                scalar_ok = False
        years_block = table.get("years")
        years_ok = isinstance(years_block, dict)
        if not years_ok:
            problems.append(f"home_flat_types[{kind}].years is missing")
        else:
            for key in ("psf", "psf_n", "rent", "rent_n"):
                series = years_block.get(key)
                if not isinstance(series, list):
                    problems.append(f"home_flat_types[{kind}].years.{key} is missing")
                    years_ok = False
                    continue
                if trends_years is not None and len(series) != len(trends_years):
                    problems.append(
                        f"home_flat_types[{kind}].years.{key} length does not match trends years"
                    )
                    years_ok = False
                    continue
                for y_idx, row in enumerate(series):
                    if not isinstance(row, list) or len(row) != len(members):
                        problems.append(
                            f"home_flat_types[{kind}].years.{key}[{y_idx}] "
                            f"length differs from homes ({len(members)})"
                        )
                        years_ok = False
        if scalar_ok:
            groups: list[tuple[list[Tx], list[Tx]]] = []
            all_present = all(i in tx_by_home for i in members)
            for pos, i in enumerate(members):
                if i not in tx_by_home:
                    continue
                sales = [t for t in tx_by_home[i][0] if t.unit_type == kind]
                rents = [t for t in tx_by_home[i][1] if t.unit_type == kind]
                groups.append((sales, rents))
                sale, rent = _type_figures(sales, rents, kind, end)
                move = rules.change(sales, end["sale_hdb"])
                expected_row = {
                    "psf": half_up(sale.psf),
                    "price": half_up(sale.amount),
                    "sale_n": sale.count,
                    "sale_w": sale.window,
                    "sale_area": half_up(sale.area),
                    "rent": half_up(rent.amount),
                    "rent_n": rent.count,
                    "rent_w": rent.window,
                    "chg": half_up(move.value, 3),
                    "chg_n0": move.before,
                    "chg_n1": move.after,
                    "chg_mix": int(move.mix_changed),
                    "yld": half_up(rules.flat_type_yield(sale, rent), 4),
                }
                for col, expected_val in expected_row.items():
                    if table[col][pos] != expected_val:
                        problems.append(
                            f"home_flat_types[{kind}] {ids[i]}: {col} is {table[col][pos]}, "
                            f"transactions give {expected_val}"
                        )
            if all_present and years_ok and trends_years is not None:
                expected_years = _yearly(groups, trends_years)
                for key in ("psf", "psf_n", "rent", "rent_n"):
                    if years_block[key] != expected_years[key]:
                        problems.append(
                            f"home_flat_types[{kind}].years.{key} disagrees with transactions"
                        )


def _verify_signals(files: dict[str, bytes], home_count: int, problems: list[str]) -> None:
    if "home-signals.json.gz" not in files:
        return
    signals = decode(files["home-signals.json.gz"])
    dims, scores = signals.get("dims"), signals.get("scores")
    if not isinstance(dims, list) or not isinstance(scores, list):
        problems.append("home_signals is missing dims or scores")
        return
    if len(scores) != len(dims):
        problems.append(f"home_signals has {len(scores)} score rows for {len(dims)} dims")
    for idx, row in enumerate(scores):
        if not isinstance(row, list) or len(row) != home_count:
            problems.append(
                f"home_signals.scores[{idx}] has length "
                f"{len(row) if isinstance(row, list) else type(row).__name__}, "
                f"expected {home_count}"
            )
            continue
        bad = [
            v
            for v in row
            if v is not None
            and (
                isinstance(v, bool)
                or not isinstance(v, (int, float))
                or not (0 <= v <= 100)
            )
        ]
        if bad:
            problems.append(f"home_signals.scores[{idx}] has out-of-range value {bad[0]!r}")


def _verify_footprints(files: dict[str, bytes], home_count: int, problems: list[str]) -> None:
    if "home-footprints.json.gz" not in files:
        return
    footprints = decode(files["home-footprints.json.gz"])
    shapes = footprints.get("shapes")
    if not isinstance(shapes, list):
        problems.append("home_footprints.shapes is missing")
        return
    seen_buildings: dict[int, int] = {}
    for pos, shape in enumerate(shapes):
        if not isinstance(shape, dict):
            problems.append(f"home_footprints.shapes[{pos}] is not an object")
            continue
        i = shape.get("i")
        valid_i = isinstance(i, int) and not isinstance(i, bool) and (0 <= i < home_count)
        if not valid_i:
            problems.append(f"home_footprints.shapes[{pos}] has invalid home index {i!r}")
        b_key = shape.get("b")
        if not isinstance(b_key, int) or isinstance(b_key, bool):
            problems.append(f"home_footprints.shapes[{pos}] has non-integer building key {b_key!r}")
        elif valid_i:
            assert isinstance(i, int)
            owner = seen_buildings.get(b_key)
            if owner is not None and owner != i:
                problems.append(
                    f"home_footprints.shapes[{pos}] duplicates building key {b_key!r} "
                    f"across homes {owner} and {i}"
                )
            else:
                seen_buildings[b_key] = i
        h = shape.get("h")
        if not isinstance(h, (int, float)) or isinstance(h, bool) or h < 1:
            problems.append(f"home_footprints.shapes[{pos}] has invalid height {h!r}")
        f = shape.get("f", 0)
        if not isinstance(f, (int, float)) or isinstance(f, bool) or f < 0 or (
            isinstance(h, (int, float)) and not isinstance(h, bool) and f >= h
        ):
            problems.append(f"home_footprints.shapes[{pos}] has invalid floor height {f!r}")
        q = shape.get("q")
        if q not in (0, 1, 2):
            problems.append(f"home_footprints.shapes[{pos}] has invalid match quality {q!r}")
        ring = shape.get("r")
        if (
            not isinstance(ring, list)
            or len(ring) < 6
            or len(ring) % 2 != 0
            or not all(isinstance(v, int) and not isinstance(v, bool) for v in ring)
        ):
            problems.append(f"home_footprints.shapes[{pos}] has invalid packed ring")


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_num(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _verify_primary_schools(files: dict[str, bytes], problems: list[str]) -> None:
    if "primary-schools.json.gz" not in files:
        return
    payload = decode(files["primary-schools.json.gz"])
    schools = payload.get("schools")
    if payload.get("version") != 1 or not isinstance(schools, list):
        problems.append("primary_schools payload is malformed")
        return
    for pos, item in enumerate(schools):
        lat = item.get("lat") if isinstance(item, dict) else None
        lon = item.get("lon") if isinstance(item, dict) else None
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("name"), str)
            or not item["name"].strip()
            or isinstance(lat, bool)
            or isinstance(lon, bool)
            or not isinstance(lat, (int, float))
            or not isinstance(lon, (int, float))
            or not (math.isfinite(lat) and math.isfinite(lon))
        ):
            problems.append(f"primary_schools.schools[{pos}] is malformed")


def _verify_nearby_amenities(files: dict[str, bytes], problems: list[str]) -> None:
    if "nearby-amenities.json.gz" not in files:
        return
    payload = decode(files["nearby-amenities.json.gz"])
    if not isinstance(payload, dict):
        problems.append("nearby_amenities payload is malformed")
        return
    version = payload.get("version")
    items = payload.get("items")
    if not _is_int(version) or version != 1 or not isinstance(items, list):
        problems.append("nearby_amenities payload is malformed")
        return
    if not items:
        problems.append("nearby_amenities.items must be omitted when empty")
        return
    seen: set[tuple[str, str, float, float]] = set()
    prev_order: tuple[str, str, float, float] | None = None
    for pos, item in enumerate(items):
        if not isinstance(item, dict):
            problems.append(f"nearby_amenities.items[{pos}] is malformed")
            continue
        name = item.get("name")
        kind = item.get("kind")
        lat = item.get("lat")
        lon = item.get("lon")
        if (
            not isinstance(name, str)
            or not name
            or name != name.strip()
            or kind not in NEARBY_AMENITY_KINDS
            or not isinstance(lat, (int, float))
            or not isinstance(lon, (int, float))
            or not rules.is_sg_coord(lat, lon)
        ):
            problems.append(f"nearby_amenities.items[{pos}] is malformed")
            continue
        dedup_key = (
            kind,
            " ".join(name.split()).casefold(),
            round(float(lat), 5),
            round(float(lon), 5),
        )
        if dedup_key in seen:
            problems.append(f"nearby_amenities.items[{pos}] duplicates an earlier entry")
            continue
        seen.add(dedup_key)
        order_key = (kind, name, float(lat), float(lon))
        if prev_order is not None and order_key < prev_order:
            problems.append(f"nearby_amenities.items[{pos}] is out of deterministic order")
        prev_order = order_key


def _verify_home_rent_slices(
    files: dict[str, bytes],
    homes: dict[str, Any],
    ids: list[str],
    end: dict[str, int | None],
    tx_by_home: dict[int, tuple[list[Tx], list[Tx]]],
    problems: list[str],
) -> None:
    if "home-rent-slices.json.gz" not in files:
        return
    payload = decode(files["home-rent-slices.json.gz"])
    if not isinstance(payload, dict):
        problems.append("home_rent_slices payload is malformed")
        return
    version = payload.get("version")
    rent_change = payload.get("rent_change")
    bedrooms = payload.get("bedrooms")
    if (
        not _is_int(version)
        or version != 1
        or not isinstance(rent_change, dict)
        or not isinstance(bedrooms, dict)
    ):
        problems.append("home_rent_slices payload is malformed")
        return

    home_count = len(ids)
    rc_cols = ("rchg", "rchg_n0", "rchg_n1", "rchg_mix")
    rc_struct_ok = True
    for col in rc_cols:
        values = rent_change.get(col)
        if not isinstance(values, list) or len(values) != home_count:
            problems.append(
                f"home_rent_slices.rent_change.{col} has length "
                f"{len(values) if isinstance(values, list) else type(values).__name__}, "
                f"expected {home_count}"
            )
            rc_struct_ok = False
    has_rent_change = False
    if rc_struct_ok:
        rchg_vals: list[Any] = rent_change["rchg"]
        n0_vals: list[Any] = rent_change["rchg_n0"]
        n1_vals: list[Any] = rent_change["rchg_n1"]
        mix_vals: list[Any] = rent_change["rchg_mix"]
        types_ok = True
        for i in range(home_count):
            rv, n0, n1, mv = rchg_vals[i], n0_vals[i], n1_vals[i], mix_vals[i]
            if rv is not None:
                if not _is_finite_num(rv):
                    problems.append(f"home_rent_slices.rent_change.rchg[{i}] is invalid: {rv!r}")
                    types_ok = False
                else:
                    has_rent_change = True
            if not _is_int(n0) or n0 < 0:
                problems.append(f"home_rent_slices.rent_change.rchg_n0[{i}] is invalid: {n0!r}")
                types_ok = False
            if not _is_int(n1) or n1 < 0:
                problems.append(f"home_rent_slices.rent_change.rchg_n1[{i}] is invalid: {n1!r}")
                types_ok = False
            if not _is_int(mv) or mv not in (0, 1):
                problems.append(f"home_rent_slices.rent_change.rchg_mix[{i}] is invalid: {mv!r}")
                types_ok = False
        if types_ok:
            for i in sorted(tx_by_home):
                rent_end = end["rent_hdb" if homes["cls"][i] == CLASS_HDB else "rent_private"]
                move = rules.rent_change(tx_by_home[i][1], rent_end)
                expected_rc = {
                    "rchg": half_up(move.value, 3),
                    "rchg_n0": move.before,
                    "rchg_n1": move.after,
                    "rchg_mix": int(move.mix_changed),
                }
                for col, expected_val in expected_rc.items():
                    if rent_change[col][i] != expected_val:
                        problems.append(
                            f"home_rent_slices.rent_change {ids[i]}: {col} is "
                            f"{rent_change[col][i]}, transactions give {expected_val}"
                        )

    allowed_buckets = set(rules.BEDROOM_BUCKETS)
    required_bed_cols = ("i", "rent", "rpsf", "n", "win", "area")
    present_bucket_homes: dict[str, set[int]] = {}
    for bucket, table in bedrooms.items():
        if bucket not in allowed_buckets:
            problems.append(f"home_rent_slices.bedrooms has invalid bucket {bucket!r}")
            continue
        if not isinstance(table, dict):
            problems.append(f"home_rent_slices.bedrooms[{bucket}] is not an object")
            continue
        indices = table.get("i")
        if not isinstance(indices, list) or not indices:
            problems.append(f"home_rent_slices.bedrooms[{bucket}].i is missing or empty")
            continue
        if any(not _is_int(idx) or not (0 <= idx < home_count) for idx in indices):
            problems.append(f"home_rent_slices.bedrooms[{bucket}].i contains invalid index")
            continue
        if indices != sorted(set(indices)):
            problems.append(f"home_rent_slices.bedrooms[{bucket}].i is not unique and sorted")
        if any(homes["cls"][idx] == CLASS_HDB for idx in indices):
            problems.append(f"home_rent_slices.bedrooms[{bucket}].i includes HDB home")
        cols_ok = True
        for col in required_bed_cols:
            if col not in table:
                problems.append(
                    f"home_rent_slices.bedrooms[{bucket}] is missing required column {col}"
                )
                cols_ok = False
        for col, values in table.items():
            if not isinstance(values, list) or len(values) != len(indices):
                problems.append(
                    f"home_rent_slices.bedrooms[{bucket}].{col} length differs from i "
                    f"({len(indices)})"
                )
                cols_ok = False
        if not cols_ok:
            continue
        present_bucket_homes[bucket] = set(indices)
        row_types_ok = True
        for pos in range(len(indices)):
            rent_v = table["rent"][pos]
            rpsf_v = table["rpsf"][pos]
            n_v = table["n"][pos]
            win_v = table["win"][pos]
            area_v = table["area"][pos]
            if not _is_finite_num(rent_v) or rent_v <= 0:
                problems.append(
                    f"home_rent_slices.bedrooms[{bucket}].rent[{pos}] is invalid: {rent_v!r}"
                )
                row_types_ok = False
            if rpsf_v is not None and (not _is_finite_num(rpsf_v) or rpsf_v < 0):
                problems.append(
                    f"home_rent_slices.bedrooms[{bucket}].rpsf[{pos}] is invalid: {rpsf_v!r}"
                )
                row_types_ok = False
            if not _is_int(n_v) or n_v < 1:
                problems.append(
                    f"home_rent_slices.bedrooms[{bucket}].n[{pos}] is invalid: {n_v!r}"
                )
                row_types_ok = False
            if not _is_int(win_v) or win_v not in (rules.SHORT_WINDOW, rules.LONG_WINDOW):
                problems.append(
                    f"home_rent_slices.bedrooms[{bucket}].win[{pos}] is invalid: {win_v!r}"
                )
                row_types_ok = False
            if area_v is not None and (not _is_finite_num(area_v) or area_v <= 0):
                problems.append(
                    f"home_rent_slices.bedrooms[{bucket}].area[{pos}] is invalid: {area_v!r}"
                )
                row_types_ok = False
        if row_types_ok:
            rent_private_end = end["rent_private"]
            for pos, idx in enumerate(indices):
                if idx not in tx_by_home:
                    continue
                bucket_rents = [
                    t
                    for t in tx_by_home[idx][1]
                    if t.amount > 0 and rules.bedroom_bucket(t.unit_type) == bucket
                ]
                fig = rules.figure(bucket_rents, rent_private_end)
                if fig.count == 0:
                    problems.append(
                        f"home_rent_slices.bedrooms[{bucket}] {ids[idx]}: "
                        "present with no in-window rentals"
                    )
                    continue
                expected_bed = {
                    "rent": half_up(fig.amount),
                    "rpsf": half_up(fig.psf, 2),
                    "n": fig.count,
                    "win": fig.window,
                    "area": half_up(fig.area),
                }
                for col, expected_val in expected_bed.items():
                    if table[col][pos] != expected_val:
                        problems.append(
                            f"home_rent_slices.bedrooms[{bucket}] {ids[idx]}: {col} is "
                            f"{table[col][pos]}, transactions give {expected_val}"
                        )

    rent_private_end = end["rent_private"]
    for i in sorted(tx_by_home):
        if homes["cls"][i] == CLASS_HDB:
            continue
        grouped: dict[str, list[Tx]] = {}
        for t in tx_by_home[i][1]:
            if t.amount <= 0:
                continue
            bucket = rules.bedroom_bucket(t.unit_type)
            if bucket is not None:
                grouped.setdefault(bucket, []).append(t)
        for bucket, txs in sorted(grouped.items()):
            fig = rules.figure(txs, rent_private_end)
            if fig.count > 0 and (
                bucket not in bedrooms
                or (bucket in present_bucket_homes and i not in present_bucket_homes[bucket])
            ):
                problems.append(f"home_rent_slices.bedrooms[{bucket}] is missing {ids[i]}")

    if rc_struct_ok and not has_rent_change and not bedrooms:
        problems.append("home_rent_slices must be omitted when empty")


def _verify_unit_transactions(
    files: dict[str, bytes],
    homes: dict[str, Any],
    ids: list[str],
    end: dict[str, int | None],
    tx_by_home: dict[int, tuple[list[Tx], list[Tx]]],
    *,
    is_rent: bool,
    problems: list[str],
) -> None:
    product_name = "home_unit_rent" if is_rent else "home_unit_sale"
    file_name = "home-unit-rent.json.gz" if is_rent else "home-unit-sale.json.gz"
    if file_name not in files:
        return
    payload = decode(files[file_name])
    if not isinstance(payload, dict):
        problems.append(f"{product_name} payload is malformed")
        return
    version = payload.get("version")
    home_count = len(ids)
    declared_homes = payload.get("homes")
    types = payload.get("types")
    off = payload.get("off")
    if (
        not _is_int(version)
        or version != 1
        or not _is_int(declared_homes)
        or declared_homes != home_count
        or not isinstance(types, list)
        or not types
        or types[0] != ""
        or not all(isinstance(t, str) for t in types)
        or len(set(types)) != len(types)
        or types[1:] != sorted(types[1:])
        or not isinstance(off, list)
        or len(off) != home_count + 1
    ):
        problems.append(f"{product_name} payload is malformed")
        return

    if not all(_is_int(v) and v >= 0 for v in off) or off[0] != 0 or any(
        off[i] > off[i + 1] for i in range(home_count)
    ):
        problems.append(f"{product_name}.off must start at 0 and be non-decreasing")
        return

    total = off[-1]
    if total == 0:
        problems.append(f"{product_name} must be omitted when empty")
        return

    cols_ok = True
    for col in ("w", "z", "b", "a", "ti"):
        values = payload.get(col)
        if not isinstance(values, list) or len(values) != total:
            problems.append(
                f"{product_name}.{col} has length "
                f"{len(values) if isinstance(values, list) else type(values).__name__}, "
                f"expected {total}"
            )
            cols_ok = False
    if not cols_ok:
        return

    w_col: list[Any] = payload["w"]
    z_col: list[Any] = payload["z"]
    b_col: list[Any] = payload["b"]
    a_col: list[Any] = payload["a"]
    ti_col: list[Any] = payload["ti"]
    type_limit = len(types)
    values_ok = True
    for k in range(total):
        if not _is_int(w_col[k]) or w_col[k] not in (0, 1):
            problems.append(f"{product_name}.w[{k}] is invalid: {w_col[k]!r}")
            values_ok = False
            break
        if not _is_int(z_col[k]) or z_col[k] < 0:
            problems.append(f"{product_name}.z[{k}] is invalid: {z_col[k]!r}")
            values_ok = False
            break
        if not _is_int(b_col[k]) or b_col[k] not in (0, 1, 2, 3):
            problems.append(f"{product_name}.b[{k}] is invalid: {b_col[k]!r}")
            values_ok = False
            break
        if not _is_int(a_col[k]):
            problems.append(f"{product_name}.a[{k}] is invalid: {a_col[k]!r}")
            values_ok = False
            break
        if not _is_int(ti_col[k]) or not (0 <= ti_col[k] < type_limit):
            problems.append(f"{product_name}.ti[{k}] is out of bounds: {ti_col[k]!r}")
            values_ok = False
            break
    if not values_ok:
        return

    hdb_end = end["rent_hdb" if is_rent else "sale_hdb"]
    priv_end = end["rent_private" if is_rent else "sale_private"]
    for i in sorted(tx_by_home):
        is_hdb = homes["cls"][i] == CLASS_HDB
        end_m = hdb_end if is_hdb else priv_end
        txs = tx_by_home[i][1] if is_rent else tx_by_home[i][0]
        in_win = (
            rules.in_window(txs, end_m, rules.LONG_WINDOW) if end_m is not None else []
        )
        expected = [
            (
                1 if end_m - t.month < rules.SHORT_WINDOW else 0,
                t.area if t.area else 0,
                t.area_kind,
                t.amount,
                t.unit_type if is_hdb else "",
            )
            for t in in_win
        ] if end_m is not None else []
        actual = [
            (w_col[k], z_col[k], b_col[k], a_col[k], types[ti_col[k]])
            for k in range(off[i], off[i + 1])
        ]
        if actual != expected:
            problems.append(f"{product_name} {ids[i]} disagrees with published transactions")
            break


def _verify_catalog(
    files: dict[str, bytes], names: dict[str, str], problems: list[str]
) -> None:
    checked_market_paths: set[str] = set()
    if "catalog.json.gz" not in files:
        problems.append("catalog.json.gz is missing")
    else:
        catalog = decode(files["catalog.json.gz"])
        datasets = catalog.get("datasets")
        if not isinstance(datasets, list):
            problems.append("catalog.json.gz is missing datasets list")
        else:
            for dataset in datasets:
                ds_id = dataset.get("id", "<unknown>")
                pages = dataset.get("pages")
                expected_cols = [f["key"] for f in dataset.get("fields", [])]
                row_count = dataset.get("row_count", 0)
                if not isinstance(pages, list) or not pages:
                    problems.append(f"catalog dataset {ds_id} has no pages")
                    continue
                total_page_rows = 0
                for page_meta in pages:
                    path = page_meta.get("path")
                    expected_bytes = page_meta.get("bytes")
                    expected_rows = page_meta.get("rows")
                    if not isinstance(path, str) or path not in files:
                        problems.append(f"catalog page {path!r} for {ds_id} is missing")
                        continue
                    raw = files[path]
                    if expected_bytes is not None and len(raw) != expected_bytes:
                        problems.append(
                            f"{path}: size is {len(raw)} bytes, catalog declares {expected_bytes}"
                        )
                    page = decode(raw)
                    rows = page.get("rows", [])
                    total_page_rows += len(rows)
                    if page.get("columns") != expected_cols:
                        problems.append(f"{path}: columns do not match catalog schema")
                    if expected_rows is not None and len(rows) != expected_rows:
                        problems.append(
                            f"{path}: has {len(rows)} rows, catalog declares {expected_rows}"
                        )
                    if row_count > 0 and len(rows) == 0:
                        problems.append(f"{path}: catalog page has no rows")
                    if path.startswith(("catalog/hdb_re", "catalog/ura_")) and names:
                        checked_market_paths.add(path)
                        _verify_market_page_links(path, page, names, problems)
                if total_page_rows != row_count:
                    problems.append(
                        f"catalog dataset {ds_id}: page rows sum to {total_page_rows}, "
                        f"expected {row_count}"
                    )
    for path, raw in sorted(files.items()):
        if (
            path.startswith(("catalog/hdb_re", "catalog/ura_"))
            and path not in checked_market_paths
            and names
        ):
            _verify_market_page_links(path, decode(raw), names, problems)


def _verify_market_page_links(
    path: str, page: dict[str, Any], names: dict[str, str], problems: list[str]
) -> None:
    cols = page.get("columns", [])
    if "home" not in cols or "name" not in cols:
        problems.append(f"{path}: missing home or name column")
        return
    home, name = cols.index("home"), cols.index("name")
    unknown_ids = sorted(
        {r[home] for r in page["rows"] if r[home] is not None and r[home] not in names}
    )
    for ident in unknown_ids:
        problems.append(f"{path}: references unknown home id {ident}")
    pairs = {
        (r[name], names[r[home]])
        for r in page["rows"]
        if r[home] is not None and r[home] in names
    }
    problems += [
        f"{path}: {said} is linked to {linked}"
        for said, linked in sorted(pairs)
        if not _same_home(said, linked, hdb="hdb" in path)
    ]


def verify_files(files: dict[str, bytes]) -> list[str]:
    """Recalculates every home's figures and checks all product/catalog invariants."""
    problems: list[str] = []
    if "home-index.json.gz" not in files:
        problems.append("home-index.json.gz is missing")
        _verify_catalog(files, {}, problems)
        return problems
    if len(files["home-index.json.gz"]) > INDEX_LIMIT:
        problems.append(
            f"home_index is {len(files['home-index.json.gz'])} bytes, "
            f"over the limit of {INDEX_LIMIT}"
        )
    index = decode(files["home-index.json.gz"])
    homes, end = index["homes"], index["end_month"]
    col_lengths = {len(v) for k, v in homes.items() if k != "id"}
    if len(col_lengths) > 1:
        problems.append("home_index columns differ in length")
    ids = expand_ids(homes["name"], homes["id"])
    home_count = len(ids)
    if ids != sorted(set(ids)):
        problems.append("home ids are not unique and sorted")
    seen_homes: dict[int, int] = {}
    tx_by_home: dict[int, tuple[list[Tx], list[Tx]]] = {}
    for n in range(SHARDS):
        shard_path = f"tx/{n}.json.gz"
        if shard_path not in files:
            problems.append(f"transaction shard {n} is missing")
            continue
        raw = files[shard_path]
        if len(raw) > SHARD_LIMIT:
            problems.append(f"transaction shard {n} is {len(raw)} bytes, over {SHARD_LIMIT}")
        shard = decode(raw)
        for key, columns in shard.items():
            try:
                i = int(key)
            except (TypeError, ValueError):
                problems.append(f"transaction shard {n} has non-integer key {key!r}")
                continue
            if not (0 <= i < home_count):
                problems.append(f"transaction shard {n} has out-of-range home index {i}")
                continue
            if i % SHARDS != n:
                problems.append(
                    f"transaction shard {n} contains home {i} ({ids[i]}), "
                    f"expected shard {i % SHARDS}"
                )
            if i in seen_homes:
                problems.append(
                    f"home {i} ({ids[i]}) appears in multiple shards ({seen_homes[i]} and {n})"
                )
            seen_homes[i] = n
            if not isinstance(columns, dict) or any(c not in columns for c in "mkazbft"):
                problems.append(f"transaction shard {n} home {ids[i]} is missing columns")
                continue
            col_lens = {len(columns[c]) for c in "mkazbft"}
            if len(col_lens) > 1:
                problems.append(f"transaction shard {n} home {ids[i]} columns differ in length")
                continue
            txs = [
                Tx(m, bool(k), a, z, b, f, t)
                for m, k, a, z, b, f, t in zip(*(columns[c] for c in "mkazbft"), strict=True)
            ]
            sales = [t for t in txs if not t.is_rent]
            rents = [t for t in txs if t.is_rent]
            tx_by_home[i] = (sales, rents)
            if len(col_lengths) == 1:
                expected = figures(homes["cls"][i], sales, rents, end)
                problems += [
                    f"{ids[i]}: {c} is {homes[c][i]}, transactions give {v}"
                    for c, v in expected.items()
                    if homes[c][i] != v
                ]
    missing_homes = sorted(set(range(home_count)) - set(seen_homes))
    if missing_homes:
        first_missing = ids[missing_homes[0]]
        problems.append(
            f"missing {len(missing_homes)} home(s) from transaction shards "
            f"(first: {first_missing}, index {missing_homes[0]})"
        )
    trends_years = _verify_trends(files, home_count, tx_by_home, problems)
    if len(col_lengths) == 1:
        _verify_flat_types(files, homes, ids, end, tx_by_home, trends_years, problems)
        _verify_home_rent_slices(files, homes, ids, end, tx_by_home, problems)
        _verify_unit_transactions(
            files, homes, ids, end, tx_by_home, is_rent=False, problems=problems
        )
        _verify_unit_transactions(
            files, homes, ids, end, tx_by_home, is_rent=True, problems=problems
        )
    _verify_signals(files, home_count, problems)
    _verify_footprints(files, home_count, problems)
    _verify_primary_schools(files, problems)
    _verify_nearby_amenities(files, problems)
    names = dict(zip(ids, homes["name"], strict=True)) if len(col_lengths) == 1 else {}
    _verify_catalog(files, names, problems)
    return problems


def compare_with_previous(
    prev_manifest: dict[str, Any] | None,
    next_manifest: dict[str, Any],
    prev_index: dict[str, Any] | None = None,
    next_index: dict[str, Any] | None = None,
    *,
    allow_anomaly: bool = False,
) -> list[str]:
    """Cross-revision statistical anomaly guard.

    Checks non-regressing ``end_month``, home-count drop floor (>= 0.85x),
    unlinked-transaction rate spike cap, and island median PSF jump sanity (0.6x..1.6x).
    """
    if allow_anomaly or prev_manifest is None:
        return []
    problems: list[str] = []
    prev_end = prev_manifest.get("end_month") or {}
    next_end = next_manifest.get("end_month") or {}
    for market, before in sorted(prev_end.items()):
        if before is None:
            continue
        after = next_end.get(market)
        if after is None or after < before:
            problems.append(f"end_month regressed for {market}: {before} -> {after}")
    prev_counts = prev_manifest.get("counts") or {}
    next_counts = next_manifest.get("counts") or {}
    prev_homes = int(prev_counts.get("homes") or 0)
    next_homes = int(next_counts.get("homes") or 0)
    if prev_homes > 0 and next_homes < prev_homes * ANOMALY_HOME_COUNT_FLOOR:
        problems.append(
            f"home count dropped from {prev_homes} to {next_homes} "
            f"({next_homes / prev_homes:.2%}, floor {ANOMALY_HOME_COUNT_FLOOR:.0%})"
        )
    prev_total = int(prev_counts.get("tx_total") or 0)
    next_total = int(next_counts.get("tx_total") or 0)
    if prev_total > 0 and next_total > 0:
        prev_unlinked = sum((prev_counts.get("tx_unlinked") or {}).values())
        next_unlinked = sum((next_counts.get("tx_unlinked") or {}).values())
        prev_rate = prev_unlinked / prev_total
        next_rate = next_unlinked / next_total
        if next_rate - prev_rate > ANOMALY_UNLINKED_RATE_SPIKE:
            problems.append(
                f"unlinked transaction rate spiked from {prev_rate:.2%} to {next_rate:.2%} "
                f"(+{next_rate - prev_rate:.2%}, cap +{ANOMALY_UNLINKED_RATE_SPIKE:.0%})"
            )
    if prev_index is not None and next_index is not None:
        prev_psfs = [
            v for v in (prev_index.get("homes") or {}).get("psf", []) if v is not None and v > 0
        ]
        next_psfs = [
            v for v in (next_index.get("homes") or {}).get("psf", []) if v is not None and v > 0
        ]
        prev_med = rules.median_of(prev_psfs)
        next_med = rules.median_of(next_psfs)
        if prev_med is not None and next_med is not None and prev_med > 0:
            ratio = next_med / prev_med
            if ratio < ANOMALY_PSF_RATIO_LOW or ratio > ANOMALY_PSF_RATIO_HIGH:
                problems.append(
                    f"island median PSF jumped from {prev_med:.1f} to {next_med:.1f} "
                    f"({ratio:.2f}x, allowed {ANOMALY_PSF_RATIO_LOW:.1f}x.."
                    f"{ANOMALY_PSF_RATIO_HIGH:.1f}x)"
                )
    return problems


def _describe_basemap(basemap: Path, build_name: str | None) -> dict[str, Any]:
    from main.home_products.footprints import read_header

    header, digest = read_header(basemap), _sha_file(basemap)
    return {
        "path": f"shared/basemap-{digest[:12]}.pmtiles",
        "bytes": basemap.stat().st_size,
        "sha256": digest,
        "source_build": build_name,
        "bbox": [header[k] / 1e7 for k in ("min_lon_e7", "min_lat_e7", "max_lon_e7", "max_lat_e7")],
    }


def _share_basemap(out: Path, basemap: Path, path: str, expected_sha: str | None = None) -> None:
    target = out / path
    sha = expected_sha or _sha_file(basemap)
    if target.is_file() and _sha_file(target) == sha:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".partial")
    shutil.copyfile(basemap, partial)
    os.replace(partial, target)


def _shared_fonts(out: Path, fonts: Path) -> str:
    found = sorted(p for p in fonts.rglob("*.pbf") if p.is_file())
    hashes = {p: _sha_file(p) for p in found}
    digest = hashlib.sha256()
    for p in found:
        digest.update(f"{p.relative_to(fonts)}:{hashes[p]};".encode())
    path = f"shared/fonts-{digest.hexdigest()[:12]}"
    for p in found:
        target = out / path / p.relative_to(fonts)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file() and _sha_file(target) == hashes[p]:
            continue
        partial = target.with_suffix(".partial")
        shutil.copyfile(p, partial)
        os.replace(partial, target)
    return path


def _read_active(out: Path) -> dict[str, Any] | None:
    path = out / "manifest.json"
    return json.loads(path.read_text()) if path.is_file() else None


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.partial")
    try:
        partial.write_text(text, encoding="utf-8")
        os.replace(partial, path)
    except Exception:
        partial.unlink(missing_ok=True)
        raise


def _pct(part: int, total: int) -> float:
    return round(100.0 * part / total, 2) if total else 0.0


def build_diagnostics(
    built: Built,
    *,
    revision: str = "",
    as_of: str = "",
) -> dict[str, Any]:
    """Deterministic build-time resolution and product coverage summary."""
    homes_total = len(built.homes)
    cls_counts = Counter(h.cls for h in built.homes)
    homes_by_class = {
        "hdb": cls_counts[rules.CLASS_HDB],
        "condo": cls_counts[rules.CLASS_CONDO],
        "landed": cls_counts[rules.CLASS_LANDED],
        "mixed": cls_counts[rules.CLASS_MIXED],
    }

    loc_verified = int(built.counts.get("location_ok", 0))
    loc_unverified = int(built.counts.get("location_approx", 0))
    loc_failed = int(built.counts.get("location_failed", 0))
    locations = {
        "verified": loc_verified,
        "unverified": loc_unverified,
        "failed": loc_failed,
        "verified_pct": _pct(loc_verified, homes_total),
    }

    fp_exact = int(built.counts.get("footprints_inside", 0))
    fp_same_site = int(built.counts.get("footprints_site", 0))
    fp_nearby = int(built.counts.get("footprints_near", 0))
    fp_none = int(built.counts.get("footprints_none", 0))
    fp_matched = fp_exact + fp_same_site + fp_nearby
    footprints = {
        "exact": fp_exact,
        "same_site": fp_same_site,
        "nearby": fp_nearby,
        "none": fp_none,
        "matched_pct": _pct(fp_matched, homes_total),
    }

    tx_total = int(built.counts.get("tx_total", 0))
    tx_linked = len(built.home_of_tx)
    tx_unlinked = max(tx_total - tx_linked, 0)
    top_unlinked = [
        {"project": project, "count": count}
        for project, count in sorted(
            built.unlinked_projects.items(), key=lambda pair: (-pair[1], pair[0])
        )[:15]
    ]
    transactions = {
        "linked": tx_linked,
        "unlinked": tx_unlinked,
        "unlinked_pct": _pct(tx_unlinked, tx_total),
        "top_unlinked_projects": top_unlinked,
    }

    primary_schools = built.products.get("primary_schools")
    primary_schools_count = (
        len(primary_schools["schools"]) if isinstance(primary_schools, dict) else 0
    )

    nearby_by_kind: dict[str, int] = dict.fromkeys(sorted(NEARBY_AMENITY_KINDS), 0)
    nearby_payload = built.products.get("nearby_amenities")
    if isinstance(nearby_payload, dict):
        for item in nearby_payload.get("items", []):
            kind = item.get("kind")
            if kind in nearby_by_kind:
                nearby_by_kind[kind] += 1

    rent_change_homes = 0
    bedroom_rows_by_bucket: dict[str, int] = dict.fromkeys(rules.BEDROOM_BUCKETS, 0)
    rent_slices = built.products.get("home_rent_slices")
    if isinstance(rent_slices, dict):
        rchg = (rent_slices.get("rent_change") or {}).get("rchg", [])
        rent_change_homes = sum(v is not None for v in rchg)
        for bucket, table in (rent_slices.get("bedrooms") or {}).items():
            if bucket in bedroom_rows_by_bucket and isinstance(table, dict):
                bedroom_rows_by_bucket[bucket] = len(table.get("i", []))

    return {
        "revision": revision,
        "as_of": as_of,
        "homes_total": homes_total,
        "homes_by_class": homes_by_class,
        "locations": locations,
        "footprints": footprints,
        "transactions": transactions,
        "products": {
            "primary_schools_count": primary_schools_count,
            "nearby_amenities_by_kind": nearby_by_kind,
            "rent_change_homes": rent_change_homes,
            "bedroom_slice_rows_by_bucket": bedroom_rows_by_bucket,
        },
    }


def _prune(out: Path, manifest: dict[str, Any]) -> None:
    """Removes this tool's own revisions beyond the active and previous ones."""
    keep = {manifest["revision"], manifest["previous_revision"]}
    for path in out.glob("rev-*"):
        if path.is_dir() and path.name not in keep:
            shutil.rmtree(path)
    used: set[str] = set()
    for path in out.glob("rev-*/manifest.json"):
        kept = json.loads(path.read_text())
        used |= {Path(p).name for p in (kept["fonts"], (kept["basemap"] or {}).get("path")) if p}
    for pattern in ("basemap-*", "fonts-*"):
        for path in (out / "shared").glob(pattern):
            if path.name not in used:
                shutil.rmtree(path) if path.is_dir() else path.unlink()


def publish(
    source: Source,
    out: Path,
    *,
    as_of: str,
    basemap: Path | None = None,
    basemap_build: str | None = None,
    fonts: Path | None = None,
    buildings: Path | None = None,
    allow_anomaly: bool = False,
    diagnostics: Path | None = None,
) -> tuple[dict[str, Any], ProjectChanges]:
    shapes = None
    if buildings or basemap:
        from main.home_products.buildings import load_basemap, load_geojson

        if buildings:
            shapes = load_geojson(buildings)
        elif basemap:
            shapes = load_basemap(basemap, [(r["lat"], r["lon"]) for r in source.residential])
    built = build(source, shapes)
    if shapes:
        from main.home_products.footprints import build_footprints

        built.products["home_footprints"], matched = build_footprints(built.homes, shapes)
        built.counts |= matched
    base = _describe_basemap(basemap, basemap_build) if basemap else None
    files = _files(source, built, as_of, base)
    if problems := verify_files(files):
        shown = "\n  ".join(problems[:10])
        raise VerificationError(f"{len(problems)} problem(s):\n  {shown}")

    out.mkdir(parents=True, exist_ok=True)
    if basemap and base:
        _share_basemap(out, basemap, base["path"], base["sha256"])
    font_path = _shared_fonts(out, fonts) if fonts else None
    identity = {name: _sha(raw) for name, raw in sorted(files.items())}
    seed = json.dumps([identity, base, font_path, as_of, source.digest], sort_keys=True)
    revision = f"rev-{_sha(seed.encode())[:16]}"
    active = _read_active(out)
    previous = active["revision"] if active else None
    if active and previous == revision:
        previous = active["previous_revision"]

    def entry(name: str) -> dict[str, Any]:
        raw = files[name]
        return {"path": f"{revision}/{name}", "version": 1, "bytes": len(raw), "sha256": _sha(raw)}

    products = {n: entry(f"{n.replace('_', '-')}.json.gz") for n in (*built.products, "catalog")}
    for n, payload in built.products.items():
        products[n]["version"] = payload.get("version", 1)
    shards = [files[f"tx/{n}.json.gz"] for n in range(SHARDS)]
    products["home_transactions"] = {
        "path": f"{revision}/tx/{{shard}}.json.gz",
        "version": 1,
        "shards": SHARDS,
        "bytes": sum(map(len, shards)),
        "bytes_total": sum(map(len, shards)),
        "max_bytes": max(map(len, shards)),
        "sha256": _sha("".join(_sha(s) for s in shards).encode()),
    }
    manifest = {
        "schema": 1,
        "revision": revision,
        "previous_revision": previous,
        "as_of": as_of,
        "source": {"revision": source.revision, "sha256": source.digest},
        "end_month": built.end_month,
        "expected_by": {k: expected_by(v) for k, v in built.end_month.items()},
        "products": dict(sorted(products.items())),
        "basemap": base,
        "fonts": font_path,
        "counts": built.counts,
    }
    if active and active["revision"] != revision:
        prev_index_meta = (active.get("products") or {}).get("home_index")
        prev_index_path = (
            out / prev_index_meta["path"]
            if isinstance(prev_index_meta, dict) and isinstance(prev_index_meta.get("path"), str)
            else None
        )
        prev_index = (
            decode(prev_index_path.read_bytes())
            if prev_index_path is not None and prev_index_path.is_file()
            else None
        )
        if anomalies := compare_with_previous(
            active,
            manifest,
            prev_index,
            built.products["home_index"],
            allow_anomaly=allow_anomaly,
        ):
            shown = "\n  ".join(anomalies[:10])
            raise VerificationError(
                f"{len(anomalies)} anomaly(ies) vs previous revision:\n  {shown}"
            )
    text = json.dumps(manifest, indent=1, sort_keys=True) + "\n"
    if not (out / revision).is_dir():
        staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=out))
        try:
            for name, raw in files.items():
                target = staging / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
            (staging / "manifest.json").write_text(text)
            staging.chmod(0o777 & ~_umask())
            staging.rename(out / revision)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
    _write_atomic(out / "manifest.json", text)
    _prune(out, manifest)
    if diagnostics is not None:
        diag_payload = build_diagnostics(built, revision=revision, as_of=as_of)
        _write_atomic(diagnostics, json.dumps(diag_payload, indent=2, sort_keys=True) + "\n")
    return manifest, built.project_changes


def check_site(site: Path, base: str) -> list[str]:
    """Checks the assembled site exactly as it would be served, before it is pushed."""
    problems = [
        f"{p.relative_to(site)} is over GitHub's 100 MB limit"
        for p in site.rglob("*")
        if p.is_file() and p.stat().st_size > FILE_LIMIT
    ]
    page = site / "index.html"
    if not page.is_file() or f'"{base}assets/' not in page.read_text():
        problems.append(f"index.html is missing or was not built for {base}")
    homes = site / "homes"
    active = _read_active(homes)
    if active is None:
        return [*problems, "homes/manifest.json is missing"]
    root = homes / active["revision"]
    files = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.json.gz")}
    expected = {f"tx/{n}.json.gz" for n in range(SHARDS)}
    for name, product in active["products"].items():
        if name == "home_transactions":
            continue
        path = product["path"].removeprefix(f"{active['revision']}/")
        expected.add(path)
        if path in files:
            raw = files[path]
            if _sha(raw) != product["sha256"]:
                problems.append(f"{name} does not match its hash")
            elif "bytes" in product and (
                not _is_int(product["bytes"]) or len(raw) != product["bytes"]
            ):
                problems.append(f"{name} does not match its declared byte size")
            else:
                payload = decode(raw)
                if isinstance(payload, dict) and "version" in product:
                    payload_version = payload.get("version", 1)
                    if (
                        not _is_int(product["version"])
                        or not _is_int(payload_version)
                        or payload_version != product["version"]
                    ):
                        problems.append(
                            f"{name} version {payload_version!r} "
                            f"does not match manifest {product['version']!r}"
                        )
    for path in sorted(files):
        if "/" not in path and path.endswith(".json.gz"):
            product_name = path.removesuffix(".json.gz").replace("-", "_")
            if product_name not in active["products"]:
                problems.append(f"{path} is present but {product_name} is not registered")
    if "catalog.json.gz" in files:
        catalog = decode(files["catalog.json.gz"])
        for dataset in catalog.get("datasets", []):
            for page_meta in dataset.get("pages", []):
                if isinstance(page_meta.get("path"), str):
                    expected.add(page_meta["path"])
    if missing := sorted(expected - files.keys()):
        return [*problems, f"missing: {', '.join(missing[:5])}"]
    shards = "".join(_sha(files[f"tx/{n}.json.gz"]) for n in range(SHARDS))
    if _sha(shards.encode()) != active["products"]["home_transactions"]["sha256"]:
        problems.append("home_transactions does not match its hash")
    basemap, fonts = active["basemap"], active["fonts"]
    if not basemap or not (homes / basemap["path"]).is_file():
        problems.append("the basemap is missing")
    elif _sha_file(homes / basemap["path"]) != basemap["sha256"]:
        problems.append("the basemap does not match its hash")
    if not fonts or not any((homes / fonts).rglob("*.pbf")):
        problems.append("the fonts are missing")
    previous = active["previous_revision"]
    if previous and not (homes / previous / "manifest.json").is_file():
        problems.append(f"the previous revision {previous} is no longer served")
    return problems + verify_files(files)


def _umask() -> int:
    current = os.umask(0o022)
    os.umask(current)
    return current
