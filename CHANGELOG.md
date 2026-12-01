# Changelog

Format: each release entry starts with **Deleted** — a smaller plugin each release is the goal. Manual steps for
existing installs come right after it. An `## Unreleased` entry is not held to this.

## 0.2.1 — 2026-12-01

Everything since 0.1.0, the rename that carried version 0.2.0 included.

### Deleted
- **Python publish rules in the core deny list**: `twine upload`, `uv publish` and `poetry publish` moved to
  `templates/stack-python/permissions-deny.json`. `/setup` merges each chosen stack's file, so a repo with
  `Stacks: none` gets no package publish rule (the destructive guard still blocks `publish`).
- **One check for lint and format**: they are two now.
- **Only the first runtime pin in the session briefing**: every pin file at the root is shown.
- **Two always-loaded files**: core `protected-paths.md` now loads only when a protected-paths list is read or edited
  (the guard still reads it, so blocking is unchanged), and `CLAUDE.md` no longer imports `docs/RUNBOOK.md`.
- **Python-only stack hooks**: both now serve TypeScript too.
- **The "TypeScript rules not shipped yet" path in `/setup`**: choosing TypeScript now installs a layer.
- **Appending stack entries to shared files**: `/setup` no longer appends to `protected-paths.md` or
  `destructive-commands.txt`. `templates/stack-python/protected-paths.py.md` moved to
  `rules/stack-python/protected-paths.md`.
- **Lockfile and build-output globs in the core list**: they moved to the stack lists. A repo set up from now on with
  `Stacks: none` has no default protection for them, and a Python-only one none for `out/`, `*-lock.json` and
  `*-lock.yaml`.
- **The "not Python, skip" branch of `/setup`**: step 4.5 no longer skips a repo that is not Python. It follows the `Stacks:` line instead.
- **The `rln-agent` name**: plugin `rln-agent`, marketplace `rln` and repository `rln-agent` are gone. The plugin is
  now `code-writer`, the marketplace `code-writer` and the repository `code-writer-plugin`. The environment variable
  `RLN_PROTECTED_BRANCHES` is removed with no fallback; use `CODE_WRITER_PROTECTED_BRANCHES`.
- **Node**: the nine `bin/*.mjs` hooks, `bin/lib/util.mjs` and the two `tests/*.test.mjs` suites. Node.js is no longer a
  requirement of the plugin or of its tests.
- The `format the changed files` row and its table in the Python stack section, with `{{CMD_FORMAT}}`.
- The `typecheck` row and `{{CMD_TYPECHECK}}`: no Python repo this plugin targets runs one by default.
- The `build-validator` agent (typecheck and build runner); `test-runner` and `code-reviewer` remain.

### Upgrading a set-up repo

**Manual step for repos with JavaScript or TypeScript that were set up before: run `/setup` again.** Version 0.2.0
had no TypeScript layer. A re-run asks the stack, installs the layer and its guard files, and writes the `Stacks:`
line and, for two stacks, the `Gate paths` lines. Review its pull request as you would the first one.

- **From 0.1.0:** renamed to `code-writer`. Install with `claude plugin install code-writer@code-writer`; existing
  users must reinstall and change `rln-agent@rln` in their `enabledPlugins`. Hook messages are prefixed `[code-writer]`
  and the plan gate is `code-writer:plan-gate`. The description now says Python and TypeScript projects.

**Breaking for set-up repos: the plan gate's rule ID is now F4, not B4.** B4 also meant "stop when the correct fix is
bigger than the ticket" in the constitution, and keeps that meaning. The hooks update with the plugin; your `CLAUDE.md`
does not. **Manual step:** copy the F4 line from `rules/core/CLAUDE.template.md` into section F of your `CLAUDE.md`.
Rule IDs otherwise stay stable; this one is changed because it had two meanings.

