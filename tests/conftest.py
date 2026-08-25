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
