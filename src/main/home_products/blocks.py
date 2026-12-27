"""Splits homes by the block or project each transaction names, and places the new ones.

The source links neighbouring blocks, and projects with similar names, to one property
record. The name in the transaction is the evidence, so it decides the home.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from main.home_products import rules
from main.home_products.naming import differs_by_plural, project_key
from main.home_products.source import Row, most_common

SEARCH_M = 600.0
STREET_M = 250.0
ON_BUILDING_M = 15.0
SIGNAL_M = 300.0
STREET_RANK = 3

Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Block:
    """One block or project: its name, the record it came from, and its transactions."""

    name: str
    record: Row
    rows: list[Row]
    split: bool
    point: Point
    point_known: bool


def block_name(text: str) -> str:
    return " ".join(text.upper().split())


def number_and_street(name: str) -> tuple[str, str]:
    number, _, street = block_name(name).partition(" ")
    return number, street


def split_blocks(records: Sequence[tuple[Row, list[Row]]]) -> list[Block]:
    """One block per name. The record's own block keeps the record's point."""
    ordered = sorted(records, key=lambda r: (block_name(r[0]["canonical_name"]), r[0]["lat"]))
    owners: dict[str, Row] = {}
    for record, _ in ordered:
        owners.setdefault(block_name(record["canonical_name"]), record)
    own = set(owners)
    rows_of: defaultdict[str, list[Row]] = defaultdict(list)
    for record, rows in ordered:
        for row in rows:
            name = block_name(row["project"])
            owners.setdefault(name, record)
            rows_of[name].append(row)
    out = []
    for name, record in owners.items():
        out.append(_block(name, record, rows_of[name], name not in own))
    return out


def _block(name: str, record: Row, rows: list[Row], split: bool) -> Block:
    """A split-off home stands on its record's point unless its transactions state another."""
    point = (record["lat"], record["lon"])
    stated = Counter(
        (r["lat"], r["lon"])
        for r in rows
        if split
        and r.get("lat") is not None
        and r.get("lon") is not None
        and (r["lat"], r["lon"]) != point
    )
    if stated:
        point = min(stated, key=lambda p: (-stated[p], p))
    return Block(name, record, rows, split, point, not split or bool(stated))


@dataclass(slots=True)
class ProjectChanges:
    """What happened to names that differ from their record: (record, name) -> rows."""

    kept: Counter[tuple[str, str]] = field(default_factory=Counter)
    moved: Counter[tuple[str, str]] = field(default_factory=Counter)
    split: Counter[tuple[str, str]] = field(default_factory=Counter)


def split_projects(
    records: Sequence[tuple[Row, list[Row]]],
) -> tuple[list[Block], ProjectChanges]:
    """Files every private transaction under the project it names.

    A name that belongs to another record moves there. A plural variant stays when every one of
    its rows is on a street of the rows that carry the record's own name. Anything else is a
    different project and becomes its own home.
    """
    ordered = sorted(records, key=lambda r: (r[0]["canonical_name"], r[0]["lat"], r[0]["lon"]))
    owner: dict[str, int] = {}
    for n, (record, _) in enumerate(ordered):
        owner.setdefault(project_key(record["canonical_name"]), n)
    rows_of: defaultdict[int, list[Row]] = defaultdict(list)
    new_rows: defaultdict[str, list[Row]] = defaultdict(list)
    new_record: dict[str, Row] = {}
    changes = ProjectChanges()
    for n, (record, rows) in enumerate(ordered):
        name = record["canonical_name"]
        streets = {_street(r) for r in rows if project_key(r["project"]) == project_key(name)}
        variants = {r["project"] for r in rows if differs_by_plural(name, r["project"])} - {
            r["project"] for r in rows if _street(r) not in streets
        }
        for row in rows:
            key, pair = project_key(row["project"]), (name, row["project"])
            if key == project_key(name):
                rows_of[n].append(row)
            elif key in owner:
                rows_of[owner[key]].append(row)
                changes.moved[pair] += 1
            elif row["project"] in variants:
                rows_of[n].append(row)
                changes.kept[pair] += 1
            else:
                new_record.setdefault(key, record)
                new_rows[key].append(row)
                changes.split[pair] += 1
    out = [
        _block(record["canonical_name"], record, rows_of[n], False)
        for n, (record, _) in enumerate(ordered)
    ]
    for key, rows in new_rows.items():
        name = most_common(Counter(block_name(r["project"]) for r in rows))
        out.append(_block(name, new_record[key], rows, True))
    return out, changes


def _street(row: Row) -> tuple[str, str]:
    return row["district"] or "", block_name(row["address"] or "")


def street_check(names: Sequence[str], points: Sequence[Point]) -> Callable[[str, Point], bool]:
    """Whether a place fits a street, judged by blocks whose location is verified.

    House numbers repeat across streets, so a block of the same street must be within
    250 m and among the three nearest blocks.
    """
    streets = [number_and_street(n)[1] for n in names]
    known = rules.as_points(points)

    def fits(name: str, place: Point) -> bool:
        if not streets:
            return False
        metres = rules.distances_m(*place, known)
        nearest = metres.argsort(kind="stable")[:STREET_RANK]
        street = number_and_street(name)[1]
        return any(streets[k] == street and metres[k] <= STREET_M for k in nearest)

    return fits


def lease_end_from_sales(rows: Sequence[Row]) -> int | None:
    """Lease end from each sale's own date plus the lease left on that date."""
    ends = []
    for row in rows:
        left = rules.lease_left_months(row["tenure"])
        if left is not None:
            ends.append(rules.month_index(row["contract_date"]) + left)
    middle = rules.median_of(ends)
    return int(middle // 12) if middle is not None else None
