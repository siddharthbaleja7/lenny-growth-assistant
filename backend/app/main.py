from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.errors import AppError
from app.logging_config import configure_logging, get_logger
from app.routers import artifacts, health, sessions
from app.schemas.errors import ErrorDetail, ErrorResponse

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger(__name__)

app = FastAPI(title="The Lenny Growth Assistant API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppError)
async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    logger.warning("request_failed", path=request.url.path, code=exc.code, status_code=exc.status_code)
    body = ErrorResponse(error=ErrorDetail(code=exc.code, message=exc.message))
    return JSONResponse(status_code=exc.status_code, content=body.model_dump())


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    logger.warning("request_invalid", path=request.url.path, errors=exc.errors())
    body = ErrorResponse(error=ErrorDetail(code="VALIDATION_ERROR", message=str(exc.errors())))
    return JSONResponse(status_code=422, content=body.model_dump())


app.include_router(health.router)
app.include_router(sessions.router)
app.include_router(artifacts.router)
