"""Collect paired probe and certified comparator measurements."""
from typing import Annotated

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.donation import CODE

Ratio = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Pair(BaseModel):
    code: str = Field(pattern=CODE)
    probe: str = Field(pattern=CODE)
    test_ratio: Ratio
    standard_ratio: Ratio


def register(conn, entry):
    """Append one reference pair and advance the probe calibration epoch.

    Any estimate calibrated before this pair arrived is now out of date, so the
    epoch bump is what later makes an older prediction unusable.
    """
    instrument = probe(conn, entry.probe, lock=True)
    pair = conn.execute(
        "INSERT INTO calibration_pairs VALUES(%s,%s,%s,%s) RETURNING *",
        (entry.code, entry.probe, entry.test_ratio, entry.standard_ratio),
    ).fetchone()
    epoch = instrument["calibration_epoch"] + 1
    conn.execute("UPDATE probes SET calibration_epoch=%s WHERE code=%s", (epoch, entry.probe))
    conn.execute(
        "UPDATE calibration_estimates SET status='stale' "
        "WHERE probe=%s AND calibration_epoch<>%s AND status='valid'",
        (entry.probe, epoch),
    )
    return dict(pair, calibration_epoch=epoch)


def probe(conn, code, *, lock=False):
    sql = "SELECT * FROM probes WHERE code=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Optical meter not registered")
    return row


def references(conn, code):
    return conn.execute("SELECT * FROM calibration_pairs WHERE probe=%s ORDER BY code", (code,)).fetchall()
