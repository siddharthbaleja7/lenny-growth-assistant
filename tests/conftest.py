import sys
from pathlib import Path

# Host runs (repo_root/tests) need repo_root/backend on sys.path to import `app.*`; inside the
# backend container (where tests/ is mounted at /app/tests) `app` already sits at /app, the
# parent of this file's directory, so the first candidate below covers that case too.
_TESTS_DIR = Path(__file__).resolve().parent
for _candidate in (_TESTS_DIR.parent, _TESTS_DIR.parent / "backend"):
    if (_candidate / "app").is_dir():
        sys.path.insert(0, str(_candidate))
        break

import pytest  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from app.db import engine, get_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_db_session():
    """Wrap every test in an outer transaction that's rolled back at teardown, so pytest never
    leaves rows behind in the same database the running app/UI reads from — tests previously
    wrote real sessions (client_label="pytest") straight into the dev DB via TestClient, with no
    cleanup, and 144 of them accumulated and cluttered the actual sidebar.

    Uses SQLAlchemy's documented "join a session into an external transaction" recipe: open one
    connection + one outer transaction per test, bind a session to that connection, and start a
    SAVEPOINT. The FastAPI `get_db` dependency is overridden to hand out that same session for
    every request in the test. When application code calls `session.commit()` (as every route
    handler does), SQLAlchemy only ends the current SAVEPOINT — not the outer transaction — and
    the `after_transaction_end` listener immediately reopens a new SAVEPOINT so the next commit
    in the same test behaves the same way. The outer transaction itself is never committed; it's
    rolled back and the connection closed at teardown, discarding everything the test wrote.

    Read-only queries against transcript_chunks (retrieval) go through a *different* connection
    (`app.services.retrieval.retrieve()` calls `SessionLocal()` directly, not `get_db`) and are
    unaffected — the already-ingested sample corpus stays visible to tests without needing its
    own duplicate ingestion into an isolated database.
    """
    connection = engine.connect()
    outer_transaction = connection.begin()

    TestSessionLocal = sessionmaker(bind=connection, autoflush=False, autocommit=False)
    session = TestSessionLocal()
    session.begin_nested()

    @event.listens_for(session, "after_transaction_end")
    def _restart_savepoint(sess, trans):
        if not connection.in_nested_transaction():
            connection.begin_nested()

    def _override_get_db():
        yield session

    app.dependency_overrides[get_db] = _override_get_db

    yield session

    app.dependency_overrides.pop(get_db, None)
    session.close()
    outer_transaction.rollback()
    connection.close()
