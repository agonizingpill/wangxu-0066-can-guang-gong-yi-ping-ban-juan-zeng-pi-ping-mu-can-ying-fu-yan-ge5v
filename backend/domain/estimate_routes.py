"""Schedule a final residual prediction in the dedicated worker."""
from fastapi import APIRouter, Depends
from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain import estimates, meter_pairs, test_book

router = APIRouter(tags=["Paired residual calibration"])


@router.post("/tests/{code}/estimates", status_code=202)
def estimate(code: str, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        test = test_book.get(conn, code)
        instrument = meter_pairs.probe(conn, test["probe"])
        return enqueue(conn, "screen_residual", {"test": code, "epoch": instrument["calibration_epoch"]})


@router.get("/estimates/{ident}")
def get(ident: int, _actor=Depends(allow())):
    with transaction() as conn:
        return estimates.get(conn, ident)
