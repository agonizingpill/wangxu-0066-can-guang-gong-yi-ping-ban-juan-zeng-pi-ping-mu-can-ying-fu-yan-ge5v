"""Domain-level tests for the borderline retest and backfill rules.

Run with a writable PostgreSQL, e.g.:

    cd backend
    DATABASE_URL=postgresql://wangxu@/wangxu?host=/tmp/pgdata&port=18155 \
    REDIS_URL=redis://localhost:6379/0 python -m pytest
"""
import pytest

from core.errors import DomainError
from domain import calculations, estimates, meter_pairs, retests, routing, test_book
from domain.seed import seed

# A 60 second residual whose METER-04 interval straddles ten percent.
BORDERLINE = .0995
# The second meter's 60 second residual on the re-measurement; its interval
# intersects the initial one and stays under ten percent.
RETEST = .0966
# A 60 second residual clearly under the threshold.
CLEAR = .0800


@pytest.fixture()
def db(clean):
    seed(clean)
    return clean


def initial(conn, tablet="TAB-A01", probe="METER-04", raw=BORDERLINE, code="TS-A1", sheet="PS-A1"):
    """Record a 15 s and 60 s reading and calculate the initial estimate."""
    test_book.add(conn, test_book.Test(code=code, tablet=tablet, probe=probe, panel_sheet=sheet), "operator")
    test_book.record(conn, code, test_book.Reading(elapsed_seconds=15, residual=round(raw + .06, 3)))
    test_book.record(conn, code, test_book.Reading(elapsed_seconds=60, residual=raw))
    return estimates.derive(conn, code)


def book_retest(conn, test, estimate, ref="BOOK-A1", tablet="TAB-A01", probe="METER-07", tester="tester2"):
    return retests.book(conn, tablet, retests.Booking(
        test=test, estimate=estimate, probe=probe, tester=tester, request_ref=ref), "operator")


def open_retest(conn, tablet="TAB-A01", code="TS-A2", sheet="PS-A2", raw=RETEST, actor="tester2"):
    return retests.open_test(conn, retests.Opening(
        tablet=tablet, code=code, panel_sheet=sheet, probe="METER-07"), actor)


def retest_estimate(conn, code="TS-A2", raw=RETEST):
    test_book.record(conn, code, test_book.Reading(elapsed_seconds=15, residual=round(raw + .06, 3)))
    test_book.record(conn, code, test_book.Reading(elapsed_seconds=60, residual=raw))
    return estimates.derive(conn, code)


def classroom(conn, estimate, retest=None, tablet="TAB-A01", test="TS-A1", form="FORM-A1"):
    return routing.Decision(test=test, estimate=estimate, use_kind="classroom",
                            outlet="Grade 3 classroom", form_code=form, retest_estimate=retest)


def test_borderline_interval_straddles_threshold(db):
    value = initial(db)
    assert value["result"]["lower"] < .10 < value["result"]["upper"]


def test_booking_fixes_probe_and_tester_and_is_idempotent(db):
    value = initial(db)
    booked = book_retest(db, "TS-A1", value["id"])
    rest = retests.book(db, "TAB-A01", retests.Booking(
        test="TS-A1", estimate=value["id"], probe="METER-07", tester="tester2", request_ref="BOOK-A1"), "operator")
    assert rest["tablet"] == booked["tablet"] and rest["request_ref"] == "BOOK-A1"


