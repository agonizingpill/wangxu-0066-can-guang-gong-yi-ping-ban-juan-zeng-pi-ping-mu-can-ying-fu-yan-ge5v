"""Compute and freeze a meter estimate from the final elapsed reading."""
from hashlib import sha256
import json

from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import deming, meter_pairs, test_book


def digest(rows):
    return sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def derive(conn, code):
    test = test_book.get(conn, code, lock=True)
    measurements = test_book.readings(conn, code)
    if [x["elapsed_seconds"] for x in measurements] != [15, 60]:
        raise DomainError(409, "Both 15 and 60 second screen residuals are required")
    if measurements[1]["residual"] > measurements[0]["residual"] + .015:
        raise DomainError(409, "Residual sequence must be checked for a swapped sample")
    instrument = meter_pairs.probe(conn, test["probe"])
    rows = meter_pairs.references(conn, test["probe"])
    result = deming.estimate(measurements[1]["residual"], rows, instrument["variance_ratio"])
    result["supports_screen_use"] = result["upper"] <= .10
    return conn.execute(
        "INSERT INTO calibration_estimates(test,result,corpus_hash) VALUES(%s,%s,%s) RETURNING *",
        (code, Jsonb(result), digest(rows)),
    ).fetchone()


def get(conn, ident):
    row = conn.execute("SELECT * FROM calibration_estimates WHERE id=%s", (ident,)).fetchone()
    if row is None:
        raise DomainError(404, "Optical estimate not found")
    return row
