"""Book and open one independent re-measurement of a borderline tablet.

A tablet whose initial 60 second interval straddles ten percent is measured once
more. The booking fixes the second probe and the second tester before measuring,
so neither can be chosen after the numbers are in. A retried booking with the
same request reference replays the existing booking instead of taking a second
slot on the tablet.
"""
from typing import Annotated

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import donation, estimates, meter_pairs, test_book

THRESHOLD = .10

Tester = Annotated[str, Field(min_length=1, max_length=40)]


class Booking(BaseModel):
    test: str = Field(pattern=donation.CODE)
    estimate: int = Field(gt=0)
    probe: str = Field(pattern=donation.CODE)
    tester: Tester
    request_ref: str = Field(pattern=donation.CODE)


class Opening(BaseModel):
    tablet: str = Field(pattern=donation.CODE)
    code: str = Field(pattern=donation.CODE)
    panel_sheet: str = Field(pattern=donation.CODE)
    probe: str = Field(pattern=donation.CODE)


def crosses_threshold(value):
    interval = value["result"]
    return interval["lower"] < THRESHOLD < interval["upper"]


def get(conn, tablet, *, lock=False):
    sql = (
        "SELECT b.*, t.probe AS initial_probe, t.created_by AS initial_tester "
        "FROM retest_bookings b JOIN persistence_tests t ON t.code = b.initial_test "
        "WHERE b.tablet=%s"
    )
    row = conn.execute(sql + (" FOR UPDATE OF b" if lock else ""), (tablet,)).fetchone()
    if row is None:
        raise DomainError(404, "This tablet has no re-measurement booked")
    return row


def maybe_get(conn, tablet, *, lock=False):
    """The booking if one exists, else None; still locks the row when present."""
    sql = (
        "SELECT b.*, t.probe AS initial_probe, t.created_by AS initial_tester "
        "FROM retest_bookings b JOIN persistence_tests t ON t.code = b.initial_test "
        "WHERE b.tablet=%s"
    )
    return conn.execute(sql + (" FOR UPDATE OF b" if lock else ""), (tablet,)).fetchone()


def book(conn, tablet_code, body, actor):
    donation.inspect(conn, tablet_code, lock=True)
    replay = conn.execute("SELECT * FROM retest_bookings WHERE request_ref=%s", (body.request_ref,)).fetchone()
    if replay is not None:
        # A retried booking must replay the same tablet, not take a second slot.
        if replay["tablet"] != tablet_code:
            raise DomainError(409, "Booking reference is already used by another tablet")
        return get(conn, tablet_code)
    if conn.execute("SELECT 1 FROM retest_bookings WHERE tablet=%s", (tablet_code,)).fetchone() is not None:
        raise DomainError(409, "This tablet already carries its one booked re-measurement")
    initial = test_book.get(conn, body.test, lock=True)
    if initial["tablet"] != tablet_code:
        raise DomainError(409, "The initial test does not belong to this tablet")

    value = estimates.get(conn, body.estimate)
    if value["test"] != body.test or not estimates.calibration_is_current(conn, value):
        raise DomainError(409, "The initial estimate is not a current calculation of that test")
    latest = estimates.latest(conn, body.test)
    if latest is None or latest["id"] != value["id"] or not crosses_threshold(latest):
        raise DomainError(409, "Only a current initial interval that straddles ten percent is re-measured")

    meter_pairs.probe(conn, body.probe, lock=True)
    if body.probe == initial["probe"]:
        raise DomainError(409, "A re-measurement needs a second, different probe")
    if conn.execute(
        "SELECT 1 FROM users WHERE username=%s AND active", (body.tester,)
    ).fetchone() is None:
        raise DomainError(409, "The named re-measurement tester is not an active account")
    if body.tester == initial["created_by"]:
        raise DomainError(409, "A re-measurement needs a second, independent tester")
    return conn.execute(
        "INSERT INTO retest_bookings(tablet,initial_test,initial_estimate,probe,tester,request_ref,booked_by) "
        "VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (tablet_code, body.test, body.estimate, body.probe, body.tester, body.request_ref, actor),
    ).fetchone()


