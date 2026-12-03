#!/usr/bin/env python3
"""Makes the plan-approval gate mechanical instead of advisory (rule F4 / the /plan go-ahead).
PreToolUse: Edit|Write|MultiEdit|NotebookEdit|Bash|mcp__.*

Keyed to the action rather than to a list of tool names: code written through an MCP server or through
a shell redirection is code, and used to walk past this gate untouched (review A5).

Scope, deliberately narrow: it only speaks when the branch name holds the name of a folder with a plan that EXISTS and
carries no approval signature. No such folder, or no plan file, means no opinion - this hook
enforces "approved before code", not "a plan must exist" (that is /implement's precondition and
the definition-of-done gate's job).

It also asks before a plan is signed, so that an agent does not approve its own plan unseen (I14), and it refuses a
new plan that has nowhere to sign (I15).

The escape is visible rather than hidden: there is no env bypass. A human writes the signature line
into the plan itself, as ordinary text, which is durable, reviewable in the PR diff, and can say what it is
(`Approved-by: spike, no review - APK-142`) instead of silently disabling a check.
"""
import os
import re
from collections import Counter

from lib.util import (read_payload, project_dir, rel_from_root, is_code_file, current_branch, write_targets, prose, block,
                      ask, allow)

# `[^\S\n]*` on purpose: `\s*` matches newlines, so an empty `Approved-by:` line would have
# swallowed the blank line and read the NEXT line as the signature. An empty signature is not approval, and
# neither is a placeholder: the value starts with a letter or `@`, and is none of the words people park there. Four
# spaces make a line a code block, so at most three may lead it. It is searched in the plan's ordinary text only: an
# example in a comment or a code block is not a signature (I13).
APPROVAL = re.compile(r'^ {0,3}Approved-by:[^\S\n]*'
                      r'(?!(?:tbd|todo|pending|not|none|n/a|awaiting|waiting|unsigned|name|your)\b)(?:@|[^\W\d_])',
                      re.M | re.I)

# the line a person fills in. No indent: it is the line as the plan template has it
UNSIGNED_LINE = re.compile(r'Approved-by:[ \t]*\r?$')

# a plan the gate would read, known by its path alone: it is signed before the ticket branch exists
PLAN_PATH = re.compile(r'docs/(?:features?/)?(?=[^/]*\d)[^/]+/plan\.md', re.I)

p = read_payload()
root = project_dir(p)

targets = [rel for rel in (rel_from_root(root, t) for t in write_targets(p)) if rel]
branch = current_branch(root) or ''


def named_at(folder):
    """Where the branch name holds this plan folder's name as a whole token, or None."""
    # a bare number is a ticket only as the start of a name: not the 42 of `APK-42` or `v1.42`, nor the 1 of `1.2.0`
    before, after = (r'(?<![^/])', r'(?![^-_/])') if folder.isdigit() else (r'(?<![A-Za-z0-9])', r'(?![A-Za-z0-9])')
    m = re.search(before + re.escape(folder) + after, branch, re.I)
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


def require_signature(rel):
    """Block the write to the code file `rel` while the plan the branch names is unsigned."""
    plan = find_plan()
    if not plan or APPROVAL.search(prose(plan['text'])):
        return                   # no plan named by the branch, or signed off
    ticket = plan['ticket']
    block(
        'F4',
        f'the plan for {ticket} is not approved yet, so "{rel}" must not be written: code for a ticket with a plan '
        'waits for a human signature.\n'
        f'Plan: {plan["path"]} - no line of its own starting "Approved-by:" and signed with a name, outside comments and code blocks.',
        'present the plan (scope, requirements, risks) and get a human decision. When they approve, add the '
        'signature to the plan itself:\n  Approved-by: <name> · <YYYY-MM-DD>\n'
        'Documentation, the spec and the plan can be written meanwhile. A deliberate exception is written the '
        f'same way, with its reason: "Approved-by: spike, no review - {ticket}".'
    )


def signatures(text):
    return Counter(line.strip() for line in prose(text).split('\n') if APPROVAL.match(line))


def has_signature_line(text):
    """Whether `text` holds the empty line, in its ordinary text and as written, or a signature."""
    ordinary = prose(text)       # keeps every line break, so the two lists stay in step
    return bool(APPROVAL.search(ordinary)) or any(
        UNSIGNED_LINE.match(raw) and UNSIGNED_LINE.match(read)
        for raw, read in zip(text.split('\n'), ordinary.split('\n')))


def require_signature_line(rel):
    """Block a `Write` that creates the plan `rel` with nowhere to sign. A plan that exists is not judged, and a shell
    or MCP write is not read: it gets the signing question.
    """
    if p.get('tool_name') != 'Write' or os.path.exists(os.path.join(root, rel)):
        return
    if has_signature_line(str((p.get('tool_input') or {}).get('content') or '')):
        return
    block(
        'F4',
        f'the new plan "{rel}" has no empty signature line, and a person needs a line to sign.',
        'write the plan again with this line on its own under the title, not indented, bold or in a comment or a code '
        'block, and with nothing after it:\nApproved-by:\nLeave it empty: the person who approves the plan fills it in.'
    )


def signs(rel):
    """Could this call put a new signature into the plan `rel`? The edit tools say what the file will hold, so the two
    readings are compared. A shell or MCP write does not, and the plan template already holds `Approved-by:`, so a name
    can be filled in without the words appearing: every such write to a plan is asked about.
    """
    tool, tool_input = p.get('tool_name') or '', p.get('tool_input') or {}
    if tool == 'Bash' or tool.startswith('mcp__'):
        return True
    try:
        with open(os.path.join(root, rel), encoding='utf-8', errors='replace') as fh:
            before = fh.read()
    except OSError:
        before = ''
    if tool == 'Write':
        after = str(tool_input.get('content') or '')
    else:
        after = before
        changes = tool_input.get('edits') or [tool_input]
        for e in changes if isinstance(changes, list) else []:
            if not isinstance(e, dict):
                continue
            old, new = str(e.get('old_string') or ''), str(e.get('new_string') or '')
            if old in after:
                after = after.replace(old, new, -1 if e.get('replace_all') else 1)
            else:                # the tool may match more loosely than this: judge the new text on its own
                after += '\n' + new
    return bool(signatures(after) - signatures(before))


# writing prose, the plan, the spec or the agent config is always allowed - that is how you get approved. Code is judged
# also by location, so docs/x.json is not caught by extension
code = next((rel for rel in targets if is_code_file(rel) and not re.match(r'(docs|\.claude)/', rel)), None)
if code:
    require_signature(code)      # first: a block must not be softened to a question
# judged where the file really is, so that a link to a plan is the plan
real_root = os.path.realpath(root)
real = (rel_from_root(real_root, os.path.realpath(os.path.join(real_root, rel))) for rel in targets)
plans = [rel for rel in real if rel and PLAN_PATH.fullmatch(rel)]
for rel in plans:
    require_signature_line(rel)  # before the question: a refusal must not be softened to one
signed = next((rel for rel in plans if signs(rel)), None)
if signed:
    ask(f'This write can sign the plan "{signed}" (rule F4). A signature is your approval of that plan: confirm only if '
        'you approve it, or if the change adds no signature.')
allow()
