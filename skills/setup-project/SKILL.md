---
name: setup
description: Day-one bootstrap of the code-writer config in a repository. Greenfield runs a guided interview; brownfield derives the rules from the code that already exists; the stack is asked first and only the chosen stack layers are installed. Produces CLAUDE.md, .claude/rules, .mcp.json, docs/ and the CI checks as one PR.
argument-hint: "[greenfield|brownfield] (auto-detected if omitted)"
disable-model-invocation: true
---

# Set up a project

Run once per repository. Output: a single PR titled `chore: bootstrap agent config` — never a direct commit to a protected branch (rule A1).

## Step 0 — Detect the mode

Brownfield if there is application source code with history (`git log --oneline | wc -l` > ~20 and `src`/`apps` populated). Greenfield otherwise. Announce which mode you are in and why, then confirm with the human in one line.

## Step 1 — Read the repo (both modes, before asking anything)

The dependency manifest(s) and any workspace declaration, the lockfile, the runtime version pin, the compiler/analyser config, the lint and format config, the declared task scripts, `.github/workflows/**` or the equivalent pipeline files, container and compose files, `README.md`, the persistence schema, the app/build configuration, and any existing `CLAUDE.md`.

From this, fill as much of the command map as you can **without asking**: install, lint, test, affected tests, build, dev, e2e. Only ask about what the repo does not tell you.

## Step 1.5 — Which stack? (before anything is copied)

Ask this before the interview and before any file is copied or written. Greenfield or brownfield, the question is the same.

1. **Read an existing answer.** If `CLAUDE.md` has a `Stacks:` line, that is the answer: confirm it in one line and move on. If it has **no `Stacks:` line** but already holds a stack section from an earlier `/setup`, infer the stack from the evidence (an S1 bullet citing `.claude/rules/python-tooling.md` or a TS1 bullet citing `.claude/rules/ts-tooling.md`, or that file present in `.claude/rules/`), ask the human to confirm, insert the line directly above `Dependency manager:` in step 4, and never append the section again.
2. **Detect.** Look at the repo root and two levels down (`apps/*`, `packages/*`), skipping `node_modules`, `.venv` and `venv`. `pyproject.toml` or `requirements*.txt` suggests Python. `package.json` or `tsconfig.json` suggests TypeScript. Both together suggests Both. Nothing found (an empty greenfield repo) means no suggestion.
3. **Ask** with `AskUserQuestion`: TypeScript, Python or Both, with the detected option first. The user's answer wins over detection. Any other stack (Go, Rust...) is answered through "Other" and recorded as `Stacks: none`; the PR then names which stack rules the repo will need and who writes them.
4. **Hold the answer**; step 4.1 writes it as `{{STACKS}}` into the `Stacks:` line of `CLAUDE.md` (format: see CONTRIBUTING.md). Once it exists, step 4.5, the interview and every later re-run read this line and nothing else. Do not create a stub `CLAUDE.md` early.

Re-run with a changed answer (or the same one): install only the stacks that are in the line but not yet installed, and skip a stack that is already installed (its section is in `CLAUDE.md` and its files are in `.claude/rules/`). For a stack that was dropped, list its files and delete nothing. A repo with two stacks and no `Gate paths` lines gets them added (step 4.5), even when both stacks are already installed.

## Step 2 — Greenfield: the interview

Follow @references/interview.md. Rules: batch questions, never ask what step 1 already answered, and keep the whole interview under ~15 minutes of the human's time. `docs/BUSINESS_MODEL.md` goals and non-negotiables are **required** output — an unranked goal list gives the agent no way to break a tie later.

## Step 3 — Brownfield: convention discovery

Follow @references/brownfield-discovery.md. The principle: **the constitution is derived from the code that already exists**, not from generic preferences. Read 5–10 representative files per area, surface conventions that are *unusual, opinionated, tribal or consistent*, ask why for each, draft each as a candidate rule, and let the developer confirm / edit / skip one by one. Never silently import a convention you merely inferred.

