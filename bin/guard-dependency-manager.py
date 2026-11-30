#!/usr/bin/env python3
"""Enforces the dependency manager this repo declares. PreToolUse: Bash

Two ecosystems, each judging only its own commands: Python (py-tooling-1..3) and Node (ts-tooling-1..3).
A block in any segment wins; the confirmation questions are collected and asked after every segment was seen.
"""
import json
import os
import re

from lib.util import read_payload, project_dir, segments, only_mentions, without_messages, block, ask, allow

p = read_payload()
if p.get('tool_name') != 'Bash':
    allow()
root = project_dir(p)


def read(f):
    try:
        with open(f, encoding='utf-8', errors='replace') as fh:
            return fh.read()
    except OSError:
        return ''


def has(d, *names):
    return any(os.path.exists(os.path.join(d, f)) for f in names)


def folders(start):
    """`start` and its parents up to the project root; nothing for a folder outside the project."""
    top = os.path.realpath(root)
    d = os.path.realpath(start)
    while d == top or d.startswith(top + os.sep):
        yield d
        if d == top:
            return
        d = os.path.dirname(d)


def below():
    """The folders up to two levels under the project root, skipping dependency and hidden ones."""
    level = [os.path.realpath(root)]
    for _ in range(2):
        found = []
        for d in level:
            try:
                with os.scandir(d) as entries:
                    found += [e.path for e in entries if e.is_dir(follow_symlinks=False)
                              and not e.name.startswith('.') and e.name not in ('node_modules', 'venv', 'env')]
            except OSError:
                pass
        level = sorted(found)
        yield from level


def enter(cwd, path):
    """Where `path` leads from `cwd`; a path holding a variable cannot be known, so it is not followed."""
    return cwd if '$' in path else os.path.normpath(os.path.join(cwd, os.path.expanduser(path)))


# ---------------- Python: which manager a folder declares ----------------

def python_evidence(d):
    """(a Python project is here, manager named by a lockfile or tool table, manager a requirements file implies)"""
    pyproject = read(os.path.join(d, 'pyproject.toml'))
    strong = None
    if has(d, 'uv.lock') or re.search(r'^\[tool\.uv\]', pyproject, re.M):
        strong = 'uv'
    elif has(d, 'poetry.lock') or re.search(r'^\[tool\.poetry\]', pyproject, re.M):
        strong = 'poetry'
    elif has(d, 'Pipfile', 'Pipfile.lock'):
        strong = 'pipenv'
    weak = 'pip' if has(d, 'requirements.txt', 'requirements-dev.txt', 'requirements.in') else None
    return bool(strong or weak or has(d, 'pyproject.toml')), strong, weak


def python_managers(start):
    """{manager: folder declaring it} that a command run in `start` is held to; empty when nothing says.

    A lockfile or tool table anywhere up the tree wins over a bare requirements file. Subfolders are read
    only when no folder up to the root holds a Python project at all.
    """
    chain = [(d, python_evidence(d)) for d in folders(start)]
    for rank in (1, 2):
        for d, evidence in chain:
            if evidence[rank]:
                return {evidence[rank]: d}
    if not chain or any(evidence[0] for _, evidence in chain):
        return {}
    out = {}
    for d in below():
        _, strong, weak = python_evidence(d)
        if strong or weak:
            out.setdefault(strong or weak, d)
    return out


# ---------------- Node: npm, pnpm, yarn, bun ----------------

LOCKFILES = {'package-lock.json': 'npm', 'npm-shrinkwrap.json': 'npm', 'pnpm-lock.yaml': 'pnpm',
             'yarn.lock': 'yarn', 'bun.lock': 'bun', 'bun.lockb': 'bun'}
# subcommands that change what is installed: 'add' may name a new package, 'sync' only installs, then remove/update
NODE_COMMANDS = {
    'npm': {'add': 'install add i in ins inst insta instal isnt isnta isntal isntall install-test it',
            'sync': 'ci clean-install ic install-clean isntall-clean cit install-ci-test',
            'remove': 'uninstall unlink remove rm r un', 'update': 'update u up upgrade udpate'},
    'pnpm': {'add': 'add install i', 'sync': 'ci', 'remove': 'remove rm uninstall un', 'update': 'update up upgrade'},
    'yarn': {'add': 'add', 'sync': 'install', 'remove': 'remove', 'update': 'up upgrade upgrade-interactive'},
    'bun': {'add': 'add a install i', 'sync': 'ci', 'remove': 'remove rm', 'update': 'update'},
}
# `-P` is a peer dependency for yarn only; npm and pnpm read it as a production one
NOT_RUNTIME = {
    'npm': {'-D', '--save-dev', '-O', '--save-optional', '--save-peer'},
    'pnpm': {'-D', '-d', '--save-dev', '-O', '-o', '--save-optional', '--save-peer'},
    'yarn': {'-D', '--dev', '-O', '--optional', '-P', '--peer'},
    'bun': {'-D', '-d', '--dev', '--development', '--optional', '--peer'},
}
FORCING = {'npm': {'--force', '-f', '--legacy-peer-deps'}, 'pnpm': {'--force'},
           'yarn': {'--force', '--ignore-engines'}, 'bun': {'--force'}}
