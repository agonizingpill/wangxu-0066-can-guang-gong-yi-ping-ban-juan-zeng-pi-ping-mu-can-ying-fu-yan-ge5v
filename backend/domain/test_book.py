"""Associate a physical panel sheet and two timed readings with one asset."""
from typing import Literal

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import donation, meter_pairs


class Test(BaseModel):
    code: str = Field(pattern=donation.CODE)
    tablet: str = Field(pattern=donation.CODE)
    probe: str = Field(pattern=donation.CODE)
    panel_sheet: str = Field(pattern=donation.CODE)


class Reading(BaseModel):
    elapsed_seconds: Literal[15, 60]
    residual: meter_pairs.Ratio


def add(conn, body, actor):
    tablet = donation.inspect(conn, body.tablet, lock=True)
    if tablet["state"] == "routed":
        raise DomainError(409, "Transferred tablet no longer accepts bench tests")
    return conn.execute(
        "INSERT INTO persistence_tests(code,tablet,probe,panel_sheet,created_by) "
        "VALUES(%s,%s,%s,%s,%s) RETURNING *",
        (body.code, body.tablet, body.probe, body.panel_sheet, actor),
    ).fetchone()


def get(conn, code, *, lock=False):
    sql = "SELECT * FROM persistence_tests WHERE code=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Optical test not recorded")
    return row


def record(conn, code, body):
    test = get(conn, code, lock=True)
    current = donation.inspect(conn, test["tablet"])
    if current["state"] != "awaiting_test":
        raise DomainError(409, "Transferred tablet test is immutable")
    return conn.execute("INSERT INTO persistence_readings VALUES(%s,%s,%s) RETURNING *",
                        (code, body.elapsed_seconds, body.residual)).fetchone()


def readings(conn, code):
    return conn.execute(
        "SELECT elapsed_seconds,residual FROM persistence_readings WHERE test=%s ORDER BY elapsed_seconds", (code,),
    ).fetchall()
