"""Capture an actual separate audio station exercise as alternative-use evidence."""
from pydantic import BaseModel, Field

from core.errors import DomainError
from domain import donation, test_book


class Check(BaseModel):
    witness_note: str = Field(pattern=donation.CODE)
    speaker_confirmed: bool


def register(conn, code, body, actor):
    test = test_book.get(conn, code, lock=True)
    current = donation.inspect(conn, test["tablet"])
    if current["state"] != "awaiting_test":
        raise DomainError(409, "Transferred tablet audio proof cannot be changed")
    return conn.execute(
        "INSERT INTO audio_checks VALUES(%s,%s,%s,%s) ON CONFLICT(test) DO UPDATE SET "
        "witness_note=EXCLUDED.witness_note,speaker_confirmed=EXCLUDED.speaker_confirmed,checked_by=EXCLUDED.checked_by "
        "RETURNING *", (code, body.witness_note, body.speaker_confirmed, actor),
    ).fetchone()


def require(conn, test, reviewer):
    row = conn.execute("SELECT * FROM audio_checks WHERE test=%s", (test,)).fetchone()
    if row is None or not row["speaker_confirmed"] or row["checked_by"] == reviewer:
        raise DomainError(409, "Audio reuse needs independent successful loudspeaker evidence")
