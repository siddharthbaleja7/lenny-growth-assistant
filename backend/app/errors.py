# Shared application error type: every deliberately-raised failure (missing API key, provider
# unreachable, model timeout, DB failure, not-found) carries a machine-readable `code`, a
# human-readable `message`, and the HTTP status to respond with — so routers never have to
# guess, and a caught AppError becomes a structured error response, never a raw traceback.


class AppError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 500):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)
