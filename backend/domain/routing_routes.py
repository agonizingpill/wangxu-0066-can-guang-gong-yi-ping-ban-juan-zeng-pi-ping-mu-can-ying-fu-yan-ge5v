"""Record a separate audio check and supervisor pickup authority."""
from fastapi import APIRouter, Depends
from core.access import allow
from core.db import transaction
from domain import audio, routing

router = APIRouter(tags=["Device reuse"])


@router.post("/tests/{code}/audio", status_code=201)
def verify(code: str, body: audio.Check, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return audio.register(conn, code, body, actor["username"])


@router.post("/tablets/{code}/handoff", status_code=201)
def sign(code: str, body: routing.Decision, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return routing.sign(conn, code, body, actor["username"])


@router.get("/tablets/{code}/handoff")
def detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return routing.get(conn, code)
