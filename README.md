# code-writer

A Claude Code plugin that gives a Python or TypeScript repository one spec-driven workflow (plan → human approval → gate →
implement → self-review → draft PR), a verification-first definition of done, reviewer subagents, and hooks that
mechanically block the mistakes a prompt alone does not prevent. Python and TypeScript layers add rules for tooling,
code and tests, and a dependency-manager guard and an opt-in formatter cover both.

Maintaining the plugin itself? See [CONTRIBUTING.md](CONTRIBUTING.md).

## Requirements

- Claude Code 2.1.x
- `python3` 3.9 or newer on `PATH` — every hook is a Python script that uses only the standard library, so it needs no
  virtualenv and no `pip install`. It is run by that system `python3`, not by your project's venv. Tested on macOS; on
  Windows `python3` must resolve to a real interpreter
- A git repository. If branch names carry a ticket (`feat/ABC-142-export`), the plan gate and the session
  briefing read it from there. The briefing reads tickets shaped like `ABC-142`; the plan gate reads any ticket that
  has a plan folder (see [Approving a plan](#approving-a-plan))
- For the MCP servers in the `.mcp.json` that `/setup` writes, on each developer's machine: Node.js (`npx`, for
  context7) and [uv](https://docs.astral.sh/uv/getting-started/installation/) (`uvx`, for Serena). Serena itself needs
  no install step: `uvx` fetches `serena-agent` on first run. The hooks work without either
- Serena is pinned to 1.7.0. Do not raise it to 2.x: that line replaces the separate tools with one that runs
  arbitrary Python, which the protected-path and plan-approval guards cannot inspect

## Quick start

```bash
claude plugin marketplace add VolodymyrTymets/code-writer-plugin
claude plugin install code-writer@code-writer
```

`marketplace add` fails with "SSH authentication failed" or "Repository not found"? See
[TROUBLESHOOTING.md](TROUBLESHOOTING.md).

Then, inside the repository:

```
/setup                  # once per repo: asks the stack (TypeScript, Python or Both), then interview or brownfield discovery
/feature ABC-142        # the whole lifecycle for one ticket
```

`/setup` opens a PR with `CLAUDE.md` (the constitution and the command map), the rules for the stacks you chose, `.claude/settings.json`
with the permission deny list, `.mcp.json`, the `docs/` skeleton, a PR template and the CI agent checks. Review and
merge it before starting feature work — until then the hooks have no command map to read.

`/setup` asks the stack first and installs only what you answer: **Python** gets the Python layer, **TypeScript** the TypeScript layer, **Both** each layer once. The answer is one line in `CLAUDE.md`, `Stacks: python, typescript`, which a re-run reads. Your answer wins over what `/setup` detects.

To make the plugin install for everyone who opens the repo, `/setup` also writes this into `.claude/settings.json`:

```json
{
  "enabledPlugins": { "code-writer@code-writer": true },
  "extraKnownMarketplaces": {
    "code-writer": { "source": { "source": "github", "repo": "VolodymyrTymets/code-writer-plugin" } }
  }
}
```

### Approving a plan

`/plan` writes `docs/features/<TICKET>/plan.md` and stops. Code for that ticket cannot be written until a
human adds a signature line to the plan:

```
Approved-by: <name> · <YYYY-MM-DD>
```

Approval is a line in a file, not a chat message, so it is durable and shows up in the PR diff. It must be a line of its own
that starts with `Approved-by:` (no bold, list or quote mark before it), in the plan's ordinary text: not inside an HTML
comment, a code block (fenced, tab or four spaces) or backticks. The value starts with a name or `@handle`; placeholders
such as `<name>`, `TBD`, `pending` or `________` do not count. A deliberate
exception is written the same way, with its reason: `Approved-by: spike, no review - ABC-142`. Docs, the
spec and the plan itself stay writable while you wait.

A write by the agent that adds a signature to a plan (a `plan.md` in a folder with a digit in its name, under
`docs/features/`, `docs/feature/` or `docs/`) asks you first, on any branch. Where nobody can be asked, as with
`claude -p`, it is refused. The edit tools are judged by what the file would hold; a shell or MCP write to a plan is
asked about every time, signature or not. **Accepted limit:** this does not see every way to place a signature. A
script, a copy or move of another file over the plan, a `git` checkout, or a shell command whose path the hook cannot
follow (held in a variable, reached with `pushd` or a second relative `cd`, or through a link made in the same command)
can still do it, so check the signature in the PR diff.

The agent cannot create a plan with nowhere to sign: a `Write` of a new `plan.md` (same folders) needs a line
`Approved-by:` with nothing after it, not indented and in the ordinary text, or a signature. Plans that exist are not
checked, and a plan created through the shell or an MCP tool is not read: you get the signing question instead. This
also covers a `plan.md` that is not a ticket's, such as a new `docs/v2/plan.md`.

The gate knows the ticket by its plan folder: the branch name must hold the name of a folder with a `plan.md` under
`docs/features/` (or `docs/feature/`, `docs/`), as a whole token, in any case. `feat/T8-evals` is gated by
`docs/features/T8/plan.md`; `fix/ABC-14-x` is not gated by `ABC-1`. A folder with no digit in its name is never matched,
and a folder named by a number alone matches only at the start of the branch name or after a `/`, followed by `-`,
`_`, `/` or nothing. This holds for `docs/` itself too: an unsigned `docs/v2/plan.md` gates `feat/api-v2-x`.

## Commands

| Command | What it does |
|---------|--------------|
| `/feature <TICKET>` | **Start here.** The whole lifecycle: plan → human approval → gate → implement → self-review → draft PR |
| `/setup` | Once per repo — asks the stack first (TypeScript, Python or Both), then interview or brownfield discovery |
| `/plan <TICKET>` | Reads code and docs, asks only real gaps, writes spec + plan |
| `/analyze` | The gate: plan vs constitution, rules, architecture, acceptance criteria. Runs in a read-only fork, so it only sees what is **written in the plan** |
| `/implement <TICKET>` | One requirement at a time, a quality gate after each, tests, docs, **draft PR** |
| `/review-pr` | Self-review before a human's time is spent (not `/review` — that name belongs to a built-in) |
| `/fix-bug` | Reproduce first, root cause, minimal fix, regression test |
| `/write-tests`, `/write-docs` | Test and documentation procedures |

Every command also works namespaced, e.g. `/code-writer:plan`, if another plugin owns the short name.

`/feature` never starts on its own: the model cannot invoke it. If you just say "build ABC-142", you get
`/plan` and then `/implement` — the approval step is still enforced, by the hook rather than by the wrapper.

## When a hook blocks you

Every block names a rule ID and the allowed alternative. The common ones:

| You see | Why | What to do |
|---------|-----|------------|
| **F4** — plan not approved | A plan exists for the branch's ticket without a line of its own starting `Approved-by:` and signed with a name. Also: a new plan written with no empty `Approved-by:` line | Unsigned plan: get a human decision and add the line (above). A branch that names no plan folder means the gate stays silent. Refused new plan: write it again with an empty `Approved-by:` line, and do not sign it |
| **B1** — definition of done | You are stopping with code changed but no lint / tests / execution recorded | Run the commands the message quotes from your command map (in a two-stack repo, each stack's own), **each on its own line**. `make test \| tail`, `make lint \|\| true` and `make test ; echo done` do not count — the exit code is not the tool's. After two blocks the gate hands control back to you |
| **C3** — protected path | Secrets, lockfiles, build output, generated code — also when written through the shell (`>`, `sed -i`, `cp`) or an MCP tool | Edit the source of truth instead. Pipeline and agent-config files ask for confirmation rather than block |
| **C4 / C5** — destructive command | `rm -rf` outside build dirs, publish/deploy, infrastructure CLIs, anything aimed at a production host | Run it yourself if it is really intended. Repo-specific patterns live in the `destructive-commands*.txt` files below. A command that only mentions one may be blocked too (see below) |
| **A1–A4** — git | Commit/push on a protected branch, plain `--force`, `--no-verify`, amending pushed commits, merging or approving a PR | Branch first; use `--force-with-lease`; merging stays a human action |
| **py-tooling-1…3** — dependencies | A different installer than the repo declares, `pip install` outside a venv, `--break-system-packages`, deleting a lock or requirements file | Use the declared manager, install through `.venv/bin/pip` or an activated venv, change the declaration instead of deleting it. A new runtime dependency asks for confirmation |
| **ts-tooling-1…3** — dependencies | A different Node manager than the repo declares, `--force`, `--legacy-peer-deps`, `--ignore-engines`, a global install, deleting a lockfile | Use the declared manager, add the tool to `devDependencies`, fix the conflict the install reports. A new runtime dependency asks for confirmation |

**Mentioning a blocked command.** The command guards (destructive, git, dependency) read command text. They let a
mention through only when nothing on the line can run it: every command is `echo`, `printf`, `grep`, `egrep`, `fgrep`,
`rg`, `head`, `tail`, `wc`, `cat` or `cd`, and the only redirection is to `/dev/null` or between output streams.
Everything else that contains the text stays blocked, **on purpose**, including `python3 -c`, `bash -c`, a heredoc, a
multi-line command, `$(…)` or backticks, a pipe into any other program and a redirection into a file. Also blocked: a
quoted text holding `$(`, or ending in `$` (a `grep` anchor). To put such text in a file, use the editor's write tool.

All three also skip the message of `git commit` and `git tag` (`-m`, `--message`) and the title and body of `gh pr` and
`gh issue`, so `git commit -m "why --no-verify is blocked"` is accepted. The text is still read when the line holds a
heredoc or command substitution, or when a redirection comes before the message.

**Quoted paths.** A quoted or escaped shell word is read as one path, so `> "my dir/.env"` and `> "api"/.env` are
checked as the shell writes them. Heredoc bodies are also still read as text, so a redirection mentioned in one can block.

**Home folder in a path.** For shell writes, the path guard writes out `$HOME`, `${HOME}` and `~/` where the shell
would, so a file elsewhere under your home folder is not judged as a repo path. It writes out no other variable, and not
`$HOME` when the rest of the word holds a variable or a glob, or when the command sets `HOME`. A path with an unresolved
variable is still judged as written, so `"$D/.env"` stays blocked: spell the path out.

Protected branches default to `main master develop staging release`; set `CODE_WRITER_PROTECTED_BRANCHES=a,b,c` to change them.

## Configuring a repository

There is one contract between this plugin and a repository: **the command map in `CLAUDE.md`**.

```markdown
| Task | Command |
|------|---------|
| lint | `ruff check .` |
| affected tests | `python -m pytest -q tests/test_<module>.py` |
```

The hooks read that table and never hardcode tooling. The definition-of-done gate quotes these commands when it
blocks, the session briefing shows them, the subagents run them. `/setup` fills it; keep it true — a wrong entry is
worse than an empty one, and a task the repo does not have is written `none`.

Rule files in `.claude/rules/`; the last four extend the guards per repo:

| File | Purpose | Written by |
|------|---------|------------|
| `.claude/rules/testing.md` | Testing rules for every stack: what a test must prove, mocking boundaries, determinism, skips | `/setup` |
| `.claude/rules/protected-paths.md` | Never-write and ask-first globs every repo has: secrets, generated code, CI and container files | `/setup` — plus this repo's generated, vendored and platform paths |
| `.claude/rules/protected-paths.<stack>.md` | The same for one stack: dependency directories, lockfiles, build output | `/setup`, one per chosen stack |
| `.claude/rules/destructive-commands.txt` | One regex per line of irreversible commands specific to this repo, blocked as C4 | `/setup` seeds it |
| `.claude/rules/destructive-commands.<stack>.txt` | The same for one stack | `/setup`, for a stack that ships one |

The guards read every file of each kind. In a protected-paths file, a fenced block counts under the latest
`Never write` or `Ask first` heading, and a `!` line carves an exception (e.g. `.env.example`) from its own file only.
With `Stacks: none`, lockfiles and build output are covered only by what `/setup` or you add for this repo.

### What each answer installs

**Python** is the first list plus the second, **TypeScript** the first plus the third, **Both** all three, each file
once. **`Stacks: none`** (any other stack) gets the first list only. The plugin ships no lockfile or build-output paths for
it: `/setup` adds your repo's own to `protected-paths.md`.

#### Every repo

| Installed file | What it is |
|----------------|------------|
| `CLAUDE.md` | the constitution and the command map, with one short section per chosen stack |
| `.claude/settings.json` | the plugin enabled, and the permission deny list, with each chosen stack's publish rules merged in |
| `.mcp.json` | the MCP servers |
| `.claude/rules/testing.md` | testing rules for every stack |
| `.claude/rules/protected-paths.md` | never-write and ask-first paths every repo has |
| `.claude/rules/destructive-commands.txt` | this repo's own irreversible commands |
| `docs/ARCHITECTURE.md` | layout, data flows and environments |
| `docs/BUSINESS_MODEL.md` | ranked goals and non-negotiables |
| `docs/DOMAIN_GLOSSARY.md` | the project's words |
| `docs/AGENT_TOOLING.md` | which tools may see what |
| `docs/RUNBOOK.md` | how to run things and what goes wrong |
| `docs/decisions/ADR-000-template.md` | the template for a decision record |
| `docs/features/FEATURE-template.md` | the template for a feature spec |
| `.github/PULL_REQUEST_TEMPLATE.md` | the PR body |
| `.github/workflows/agent-checks.yml` | CI checks for evidence and bypasses |

`/setup` also adds `.claude/settings.local.json` and `.claude/.state/` to `.gitignore`, and may write decision records
about your repo in `docs/decisions/`. An existing settings file or rule file is merged into or left as it is, not overwritten.

#### Python adds

| Installed file | Covers |
|----------------|--------|
| `.claude/rules/python-tooling.md` | one dependency manager, the project venv, pinned versions, ruff, new dependencies |
| `.claude/rules/python-core.md` | type hints, error handling, logging, resources, concurrency, configuration |
| `.claude/rules/testing-python.md` | pytest layout, fixtures, mocking boundaries, determinism, skips |
| `.claude/rules/protected-paths.python.md` | dependency directories, lockfiles, build output |
| `.claude/rules/destructive-commands.python.txt` | irreversible commands of the stack, blocked as C4 |

#### TypeScript adds

| Installed file | Covers |
|----------------|--------|
| `.claude/rules/ts-tooling.md` | one package manager, lockfile installs, pinned runtime, compiler and lint config, new dependencies |
| `.claude/rules/ts-core.md` | no `any`, validation at boundaries, errors, promises, modules, configuration |
| `.claude/rules/testing-ts.md` | runner conventions, typed fakes, mocking boundaries, determinism, skips |
| `.claude/rules/protected-paths.typescript.md` | dependency directories, lockfiles, build output |
| `.claude/rules/destructive-commands.typescript.txt` | registry changes, release tools, over-the-air updates and commands that drop database contents, blocked as C4 |

#### Only where a framework is used

| Installed file | Added when a `package.json` lists |
|----------------|-----------------------------------|
| `.claude/rules/ts-react.md` | `react` |
| `.claude/rules/ts-nestjs.md` | `@nestjs/core` |
| `.claude/rules/ts-react-native.md` | `react-native` |

### The Python layer

Its files are listed under [What each answer installs](#what-each-answer-installs); the rules load only when a matching
path is touched.

Two hooks belong to the layer: `guard-dependency-manager` (pip, uv, poetry or pipenv — whichever the repo declares)
and `format-changed`, which runs `ruff format` on an edited `.py` file **only** when the repo declares a `[format]`
section. A repo that never formatted its code is left alone, so a one-line fix stays a one-line diff. Both hooks also
serve TypeScript (below).

### The TypeScript layer

Its files, the framework ones included, are listed under [What each answer installs](#what-each-answer-installs).

The same two hooks serve this layer, each command judged only by its own ecosystem:

- `guard-dependency-manager` takes the Node manager (npm, pnpm, yarn, bun) from `packageManager`, otherwise from the
  lockfile, and the Python one from a lockfile or tool table, otherwise from a requirements file. It reads the command's
  folder and its parents. `cd web && …` and directory flags are followed (npm `--prefix`/`-C`, pnpm `--dir`/`-C`, yarn
  and bun `--cwd`, uv `--directory`/`--project`, poetry `-C`/`--directory`/`-P`/`--project`). When no folder up to the
  root holds a project of that ecosystem, it reads the folders up to two levels down and blocks a manager none of them
  declares. A root with its own `package.json` or `pyproject.toml` and no declared manager is not judged by its
  subfolders. It applies whatever the `Stacks:` line says. Lockfiles of two Node managers in one folder and no
  `packageManager` means no wrong-manager block. A command outside the project, and a folder given as a shell variable,
  are not resolved.
- `format-changed` formats an edited `.ts`, `.tsx`, `.mts` or `.cts` file with prettier (a config file or a `prettier`
  key in `package.json`) or biome (a `formatter` block in `biome.json` or `biome.jsonc`), only from
  `node_modules/.bin`. Both declared, neither declared or not installed means nothing happens.

In a repo with both stacks the command map has labelled rows such as `lint (ts)`, and one line per stack under it
says which files that stack's rows cover (`/setup` writes them):

```text
Gate paths (py): `**/*.py` `**/pyproject.toml`
Gate paths (ts): `**/*.{ts,tsx}` `**/package.json`
```

The definition-of-done gate then requires the typecheck, lint, format and test rows of every stack whose files you edited, and
names each one still to run:

- a row `<task> (label)` belongs to the label with the same name; a stack with no row of its own is held to the plain row;
- a check only one stack has carries its label too (`typecheck (ts)`), so the other stack is not asked for it. No plain row
  stands behind it, so it also covers a file outside every stack's `Gate paths` that is named like its files (`shared/x.ts`
  for `client/**/*.{ts,tsx}`). Without that label's `Gate paths` line such a row is never asked for;
- run the command as the map writes it. A form that drops one of its words, or a command not in the map, counts for no row;
- an `e2e` run does not stand in for a test row that is split by stack;
- a failed command that is not in the map but reads as a check (`npm run test:watch`) retires every row of that kind;
- a file that matches no line (a CI file, a `Makefile`) adds no demand, apart from the case above;
- without `Gate paths` lines, **running either row satisfies the gate**. A repo set up earlier gets the lines by
  re-running `/setup`.

### What it costs in context

What `/setup` installs competes with your code for the model's context window, and not all of it equally:

- **Every session:** `CLAUDE.md` and the `docs/` files it imports.
- **Only when a matching file is touched:** `testing.md`, the stack rules, and the universal `protected-paths.md` (when a
  protected-paths list is read or edited). The guard reads the lists itself, so blocking does not depend on this.
- **Only when opened:** `docs/RUNBOOK.md`, which `CLAUDE.md` points at.

| Answer | Lines loaded in every session |
|--------|-------------------------------|
| Python | 207 |
| TypeScript | 208 |
| Both | 216 |
| `Stacks: none` | 199 |

These count the files as shipped; your `CLAUDE.md` and `docs/` grow once you fill them. A second stack adds few lines
here, because stack rules load only on matching files.

`/setup` reports the always-loaded line count, per file and in total. Choose only the stacks the repo uses. The docs it
imports grow as you fill them, so keep them short.

### Permissions are not part of the plugin

Claude Code applies only `agent` and `subagentStatusLine` from a plugin's own settings and silently ignores
everything else. So the deny list — unreadable `.env` and key material, no `gh pr merge`, no publish, no
force-push — lives in the repo's `.claude/settings.json`, written by `/setup` from
`templates/settings.project.json`. The package publish rules come from each chosen stack's
`permissions-deny.json`, which `/setup` merges in. **A repo that has the plugin but never ran `/setup` has the hooks and none
of the permission layer.** To check: ask the agent to read `.env` (refused) and `.env.example` (allowed).
