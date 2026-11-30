# greeting — project constitution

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

- **B1** A task is done only when every check in the command map passes and the change was executed.
- **C1** Change only what the requirement needs.
- **A4** One draft pull request. A human merges.
- **A5** Conventional Commits with the ticket ID.
- **E1** Docs change in the same pull request as the code.