**Manual step for set-up repos with two stacks: label a check only one stack has.** A plain `typecheck` or `format`
row is demanded of both stacks, so a change in one is sent to the other's check. Rename it in `CLAUDE.md` to
`typecheck (ts)`, `format (py)` and the like, and keep the `Gate paths` lines: without them such a row is never asked
for. End each glob in a file pattern (`client/**/*.{ts,tsx}`, not `client/**`), so the check also covers such files
outside those folders.

**Optional manual step for set-up repos: rule D7.** It no longer asks for i18n keys in a repo that has no i18n. To get
the new wording, copy the D7 line from `rules/core/CLAUDE.template.md` into your `CLAUDE.md`.

**Manual step for set-up repos: deny package publishing.** Add the entries of your stacks'
`templates/stack-<stack>/permissions-deny.json` to `permissions.deny`. JavaScript and TypeScript repos had no rule at
all. Python repos had only the plain forms, so `uv --directory api publish` was not denied.

**The deny rules are broader than the guard.** A rule such as `Bash(uv * publish)` or `Bash(npm * publish)` also denies
`uv run pytest -k publish` and a script named `publish`. Remove or narrow a rule that gets in the way.

**Optional manual step for set-up repos: rule D5 is worded for any language.** It now reads "No empty error handler, no empty
value returned in place of an error." The meaning is unchanged; edit your `CLAUDE.md` only if you want the new wording.

