"""Release a donated physical device to an authorized outlet after real evidence."""
from typing import Literal

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import audio, donation, estimates, meter_pairs, test_book


class Decision(BaseModel):
    test: str = Field(pattern=donation.CODE)
    estimate: int = Field(gt=0)
    use_kind: Literal["classroom", "audio_station"]
    outlet: str = Field(min_length=3, max_length=70)
    form_code: str = Field(pattern=donation.CODE)


def sign(conn, tablet, body, actor):
    test = test_book.get(conn, body.test, lock=True)
    item = donation.inspect(conn, tablet, lock=True)
    value = estimates.get(conn, body.estimate)
    if test["tablet"] != tablet or value["test"] != body.test or item["state"] == "routed":
        raise DomainError(409, "Transfer evidence does not match this pending physical tablet")
    if test["created_by"] == actor:
        raise DomainError(409, "Transfer needs a supervisor independent from optical bench intake")
    meter_pairs.probe(conn, test["probe"], lock=True)
    if estimates.digest(meter_pairs.references(conn, test["probe"])) != value["corpus_hash"]:
        raise DomainError(409, "Probe calibration was extended after the estimate")
    if body.use_kind == "classroom":
        if item["scope"] != "classroom_and_audio" or not value["result"]["supports_screen_use"]:
            raise DomainError(409, "Classroom release needs donor authorization and passing residual interval")
    else:
        audio.require(conn, body.test, actor)
    conn.execute("UPDATE tablets SET state='routed' WHERE code=%s", (tablet,))
    return conn.execute(
        "INSERT INTO asset_handoffs(tablet,test,estimate,use_kind,outlet,form_code,signed_by) "
        "VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (tablet, body.test, body.estimate, body.use_kind, body.outlet, body.form_code, actor),
    ).fetchone()


def get(conn, tablet):
    row = conn.execute("SELECT * FROM asset_handoffs WHERE tablet=%s", (tablet,)).fetchone()
    if row is None:
        raise DomainError(404, "Asset handoff not found")
    return row
