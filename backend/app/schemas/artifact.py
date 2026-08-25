from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ArtifactOut(BaseModel):
    artifact_id: UUID
    type: str
    title: str | None
    content: str
    created_at: datetime