## Step 4 — Write the config

1. `CLAUDE.md` from the plugin's `rules/core/CLAUDE.template.md`, every `{{PLACEHOLDER}}` filled. Confirmed brownfield conventions go under the project-specific section at the bottom. **Check the line count — if over 200, move depth into `.claude/rules/`.**
2. `.claude/rules/` — `testing.md` and `protected-paths.md` from `rules/core/`, with the repo's real protected paths added under a `### Never write` or `### Ask first` heading (dependency directories, build output, generated clients, platform build folders). The core list holds no lockfile or build-output globs, so with `Stacks: none` add this repo's here. Stack rule files come from the chosen stacks' `rules/stack-<name>/` folders in step 4.5 — **only the chosen stacks**, never a stack "just in case".
3. `.claude/settings.json` from `templates/settings.project.json` — `enabledPlugins` set, the repo's real commands in `allow` and `ask`. The whole `permissions` block is a **starter this repo then owns**: permissions cannot live in a plugin at all (only `agent` and `subagentStatusLine` apply from one; every other key is read and silently discarded), so nothing upstream updates any of it later. `allow` and `ask` fill mechanically from the command map, and a gap there shows up at once as extra prompts. `permissions.deny` is where a gap stays invisible: a missing rule changes nothing anyone sees, and for reads of secrets no hook covers the same ground, so a repo without it has no deny layer whatsoever. That is why it takes judgement rather than substitution — adapt it in both directions, neither is optional:
   - **Add** what the plugin cannot know about. Hunt for: infrastructure state that stores secrets in the clear (`*.tfstate`, `*.tfvars`), registry and cluster credentials (`.npmrc`, `.netrc`, `kubeconfig`, `*.ovpn`), framework secret stores (a Rails `master.key` and `credentials.yml.enc`, a `.pypirc`), and irreversible publish verbs (`cargo publish`, `gem push`, `helm push`, `flyctl deploy`). The chosen stacks' own package publish verbs need no hunting: step 4.5 merges them from each stack's `permissions-deny.json`.
   - **Remove or carve out** what over-blocks *this* repo — after seeing it block, not by guessing. The patterns match by extension and substring, so `*credentials*.json` catches a test fixture and `*.key` catches an i18n bundle; a `Read` deny also blocks writes, so the agent can neither read nor create the file. Either drop the entry or carve the file out with a `!` negation placed **below** the rule it carves from.

   Keep the `.env` values, the key material and the merge/publish rules unless the PR says why not — those are the ones the constitution's A4 and A6 depend on. If the repo already has `.claude/settings.json`, merge into it rather than overwrite it.
4. `.mcp.json` (repo root - Claude Code does not read `.claude/.mcp.json`) from `mcp/base.json`. Secrets as `${ENV_VAR}` only, never inline.
5. `docs/` from `templates/`: `ARCHITECTURE.md`, `BUSINESS_MODEL.md`, `DOMAIN_GLOSSARY.md`, `AGENT_TOOLING.md`, `RUNBOOK.md`, `decisions/` (+ the ADR template), `features/`.
6. `.github/PULL_REQUEST_TEMPLATE.md` and `.github/workflows/agent-checks.yml` from `templates/github/`.
7. `.claude/rules/destructive-commands.txt` from `templates/` — add this repo's own irreversible commands (device copies, publishes, cache wipes) so the guard blocks them by name. Stacks add their own `destructive-commands.<stack>.txt` in step 4.5.
8. `.gitignore`: add `.claude/settings.local.json` and `.claude/.state/`.

### Placeholders in the core template

