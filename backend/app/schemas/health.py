from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    db: str
    provider: str
    ollama_reachable: bool