def open_test(conn, body, actor):
    """Open the booked re-measurement sheet with the probe and tester fixed earlier."""
    booking = get(conn, body.tablet, lock=True)
    if booking["test"] is not None:
        raise DomainError(409, "The booked re-measurement sheet is already open")
    if body.probe != booking["probe"]:
        raise DomainError(409, "The re-measurement must use the probe fixed at booking")
    if actor != booking["tester"]:
        raise DomainError(409, "Only the tester fixed at booking may open this re-measurement")
    created = test_book.add(conn, body, actor)
    conn.execute("UPDATE retest_bookings SET test=%s WHERE tablet=%s", (created["code"], body.tablet))
    return created


def classroom_evidence(conn, tablet, booking, initial_test, initial_estimate, retest_estimate):
    """Validate and freeze both calibrated intervals at the moment of signing.

    The booking row is already locked by the caller, before the probe locks are
    taken, so a concurrent recalculation cannot move the generation mid-check.
    """
    if booking["initial_test"] != initial_test["code"]:
        raise DomainError(409, "The signature's initial test is not the one booked for re-measurement")
    if booking["test"] is None:
        raise DomainError(409, "The booked re-measurement was never measured")
    if retest_estimate["test"] != booking["test"] or retest_estimate["probe"] != booking["probe"]:
        raise DomainError(409, "The re-measurement estimate does not belong to the booked retest")
    second = test_book.get(conn, booking["test"])
    if second["created_by"] != booking["tester"] or second["probe"] == initial_test["probe"]:
        raise DomainError(409, "The re-measurement was not carried out as booked")
    readings = test_book.readings(conn, second["code"])
    if [row["elapsed_seconds"] for row in readings] != [15, 60]:
        raise DomainError(409, "The re-measurement needs both 15 and 60 second readings")
    for value in (initial_estimate, retest_estimate):
        if not estimates.calibration_is_current(conn, value):
            # The backfill landed first: wait for a recalculation before signing.
            raise DomainError(
                409, "A probe reference was appended after this estimate; recalculate before signing")
        newest = estimates.latest(conn, value["test"])
        if newest is None or newest["id"] != value["id"]:
            raise DomainError(409, "An estimate was superseded by a later recalculation")
    first_interval, second_interval = initial_estimate["result"], retest_estimate["result"]
    overlap_low = max(first_interval["lower"], second_interval["lower"])
    overlap_high = min(first_interval["upper"], second_interval["upper"])
    if overlap_low > overlap_high:
        raise DomainError(409, "The two calibrated intervals do not intersect")
    if second_interval["upper"] > THRESHOLD:
        raise DomainError(409, "The re-measurement interval does not stay within ten percent")
    return {
        "initial": {"test": initial_test["code"], "estimate": initial_estimate["id"],
                    "probe": initial_estimate["probe"], "epoch": initial_estimate["calibration_epoch"],
                    "interval": {"lower": first_interval["lower"], "upper": first_interval["upper"]},
                    "readings": test_book.readings(conn, initial_test["code"])},
        "retest": {"test": second["code"], "estimate": retest_estimate["id"],
                   "probe": retest_estimate["probe"], "epoch": retest_estimate["calibration_epoch"],
                   "interval": {"lower": second_interval["lower"], "upper": second_interval["upper"]},
                   "readings": readings},
        "intersection": {"lower": overlap_low, "upper": overlap_high},
    }


def view(conn, tablet):
    booking = get(conn, tablet)
    payload = dict(booking)
    payload["initial_estimate_detail"] = estimates.get(conn, booking["initial_estimate"])
    payload["retest_estimate_detail"] = (
        estimates.latest(conn, booking["test"]) if booking["test"] is not None else None
    )
    return payload