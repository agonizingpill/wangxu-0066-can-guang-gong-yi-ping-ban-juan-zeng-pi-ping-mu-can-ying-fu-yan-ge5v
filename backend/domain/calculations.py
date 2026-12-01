"""Recalculate a booked re-measurement after either probe's calibration was backfilled.

A classroom signature reads two estimates, one from the initial probe and one
from the retest probe. A backfill can land on either probe, so one recalculation
re-derives both estimates against the now-current calibrations. `request` runs
inside the caller's transaction and enqueues a recalculation for a new
generation. `apply` runs inside the worker transaction and settles it. A verdict
for a generation the booking has already moved past is settled as `stale` and is
never used for a signature. Both `apply` and the signature lock the booking row,
so a signature either lands before a generation moves or after it settles.
"""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from core.jobs import enqueue
from domain import donation, estimates, retests, test_book


def _current(conn, booking):
    """True when both of the booking's estimates match the current calibrations."""
    for code in (booking["initial_test"], booking["test"]):
        if code is None:
            return False
        value = estimates.latest(conn, code)
        if value is None or not estimates.calibration_is_current(conn, value):
            return False
    return True


def request(conn, tablet, actor):
    # Same lock order as a signature: tablet, then booking.
    donation.inspect(conn, tablet, lock=True)
    booking = retests.get(conn, tablet, lock=True)
    if booking["test"] is None:
        raise DomainError(409, "The re-measurement sheet has not been opened")
    if booking["pending_generation"] is not None:
        # A retry of a pending request replays it instead of taking a new generation.
        return {"tablet": tablet, "generation": booking["generation"], "status": "pending",
                "job": None, "replayed": True}
    if _current(conn, booking):
        raise DomainError(409, "Both estimates already match their current calibrations")
    generation = booking["generation"] + 1
    conn.execute(
        "UPDATE retest_bookings SET generation=%s, pending_generation=%s WHERE tablet=%s",
        (generation, generation, tablet),
    )
    conn.execute(
        "INSERT INTO retest_recalculations(tablet,generation,requested_by,status) "
        "VALUES(%s,%s,%s,'pending')",
        (tablet, generation, actor),
    )
    job = enqueue(conn, "retest_recalculation", {"tablet": tablet, "generation": generation})
    return {"tablet": tablet, "generation": generation, "status": "pending", "job": job["id"]}


def apply(conn, tablet, generation):
    # Same lock order as a signature: tablet, booking, then the probes it reads.
    donation.inspect(conn, tablet, lock=True)
    booking = retests.get(conn, tablet, lock=True)
    record = conn.execute(
        "SELECT * FROM retest_recalculations WHERE tablet=%s AND generation=%s", (tablet, generation),
    ).fetchone()
    if record is None:
        raise DomainError(404, "Recalculation generation is unknown")
    if record["status"] in ("passed", "failed", "stale"):
        return {"tablet": tablet, "generation": generation, "status": record["status"]}
    if booking["generation"] != generation or booking["test"] is None:
        _release(conn, tablet, generation)
        _settle(conn, tablet, generation, "stale", "Verdict arrived after the booking moved on", None)
        return {"tablet": tablet, "generation": generation, "status": "stale"}

    refreshed = []
    try:
        for code in (booking["initial_test"], booking["test"]):
            # The booking row is locked first (as in a signature), then the probe,
            # so a concurrent backfill is either seen here or waits for this.
            test = test_book.get(conn, code)
            estimates.lock_probes(conn, [test["probe"]])
            value = estimates.derive(conn, code)
            refreshed.append({"test": code, "estimate": value["id"], "probe": value["probe"],
                              "epoch": value["calibration_epoch"],
                              "interval": {"lower": value["result"]["lower"],
                                           "upper": value["result"]["upper"]}})
    except DomainError as exc:
        _release(conn, tablet, generation)
        _settle(conn, tablet, generation, "failed", exc.detail, None)
        return {"tablet": tablet, "generation": generation, "status": "failed", "reason": exc.detail}

    _release(conn, tablet, generation)
    _settle(conn, tablet, generation, "passed", "Recalculated against the current calibrations",
            {"estimates": refreshed})
    return {"tablet": tablet, "generation": generation, "status": "passed",
            "estimates": refreshed}


def _release(conn, tablet, generation):
    conn.execute(
        "UPDATE retest_bookings SET pending_generation=NULL "
        "WHERE tablet=%s AND pending_generation=%s", (tablet, generation),
    )


def _settle(conn, tablet, generation, status, detail, report):
    conn.execute(
        "UPDATE retest_recalculations SET status=%s, detail=%s, report=%s, settled_at=now() "
        "WHERE tablet=%s AND generation=%s",
        (status, detail, Jsonb(report) if report is not None else None, tablet, generation),
    )


def history(conn, tablet):
    return conn.execute(
        "SELECT id,generation,status,detail,report,requested_by,created_at,settled_at "
        "FROM retest_recalculations WHERE tablet=%s ORDER BY id", (tablet,),
    ).fetchall()
