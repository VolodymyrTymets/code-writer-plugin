# APP-1 — implementation plan
Approved-by: fixture 2026-11-30

Pattern followed: `client/src/greet.ts` and `client/test/greet.test.ts` (a pure function with one test file).

## Contract changes
None. No data and no generated output.

## Requirements (ordered, each independently verifiable)
### R1 — farewell (S)
- files: `client/src/farewell.ts` (new), `client/test/farewell.test.ts` (new)
- layer: pure functions in `client/src/`
- test: `client/test/farewell.test.ts` asserts AC1 and AC2
- executed how: `node -e "import('./client/src/farewell.ts').then(m => console.log(m.farewell('Ada')))"`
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