**Manual step for set-up repos: Serena never started.** `.mcp.json` launched it from `serena-mcp`, an npm package that
does not exist. Replace the `serena` entry in your repo's `.mcp.json` with the one in `mcp/base.json`. Each developer
needs [uv](https://docs.astral.sh/uv/getting-started/installation/) installed. The new entry pins Serena to 1.7.0,
because 2.x replaces the separate tools with `serena_repl`, which runs arbitrary Python past the path and plan guards.
If you run Serena 2.x from your own config, those guards do not cover its writes.

**Manual step for set-up repos with JavaScript or TypeScript: copy the CI check again.** The `bypass-scan` job in
`.github/workflows/agent-checks.yml` matched only Python suppressions and `--no-verify`. It now also fails a pull
request that adds `@ts-ignore`, `@ts-nocheck`, `eslint-disable`, `biome-ignore`, `.only`, `.skip`, `.skipIf`,
`.runIf`, `.todo`, `.fixme`, `xit`, `xtest` or `xdescribe` to a JavaScript or TypeScript file without `WHY:` on the same
line. Copy `templates/github/workflows/agent-checks.yml` over yours, keeping any changes you made to it. A pull request
that adds the workflow also no longer fails its own scan.

**Manual step for set-up repos: copy the CI check again for the ticket fix.** `evidence-check` accepted any text shaped
like a ticket ID anywhere in the title or body, so `UTF-8` passed, and it rejected a `chore:` pull request without a
ticket, `/setup`'s own included. A ticket now counts in the title, or at the start of a body heading or a `Ticket`,
`Closes`, `Fixes` or `Refs` line, so **a pull request that names its ticket only in other body text now fails**. Common
standard names (`UTF`, `ADR`, `RFC`, ...) do not count: edit `notTickets` if one is your project key. A `chore:` title
needs no ticket; rule A5 in `CLAUDE.md` can say the same. The checks now also run again when the title or body is
edited, so adding a ticket no longer needs a new push.

**Manual step for set-up repos: add the testing rules.** `/setup`, `/write-tests`, `/fix-bug`, the `test-runner`
agent and the Python testing rules referred to `rules/core/testing.md`, which was never in the plugin. It exists now
and loads only when a test file is touched. Copy it to `.claude/rules/testing.md`; if your repo already has its own
file there, keep yours and check that rules 3, 5 and 12 still say what the citations expect (reproduce before fixing
and never mock the unit under test; deterministic, no re-running a flaky test; assert on values).

**Optional manual step for set-up repos, to load less in every session.** Do not copy the new
`protected-paths.md` over yours: that would erase the entries added for your repo. Instead:

1. Add these two lines to the frontmatter of `.claude/rules/protected-paths.md`:

   ```yaml
   paths:
     - ".claude/rules/protected-paths*.md"
   ```

2. In `CLAUDE.md`, replace the line that imports `@docs/RUNBOOK.md` with
   ``- How to run things and what goes wrong: `docs/RUNBOOK.md` — read it when a command or the environment fails``.

**A plan nobody signed no longer passes the approval gate (F4).** The plan template showed an example `Approved-by:`
line inside a comment, and the hook read it as a signature, so a plan copied from the template counted as approved. A
signature is now a line of its own starting `Approved-by:`, outside HTML comments, code blocks and backticks, indented at
most three spaces, whose value starts with a name or `@handle`. `TBD`, `pending`, `________` and similar no longer
count, and a plan that is not UTF-8 no longer crashes the hook, which let the write through. **Set-up repos:** a plan
signed only in a comment or a code block, with a tab or four spaces, or with a value in brackets or bold now blocks. A
plan copied from the old template and never signed was not gated; it is now.

**A new plan always has a line to sign.** In the evals `/plan` sometimes wrote its own approval text instead of the
empty `Approved-by:` line, when it had not read its template. A `Write` that creates a plan without that line, or a
signature, is now refused (F4). **Set-up repos:** an agent that writes plans in another shape must add the line. This
includes a new `plan.md` that is not a ticket's, in a folder with a digit in its name, such as `docs/v2/plan.md`.

**The plan gate covers any ticket that has a plan.** It read only tickets shaped like `APP-1`, so a branch such as
`feat/T8-evals` was never gated. It now matches the branch name against the plan folders that have a digit in their
name. **Set-up repos:** an unsigned plan on such a branch starts to block. That includes a `plan.md` that is not a
ticket's, such as `docs/v2/plan.md` on a branch `feat/api-v2-x`: sign it, or move it out of those folders.

### Added
- **Context budget**: `bin/context-cost.py` lists the lines a repo loads in every session (`CLAUDE.md`, its `@`
  imports and rule files without `paths:`). `/setup` runs it and reports the result, and the structure test fails a
  Python, TypeScript or Both export above 250 lines. CONTRIBUTING and README explain what loads when.

**The plugin has an icon.** `.claude-plugin/icon.png`.

**Evals.** `claude plugin eval` now has three cases: `/plan` on a TypeScript repo and `/implement` on a TypeScript and
on a two-stack repo. They are run by hand, see `evals/README.md`.

### Changed
- `/analyze`, `/review-pr` and `code-reviewer` now read the protected-paths lists before checking C3.
- `/implement` and `/fix-bug` now run every check the command map has (`lint`, `typecheck`, `format` and the labelled
  rows covering the edited files), not only lint and tests.
- Core skills and rule D5 no longer use one language's words or comment syntax, and the structure test warns on more of
  them.
- **Repos with a `package.json` or Node lockfile get stricter**, set up or not: `guard-dependency-manager` blocks another
  Node manager (`ts-tooling-1`), forced and global installs (`ts-tooling-2`) and lockfile deletion (`ts-tooling-3`),
  and asks before a new runtime dependency. A confirmation question no longer stops later commands on the same line
  from being checked.
- `format-changed` also formats `.ts`, `.tsx`, `.mts` and `.cts` files where the repo declares prettier or biome.
- Each stack installs `protected-paths.<stack>.md` and `destructive-commands.<stack>.txt`, and the guards read every
  such file. A `!` exception applies within its own file. The C4 message names the file that matched.
- `rules/stack-typescript/protected-paths.md` is new.
- TypeScript layer: `ts-tooling.md`, `ts-core.md`, `testing-ts.md`, stack rules `TS1`–`TS3`, destructive-command
  patterns, and React, NestJS and React Native files installed only when `package.json` lists the framework.
- A repo with both stacks gets labelled command-map rows (`lint (ts)`) and one `Gate paths (<label>)` line per stack.
  The definition-of-done gate (B1) then requires the rows of every stack whose files were edited and names each missing
  one; an `e2e` run no longer stands in for a split test row. Without the lines, either row satisfies the gate.
- `/setup` asks first which stack the repo uses (TypeScript, Python or Both), detecting from `pyproject.toml`, `requirements*.txt`, `package.json` and `tsconfig.json`, and records `Stacks: python, typescript` in `CLAUDE.md`. Only the chosen stacks' files are copied, each once. Repos set up earlier get the line inferred and inserted on a re-run. `references/stack-typescript.md` is added.
- Hooks and tests are Python. `bin/*.py` use only the standard library and run as `python3 bin/<name>.py` (Python 3.9+),
  with the same rule IDs and block messages. `tests/` is pytest (`requirements-dev.txt`), same cases as before plus
  parametrised variants. The old and new helpers were compared on a shared corpus (0 differences) and the old and new
  hooks on 706 payloads against a fixture repo (the only difference was the session briefing, which at that point
  also listed a `format` row).
- `testing-python.md` grew from 10 to 19 rules: fixture scoping and factories, mocking at the lookup seam, fakes over
  `MagicMock` and `create_autospec`, injected clock and seeded randomness, import-time side effects, GUI and
  hardware fakes, strict markers, flaky tests. `write-tests` now points at the stack testing rules.
- The default command map has a single static check, `lint`, and it is a B1 gate whenever the map holds a real
  command (`none` skips it). `typecheck` and `format` rows are optional: a repo that adds one has it enforced, as the
  hooks are generic. The opt-in `format-changed` hook does not read the map and is unchanged.
- The map parser reads `none` as "no such task" (it used to demand a command literally named `none`) and accepts a
  note after the backticked command, so `` `ruff check .` (report only) `` is no longer dropped.

**`/implement` always runs `/analyze` first.** In the evals it wrote code without running the gate. It now runs it
before the first write to code, also for a signed plan, unless the conversation already holds a PASS for the plan as
it is.

**An agent can no longer sign a plan unseen.** An edit that adds an `Approved-by:` line to a plan, and every shell or
MCP write to a plan, now asks the person, also in `/feature`'s approval step, and is refused where nobody can be asked. It asks rather than blocks so that
`/feature` can still record an approval. A script, a copy, a move or a path the hook cannot follow can still place a signature (see the README).

The session briefing now also shows runtime pin files up to two folders below the root, at most eight. No file needs to
change.

**Set-up repos with a `format` row get stricter.** The definition-of-done gate (B1) counted `lint` and `format` as one
check, so running either satisfied both. Each is now required on its own, and a formatter run that no row names no
longer counts as lint. No file needs to change.

**Repos with projects in subfolders get stricter.** The dependency guard now blocks the wrong manager when it is only
declared below the root (`yarn add` at the root of a repo whose only app uses npm), in a Python subfolder
(`cd api && poetry add`) and behind a directory flag (`yarn --cwd client add`, `poetry -C api add`). The Python side now
reads the command's folder and its parents instead of the root only, and no longer judges a command run outside the
project by the root's manager. No file needs to change.

**Quoted paths no longer slip past the path guard.** `echo x > "my dir/.env"` was not seen as a write, and in
`> "api"/.env` only `api` was checked. Quoted and escaped words are now read as one path, also after `2>`, `&>` and `>|`,
which the plan guard and the definition-of-done gate see too. No file needs to change.

**`$HOME` and `~` are read as the home folder.** A shell write to `"$HOME/elsewhere/.env"` is no longer blocked as if
it were inside the repo, and `"$HOME"/path/to/repo/.env`, which passed unchecked, is now blocked. Other variables are
not resolved: such a path is still blocked when it looks protected, and the message says to spell it out. No file needs
to change.

**The git and dependency guards block less.** They let the same print-or-search lines through. All three command
guards, the destructive one included, no longer read the message of `git commit` and `git tag` or the title and body
of `gh pr` and `gh issue`. No file needs to change.

**The destructive guard blocks less.** A line that only prints or searches, such as `grep -rn "helm push" docs/` or
`echo "run terraform apply by hand"`, is no longer blocked when nothing on it can run the text. This covers the
repo-declared patterns too. Heredocs, `python3 -c` and anything else that contains the text stay blocked, as intended
(README, "Mentioning a destructive command"). No file needs to change.

**Set-up repos get stricter.** The protected-paths guard used to read only the first two blocks of a file, so entries
`/setup` had appended below them (the Python ones) were ignored. They are now enforced. Unlabelled additions placed
after the ask-first list now ask for confirmation. No file needs to change for this.

**The destructive guard blocks more.** `publish` is now found behind options and `workspace <name>`, as in
`pnpm --filter x publish`, which passed before. A command where `publish` is the value of an option, or follows a flag
and its argument, such as `pytest -q -k publish` or `docker build -t publish .`, is blocked too. Common file commands
(`cp`, `mv`, `ln`, `rsync`, `tar`, `diff`, `chmod` and the like) are not affected.

### Known issues
- A script, a copy or move over the plan, a `git` checkout or a path the plan gate cannot follow can still place a
  signature unseen.
- An edit can remove a plan's empty signature line, and a plan created through the shell or an MCP tool is not checked
  for one.
- `/plan` does not always read its template. Only the missing signature line is caught.
- A `plan.md` that is not a ticket's, such as `docs/v2/plan.md`, is gated, and refused when new without the line.
- A plan the gate is not allowed to read, or cannot open for another reason, crashes it, and the code write goes
  through.
- `/analyze` without a path, and the session briefing, read only tickets shaped like `APP-1` from the branch name.

## 0.1.0 — 2026-10-12 ·

First release as `rln-agent`: the plugin, moved to a Python flow and simplified.

### Deleted
- **The JS/TS stack layer**: `rules/stack-js/` (backend core, NestJS / Express / Fastify, REST / GraphQL, React,
  React Native, JS tooling, JS testing), `templates/stack-js/`, and `mcp/web.json`, `mcp/mobile.json`, `mcp/backend.json`.
- **Eight stack skills**: `backend-feature`, `graphql-resolver`, `api-contract`, `db-migration`, `react-feature`,
  `react-data-layer`, `rn-screen`, `rn-verify-on-device`. 17 skills became 9.
- **All database material**: the `db-migration` skill, the non-local-database-host check (C5) and its
  `local-db-hosts.txt`, the `migrate reset` / destructive-SQL patterns, the `{{CMD_MIGRATE}}` command-map row, the
  migration path rule and the schema lines in the gate, review and PR checklists.

### Changed
- Names: plugin `rln-agent`, marketplace `rln`, repository `VolodymyrTymets/rln-agent`, hook messages prefixed
  `[rln-agent]`, protected-branch override `RLN_PROTECTED_BRANCHES`. The version restarts at 0.1.0.
- `guard-dependency-manager` now follows pip, uv, poetry or pipenv, whichever the repo declares. It blocks a different
  installer, a bare `pip install` outside a venv, `--break-system-packages`, and deleting a requirements or lock file;
  a new runtime dependency asks first. Rule IDs `js-tooling-*` became `py-tooling-*`.
- `format-changed` formats `.py` files with `ruff format`, and only when the repo declares a `[format]` section.
- The CI evidence check scans for Python suppressions (`# noqa`, `# type: ignore`, `pytest.mark.skip`, …) instead of
  JS ones. The settings template denies `twine upload`, `uv publish` and `poetry publish`.

### Added
- `rules/stack-python/` (`python-tooling`, `python-core`, `testing-python`, `CLAUDE.stack-section`),
  `templates/stack-python/` and `skills/setup-project/references/stack-python.md`.
- pip and uv fixtures in `tests/hooks.test.mjs`.

### Not changed
- The workflow (`/feature`, `/plan`, `/analyze`, `/implement`, `/review-pr`, `/fix-bug`), the four subagents and
  the other seven hooks. Hooks remain Node scripts.
