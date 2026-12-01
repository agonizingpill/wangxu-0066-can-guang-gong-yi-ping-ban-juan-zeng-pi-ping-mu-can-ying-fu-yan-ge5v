"""Concurrency: a backfill and a classroom signature are serialized on the probes.

The rule is first commit wins. A backfill that commits first advances the probe
epoch, so the signature that blocked behind it fails and must wait for a
recalculation. A signature that commits first keeps the evidence it read even
though the backfill lands afterwards. Both take the probe row lock, so the order
of the two commits decides which one sees the other.
"""

import os
import threading
import time

import psycopg
import pytest

from core.errors import DomainError
from domain import calculations, estimates, meter_pairs, retests, routing
from domain.seed import seed
from tests.test_retests import classroom, initial, open_retest, retest_estimate

DB = os.environ["DATABASE_URL"]


def connect():
    return psycopg.connect(DB, row_factory=psycopg.rows.dict_row, autocommit=True)


@pytest.fixture(autouse=True)
def _seeded(clean):
    """Each concurrency test starts from the demo lots, tablets and probes."""
    seed(clean)


def prepare(fn):
    """Run a single-connection setup step in its own transaction and close it."""
    conn = connect()
    try:
        return fn(conn)
    finally:
        conn.close()


def wait_for_lock_waiters(minimum=1, timeout=5.0):
    """Block until at least `minimum` sessions are waiting on a relation lock."""
    probe = connect()
    try:
        deadline = time.time() + timeout
        while time.time() < deadline:
            waiting = probe.execute(
                "SELECT count(*) AS n FROM pg_locks WHERE NOT granted").fetchone()["n"]
            if waiting >= minimum:
                return
            time.sleep(0.02)
    finally:
        probe.close()
    raise AssertionError("the contending transaction never blocked on a probe lock")


def test_backfill_committing_first_forces_a_recalculation():
    value = prepare(initial)
    prepare(lambda c: retests.book(c, "TAB-A01", retests.Booking(
        test="TS-A1", estimate=value["id"], probe="METER-07", tester="tester2",
        request_ref="BOOK-C1"), "operator"))
    prepare(open_retest)
    second = prepare(retest_estimate)

    # Real transactions (not autocommit) so the probe lock is held until COMMIT.
    backfiller = psycopg.connect(DB, row_factory=psycopg.rows.dict_row)
    signer = psycopg.connect(DB, row_factory=psycopg.rows.dict_row)
    outcome = {}

    # The backfill locks the probe (as meter_pairs.register does), then waits to
    # commit, while the signature tries to take the same probe lock.
    meter_pairs.probe(backfiller, "METER-04", lock=True)

    def backfill():
        meter_pairs.register(backfiller, meter_pairs.Pair(
            code="PAIR-EXTRA", probe="METER-04", test_ratio=.2, standard_ratio=.19))
        backfiller.commit()

    def sign():
        try:
            routing.sign(signer, "TAB-A01", classroom(signer, value["id"], second["id"]), "admin")
            signer.commit()
            outcome["sign"] = "signed"
        except DomainError as exc:
            outcome["sign"] = exc.detail
            signer.rollback()

    sign_thread = threading.Thread(target=sign)
    sign_thread.start()
    # The signer is now blocked behind the backfill's probe lock.
    wait_for_lock_waiters()
    backfill_thread = threading.Thread(target=backfill)
    backfill_thread.start()
    backfill_thread.join()
    sign_thread.join()
    signer.close()
    backfiller.close()

    assert outcome["sign"] != "signed"
    assert "calibration" in outcome["sign"] or "extended" in outcome["sign"]
    check = connect()
    assert check.execute("SELECT count(*) AS n FROM asset_handoffs").fetchone()["n"] == 0
    check.close()


def test_signature_committing_first_keeps_its_evidence():
    value = prepare(initial)
    prepare(lambda c: retests.book(c, "TAB-A01", retests.Booking(
        test="TS-A1", estimate=value["id"], probe="METER-07", tester="tester2",
        request_ref="BOOK-C2"), "operator"))
    prepare(open_retest)
    second = prepare(retest_estimate)

    signer = connect()
    handoff = routing.sign(signer, "TAB-A01", classroom(signer, value["id"], second["id"]), "admin")
    signer.execute("COMMIT")
    signer.close()

    backfiller = connect()
    meter_pairs.register(backfiller, meter_pairs.Pair(
        code="PAIR-EXTRA", probe="METER-04", test_ratio=.2, standard_ratio=.19))
    backfiller.close()

    reader = connect()
    stored = routing.get(reader, "TAB-A01")
    reader.close()
    assert stored["evidence"] == handoff["evidence"]
    signed = handoff["evidence"]
    assert signed["initial"]["estimate"] == value["id"]
    assert signed["retest"]["estimate"] == second["id"]
    assert stored["evidence"] == signed


def test_signature_waits_for_an_in_flight_recalculation():
    value = prepare(initial)
    prepare(lambda c: retests.book(c, "TAB-A01", retests.Booking(
        test="TS-A1", estimate=value["id"], probe="METER-07", tester="tester2",
        request_ref="BOOK-C3"), "operator"))
    prepare(open_retest)
    second = prepare(retest_estimate)
    prepare(lambda c: meter_pairs.register(c, meter_pairs.Pair(
        code="PAIR-EXTRA", probe="METER-04", test_ratio=.2, standard_ratio=.19)))

    runner = psycopg.connect(DB, row_factory=psycopg.rows.dict_row)
    signer = psycopg.connect(DB, row_factory=psycopg.rows.dict_row)
    locked = threading.Event()
    outcome = {}

    def settle():
        # Hold the booking lock, then run request+apply while holding it. A
        # signature takes the same booking lock first, so it cannot read an
        # estimate the recalculation is about to supersede.
        runner.execute("SELECT * FROM retest_bookings WHERE tablet='TAB-A01' FOR UPDATE")
        locked.set()
        requested = calculations.request(runner, "TAB-A01", "operator")
        result = calculations.apply(runner, "TAB-A01", requested["generation"])
        outcome["recalc"] = result["status"]
        runner.commit()

    settle_thread = threading.Thread(target=settle)
    settle_thread.start()
    locked.wait()

    def sign():
        try:
            legacy = estimates.get(signer, value["id"])
            routing.sign(signer, "TAB-A01", classroom(signer, legacy["id"], second["id"]), "admin")
            signer.commit()
            outcome["sign"] = "signed"
        except DomainError as exc:
            outcome["sign"] = exc.detail
            signer.rollback()

    sign_thread = threading.Thread(target=sign)
    sign_thread.start()
    settle_thread.join()
    sign_thread.join()
    signer.close()
    runner.close()

    assert outcome["recalc"] == "passed"
    # The recalculation superseded the initial estimate before the signature read it.
    assert outcome["sign"] != "signed"
