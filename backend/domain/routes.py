from fastapi import APIRouter

from domain.deck_routes import router as decks
from domain.run_routes import router as runs

router = APIRouter()
router.include_router(decks)
router.include_router(runs)
