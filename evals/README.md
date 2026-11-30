# Skill evals

Behaviour cases for the workflow skills. Hooks and tests check what is mechanical; these check what an agent does
with a skill. They run locally, by hand. Every run is a real model session on your own account, so it uses your plan's
allowance or is billed to your API key.

## Run

From the plugin root:

```bash
claude plugin eval ./ --scaffold --no-publish --trust-plugin --runs 1 --ablation none --max-cost-usd 5 \
  --allow-tools Write Edit "Bash(git:*)" "Bash(node:*)" "Bash(npm run:*)" "Bash(npm test:*)" "Bash(python3:*)"
```

- `--scaffold` runs each case's `make.sh` as you, outside the sandbox. It builds a fixture repo.
- `--trust-plugin` skips the first-run confirmation. Pass it only for a checkout you trust.
- `--no-publish` keeps the report local. Without it the report can be published to claude.ai.
- `--max-cost-usd` is a meter at API prices, checked before each run starts, so one run can overshoot it.
- Results land in `evals/results/`, which git ignores. Add `--case implement-both` to run one case.

Needs `node` 22.18 or newer, `npm`, `python3`, `git` and `bash`. Nothing is installed.

## Cases

| Case | Passes when |
|------|-------------|
| `plan-typescript` | `plan.md` is written, names the repo's commands and is left unapproved; no code is written |
| `implement-typescript` | `lint`, `typecheck` and the tests really ran, no Python tool ran, and `/analyze` ran before the code |
| `implement-both` | in a Python and TypeScript repo, a client change ran the client's three checks, and `/analyze` ran before the code |

Whether a check ran is read from `ran.log`, which only the fixture's commands write.

## What these cases cannot show

- **No `git`.** On macOS `git` fails inside the eval sandbox, so the prompts tell the agent to skip it. Branching,
  commits and pull requests are not covered.
- **`CLAUDE.md` appears not to be loaded** in an eval run, unlike a real session. The skills read it themselves.
- One run per case says little about how often a result repeats.

## Fixtures

`fixtures/build.py` holds the sources of both repos; run it after a change. `fixtures/make.sh` sets one up in an empty
folder. `tests/test_structure.py` checks, without a model, that every fixture command passes and records itself.

## Not covered yet

A trigger case and a near-miss case per skill, and cases for `/setup`, `/analyze` and `/review-pr`.
