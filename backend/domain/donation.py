"""Track signed intake and per-tablet donor restrictions."""
from typing import Literal

from pydantic import BaseModel, Field

from core.errors import DomainError

CODE = r"^[A-Z0-9-]{3,30}$"


class Lot(BaseModel):
    code: str = Field(pattern=CODE)
    donor_code: str = Field(pattern=CODE)
    transfer_stub: str = Field(pattern=CODE)
    scope: Literal["classroom_and_audio", "audio_only"]


class Tablet(BaseModel):
    code: str = Field(pattern=CODE)
    lot: str = Field(pattern=CODE)
    serial: str = Field(pattern=CODE)
    category: Literal["small", "large"]


def receive(conn, body):
    return conn.execute("INSERT INTO donor_lots VALUES(%s,%s,%s,%s) RETURNING *",
                        (body.code, body.donor_code, body.transfer_stub, body.scope)).fetchone()


def add_tablet(conn, body):
    return conn.execute(
        "INSERT INTO tablets(code,lot,serial,category) VALUES(%s,%s,%s,%s) RETURNING *",
        (body.code, body.lot, body.serial, body.category),
    ).fetchone()


def inspect(conn, serial, *, lock=False):
    sql = "SELECT t.*, d.scope, d.transfer_stub FROM tablets t JOIN donor_lots d ON t.lot=d.code WHERE t.code=%s"
    row = conn.execute(sql + (" FOR UPDATE OF t" if lock else ""), (serial,)).fetchone()
    if row is None:
        raise DomainError(404, "Donated tablet not registered")
    return row
