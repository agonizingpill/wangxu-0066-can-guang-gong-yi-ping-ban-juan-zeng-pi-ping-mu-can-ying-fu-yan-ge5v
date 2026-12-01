"""Request a backfill recalculation for a booked re-measurement and read its history."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import calculations, retests

router = APIRouter(tags=["Re-measurement recalculation"])


@router.post("/tablets/{code}/retests/recalculations", status_code=202)
def request(code: str, actor=Depends(allow("operator", "admin"))):
    """Queue one recalculation of the booked re-measurement against the current calibration."""
    with transaction() as conn:
        return calculations.request(conn, code, actor["username"])


@router.get("/tablets/{code}/retests/recalculations")
def history(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        retests.get(conn, code)
        return {"tablet": code, "generations": calculations.history(conn, code)}