def test_one_booking_per_tablet_is_not_double_booked(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"], ref="BOOK-A1")
    with pytest.raises(DomainError, match="one booked re-measurement"):
        book_retest(db, "TS-A1", value["id"], ref="BOOK-A2")


def test_booking_requires_a_different_probe_and_tester(db):
    value = initial(db)
    with pytest.raises(DomainError, match="different probe"):
        book_retest(db, "TS-A1", value["id"], probe="METER-04")
    with pytest.raises(DomainError, match="independent tester"):
        book_retest(db, "TS-A1", value["id"], tester="operator")


def test_only_a_borderline_interval_is_remeasured(db):
    value = initial(db, raw=CLEAR)
    with pytest.raises(DomainError, match="straddles ten percent"):
        book_retest(db, "TS-A1", value["id"])


def test_opening_needs_the_booked_tester_and_probe(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"])
    with pytest.raises(DomainError, match="tester fixed at booking"):
        open_retest(db, actor="operator")
    with pytest.raises(DomainError, match="probe fixed at booking"):
        retests.open_test(db, retests.Opening(
            tablet="TAB-A01", code="TS-A2", panel_sheet="PS-A2", probe="METER-04"), "tester2")
    assert open_retest(db)["code"] == "TS-A2"


def test_borderline_classroom_requires_the_retest_estimate(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"])
    open_retest(db)
    second = retest_estimate(db)
    with pytest.raises(DomainError, match="must be re-measured"):
        routing.sign(db, "TAB-A01", classroom(db, value["id"]), "admin")
    assert second["test"] == "TS-A2"


def test_intervals_must_intersect(db):
    # A borderline interval so the retest can be booked.
    value = initial(db, tablet="TAB-A02", code="TS-B1", sheet="PS-B1", raw=.0995)
    book_retest(db, "TS-B1", value["id"], tablet="TAB-A02", ref="BOOK-B1")
    open_retest(db, tablet="TAB-A02", code="TS-B2", sheet="PS-B2", actor="tester2")
    # A very high second reading makes its interval disjoint from the first.
    second = retest_estimate(db, "TS-B2", raw=.130)  # far above the initial interval
    with pytest.raises(DomainError, match="do not intersect"):
        routing.sign(db, "TAB-A02", classroom(db, value["id"], second["id"], tablet="TAB-A02",
                                               test="TS-B1", form="FORM-B1"), "admin")


def test_retest_upper_bound_must_stay_within_ten_percent(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"])
    open_retest(db)
    # .0985 corrects under .10 but its upper bootstrap bound sits above it; the
    # interval still intersects the initial one, so only the bound can reject it.
    second = retest_estimate(db, raw=.0985)
    assert second["result"]["lower"] < .10 < second["result"]["upper"]
    with pytest.raises(DomainError, match="within ten percent"):
        routing.sign(db, "TAB-A01", classroom(db, value["id"], second["id"]), "admin")


def test_classroom_rejects_audio_only_donor(db):
    value = initial(db, tablet="TAB-B01", code="TS-C1", sheet="PS-C1")
    book_retest(db, "TS-C1", value["id"], tablet="TAB-B01", ref="BOOK-C1")
    open_retest(db, tablet="TAB-B01", code="TS-C2", sheet="PS-C2")
    second = retest_estimate(db, "TS-C2")
    with pytest.raises(DomainError, match="classroom authorization"):
        routing.sign(db, "TAB-B01", classroom(db, value["id"], second["id"], tablet="TAB-B01",
                                               test="TS-C1", form="FORM-C1"), "admin")


def test_signing_freezes_both_intervals(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"])
    open_retest(db)
    second = retest_estimate(db)
    handoff = routing.sign(db, "TAB-A01", classroom(db, value["id"], second["id"]), "admin")
    evidence = handoff["evidence"]
    assert evidence["decision"] == "retest_intersection"
    assert evidence["initial"]["estimate"] == value["id"]
    assert evidence["retest"]["estimate"] == second["id"]
    assert evidence["intersection"]["upper"] <= .10
    # A later backfill does not rewrite what was signed.
    meter_pairs.register(db, meter_pairs.Pair(
        code="PAIR-EXTRA", probe="METER-04", test_ratio=.2, standard_ratio=.19))
    assert routing.get(db, "TAB-A01")["evidence"] == evidence


def test_backfill_first_forces_recalculation_before_signing(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"])
    open_retest(db)
    second = retest_estimate(db)
    # The backfill arrives after both estimates were calculated.
    meter_pairs.register(db, meter_pairs.Pair(
        code="PAIR-EXTRA", probe="METER-04", test_ratio=.2, standard_ratio=.19))
    assert not estimates.calibration_is_current(db, estimates.get(db, value["id"]))
    with pytest.raises(DomainError, match="calibration was extended"):
        routing.sign(db, "TAB-A01", classroom(db, value["id"], second["id"]), "admin")
    # One recalculation refreshes both estimates; sign against the new values.
    requeued = calculations.request(db, "TAB-A01", "operator")
    assert requeued["status"] == "pending"
    result = calculations.apply(db, "TAB-A01", requeued["generation"])
    assert result["status"] == "passed"
    fresh = {item["test"]: item["estimate"] for item in result["estimates"]}
    handoff = routing.sign(db, "TAB-A01", classroom(db, fresh["TS-A1"], fresh["TS-A2"]), "admin")
    assert handoff["evidence"]["initial"]["estimate"] == fresh["TS-A1"]
    assert handoff["evidence"]["retest"]["estimate"] == fresh["TS-A2"]


def test_retest_probe_backfill_refreshes_the_booked_sheet(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"])
    open_retest(db)
    retest_estimate(db)
    meter_pairs.register(db, meter_pairs.Pair(
        code="PAIR-EXTRA", probe="METER-07", test_ratio=.2, standard_ratio=.19))
    requeued = calculations.request(db, "TAB-A01", "operator")
    result = calculations.apply(db, "TAB-A01", requeued["generation"])
    assert result["status"] == "passed"
    refreshed = {item["test"]: item for item in result["estimates"]}
    assert refreshed["TS-A2"]["estimate"] > 0
    assert estimates.get(db, refreshed["TS-A2"]["estimate"])["calibration_epoch"] == 2


def test_late_verdict_for_an_old_generation_is_stale(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"])
    open_retest(db)
    retest_estimate(db)
    meter_pairs.register(db, meter_pairs.Pair(
        code="PAIR-EXTRA", probe="METER-07", test_ratio=.2, standard_ratio=.19))
    first = calculations.request(db, "TAB-A01", "operator")
    assert calculations.apply(db, "TAB-A01", first["generation"])["status"] == "passed"
    # A queued calculation for that first generation returns after a new request.
    meter_pairs.register(db, meter_pairs.Pair(
        code="PAIR-EXTRA-2", probe="METER-07", test_ratio=.3, standard_ratio=.29))
    second = calculations.request(db, "TAB-A01", "operator")
    replay = calculations.apply(db, "TAB-A01", first["generation"])
    assert replay["status"] == "passed"  # already settled; not recomputed
    latest = calculations.apply(db, "TAB-A01", second["generation"])
    assert latest["status"] == "passed"


def test_recalculation_is_idempotent_per_generation(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"])
    open_retest(db)
    retest_estimate(db)
    meter_pairs.register(db, meter_pairs.Pair(
        code="PAIR-EXTRA", probe="METER-07", test_ratio=.2, standard_ratio=.19))
    first = calculations.request(db, "TAB-A01", "operator")
    one = calculations.apply(db, "TAB-A01", first["generation"])
    two = calculations.apply(db, "TAB-A01", first["generation"])
    assert one["status"] == two["status"] == "passed"
    count = db.execute(
        "SELECT count(*) AS n FROM calibration_estimates WHERE test='TS-A2'").fetchone()["n"]
    assert count == 2  # original + one recalculation, not three


def test_superseded_estimate_cannot_sign(db):
    value = initial(db)
    book_retest(db, "TS-A1", value["id"])
    open_retest(db)
    second = retest_estimate(db)
    # Recalculate the retest in place; the old retest estimate is no longer latest.
    newer = estimates.derive(db, "TS-A2")
    with pytest.raises(DomainError, match="superseded"):
        routing.sign(db, "TAB-A01", classroom(db, value["id"], second["id"]), "admin")
    assert newer["id"] != second["id"]
