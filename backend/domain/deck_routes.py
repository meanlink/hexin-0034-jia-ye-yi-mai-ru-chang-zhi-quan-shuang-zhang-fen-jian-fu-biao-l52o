from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import calibration, decks
from domain.contracts import CalibrationReading, DeckEntry

router = APIRouter(tags=["Paper batches and calibration"])


@router.get("/ticket-decks")
def all_decks(_user=Depends(allow())):
    with transaction() as conn:
        return {"decks": decks.all_decks(conn)}


@router.post("/ticket-decks", status_code=201)
def add_deck(body: DeckEntry, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return decks.create(conn, body)


@router.get("/paper-calibration")
def calibration_tally(_user=Depends(allow())):
    with transaction() as conn:
        return {"calibration": calibration.tally(conn)}


@router.post("/paper-calibration", status_code=201)
def record_calibration(body: CalibrationReading, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return calibration.record(conn, body)
