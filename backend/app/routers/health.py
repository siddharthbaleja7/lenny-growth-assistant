import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.schemas.health import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> HealthResponse:
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "unreachable"

    ollama_reachable = _check_ollama(settings.ollama_base_url)

    return HealthResponse(
        status="ok" if db_status == "ok" else "degraded",
        db=db_status,
        provider=settings.model_provider,
        ollama_reachable=ollama_reachable,
    )


def _check_ollama(base_url: str) -> bool:
    try:
        response = httpx.get(f"{base_url}/api/tags", timeout=2.0)
        return response.status_code == 200
    except httpx.HTTPError:
        return False
