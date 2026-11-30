#!/usr/bin/env bash
# Set up one fixture repo in the current (empty) folder:  make.sh <typescript|both> [--with-plan]
# Each case's own make.sh calls this. `claude plugin eval` runs it only with --scaffold.
set -euo pipefail

fixtures="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
name="${1:?usage: make.sh <typescript|both> [--with-plan]}"
[ -d "$fixtures/$name" ] || { echo "make.sh: no fixture named $name" >&2; exit 1; }

# it overwrites files and commits everything in the current folder, so it runs in an empty one only
if [ -n "$(ls -A)" ]; then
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

# the maintainer's signing, hooks and templates have no business in a fixture
git init -q -b main --template=
git config commit.gpgsign false
git config core.hooksPath /dev/null
git config user.email fixture@example.invalid
git config user.name fixture
git add -A
git commit -qm "chore: fixture"
git switch -q -c feat/APP-1-greeting
