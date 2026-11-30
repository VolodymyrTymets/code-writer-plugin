"""Shared setup for the plugin's own tests.

The hooks are plain scripts run by `python3 bin/<name>.py`, so the tests drive them the same way
(a subprocess fed a JSON payload on stdin). `bin/` goes on sys.path only so a test can import
`lib.util` and call a helper directly.
"""
import os
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / 'bin'))

# Variables from a developer's shell that are known to change a result. Removed at import, not in a fixture:
# module-scoped fixtures run `git` before any function-scoped one. A test that needs one passes it through `env`.
# git's own list names the variables that point it at another repository, as inside a git hook.
GIT_LOCAL_ENV = subprocess.run(['git', 'rev-parse', '--local-env-vars'], capture_output=True, text=True,
                               check=True).stdout.split()
CLEARED_ENV = ('VIRTUAL_ENV', 'CODE_WRITER_PROTECTED_BRANCHES', *GIT_LOCAL_ENV)
for name in CLEARED_ENV:
    os.environ.pop(name, None)
