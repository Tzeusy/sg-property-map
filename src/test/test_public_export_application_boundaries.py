"""Architectural contracts for public export application-query boundaries."""

from __future__ import annotations

import ast
import inspect
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_MAIN_ROOT = _PROJECT_ROOT / "src/main"
_PUBLIC_EXPORT_ROOT = _PROJECT_ROOT / "src/main/public_export"
_APPLICATION_QUERY_ROOT = _PROJECT_ROOT / "src/main/application/queries"
_RETIRED_PROPERTY_CONTRACT_MODULE = (
    _PROJECT_ROOT / "src/main/webservice/routes/property_contract.py"
)


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


def test_public_export_does_not_import_http_route_modules() -> None:
    offenders = {
        path.relative_to(_PROJECT_ROOT).as_posix(): sorted(
            module
            for module in _imported_modules(path)
            if module.startswith("main.webservice.routes")
        )
        for path in _PUBLIC_EXPORT_ROOT.glob("*.py")
    }
    assert {path: modules for path, modules in offenders.items() if modules} == {}


def test_verify_configures_logging_before_application_imports() -> None:
    path = _PUBLIC_EXPORT_ROOT / "verify.py"
    tree = ast.parse(path.read_text(), filename=str(path))
    setup_call_line = min(
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "setup_logging"
    )
    application_import_lines = [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and node.module is not None
        and node.module.startswith("main.application")
    ]
    assert application_import_lines
    assert setup_call_line < min(application_import_lines)


def test_application_queries_are_framework_neutral() -> None:
    assert _APPLICATION_QUERY_ROOT.is_dir()
    offenders = {
        path.relative_to(_PROJECT_ROOT).as_posix(): sorted(
            module
            for module in _imported_modules(path)
            if module == "fastapi" or module.startswith("fastapi.")
        )
        for path in _APPLICATION_QUERY_ROOT.glob("*.py")
    }
    assert {path: modules for path, modules in offenders.items() if modules} == {}


def test_public_export_uses_only_public_application_query_symbols() -> None:
    offenders: dict[str, list[str]] = {}
    for path in _PUBLIC_EXPORT_ROOT.glob("*.py"):
        tree = ast.parse(path.read_text(), filename=str(path))
        private_names = sorted(
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("main.application.queries")
            for alias in node.names
            if alias.name.startswith("_")
        )
        if private_names:
            offenders[path.relative_to(_PROJECT_ROOT).as_posix()] = private_names
    assert offenders == {}


def test_retired_property_route_contract_has_no_compatibility_shim() -> None:
    assert not _RETIRED_PROPERTY_CONTRACT_MODULE.exists()
    offenders = {
        path.relative_to(_PROJECT_ROOT).as_posix(): sorted(
            module
            for module in _imported_modules(path)
            if module == "main.webservice.routes.property_contract"
        )
        for path in _MAIN_ROOT.rglob("*.py")
    }
    assert {path: modules for path, modules in offenders.items() if modules} == {}


def test_dataset_construction_has_a_public_activation_free_seam() -> None:
    from main.public_export import service

    assert callable(service.build_static_public_datasets)
    assert not hasattr(service, "_build_datasets")
    parameters = inspect.signature(service.build_static_public_datasets).parameters
    assert "session_factory" in parameters
    assert "session" not in parameters


@pytest.mark.parametrize(
    ("relative_path", "expected_context"),
    [
        ("src/main/public_export/service.py", "PUBLIC_EXPORT_QUERY_CONTEXT"),
        ("src/main/public_export/verify.py", "PARITY_VERIFICATION_QUERY_CONTEXT"),
    ],
)
def test_adapters_pass_explicit_application_query_context(
    relative_path: str,
    expected_context: str,
) -> None:
    path = _PROJECT_ROOT / relative_path
    tree = ast.parse(path.read_text(), filename=str(path))
    query_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id.startswith("query_")
    ]
    assert query_calls
    assert all(
        any(
            keyword.arg == "context"
            and isinstance(keyword.value, ast.Name)
            and keyword.value.id == expected_context
            for keyword in call.keywords
        )
        for call in query_calls
    )


async def test_residential_export_uses_application_query_and_strips_http_bbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from main.application.queries.geodata import (
        BoundingBox,
        ResidentialBuildingFeature,
        ResidentialBuildingsQuery,
        ResidentialBuildingsResponse,
    )
    from main.application.queries.observability import PUBLIC_EXPORT_QUERY_CONTEXT
    from main.public_export import service

    application_result = ResidentialBuildingsResponse(
        bbox=BoundingBox(min_lon=103.8, min_lat=1.2, max_lon=103.9, max_lat=1.4),
        items=[
            ResidentialBuildingFeature(
                property_id=42,
                canonical_name="Golden Residence",
                address="42 Example Road",
                lat=1.3,
                lon=103.85,
                property_class="private",
            )
        ],
        total=1,
    )
    query = AsyncMock(return_value=application_result)
    monkeypatch.setattr(service, "query_residential_buildings", query)
    session = AsyncMock()
    session.scalar.return_value = None

    _path, payload, metadata = await service._build_residential_listings_dataset(
        session=session,
        git_revision="golden-head",
    )

    query.assert_awaited_once_with(
        session,
        ResidentialBuildingsQuery(),
        context=PUBLIC_EXPORT_QUERY_CONTEXT,
    )
    assert payload == {
        "items": [application_result.items[0].model_dump(mode="json")],
        "total": 1,
    }
    assert "bbox" not in payload
    assert metadata["record_count"] == 1
