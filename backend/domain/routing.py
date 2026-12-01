"""Release a donated physical device to an authorized outlet after real evidence.

A classroom handoff for a tablet whose initial interval straddled ten percent
also needs its booked re-measurement: two calibrated intervals from two
independent probes that intersect, with the re-measurement's upper bound still
within ten percent. The intervals accepted at signing are frozen on the handoff,
so a later backfill cannot rewrite what was signed. When a backfill and a
signature are submitted together the tablet row lock serializes them: a backfill
that commits first makes its probe's older estimates stale, so the signature has
to wait for a recalculation; a signature that commits first keeps the evidence it
saw.
"""
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import audio, donation, estimates, retests, test_book


class Decision(BaseModel):
    test: str = Field(pattern=donation.CODE)
    estimate: int = Field(gt=0)
    use_kind: Literal["classroom", "audio_station"]
    outlet: str = Field(min_length=3, max_length=70)
    form_code: str = Field(pattern=donation.CODE)
    # Optional bound on the interval this signature reads, so a caller can refuse
    # to sign against a value it did not see.
    interval_upper: float | None = Field(default=None, ge=0, le=1)
    # Retest estimate a borderline classroom signature relies on.
    retest_estimate: int | None = Field(default=None, gt=0)


def sign(conn, tablet, body, actor):
    # Lock order is tablet, booking, tests, probes (ascending probe code). A
    # recalculation locks the booking before any probe; a backfill locks only its
    # probe. All three follow the same relative order, so they cannot deadlock.
    item = donation.inspect(conn, tablet, lock=True)
    booking = retests.maybe_get(conn, tablet, lock=True)
    test = test_book.get(conn, body.test, lock=True)
    value = estimates.get(conn, body.estimate)
    if test["tablet"] != tablet or value["test"] != body.test:
        raise DomainError(409, "Transfer evidence does not match this pending physical tablet")
    if item["state"] == "routed":
        raise DomainError(409, "This tablet has already been handed off")
    if test["created_by"] == actor:
        raise DomainError(409, "Transfer needs a supervisor independent from optical bench intake")

    retest_value = estimates.get(conn, body.retest_estimate) if body.retest_estimate is not None else None
    probes = {value["probe"]}
    if retest_value is not None:
        probes.add(retest_value["probe"])
    estimates.lock_probes(conn, probes)

    # Re-read under the probe locks so the epoch and corpus hash are the ones a
    # concurrent backfill would have changed.
    value = estimates.get(conn, body.estimate)
    if not estimates.calibration_is_current(conn, value):
        raise DomainError(409, "Probe calibration was extended after this estimate")
    if body.interval_upper is not None and value["result"]["upper"] > body.interval_upper:
        raise DomainError(409, "The estimate's upper bound exceeds the interval this signature accepts")

    evidence = {"initial": {"test": body.test, "estimate": value["id"], "probe": value["probe"],
                            "epoch": value["calibration_epoch"], "interval": value["result"]}}
    if body.use_kind == "classroom":
        if item["scope"] != "classroom_and_audio":
            raise DomainError(409, "Classroom release needs the donor's classroom authorization")
        if retests.crosses_threshold(value):
            if body.retest_estimate is None:
                raise DomainError(409, "A borderline initial interval must be re-measured before classroom release")
            if booking is None:
                raise DomainError(409, "A borderline initial interval must be re-measured before classroom release")
            evidence = retests.classroom_evidence(conn, tablet, booking, test, value, retest_value)
            evidence["decision"] = "retest_intersection"
        else:
            if not value["result"]["supports_screen_use"]:
                raise DomainError(409, "Classroom release needs a passing residual interval")
            evidence["decision"] = "single_interval"
    else:
        if body.retest_estimate is not None:
            evidence["ignored_retest_estimate"] = body.retest_estimate
        audio.require(conn, body.test, actor)

    conn.execute("UPDATE tablets SET state='routed' WHERE code=%s", (tablet,))
    return conn.execute(
        "INSERT INTO asset_handoffs(tablet,test,estimate,use_kind,outlet,form_code,signed_by,evidence) "
        "VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (tablet, body.test, body.estimate, body.use_kind, body.outlet, body.form_code, actor,
         Jsonb(evidence)),
    ).fetchone()


def get(conn, tablet):
    row = conn.execute("SELECT * FROM asset_handoffs WHERE tablet=%s", (tablet,)).fetchone()
    if row is None:
        raise DomainError(404, "Asset handoff not found")
    return row
