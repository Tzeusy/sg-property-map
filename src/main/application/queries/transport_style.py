"""Framework-neutral transport style application query."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from main.application.queries.observability import (
    INTERNAL_QUERY_CONTEXT,
    ApplicationQueryContext,
    observed_application_query,
)
from main.config.transport_styles import get_transport_style_catalog


class TrainLineStyleResponse(BaseModel):
    line_code: str
    line_name: str
    identity_token: str
    color_hex: str


class RenderStateStyleTokenResponse(BaseModel):
    render_state: str
    style_token: str


class StationMarkerStyleTokenResponse(BaseModel):
    marker_kind: str
    style_token: str


class StylingOwnershipResponse(BaseModel):
    transport_identity_metadata: Literal["backend"]
    non_transport_theming: Literal["frontend"]
    notes: str


class TransportStyleContractResponse(BaseModel):
    contract_version: str
    train_lines: list[TrainLineStyleResponse]
    render_states: list[RenderStateStyleTokenResponse]
    station_markers: list[StationMarkerStyleTokenResponse]
    ownership: StylingOwnershipResponse


@observed_application_query(
    "transport_style",
    transaction_owner="none",
    parameter_name=None,
    row_count=lambda result: len(result.train_lines),
)
async def query_transport_style_contract(
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> TransportStyleContractResponse:
    """Return backend-owned transport identity style tokens for map clients."""
    catalog = get_transport_style_catalog()

    train_lines = [
        TrainLineStyleResponse(
            line_code=line.line_code,
            line_name=line.line_name,
            identity_token=line.identity_token,
            color_hex=line.color_hex,
        )
        for line in sorted(catalog.train_lines, key=lambda item: item.line_code)
    ]
    render_states = [
        RenderStateStyleTokenResponse(render_state=state, style_token=token)
        for state, token in sorted(catalog.render_state_tokens.items())
    ]
    station_markers = [
        StationMarkerStyleTokenResponse(marker_kind=kind, style_token=token)
        for kind, token in sorted(catalog.station_marker_tokens.items())
    ]
    return TransportStyleContractResponse(
        contract_version=catalog.version,
        train_lines=train_lines,
        render_states=render_states,
        station_markers=station_markers,
        ownership=StylingOwnershipResponse(
            transport_identity_metadata="backend",
            non_transport_theming="frontend",
            notes=(
                "Backend guarantees stable transport identity tokens; broader visual "
                "theme choices remain frontend-owned."
            ),
        ),
    )
