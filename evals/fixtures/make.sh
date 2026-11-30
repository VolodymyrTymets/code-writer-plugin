#!/usr/bin/env bash
# Set up one fixture repo in the current (empty) folder:  make.sh <typescript|both> [--with-plan]
# Each case's own make.sh calls this. `claude plugin eval` runs it only with --scaffold.
set -euo pipefail

fixtures="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
name="${1:?usage: make.sh <typescript|both> [--with-plan]}"
[ -d "$fixtures/$name" ] || { echo "make.sh: no fixture named $name" >&2; exit 1; }

# it writes a constitution, docs and a git identity into the current folder, so never into one that holds a project
if [ -e CLAUDE.md ] || [ -e .git ] || [ -e docs ] || [ -e package.json ]; then
  echo "make.sh: refusing to write into $(pwd), which is not empty" >&2
  exit 1
fi

cp -R "$fixtures/$name/." .
mv CLAUDE.fixture.md CLAUDE.md
if [ "${2:-}" = "--with-plan" ]; then
  mv plan.approved.md docs/features/APP-1/plan.md
else
  rm plan.approved.md
fi

# an update check would reach for the network; ran.log is the graders', not the repo's
printf 'update-notifier=false\n' > .npmrc
printf 'ran.log\n.claude/\n' > .gitignore

git init -q -b main
git config user.email fixture@example.invalid
git config user.name fixture
git add -A
git commit -qm "chore: fixture"
git switch -q -c feat/APP-1-greeting
