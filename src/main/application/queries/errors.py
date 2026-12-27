"""Framework-neutral application-query failures."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class ApplicationQueryValidationError(ValueError):
    """A caller-supplied query is invalid before any durable state changes."""

    detail: str
    category: Literal["bad_request", "unprocessable"] = "unprocessable"

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True, slots=True)
class ApplicationQueryUnavailableError(RuntimeError):
    """Required application state is temporarily unavailable."""

    detail: str

    def __str__(self) -> str:
        return self.detail