| Placeholder | Value comes from |
|-------------|------------------|
| `{{PROJECT_NAME}}` | the repo / product name |
| `{{PROTECTED_BRANCHES}}` | the repo's real protected branches (ask, then verify against branch protection) |
| `{{CMD_INSTALL}}`, `{{CMD_LINT}}`, `{{CMD_TEST}}`, `{{CMD_TEST_AFFECTED}}`, `{{CMD_BUILD}}`, `{{CMD_DEV}}`, `{{CMD_E2E}}` | the declared task scripts, **each one actually run once** to confirm it works. Use `none` where the repo genuinely has no such task — never invent a command |
| `{{STACKS}}` | the stack answer from step 1.5, written as `python`, `typescript`, `python, typescript` or `none`. Plain text, no bold, no backticks |
| `{{DEPENDENCY_MANAGER}}` | the manifest's declared manager |
| `{{RUNTIME_VERSION_FILE}}`, `{{RUNTIME_VERSION}}` | the version pin file the repo uses, and the version in it |
| `{{I18N_NOTE}}` | `""` if the repo has no i18n, otherwise one clause naming the key convention |

Any placeholder left unfilled is a bug: the agent will read it literally. `grep -r '{{' CLAUDE.md .claude/` must come back empty (step 6).

## Step 4.5 — The stack layers

For each stack in the `Stacks:` line, follow its reference: @references/stack-python.md or @references/stack-typescript.md. Each reference ends with an `## Export manifest`; copy exactly those files, each one once per repo (an already-installed stack is skipped, see step 1.5), and no file of a stack that was not chosen. `Stacks: none` skips this step.

In a repo with two stacks, `{{DEPENDENCY_MANAGER}}` and `{{RUNTIME_VERSION*}}` hold one entry per stack, labelled (`uv (py), pnpm (ts)`), so T3 allows each stack's own manager and not a second one for the same stack. `{{CMD_INSTALL}}` and the other `{{CMD_*}}` rows hold the first stack's command only, one command per cell; the second stack's goes in its own labelled row, below.

**Command map with two stacks.** The hooks key rows by task name, so a repeated name silently replaces the earlier row. When both stacks have a task, the first keeps the plain name and the second gets a label: `install (ts)`, `lint (ts)`, `unit tests (ts)`, `affected tests (ts)`, `build (ts)` (or `(py)` when Python comes second). Never label with the full stack name: it contains `types`, which the hooks read as a type check. A check only one stack has (`typecheck`, `format`) carries that stack's label too, `typecheck (ts)` or `format (py)`: a plain row is demanded of every stack, so a plain `typecheck` would send a change in the other stack to it. A re-run that adds a second stack relabels such a plain row of the first. Such a row has no plain row behind it, so it is also asked for when a file outside every stack's globs is named like its stack's files: narrow the folders, and keep the file pattern at the end of each glob. Where files of that name outside the folders belong to something else (a script served by the other app, a tooling-only manifest at the root), drop the pattern or add a `!` exception such as `!api/**/*.js`. Do not join two commands with `&&`: the hooks never record a joined command. Then write one `Gate paths` line per stack directly under the table, `py` and `ts`, taken from each stack reference and narrowed to the folders that hold that stack's code where the layout allows. With these lines the definition-of-done gate requires the rows of every stack whose files were edited; a stack with no row of its own for a task is held to the plain row. Without the lines either row of a pair satisfies the gate, and a labelled row with no pair is never asked for, so always write them.

Each stack installs its own `protected-paths.<stack>.md` and `destructive-commands.<stack>.txt`; never append a stack's entries to `protected-paths.md` or `destructive-commands.txt`. A repo set up before these per-stack files keeps its appended block: the hooks still read it.

Python: detect the tooling as in @references/stack-python.md, install the manifest's rule files (merged with any the repo already has, never overwritten), append the filled stack section, install `protected-paths.python.md` and `destructive-commands.python.txt`, and merge the stack's `permissions-deny.json` into `.claude/settings.json`.

TypeScript: the same steps as in @references/stack-typescript.md, with `protected-paths.typescript.md`, `destructive-commands.typescript.txt` and its `permissions-deny.json`.

