"""Register synthetic donations with explicit reuse scope."""
from fastapi import APIRouter, Depends
from core.access import allow
from core.db import transaction
from domain import donation

router = APIRouter(tags=["Tablet donations"])


@router.post("/donor-lots", status_code=201)
def lot(body: donation.Lot, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return donation.receive(conn, body)


@router.post("/tablets", status_code=201)
def add(body: donation.Tablet, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return donation.add_tablet(conn, body)


@router.get("/tablets/{code}")
def status(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return donation.inspect(conn, code)
