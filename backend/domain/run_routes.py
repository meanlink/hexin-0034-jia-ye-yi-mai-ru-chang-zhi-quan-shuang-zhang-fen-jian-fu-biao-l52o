from fastapi import APIRouter, Depends, Path

from core.access import allow
from core.db import transaction
from domain import passages, reconciliation, runs, sorting, witnesses
from domain.contracts import Code, RunEntry, ScanReading, Witness

router = APIRouter(prefix="/feeder-runs", tags=["Intake and restamping"])


@router.post("", status_code=201)
def new_run(body: RunEntry, user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return runs.create(conn, body, user["id"])


@router.get("/{code}")
def run_detail(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return runs.find(conn, code)


@router.get("/{code}/passages")
def read_passages(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        runs.find(conn, code)
        return {"passages": passages.entries_with_scores(conn, code)}


@router.post("/{code}/passages", status_code=201)
def add_passage(code: Code, body: ScanReading, user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return passages.add(conn, code, body, user["id"])


@router.post("/{code}/sort", status_code=202)
def sort(code: Code, user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return sorting.request(conn, code, user["id"])


@router.put("/{code}/passages/{feed_index}/restamp")
def restamp(code: Code, body: Witness, feed_index: int = Path(ge=1, le=200), user=Depends(allow("admin"))):
    with transaction() as conn:
        return witnesses.record(conn, code, feed_index, body.stub_serials, user["id"])


@router.get("/{code}/balance")
def view_balance(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return reconciliation.balance(conn, runs.find(conn, code))


@router.post("/{code}/release")
def release(code: Code, user=Depends(allow("admin"))):
    with transaction() as conn:
        return reconciliation.release(conn, code, user["id"])
