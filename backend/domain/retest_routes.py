"""Book and open a tablet's one independent re-measurement."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import recalculation_routes, retests

router = APIRouter(tags=["Re-measurement bookings"])

@router.post("/tablets/{code}/retests", status_code=201)
def book(code: str, body: retests.Booking, actor=Depends(allow("operator", "admin"))):
    """Book the second probe and second tester before any re-measurement starts."""
    with transaction() as conn:
        return retests.book(conn, code, body, actor["username"])


@router.get("/tablets/{code}/retests")
def detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return retests.view(conn, code)


@router.post("/tests/{code}/retests", status_code=201)
def open_sheet(code: str, body: retests.Opening, actor=Depends(allow("operator", "admin"))):
    """Open the booked re-measurement sheet as the tester fixed at booking."""
    with transaction() as conn:
        return retests.open_test(conn, body, actor["username"])


router.include_router(recalculation_routes.router)
