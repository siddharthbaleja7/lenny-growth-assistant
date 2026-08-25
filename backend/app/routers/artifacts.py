import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DBSession

from app.db import get_db
from app.errors import AppError
from app.logging_config import get_logger
from app.models import Artifact
from app.schemas.artifact import ArtifactOut

logger = get_logger(__name__)
router = APIRouter(prefix="/artifacts", tags=["artifacts"])


@router.get("/{artifact_id}", response_model=ArtifactOut)
def get_artifact(artifact_id: uuid.UUID, db: DBSession = Depends(get_db)) -> ArtifactOut:
    try:
        artifact = db.get(Artifact, artifact_id)
    except SQLAlchemyError as exc:
        logger.warning("db_error", op="get_artifact", artifact_id=str(artifact_id), error=str(exc))
        raise AppError("DB_UNAVAILABLE", "Could not look up the artifact.", 503) from exc
    if artifact is None:
        raise AppError("ARTIFACT_NOT_FOUND", f"No artifact with id {artifact_id}.", 404)

    return ArtifactOut(
        artifact_id=artifact.id,
        type=artifact.type,
        title=artifact.title,
        content=artifact.content,
        created_at=artifact.created_at,
    )
