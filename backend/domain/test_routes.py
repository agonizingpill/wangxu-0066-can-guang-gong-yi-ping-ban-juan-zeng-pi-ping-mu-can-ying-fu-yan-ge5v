"""Register optical meters, physical panel sessions and elapsed readings."""
from fastapi import APIRouter, Depends
from core.access import allow
from core.db import transaction
from domain import meter_pairs, test_book

router = APIRouter(tags=["Optical readings"])


@router.post("/calibration-pairs", status_code=201)
def reference(body: meter_pairs.Pair, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return meter_pairs.register(conn, body)


@router.post("/tests", status_code=201)
def test(body: test_book.Test, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return test_book.add(conn, body, actor["username"])


@router.post("/tests/{code}/readings", status_code=201)
def reading(code: str, body: test_book.Reading, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return test_book.record(conn, code, body)


@router.get("/tests/{code}")
def detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return dict(test_book.get(conn, code), readings=test_book.readings(conn, code))