# flags that point the command at another folder
DIR_FLAGS = {'npm': {'--prefix', '-C'}, 'pnpm': {'--dir', '-C'}, 'yarn': {'--cwd'}, 'bun': {'--cwd'}}
# flags whose value is the next word, so it is neither the subcommand nor a package name
VALUE_FLAGS = {'--registry', '--filter', '-F', '--workspace', '--prefix', '--cwd', '--dir', '-C', '--tag', '--loglevel',
               '--omit', '--include', '--install-strategy', '--reporter', '--network-timeout', '--backend', '--cache'}


def words(segment):
    """The words a segment runs: no quotes, subshell parentheses, redirections, comment, `VAR=x` or wrapper."""
    out, skip = [], False
    for w in segment.split():
        if w.startswith('#'):
            break
        if skip:
            skip = False
        elif re.fullmatch(r'\d*[<>]+&?', w):
            skip = True   # `> file`
        elif not re.search(r'[<>]', w) and w != '&':
            w = w.strip('"\'').lstrip('(').rstrip(')')
            if w:
                out.append(w)
    while out and (re.match(r'[A-Za-z_]\w*=', out[0]) or out[0] in ('sudo', 'command', 'time', 'nice', 'exec', 'env', 'corepack')):
        out.pop(0)
    return out


def node_evidence(d):
    """(a Node project is here, the managers this folder declares: `packageManager`, else its lockfiles)"""
    manifest = os.path.join(d, 'package.json')
    try:
        with open(manifest, encoding='utf-8-sig') as fh:
            named = str(json.load(fh).get('packageManager') or '').split('@')[0]
    except (OSError, ValueError, AttributeError, RecursionError):
        named = ''
    managers = {named} if named in NODE_COMMANDS else {m for f, m in LOCKFILES.items() if has(d, f)}
    return bool(managers) or os.path.exists(manifest), managers


def node_project(start):
    """(is there a Node project, {manager: folder declaring it}) - the nearest folder that declares one decides.

    Subfolders are read only when no folder up to the root holds a Node project at all.
    """
    chain = list(folders(start))
    found = False
    for d in chain:
        here, managers = node_evidence(d)
        found = found or here
        if managers:
            return True, {managers.pop(): d} if len(managers) == 1 else {}  # two managers: do not guess
    if found or not chain:
        return found, {}
    out = {}
    for d in below():
        here, managers = node_evidence(d)
        found = found or here
        for m in sorted(managers):
            out.setdefault(m, d)
    return found, out


def node_command(w):
    """(manager, kind, is_global, flags, packages, directory) for an install, remove or update; otherwise None."""
    if not w:
        return None
    tool = re.sub(r'\.(cmd|exe)$', '', w[0].split('/')[-1])
    if tool not in NODE_COMMANDS:
        return None
    flags, args, i, directory = [], [], 1, ''
    while i < len(w):
        if w[i].startswith('-'):
            flags.append(w[i])
            name, equals, value = w[i].partition('=')
            if name in DIR_FLAGS[tool]:
                directory = value if equals else ''.join(w[i + 1:i + 2])
            if w[i] in VALUE_FLAGS or (w[i] == '-w' and tool == 'npm'):
                i += 1
        else:
            args.append(w[i])
        i += 1
    if {'--help', '-h', '--version', '-v'} & set(flags):
        return None
    is_global = bool({'-g', '--global', '--location=global'} & set(flags))
    if tool == 'yarn':
        if args[:1] == ['global']:
            is_global, args = True, args[1:]
        elif args[:1] == ['workspace']:
            args = args[2:]
        if not args:
            return None if is_global else (tool, 'sync', False, flags, [], directory)  # bare `yarn` installs
    if not args:
        return None
    kind = next((k for k, names in NODE_COMMANDS[tool].items() if args[0] in names.split()), None)
    return (tool, kind, is_global, flags, args[1:], directory) if kind else None


def wrong_manager(rule, segment, used, managers):
    top = os.path.realpath(root)
    names = ' or '.join(m if d == top else f'{m} in {os.path.relpath(d, top)}/' for m, d in sorted(managers.items()))
    block(rule, f'"{segment}" uses {used}, but this repo declares {names}.',
          f'use {names} — see the command map in CLAUDE.md')


