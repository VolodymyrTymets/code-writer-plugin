"""Shared setup for the plugin's own tests.

The hooks are plain scripts run by `python3 bin/<name>.py`, so the tests drive them the same way
(a subprocess fed a JSON payload on stdin). `bin/` goes on sys.path only so a test can import
`lib.util` and call a helper directly.
"""
import os
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / 'bin'))

# Variables that would let a developer's shell change a result. Removed at import, not in a fixture: module-scoped
# fixtures run `git` before any function-scoped one. A test that needs one passes it through `env`.
# The GIT_ ones point the fixtures' own git at another repository when the suite runs inside a git hook.
CLEARED_ENV = ('VIRTUAL_ENV', 'CODE_WRITER_PROTECTED_BRANCHES', 'GIT_DIR', 'GIT_INDEX_FILE', 'GIT_WORK_TREE')
for name in CLEARED_ENV:
    os.environ.pop(name, None)
