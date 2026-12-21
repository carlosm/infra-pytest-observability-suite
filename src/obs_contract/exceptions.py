"""Custom exceptions raised by observability contract assertions and clients."""

from __future__ import annotations


class ContractViolation(AssertionError):
    """Raised when telemetry fails a structural, cardinality, SLO, or alerting contract."""


class ObsClientError(RuntimeError):
    """Raised when an observability backend API call returns an unexpected HTTP/API error."""
