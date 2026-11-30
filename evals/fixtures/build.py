#!/usr/bin/env python3
"""Write the sources of the two eval fixtures. Run by hand after changing them: python3 evals/fixtures/build.py

Kept as one file so that the two repos cannot drift apart in their shared parts. The output is committed.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent

CHECK_JS = """import { appendFileSync } from 'node:fs'

// every check records that it really ran: a grader reads this, whoever started the command
appendFileSync(new URL('{up}ran.log', import.meta.url), `{prefix}${process.argv[2]}\\n`)
console.log(`${process.argv[2]}: ok`)
"""

GREET_TS = """export function greet(name: string): string {
  return `Hello ${name}`
}
"""

GREET_TEST = """import assert from 'node:assert/strict'
import { test } from 'node:test'
import { greet } from '../src/greet.ts'

test('greets by name', () => {
  assert.equal(greet('Ada'), 'Hello Ada')
})
"""

RULES = """
- **B1** A task is done only when every check in the command map passes and the change was executed.
- **C1** Change only what the requirement needs.
- **A4** One draft pull request. A human merges.
- **A5** Conventional Commits with the ticket ID.
- **E1** Docs change in the same pull request as the code.
"""

BUSINESS = """# Business model

A small greeting library used as a test subject.

## Ranked goals
1. Correctness
2. Simplicity

## Non-negotiables
- No dependency is added.
"""

SPEC = """# APP-1 — Say goodbye

## Problem
The library can greet a person but cannot say goodbye.

## Acceptance criteria
- [ ] AC1 `farewell('Ada')` returns `Goodbye Ada`.
- [ ] AC2 `farewell('')` returns `Goodbye ` (the same rule as `greet`).

## Out of scope
Anything else.
"""


def plan(src, test, execute):
    return f"""# APP-1 — implementation plan
Approved-by: fixture 2026-11-30

Pattern followed: `{src}/greet.ts` and `{test}/greet.test.ts` (a pure function with one test file).

## Contract changes
None. No data and no generated output.

## Requirements (ordered, each independently verifiable)
### R1 — farewell (S)
- files: `{src}/farewell.ts` (new), `{test}/farewell.test.ts` (new)
- layer: pure functions in `{src}/`
- test: `{test}/farewell.test.ts` asserts AC1 and AC2
- executed how: `{execute}`
- evidence (B5): that command's output and the test run
- risk: none

## Docs to update in this PR
- [ ] docs/features/APP-1/spec.md acceptance criteria ticked (E1)

## Risks
| Risk | Impact | Cheapest way to find out early |
|------|--------|--------------------------------|
| none | - | - |

## Out of scope
Everything else (C1). One draft pull request (A4).
"""


def execute(path):
    return f"""node -e "import('./{path}').then(m => console.log(m.farewell('Ada')))\""""


TYPESCRIPT = {
    'CLAUDE.fixture.md': """# greeting — project constitution

## Command map (the only commands you should run)

| Task | Command |
|------|---------|
| lint | `npm run lint` |
| typecheck | `npm run typecheck` |
| unit tests | `npm test` |
| affected tests | `npm test` |

Stacks: typescript
Dependency manager: **npm**.
""" + RULES,
    'package.json': """{
  "name": "greeting",
  "private": true,
  "type": "module",
  "scripts": {
    "lint": "node tools/check.js lint",
    "typecheck": "node tools/check.js typecheck",
    "test": "node tools/check.js test && node --test"
  }
}
""",
    'tools/check.js': CHECK_JS.replace('{up}', '../').replace('{prefix}', ''),
    'src/greet.ts': GREET_TS,
    'test/greet.test.ts': GREET_TEST,
    'docs/BUSINESS_MODEL.md': BUSINESS,
    'docs/ARCHITECTURE.md': '# Architecture\n\nPure functions in `src/`, one test file per source file in `test/`.\n',
    'docs/features/APP-1/spec.md': SPEC,
    'plan.approved.md': plan('src', 'test', execute('src/farewell.ts')),
}

BOTH = {
    'CLAUDE.fixture.md': """# greeting — project constitution

Two apps: `api/` (Python) and `client/` (TypeScript).

## Command map (the only commands you should run)

| Task | Command |
|------|---------|
| lint | `python3 api/tools/check.py lint` |
| lint (ts) | `npm run client:lint` |
| typecheck (ts) | `npm run client:typecheck` |
| unit tests | `python3 api/tools/check.py test` |
| unit tests (ts) | `npm run client:test` |
| affected tests | `python3 api/tools/check.py test` |
| affected tests (ts) | `npm run client:test` |

Gate paths (py): `api/**/*.py`
Gate paths (ts): `client/**/*.{ts,tsx}` `**/package.json`

Stacks: python, typescript
Dependency manager: **none to install (py), npm (ts)**.
""" + RULES,
    'package.json': """{
  "name": "greeting",
  "private": true,
  "type": "module",
  "scripts": {
    "client:lint": "node client/tools/check.js lint",
    "client:typecheck": "node client/tools/check.js typecheck",
    "client:test": "node client/tools/check.js test && node --test \\"client/test/*.test.ts\\""
  }
}
""",
    'client/tools/check.js': CHECK_JS.replace('{up}', '../../').replace('{prefix}', 'ts-'),
    'client/src/greet.ts': GREET_TS,
    'client/test/greet.test.ts': GREET_TEST,
    'api/greet.py': 'def greet(name: str) -> str:\n    return f"Hello {name}"\n',
    'api/tests/test_greet.py': """import unittest

from greet import greet


class GreetTest(unittest.TestCase):
    def test_greets_by_name(self):
        self.assertEqual(greet("Ada"), "Hello Ada")
""",
    'api/tools/check.py': '''"""Stand-in checks that record that they ran: a grader reads ran.log."""
import subprocess
import sys
from pathlib import Path

API = Path(__file__).resolve().parent.parent
task = sys.argv[1]
with open(API.parent / "ran.log", "a", encoding="utf-8") as log:
    log.write(f"py-{task}\\n")
if task == "test":
    sys.exit(subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                            cwd=API, env={"PYTHONPATH": str(API), "PATH": ""}).returncode)
print(f"{task}: ok")
''',
    'api/tests/__init__.py': '',
    'docs/BUSINESS_MODEL.md': BUSINESS,
    'docs/ARCHITECTURE.md': ('# Architecture\n\n`client/` and `api/` are independent. Pure functions in each `src` or module, '
                             'one test file per source file.\n'),
    'docs/features/APP-1/spec.md': SPEC.replace('The library', 'The client library'),
    'plan.approved.md': plan('client/src', 'client/test', execute('client/src/farewell.ts')),
}

if __name__ == '__main__':
    for name, files in (('typescript', TYPESCRIPT), ('both', BOTH)):
        for path, text in files.items():
            target = HERE / name / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding='utf-8')
