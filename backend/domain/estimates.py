"""Compute and freeze a meter estimate from the final elapsed reading.

Every estimate records the probe and the calibration epoch it was computed
against. Appending a reference pair advances the probe epoch, so an estimate
from before the backfill is stale and a calculation queued before the backfill
cannot silently certify the tablet afterwards.
"""
from hashlib import sha256
import json

from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import deming, meter_pairs, test_book


def digest(rows):
    return sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def derive(conn, code, expected_epoch=None):
    test = test_book.get(conn, code, lock=True)
    instrument = meter_pairs.probe(conn, test["probe"], lock=True)
    if expected_epoch is not None and instrument["calibration_epoch"] != expected_epoch:
        raise DomainError(409, "Probe calibration advanced while this calculation was queued")
    measurements = test_book.readings(conn, code)
    if [x["elapsed_seconds"] for x in measurements] != [15, 60]:
        raise DomainError(409, "Both 15 and 60 second screen residuals are required")
    if measurements[1]["residual"] > measurements[0]["residual"] + .015:
        raise DomainError(409, "Residual sequence must be checked for a swapped sample")
    rows = meter_pairs.references(conn, test["probe"])
    result = deming.estimate(measurements[1]["residual"], rows, instrument["variance_ratio"])
    result["supports_screen_use"] = result["upper"] <= .10
    return conn.execute(
        "INSERT INTO calibration_estimates(test,probe,calibration_epoch,result,corpus_hash) "
        "VALUES(%s,%s,%s,%s,%s) RETURNING *",
        (code, test["probe"], instrument["calibration_epoch"], Jsonb(result), digest(rows)),
    ).fetchone()


def latest(conn, code):
    """The newest calculation for a test, regardless of whether it is still usable."""
    return conn.execute(
        "SELECT * FROM calibration_estimates WHERE test=%s ORDER BY id DESC LIMIT 1",
        (code,),
    ).fetchone()


def get(conn, ident):
    row = conn.execute("SELECT * FROM calibration_estimates WHERE id=%s", (ident,)).fetchone()
    if row is None:
        raise DomainError(404, "Optical estimate not found")
    return row


def lock_probes(conn, codes):
    """Lock the named probe rows in a stable order shared by sign and recalculation.

    A backfill locks its probe with `FOR UPDATE`, so taking the same lock here
    makes a signature and a backfill on any probe it relies on serialize: a
    backfill that commits first is seen (and forces recalculation); a signature
    that commits first holds the lock until it saves its frozen evidence.
    """
    for code in sorted({code for code in codes if code is not None}):
        meter_pairs.probe(conn, code, lock=True)


def calibration_is_current(conn, value):
    """A prediction is usable only while its probe's reference set is unchanged."""
    instrument = meter_pairs.probe(conn, value["probe"])
    if value["status"] != "valid" or value["calibration_epoch"] != instrument["calibration_epoch"]:
        return False
    return digest(meter_pairs.references(conn, value["probe"])) == value["corpus_hash"]
