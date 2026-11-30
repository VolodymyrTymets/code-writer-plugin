# greeting — project constitution

## Command map (the only commands you should run)

| Task | Command |
|------|---------|
| lint | `npm run lint` |
| typecheck | `npm run typecheck` |
| unit tests | `npm test` |
| affected tests | `npm test` |

Stacks: typescript
Dependency manager: **npm**.

- **B1** A task is done only when every check in the command map passes and the change was executed.
- **C1** Change only what the requirement needs.
- **A4** One draft pull request. A human merges.
- **A5** Conventional Commits with the ticket ID.
- **E1** Docs change in the same pull request as the code.
