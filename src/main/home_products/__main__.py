from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from main.home_products.assets import AssetError, load_assets
from main.home_products.publish import VerificationError, check_site, publish
from main.home_products.source import SourceError, load_source


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="home-products-build",
        description="Build the property map's data products from an exported datasets directory.",
    )
    parser.add_argument(
        "--source", type=Path, required=True, help="Export, or its datasets directory."
    )
    parser.add_argument("--out", type=Path, required=True, help="Directory to publish into.")
    parser.add_argument(
        "--assets",
        type=Path,
        help="Directory made by map-assets-refresh; adds the basemap, fonts and footprints.",
    )
    parser.add_argument(
        "--buildings",
        type=Path,
        help="GeoJSON building outlines to match homes to, instead of the basemap's.",
    )
    parser.add_argument("--as-of", type=date.fromisoformat, help="Defaults to the source's date.")
    parser.add_argument(
        "--allow-anomaly",
        action="store_true",
        help="Bypass cross-revision anomaly checks when a large shift is expected.",
    )
    parser.add_argument(
        "--diagnostics",
        type=Path,
        help="Optional output path for build-time resolution diagnostics JSON.",
    )
    return parser.parse_args(argv)


def check(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="map-site-check", description="Verify an assembled map site before it is published."
    )
    parser.add_argument("site", type=Path)
    parser.add_argument("--base", default="/", help="Public path it will be served from.")
    args = parser.parse_args(argv)
    problems = check_site(args.site, args.base)
    for problem in problems[:10]:
        print(f"map-site-check: {problem}", file=sys.stderr)
    if not problems:
        print(f"{args.site} is complete and agrees with its transactions.")
    return 1 if problems else 0


def run(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        assets = load_assets(args.assets) if args.assets else None
        source = load_source(args.source)
        as_of = args.as_of.isoformat() if args.as_of else source.as_of
        if not as_of:
            raise SourceError("the source gives no date; pass --as-of")
        manifest, changes = publish(
            source,
            args.out,
            as_of=as_of,
            basemap=assets.basemap if assets else None,
            buildings=args.buildings,
            basemap_build=assets.build if assets else None,
            fonts=assets.fonts if assets else None,
            allow_anomaly=args.allow_anomaly,
            diagnostics=args.diagnostics,
        )
    except (AssetError, SourceError, VerificationError) as error:
        print(f"home-products-build: {error}", file=sys.stderr)
        return 1
    except ModuleNotFoundError as error:
        if error.name not in {"pmtiles", "mapbox_vector_tile", "shapely"}:
            raise
        print(
            f"home-products-build: {error.name} is not installed; "
            "run with `uv run --group footprints`",
            file=sys.stderr,
        )
        return 1
    print(f"{manifest['revision']}: {manifest['counts']}")
    for name, product in manifest["products"].items():
        print(f"  {name}: {product['bytes']:,} bytes")
    for label, pairs in (
        ("kept as a spelling variant", changes.kept),
        ("moved to the home it names", changes.moved),
        ("split into its own home", changes.split),
    ):
        for (record, name), rows in sorted(pairs.items(), key=lambda p: (-p[1], p[0])):
            print(f"  {label}: {name!r} from {record!r}, {rows} rows")
    return 0


def main() -> None:
    raise SystemExit(run())


def check_main() -> None:
    raise SystemExit(check())


if __name__ == "__main__":
    main()
