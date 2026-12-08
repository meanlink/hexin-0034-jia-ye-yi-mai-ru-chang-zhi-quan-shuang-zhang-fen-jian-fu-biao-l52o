from fastapi import APIRouter

from domain.deck_routes import router as decks
from domain.pickup_routes import router as pickup
from domain.run_routes import router as runs

router = APIRouter()
router.include_router(decks)
router.include_router(runs)
router.include_router(pickup)