## Step 5 — Seed the knowledge layer

Do not leave templates empty — an empty doc is worse than none, because the agent will trust it.

- `ARCHITECTURE.md`: fill from what you actually read — the real workspace layout, where data truth lives, the API contract location, environments, the two or three key flows.
- `BUSINESS_MODEL.md`: from the interview (greenfield) or from the human in three questions (brownfield): what is the product, the top three ranked goals, the non-negotiables.
- `DOMAIN_GLOSSARY.md`: extract the domain nouns already in the code (entity/model names, route segments) and ask the human to confirm each meaning and its client-facing word.
- `decisions/`: record decisions **already made** in the repo as ADRs (persistence layer, state management, auth approach, repo tooling) — brownfield usually yields three to six.

## Step 6 — Verify the setup itself

- Every `{{PLACEHOLDER}}` gone: `grep -r '{{' CLAUDE.md .claude/ docs/` returns nothing.
- Every command in the command map actually runs (run them).
- `CLAUDE.md` under 200 lines.
- Measure what every session will now load, and keep the output for step 7: `python3 "${CLAUDE_PLUGIN_ROOT}/bin/context-cost.py" .`. It lists `CLAUDE.md`, the files it imports and the rule files without `paths:`. It reports, it does not pass or fail.
- The hooks fire: try a write to a protected path and confirm it is blocked; confirm the definition-of-done gate can read the command map (it quotes your commands back when it blocks).
- The deny list is live, not merely written. The check that counts is behavioural: reading a `.env` in this repo must be refused, and reading `.env.example` must still work. Then run `claude doctor`: under **Invalid settings** it names any rule Claude Code rejected, with the file, the key and the reason. It does not print the rules that were accepted, and it does not catch every bad one (a deny rule naming a tool that does not exist was not reported), so treat it as a way to find a broken rule, never as proof that the rest are in force.
- Every entry of each chosen stack's `permissions-deny.json` is in `permissions.deny` of `.claude/settings.json`.
- MCP servers connect (`/mcp`). `context7` needs `npx` and `serena` needs `uvx`: if either is not on `PATH`, say so in step 7. A first Serena start downloads it and can time out, so reconnect once before reporting a failure.

## Step 7 — Hand over

Open the PR with the step 6 line counts (per file and total) in its body. Write that body from `.github/PULL_REQUEST_TEMPLATE.md`, with the real output of the commands you ran under `### Verification` and the gaps under `### Not verified`: the `evidence-check` job this PR installs fails it otherwise. Then tell the human: those counts and what they are (lines every session pays for), what was created, which conventions were adopted (brownfield), what still needs their input, and the workflow to use from now on (`/plan` → `/analyze` → `/implement` → `/review-pr`; the draft PR is the last stage of `/implement`). Walk the rest of the team through it — there is no onboarding command yet.

## Definition of done
- [ ] Mode detected and confirmed
- [ ] Stack asked before any file was copied; the `Stacks:` line is in `CLAUDE.md`
- [ ] Command map filled and every command verified to run
- [ ] `CLAUDE.md` complete, under 200 lines, no placeholders
- [ ] Rule files, settings, `.mcp.json`, `destructive-commands.txt`, `docs/`, PR template, CI check in place
- [ ] `permissions.deny` present in `.claude/settings.json`, adapted to this repo in both directions, and observed to block a `.env` read while blocking nothing legitimate — no other layer carries it
- [ ] Stack layers: only the chosen stacks' manifests installed, once each (merged with the repo's own), stack sections appended, `CLAUDE.md` still under 200 lines
- [ ] Every command in the map verified to run (or marked `none`)
- [ ] Always-loaded line counts reported to the human and in the PR body
- [ ] Knowledge docs actually filled, not left as templates
- [ ] Existing decisions captured as ADRs (brownfield)
- [ ] One PR opened, nothing committed to a protected branch
