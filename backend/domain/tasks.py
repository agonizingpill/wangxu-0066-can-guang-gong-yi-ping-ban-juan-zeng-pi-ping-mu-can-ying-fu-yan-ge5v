"""Asynchronous optical calibration estimate."""
from core.errors import DomainError
from domain import calculations
from domain.estimates import derive


def run(conn, kind, payload):
    if kind == "screen_residual":
        return derive(conn, payload["test"], payload.get("epoch"))
    if kind == "retest_recalculation":
        return calculations.apply(conn, payload["tablet"], payload["generation"])
    raise DomainError(422, "Unknown screen persistence calculation")
