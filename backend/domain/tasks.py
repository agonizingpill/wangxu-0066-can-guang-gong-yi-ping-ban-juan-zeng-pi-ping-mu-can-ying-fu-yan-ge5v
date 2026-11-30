"""Asynchronous optical calibration estimate."""
from core.errors import DomainError
from domain.estimates import derive


def run(conn, kind, payload):
    if kind == "screen_residual":
        return derive(conn, payload["test"])
    raise DomainError(422, "Unknown screen persistence calculation")