def check_node(segment, w, cwd):
    # only as the program itself (or `git rm`): `grep rm <lockfile>` deletes nothing
    first = 2 if w[:2] == ['git', 'rm'] else 1 if w and w[0].split('/')[-1] in ('rm', 'del', 'unlink') else len(w)
    for target in w[first:]:
        if os.path.basename(target) in LOCKFILES and node_project(os.path.dirname(os.path.join(cwd, target)))[0]:
            block('ts-tooling-3', 'deleting a lockfile.', 'never delete it — fix the dependency instead')
    found = node_command(w)
    if not found:
        return
    tool, kind, is_global, flags, packages, directory = found
    here, managers = node_project(enter(cwd, directory) if directory else cwd)
    installs = kind != 'remove'
    # a global install is the same act from any folder, so `cd /tmp` first does not lift it
    if is_global and installs and (here or node_project(session_dir)[0]):
        block('ts-tooling-2', f'"{segment}" installs globally, outside this project.',
              'add it to the project\'s devDependencies, or ask a human')
    if not here:
        return
    if managers and tool not in managers and not is_global:
        wrong_manager('ts-tooling-1', segment, tool, managers)
    if installs and FORCING[tool] & set(flags):
        block('ts-tooling-2', f'"{segment}" forces past the package manager\'s own protection.',
              'fix the conflict it reports, or ask a human')
    if kind == 'add' and not is_global and not NOT_RUNTIME[tool] & set(flags) and any(x != '.' for x in packages):
        asks.append(f'Adding a runtime dependency (rule C2): "{segment}". Confirm it is needed, pin it, and justify size/licence/maintenance in the PR.')


def follow_cd(w, cwd):
    if w[:1] != ['cd'] or len(w) < 2 or w[1].startswith('-'):
        return cwd
    return enter(cwd, w[1])


# ---------------- Python: pip, uv, poetry, pipenv ----------------

PY_DIR_FLAGS = {'uv': '--directory|--project', 'poetry': '--directory|--project|-C|-P'}


def python_command(segment, cwd):
    """(the segment without its directory flags, the folder it acts on)"""
    tool = re.match(r'(uv|poetry)\s', segment)
    if not tool:
        return segment, cwd
    flag = re.compile(rf'\s(?:{PY_DIR_FLAGS[tool.group(1)]})(?:=|\s+)([^\s)]+)')
    for value in flag.findall(segment):
        cwd = enter(cwd, value.strip('"\''))
    return flag.sub('', segment), cwd


PIP = re.compile(r'^(?:sudo\s+)?(?:(?:\S*/)?python[\d.]*\s+-m\s+)?(?:\S*/)?pip[\d.]*\s+install\b')
INSTALLERS = {
    'pip': PIP,
    'uv': re.compile(r'^uv\s+(pip\s+(install|sync)|add|sync)\b'),
    'poetry': re.compile(r'^poetry\s+(add|install)\b'),
    'pipenv': re.compile(r'^pipenv\s+(install|sync)\b'),
}

# pip installs into whatever interpreter it belongs to, so it only counts as safe inside a venv:
# an active one in this process, or one the command itself activates or points at.
raw = str((p.get('tool_input') or {}).get('command') or '')
if only_mentions(raw):
    allow()
raw = without_messages(raw)
in_venv = (bool(os.environ.get('VIRTUAL_ENV'))
           or bool(re.search(r'(^|[\s/])\.?(venv|env)/(bin|Scripts)/', raw))
           or bool(re.search(r'\bactivate\b', raw)))

asks = []
cwd = session_dir = str(p.get('cwd') or root)
for c in segments(raw):
    w = words(c)
    cwd = follow_cd(w, cwd)
    check_node(c, w, cwd)
    py, target = python_command(c, cwd)
    used = next((m for m, rx in INSTALLERS.items() if rx.search(py)), None)
    managers = python_managers(target) if used else {}
    if managers and used not in managers:
        wrong_manager('py-tooling-1', c, used, managers)

    if re.search(r'--break-system-packages|--ignore-requires-python', c) and re.search(r'\b(pip[\d.]*|uv)\b', c):
        block('py-tooling-2', f'"{c}" forces past the interpreter\'s own protection.',
              'install into the project venv, or ask a human')
    if PIP.search(c) and not in_venv:
        block('py-tooling-2', f'"{c}" would install into whichever Python is first on PATH, not the project venv.',
              'use the venv explicitly (.venv/bin/pip install ...) or activate it first; if there is no venv, ask a human')
    if re.search(r'\b(rm|del|unlink)\b.*(requirements[\w.-]*\.(txt|in)|uv\.lock|poetry\.lock|Pipfile(\.lock)?|pdm\.lock)', c):
        block('py-tooling-3', 'deleting a dependency declaration or lockfile.',
              'never delete it — fix the dependency instead')

    # a new runtime dependency is a decision (rule C2), not a side effect
    adds_package = (
        (PIP.search(c) and re.search(r'\binstall\s+(?!-)', c)
         and not re.search(r'\s-(r|e|c)\b|--(requirement|editable|constraint)\b', c)
         and not re.search(r'\binstall\s+(-\S+\s+)*(\.|pip|setuptools|wheel)(\s|$)', c))
        or (re.search(r'^uv\s+add\s+[^-\s]', py) and not re.search(r'(--dev|-d\b|--group\b|--optional)', py))
        or (re.search(r'^poetry\s+add\s+[^-\s]', py) and not re.search(r'(-D\b|--dev|--group\b)', py))
        or (re.search(r'^pipenv\s+install\s+[^-\s]', c) and not re.search(r'--dev\b', c))
    )
    if adds_package:
        asks.append(f'Adding a runtime dependency (rule C2): "{c}". Confirm it is needed, pin it, and justify size/licence/maintenance in the PR.')
if asks:
    ask(' '.join(asks))
allow()
