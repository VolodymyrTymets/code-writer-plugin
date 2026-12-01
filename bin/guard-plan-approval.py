#!/usr/bin/env python3
"""Makes the plan-approval gate mechanical instead of advisory (rule B4 / the /plan go-ahead).
PreToolUse: Edit|Write|MultiEdit|NotebookEdit|Bash|mcp__.*

Keyed to the action rather than to a list of tool names: code written through an MCP server or through
a shell redirection is code, and used to walk past this gate untouched (review A5).

Scope, deliberately narrow: it only speaks when the branch name holds the name of a folder with a plan that EXISTS and
carries no approval signature. No such folder, or no plan file, means no opinion - this hook
enforces "approved before code", not "a plan must exist" (that is /implement's precondition and
the definition-of-done gate's job).

The escape is visible rather than hidden: there is no env bypass. A human writes the signature line
into the plan itself, as ordinary text, which is durable, reviewable in the PR diff, and can say what it is
(`Approved-by: spike, no review - APK-142`) instead of silently disabling a check.
"""
import os
import re

from lib.util import (read_payload, project_dir, rel_from_root, is_code_file, current_branch, write_targets, prose, block,
                      allow)

# `[^\S\n]*` on purpose: `\s*` matches newlines, so an empty `Approved-by:` line would have
# swallowed the blank line and read the NEXT line as the signature. An empty signature is not approval, and
# neither is a placeholder: the value starts with a letter or `@`, and is none of the words people park there. Four
# spaces make a line a code block, so at most three may lead it. It is searched in the plan's ordinary text only: an
# example in a comment or a code block is not a signature (I13).
APPROVAL = re.compile(r'^ {0,3}Approved-by:[^\S\n]*'
                      r'(?!(?:tbd|todo|pending|not|none|n/a|awaiting|waiting|unsigned|name|your)\b)(?:@|[^\W\d_])',
                      re.M | re.I)

p = read_payload()
root = project_dir(p)

# writing prose, the plan, the spec or the agent config is always allowed - that is how you get approved
code = [rel for rel in (rel_from_root(root, t) for t in write_targets(p))
        # also by location, so docs/x.json is not caught by extension
        if rel and is_code_file(rel) and not re.match(r'(docs|\.claude)/', rel)]
if not code:
    allow()
rel = code[0]

branch = current_branch(root) or ''


def named_at(folder):
    """Where the branch name holds this plan folder's name as a whole token, or None."""
    # a bare number is a ticket only where a name starts: not the 42 of `APK-42` or `v1.42`
    before = r'(?<![^/])' if folder.isdigit() else r'(?<![A-Za-z0-9])'
    m = re.search(before + re.escape(folder) + r'(?![A-Za-z0-9])', branch, re.I)
    return m.start() if m else None


def find_plan():
    """The plan of the ticket the branch names. A ticket is whatever the repo made a plan folder for, so its shape is
    not guessed: the folder needs a digit in its name, which keeps `docs/features/auth` out of every branch about auth.
    Of two named folders the first in the branch name wins, then the longer name.
    """
    hits = []
    for order, base in enumerate(('docs/features', 'docs/feature', 'docs')):
        try:
            entries = os.listdir(os.path.join(root, base))
        except OSError:
            continue
        for folder in entries:
            at = named_at(folder) if re.search(r'\d', folder) else None
            if at is None:
                continue
            for name in ('plan.md', 'PLAN.md'):
                if os.path.isfile(os.path.join(root, base, folder, name)):
                    hits.append((at, -len(folder), order, folder, f'{base}/{folder}/{name}'))
                    break
    if not hits:
        return None
    folder, path = min(hits)[3:]
    with open(os.path.join(root, path), encoding='utf-8', errors='replace') as fh:    # a crash would let the write through
        return {'ticket': folder, 'path': path, 'text': fh.read()}


plan = find_plan()
if not plan:
    allow()                      # the branch names no plan - not this hook's business
if APPROVAL.search(prose(plan['text'])):
    allow()                      # signed off
ticket = plan['ticket']

block(
    'B4',
    f'the plan for {ticket} is not approved yet, so "{rel}" must not be written.\n'
    f'Plan: {plan["path"]} - no line of its own starting "Approved-by:" and signed with a name, outside comments and code blocks.',
    'present the plan (scope, requirements, risks) and get a human decision. When they approve, add the '
    'signature to the plan itself:\n  Approved-by: <name> · <YYYY-MM-DD>\n'
    'Documentation, the spec and the plan can be written meanwhile. A deliberate exception is written the '
    f'same way, with its reason: "Approved-by: spike, no review - {ticket}".'
)
