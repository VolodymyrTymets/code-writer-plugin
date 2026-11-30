"""Shared helpers for code-writer hooks. Needs python3 >= 3.9, standard library only, stack-agnostic.

Nothing in here may name a language, framework or package manager: what the repo uses is read from
the command map in CLAUDE.md and from the optional pattern files under .claude/rules/.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timezone

# Hook payloads and block messages carry non-ASCII text (arrows, dots, typographic quotes); a console
# whose default encoding is not UTF-8 must not turn that into a crash.
for _stream in (sys.stdin, sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass


def read_payload() -> dict:
    try:
        raw = sys.stdin.read().strip()
        data = json.loads(raw) if raw else {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def project_dir(payload: dict | None = None) -> str:
    return os.environ.get('CLAUDE_PROJECT_DIR') or (payload or {}).get('cwd') or os.getcwd()


def folders_below(root: str):
    """The folders up to two levels under `root`, level by level and each level sorted, skipping dependency and
    hidden ones: where a repo keeps its separate apps.
    """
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


# ---------- reading Markdown as a reader sees it ----------

# a fence closes on a run of its own character at least as long as the opening one. A backtick fence has no backtick
# after it on its line: that is a code span at the start of a sentence
FENCED = re.compile(r'^[ \t]*(`{3,}(?=[^`\n]*$)|~{3,}).*?(?:^[ \t]*\1[`~]*[ \t]*$|\Z)', re.M | re.S)
# within one line: a stray backtick must not hide what follows it
CODE_SPAN = re.compile(r'(`+)(?:(?!\1)[^\n])+?\1')
_COMMENT = re.compile(r'<!--.*?(?:-->|\Z)', re.S)


def prose(text: str) -> str:
    """The Markdown without fenced blocks, code spans and HTML comments, one that is never closed running to the
    end. Line breaks stay, so nothing on two lines ends up joined. Code goes first: a marker shown in it is no marker.
    """
    for rx in (FENCED, CODE_SPAN, _COMMENT):
        text = rx.sub(lambda m: '\n' * m.group().count('\n') or ' ', text)
    return text


def block(rule: str, message: str, alternative: str | None = None) -> None:
    """Block the action: stderr becomes the feedback the agent sees."""
    lines = [f'[code-writer] BLOCKED by rule {rule}: {message}']
    if alternative:
        lines.append(f'Do this instead: {alternative}')
    sys.stderr.write('\n'.join(lines) + '\n')
    sys.stderr.flush()
    sys.exit(2)


def ask(reason: str) -> None:
    """Ask the user instead of blocking outright."""
    sys.stdout.write(json.dumps({
        'hookSpecificOutput': {
            'hookEventName': 'PreToolUse',
            'permissionDecision': 'ask',
            'permissionDecisionReason': f'[code-writer] {reason}',
        }
    }, ensure_ascii=False, separators=(',', ':')))
    sys.stdout.flush()
    sys.exit(0)


def allow() -> None:
    sys.exit(0)


_SPLIT = r'\n|&&|\|\||;|(?<!\|)\|(?!\|)'
_SEPARATORS = re.compile('(' + _SPLIT + ')')


def segments(command: str = '') -> list:
    """Split a shell command line into individually inspectable segments."""
    return [s.strip() for s in re.split(_SPLIT, str(command or '')) if s and s.strip()]


def verifiable_segments(command: str = '') -> list:
    """The same segments, each flagged with whether the exit code the harness reported is that segment's.

    Only `&&` carries a segment's status to the end of the line: `a && b` succeeds only if both did.
    With `|`, `;` or a newline the tail's code is the line's code, so nothing earlier in the line has
    been verified by it - `make test | tail -20` reports on `tail`. And a `||` anywhere to the left means
    the segment may never have run at all. Used by record-activity: a command whose real result the hook
    cannot see is not evidence, in either direction.
    """
    parts = _SEPARATORS.split(str(command or ''))
    out = []
    for i in range(0, len(parts), 2):
        seg = (parts[i] or '').strip()
        if not seg:
            continue
        before = [parts[k].strip() for k in range(1, len(parts), 2) if k < i]
        after = [parts[k].strip() for k in range(1, len(parts), 2) if k > i]
        out.append({'seg': seg, 'covered': '||' not in before and all(x == '&&' for x in after)})
    return out


_ASSIGN = re.compile(r'[A-Za-z_]\w*=')
_WRAPPER = re.compile(r'(sudo|command|time|nice|exec|env)')


# ---------- text that only mentions a command ----------
# The command guards match command text. These two helpers take out text that cannot run, and nothing else:
# whatever they do not fully understand is left exactly as it was, so it stays blocked.

# programs that only print or search what they are given, and the options that make two of them do more
_ONLY_READ = {'echo', 'printf', 'grep', 'egrep', 'fgrep', 'rg', 'head', 'tail', 'wc', 'cat', 'cd'}
_ACTS = {'printf': ('-v',), 'rg': ('--pre', '--hostname-bin')}


def only_mentions(line: str = '') -> bool:
    """True when nothing on the line can run what it mentions. Whatever is not understood here is False."""
    # more lines (a heredoc), command substitution and $'...' quoting are not parsed, so they are not trusted
    if re.search(r'[\n\r`]|\$[\'"({\[]', line):
        return False
    lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ''   # shlex would also start a comment inside a word, where the shell does not
    try:
        tokens = list(lexer)
    except ValueError:      # an unbalanced quote
        return False
    program, i = None, 0
    while i < len(tokens):
        t = tokens[i]
        if t in (';', '&&', '||', '|'):
            program = None
        elif re.fullmatch(r'[();<>|&]+', t):
            # the one redirection allowed throws output away or joins the two output streams
            target = tokens[i + 1] if i + 1 < len(tokens) else ''
            if not (t in ('>', '>>', '&>') and target == '/dev/null' or t == '>&' and target in ('1', '2')):
                return False
            i += 1
        elif program is None:
            if t not in _ONLY_READ:
                return False
            program = t
        elif t.startswith(_ACTS.get(program, ())):
            return False
        i += 1
    return bool(tokens)


_SHELL = re.compile(r'''(?P<space>[ \t]+)|(?P<comment>\#[^\n]*)|(?P<redirect>&>>?|[<>]+[&|]?|[()]+)|(?P<end>[;&|\n]+)'''
                    r'''|(?P<word>(?:'[^']*'|"(?:\\.|[^"\\])*"|\\.|[^\s;&|<>()'"\\])+)''', re.S)
# a double-quoted or escaped chunk is kept, a single-quoted one is dropped: nothing runs inside it
_SINGLE_QUOTED = re.compile(r'''("(?:\\.|[^"\\])*"|\\.)|'[^']*\'''', re.S)
# per program: the subcommands that take prose, and the options whose next word is that prose. A short option
# cluster lists only value-less letters before the `m`, so `-Fm` (a file called m) is not mistaken for it.
_MESSAGE_OPTIONS = {
    ('git', 'commit'): r'-[aeinopqsv]*m|--message',
    ('git', 'tag'): r'-[afs]*m|--message',
    ('gh', 'pr'): r'-t|-b|--title|--body',
    ('gh', 'issue'): r'-t|-b|--title|--body',
}
# after one of these, the next word is its value, even when it looks like a message option
_TAKES_VALUE = {'-F', '--file', '-t', '--template', '-C', '-c', '--author', '--date'}


def _message_spans(words: list) -> list:
    """The (start, end) of each message in one command, given its [(start, end, text)] words."""
    text = [w[2] for w in words]
    if text[:1] == ['git']:
        at = 1
        while text[at:at + 1] in (['-C'], ['-c']):
            at += 2
    else:
        at = 1
    options = _MESSAGE_OPTIONS.get((text[0], text[at])) if len(text) > at else None
    spans, i = [], at + 1
    while options and i < len(words) and text[i] != '--':
        start, end, word = words[i]
        inline = re.match(r'(--(?:message|title|body)=)', word)
        if inline and re.fullmatch(options, inline.group(1)[:-1]):
            spans.append((start + len(inline.group(1)), end))
        elif re.fullmatch(options, word) and i + 1 < len(words) and not (text[0] == 'git' and text[i - 1] in _TAKES_VALUE):
            spans.append(words[i + 1][:2])
            i += 1
        i += 1
    return spans


def without_messages(line: str = '') -> str:
    """The line with each commit, tag, pull request and issue message replaced by `MSG`.

    A message is data, so what it mentions is not a command. The line comes back untouched when it holds
    anything that could make the reading wrong: a heredoc, command substitution, or an unbalanced quote.
    """
    line = str(line or '')
    if re.search(r'<<|\r|\\\n|\$[\'"{\[]', line):
        return line
    spans, words, at, redirected = [], [], 0, False
    while at < len(line):
        m = _SHELL.match(line, at)
        if not m:
            return line
        # from a redirection to the end of its command a word may be a file name rather than an argument, so
        # nothing after it is read as a message. A `(` that opens a subshell is not one.
        if m.lastgroup == 'redirect':
            redirected = redirected or bool(words) or bool(m.group().strip('('))
        elif m.lastgroup == 'word':
            if re.search(r'`|\$\(', _SINGLE_QUOTED.sub(lambda q: q.group(1) or '', m.group())):
                return line
            if not redirected:
                words.append((m.start(), m.end(), m.group()))
        elif m.lastgroup == 'end':
            spans += _message_spans(words) if words else []
            words, redirected = [], False
        at = m.end()
    if words:
        spans += _message_spans(words)
    for start, end in reversed(spans):
        line = line[:start] + 'MSG' + line[end:]
    return line


def command_tokens(segment: str = '') -> list:
    """The tokens a segment actually runs: leading `VAR=value` assignments and a `sudo`/`time`-style
    wrapper dropped, the program reduced to its basename, everything lowercased. `CI=1 sudo
    /usr/bin/make test` and `make test` both come back as `['make', 'test']`.
    """
    t = str(segment).strip().split()
    i = 0
    while i < len(t) and _ASSIGN.match(t[i]):
        i += 1
    while i < len(t) and _WRAPPER.fullmatch(t[i]):
        i += 1
    out = [x.lower() for x in t[i:]]
    if out:
        out[0] = out[0].split('/')[-1]
    return out


def git(args: list, cwd: str):
    try:
        r = subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.SubprocessError):
        return None
    return (r.stdout or '').strip() if r.returncode == 0 else None


def current_branch(cwd: str):
    return git(['rev-parse', '--abbrev-ref', 'HEAD'], cwd)


def protected_branches() -> list:
    from_env = os.environ.get('CODE_WRITER_PROTECTED_BRANCHES')
    if from_env:
        return [s.strip() for s in from_env.split(',') if s.strip()]
    return ['main', 'master', 'develop', 'staging', 'release']


def is_protected_branch(name) -> bool:
    if not name:
        return False
    return name in protected_branches() or bool(re.match(r'(release|hotfix)/', name))


_GLOB_ESCAPE = '.+^$()|[]\\'


def glob_to_regex(glob: str):
    """Minimal glob -> regex (supports **, *, ?, {a,b}). Paths use forward slashes.

    `**/` spans whole path segments or none of them, so `**/dist/**` covers `dist/main` and
    `apps/api/dist/main` but not `src/mydist/main`. Emitting a bare `.*` there instead would make every
    `**/`-prefixed rule match half-words, and a rule that blocks the wrong file gets the hook turned off.
    """
    out = ''
    i = 0
    n = len(glob)
    while i < n:
        c = glob[i]
        if c == '*':
            if i + 1 < n and glob[i + 1] == '*':
                i += 1
                if i + 1 < n and glob[i + 1] == '/':
                    out += '(?:.*/)?'
                    i += 1
                else:
                    out += '.*'
            else:
                out += '[^/]*'
        elif c == '?':
            out += '[^/]'
        elif c == '{':
            end = glob.find('}', i)
            if end == -1:
                out += '\\{'
            else:
                alts = glob[i + 1:end].split(',')
                out += '(' + '|'.join(''.join('\\' + ch if ch in _GLOB_ESCAPE else ch for ch in a) for a in alts) + ')'
                i = end
        elif c in _GLOB_ESCAPE:
            out += '\\' + c
        else:
            out += c
        i += 1
    return re.compile(r'(?:\./)?' + out)


def matches_any(rel_path: str, globs: list) -> bool:
    """A path matches a list when some glob matches it and no `!` exception does.

    The exception wins wherever it sits in the file. That is deliberately *unlike* the `!` entries in a
    project's `.claude/settings.json`, which are gitignore negations and only carve out of the rules listed
    above them - a negation placed first there silently does nothing. This list is parsed here, so there is
    no reason to reproduce a failure mode that reports success either way.
    """
    p = rel_path.replace(os.sep, '/')

    def hit(g: str) -> bool:
        rx = glob_to_regex(g)
        return bool(rx.fullmatch(p) or rx.fullmatch('./' + p))

    if any(g.startswith('!') and hit(g[1:]) for g in globs):
        return False
    return any(not g.startswith('!') and hit(g) for g in globs)


def rule_files(root: str, stem: str, ext: str) -> list:
    """The project's rule files of one kind: `<stem>.<ext>` and any `<stem>.<label>.<ext>` beside it.
    Each writer owns its own file, so two of them never append to the same one.
    """
    folder = os.path.join(root, '.claude', 'rules')
    name = re.compile(rf'{re.escape(stem)}(\.[\w-]+)?\.{re.escape(ext)}')
    try:
        found = sorted(os.listdir(folder))
    except OSError:
        return []
    paths = [os.path.join(folder, f) for f in found if name.fullmatch(f)]
    return [p for p in paths if os.path.isfile(p)]  # not a directory or a dangling link


def read_text(path: str) -> str:
    """A rule file's text. It never raises: a guard that crashes blocks nothing, so one bad file must not
    take the other files and the built-in checks down with it.
    """
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as fh:
            return fh.read()
    except OSError:
        return ''


def parse_path_lists(md: str) -> dict:
    """Sort the fenced glob blocks of one protected-paths file into never-write and ask-first.

    A block belongs to the latest heading, of any level, that starts "Never write" or "Ask first". A block
    above the first such heading is read by position: the first is never-write, the second ask-first.
    """
    lists = {'never': [], 'ask': []}
    heading = block = None
    position = 0
    for line in (ln.strip() for ln in md.split('\n')):
        if line.startswith('```'):
            if block is None:
                block = []
                continue
            kind = heading or {0: 'never', 1: 'ask'}.get(position)
            if kind:
                lists[kind].extend(block)
            position += 1
            block = None
        elif block is not None:
            if line and not line.startswith('#'):
                block.append(line)
        else:
            m = re.match(r'#{1,6}\s+(never write|ask first)\b', line, re.I)
            if m:
                heading = 'never' if m.group(1).lower().startswith('never') else 'ask'
    return lists


def protected_path_lists(root: str) -> list:
    """One {'never', 'ask'} pair per protected-paths file, kept apart so a `!` exception stays in its file.

    The project's files win. The plugin's rules/ is an inert library that /setup copies from, so it is only
    a fallback, all layers together, for a repo that has not been set up yet.
    """
    files = rule_files(root, 'protected-paths', 'md')
    plugin = os.environ.get('CLAUDE_PLUGIN_ROOT')
    if not files and plugin:
        library = os.path.join(plugin, 'rules')
        try:
            layers = sorted(os.listdir(library))
        except OSError:
            layers = []
        files = [f for f in (os.path.join(library, d, 'protected-paths.md') for d in layers) if os.path.exists(f)]
    return [parse_path_lists(read_text(f)) for f in files]


def extra_command_patterns(root: str, stem: str) -> list:
    """Extra (file name, regex) pairs a project or a stack pack drops in, one regex per line, `#` for
    comments: .claude/rules/destructive-commands.txt and destructive-commands.<label>.txt - commands
    (device copies, publishes) that guard-destructive should also treat as destructive.
    """
    out = []
    for f in rule_files(root, stem, 'txt'):
        for line in read_text(f).split('\n'):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            try:
                out.append((os.path.basename(f), re.compile(line, re.I)))
            except re.error:
                pass
    return out


def rel_from_root(root: str, file_path):
    if not file_path:
        return None
    try:
        absolute = os.path.abspath(os.path.join(root, file_path))
        rel = os.path.relpath(absolute, root)
    except ValueError:  # another drive on Windows
        return None
    # Outside the repository is outside every rule this plugin has: a scratch file in /tmp is not a code
    # edit, and a protected-path glob written for this repo says nothing about another one. Returning the
    # absolute path instead made the definition-of-done gate fire on sessions that never touched the repo.
    if rel.startswith('..'):
        return None
    return rel.replace(os.sep, '/')


# ---------- what a tool call is about to write ----------

# A path can arrive under any key. The built-in tools use `file_path` and `notebook_path`; an MCP server
# uses whatever it likes, and Serena - which this plugin installs into every project - uses
# `relative_path`. Three hardcoded field names is one hole per server (review A5), so the field is found
# rather than listed.
_PATH_KEY = re.compile(r'(.*_)?(file|files|filename|filenames|filepath|path|paths|uri)', re.I)
# ...except the keys that carry a name shaped like a path but addressing something that is not a file.
_NOT_A_FILE_KEY = re.compile(r'(name_path|symbol_path|module_path|class_path|package_path|project_path|repo_path)', re.I)


def tool_input_paths(value, depth: int = 0) -> list:
    """Every path in a tool input, at any depth - `edits: [{ file_path }]` and `paths: [...]` included."""
    if not isinstance(value, (dict, list)) or depth > 4:
        return []
    if isinstance(value, list):
        out = []
        for v in value:
            out.extend(tool_input_paths(v, depth + 1))
        return out
    out = []
    for k, v in value.items():
        is_path_key = bool(_PATH_KEY.fullmatch(k)) and not _NOT_A_FILE_KEY.fullmatch(k)
        if isinstance(v, str):
            if is_path_key and v.strip():
                out.append(v.strip())
        elif isinstance(v, list):
            if is_path_key:
                out.extend(x.strip() for x in v if isinstance(x, str) and x.strip())
            out.extend(tool_input_paths(v, depth + 1))
        elif isinstance(v, dict):
            out.extend(tool_input_paths(v, depth + 1))
    return out


# An MCP call that only reads carries a path too, and a gate that blocks reads is a gate the team turns
# off. Read verbs are listed and everything else counts as a write: an unknown verb that turns out to be
# read-only costs one visible false block, while an unknown verb assumed read-only is a silent bypass.
_MCP_READ_VERB = re.compile(
    r'(^|_)(find|get|read|list|search|query|grep|show|view|inspect|describe|overview|symbols|summary|check|status|diff|log)(_|$)', re.I)
_MCP_NAME = re.compile(r'^mcp__[^_]+(?:_[^_]+)*?__(.+)$')


def is_mcp_write(tool_name: str = '') -> bool:
    """Does this MCP tool call write? Judged on the part of the name after the server prefix."""
    m = _MCP_NAME.match(str(tool_name))
    return (not _MCP_READ_VERB.search(m.group(1))) if m else False


_REDIRECT = re.compile(r'(?<![0-9&])>>?\s*(?!&)(["\']?)([^\s"\'|;&<>]+)\1')
_QUOTE_ENDS = re.compile(r'^["\']|["\']$')
_INPLACE_FLAG = re.compile(r'-[A-Za-z]*i')


# a whole word that starts with the home folder: "$HOME/x", "$HOME"/x, ${HOME}/x, $HOME/x or ~/x. The rest must be
# literal, so a second variable, a glob or a quote leaves the word as it was.
_REST = r'''(?:/[^\s"'$`\\|;&<>*?\[{]*)'''
_HOME_WORD = re.compile(rf'''(?<![^\s>])(?:"\$(?:HOME|\{{HOME\}})(?:({_REST}?)"|"({_REST}?))'''
                        rf'''|(?:\$(?:HOME|\{{HOME\}})|~)({_REST}?))(?![^\s;|&<>)])''')


def expand_home(segment: str, command: str) -> str:
    """The segment with its home-folder words written out, as the shell would. Nothing else is expanded: when the
    value cannot be known for certain the word stays, and a path with a `$` in it is judged as written.
    """
    home = os.environ.get('HOME', '')
    # a command that names HOME other than to read it may have moved it
    if not re.fullmatch(r'/[\w./-]*', home) or re.search(r'(?<![$\w{])HOME\b', command):
        return segment

    def written_out(m):
        if segment[:m.start()].count("'") % 2:   # inside single quotes it is literal text
            return m.group()
        return home + next((g for g in m.groups() if g is not None), '')

    return _HOME_WORD.sub(written_out, segment)


def _joined(cwd: str, f: str) -> str:
    if not f or f.startswith('/') or not cwd:
        return f
    return re.sub(r'/+$', '', cwd) + '/' + f


def _program_writes(words: list):
    """(program, the paths it writes) for one command's words. For `cd` the path is where it goes."""
    i = 0
    while i < len(words) and _ASSIGN.match(words[i]):
        i += 1
    if _WRAPPER.fullmatch(words[i] if i < len(words) else ''):
        i += 1
    prog = (words[i] if i < len(words) else '').split('/')[-1]
    rest = words[i + 1:]
    operands = [a for a in rest if not a.startswith('-')]
    if prog == 'cd':
        return prog, operands[:1]
    if prog == 'tee':
        return prog, operands
    if re.fullmatch(r'cp|mv|install|rsync', prog) and len(operands) >= 2:
        return prog, operands[-1:]
    if re.fullmatch(r'sed|perl|ruby|gsed', prog) and any(_INPLACE_FLAG.match(a) for a in rest):
        return prog, operands[1:]
    return prog, []


def _word_value(raw: str, command: str) -> str:
    """One shell word as the program receives it: quotes and escapes removed, the home folder written out."""
    # spaces are masked so that a path with one still reads as a single word
    if not re.search(r'["\']', raw):
        raw = raw.replace('\\ ', ' ')   # unquoted, `\ ` is a space; inside quotes the backslash is part of the name
    masked = expand_home(raw.replace(' ', '\0'), command)
    try:
        return ''.join(shlex.split(masked)).replace('\0', ' ')
    except ValueError:
        return raw


def _whole_word_targets(command: str) -> list:
    """The write targets read word by word, so that a quoted or escaped path stays one path. Heredoc bodies are
    data and are stepped over. An unbalanced quote ends the reading: what was found until then stands.
    """
    command = command.replace('\\\n', '')
    out, words, heredocs = [], [], []
    cwd, redirect, at = '', '', 0     # redirect: the operator whose word comes next
    while True:
        m = _SHELL.match(command, at)
        kind = m.lastgroup if m else 'end'
        if kind == 'word':
            word = _word_value(m.group(), command)
            if redirect == '<<':
                if word != '-':       # `<<- END`
                    heredocs.append(word.lstrip('-'))
                    redirect = ''
            elif redirect:
                # `>&2` and `>&-` move a stream, they write no file
                if '>' in redirect and not (redirect.endswith('&') and re.fullmatch(r'\d+|-', word)):
                    out.append(_joined(cwd, word))
                redirect = ''
            elif not (m.group().isdigit() and command[m.end():m.end() + 1] in ('<', '>')):   # not the 2 of `2>`
                words.append(word)
        elif kind == 'redirect' and not set('()') & set(m.group()):
            redirect = m.group()
        elif kind in ('end', 'redirect'):   # a parenthesis also ends a command
            prog, paths = _program_writes(words)
            if prog == 'cd':
                cwd = paths[0] if paths else ''
            else:
                out.extend(_joined(cwd, f) for f in paths)
            words, redirect = [], ''
            if m and heredocs and '\n' in m.group():
                at = m.start() + m.group().index('\n') + 1
                while heredocs and at < len(command):
                    end = command.find('\n', at)
                    end = len(command) if end < 0 else end
                    if command[at:end].lstrip('\t') == heredocs[0]:
                        heredocs.pop(0)
                    at = end + 1
                continue
        if not m:
            return out
        at = m.end()


def bash_write_targets(command: str = '') -> list:
    """The paths a shell command is about to write. Deliberately not exhaustive, and it cannot be: a script
    can write a file any way it likes. It covers the forms an agent actually reaches for - a redirection,
    `tee`, an in-place editor, a copy or a move - so that the protected-path rule is not simply absent from
    the shell (review A5). `cd x && ...` is followed, because in a monorepo that is how the agent gets to
    the file. Anything subtler stays a matter for review, and the README says so.

    Two readings are joined. The first splits the raw text, which also catches what sits in a string or a
    heredoc. The second reads whole words, which catches quoted and escaped paths. Neither removes a path
    the other found.
    """
    out: list = []
    cwd = ''
    for seg in segments(command):
        seg = expand_home(seg, command)
        # `> file` and `>> file`, but not `2>&1` or `>&2`
        for m in _REDIRECT.finditer(seg):
            out.append(_joined(cwd, m.group(2)))
        prog, paths = _program_writes([_QUOTE_ENDS.sub('', a) for a in seg.strip().split()])
        if prog == 'cd':
            cwd = paths[0] if paths else ''
        else:
            out.extend(_joined(cwd, f) for f in paths)
    out.extend(_whole_word_targets(str(command or '')))
    return list(dict.fromkeys(x for x in out if x))


# The built-in tools that write a file. Unlike the MCP side this set is finite and known, so it is listed
# rather than guessed - `Read` and `Grep` carry a `file_path` too, and a gate that blocks reading is worse
# than useless. A structure case keeps this in step with the matcher in hooks.json.
BUILTIN_WRITE_TOOLS = ['Edit', 'Write', 'MultiEdit', 'NotebookEdit']


def write_targets(payload: dict | None = None) -> list:
    """Every path THIS tool call is about to write, whatever tool it is."""
    payload = payload or {}
    name = str(payload.get('tool_name') or '')
    tool_input = payload.get('tool_input') or {}
    if name == 'Bash':
        return bash_write_targets((tool_input or {}).get('command') or '')
    if name.startswith('mcp__'):
        return tool_input_paths(tool_input) if is_mcp_write(name) else []
    if name and name not in BUILTIN_WRITE_TOOLS:
        return []
    return tool_input_paths(tool_input)


# ---------- the command map: the only place the hooks learn what this repo runs ----------

_MAP_ROW = re.compile(r'^\|\s*([^|]+?)\s*\|\s*`([^`]+)`[^|]*\|')


def command_map(root: str) -> dict:
    """Parse the `| task | `command` |` table out of the project CLAUDE.md."""
    f = os.path.join(root, 'CLAUDE.md')
    out: dict = {}
    if not os.path.exists(f):
        return out
    try:
        with open(f, encoding='utf-8') as fh:
            text = fh.read()
    except OSError:
        return out
    for line in text.split('\n'):
        # text after the closing backtick (a note such as "report only") is allowed; `none` is a real answer
        m = _MAP_ROW.match(line)
        if m and not m.group(2).startswith('{{') and m.group(2).strip().lower() != 'none':
            out[m.group(1).strip().lower()] = m.group(2).strip()
    return out


_GATE_PATHS = re.compile(r'^(?:[-*][ \t]+)?gate paths \(([\w-]+)\):(.*)$', re.I | re.M)


def gate_paths(root: str) -> dict:
    """The repo's own ``Gate paths (label): `glob` `glob` `` lines in CLAUDE.md, as {label: globs}.

    A command-map row named `<task> (label)` is then required when a file matching its label's globs was edited.
    No line, no change: the globs are the repo's statement, and this hook guesses none.
    """
    out: dict = {}
    for label, rest in _GATE_PATHS.findall(read_text(os.path.join(root, 'CLAUDE.md'))):
        globs = [g.strip() for g in re.findall(r'`([^`]+)`', rest) if '{{' not in g]
        if globs:
            out.setdefault(label.lower(), []).extend(globs)
    return out


_BUCKET_BY_TASK = [
    (re.compile(r'typecheck|type-check|types'), 'typecheck'),
    (re.compile(r'lint|static analysis'), 'lint'),     # first, so a "lint and format" row stays lint
    (re.compile(r'format'), 'format'),
    (re.compile(r'e2e|end-to-end|integration'), 'e2e'),
    (re.compile(r'test'), 'test'),
    (re.compile(r'build|compile|bundle'), 'build'),
    (re.compile(r'dev|serve|run|start'), 'run'),
]


def command_rows(root: str) -> list:
    """Every command-map row that is a kind of check: [{ task, bucket, needle }]."""
    out = []
    for task, cmd in command_map(root).items():
        bucket = next((b for rx, b in _BUCKET_BY_TASK if rx.search(task)), None)
        needle = re.sub(r'\s+', ' ', re.sub(r'\{\{[^}]*\}\}', '', cmd)).strip().lower()
        if bucket and needle:
            out.append({'task': task, 'bucket': bucket, 'needle': needle})
    return out


def verification_needles(root: str) -> list:
    """The rows long enough to stand for a whole kind of check: [{ task, bucket, needle }]."""
    return [r for r in command_rows(root) if len(r['needle']) >= 4]


# ---------- session state (record-activity -> verify-dod) ----------

def state_file(root: str, session_id) -> str:
    d = os.path.join(root, '.claude', '.state')
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return os.path.join(d, 'session-' + re.sub(r'[^\w-]', '', session_id or 'unknown', flags=re.ASCII) + '.json')


def _empty_state() -> dict:
    return {'codeEdits': [], 'docEdits': [], 'verified': {}, 'rows': {}, 'stopBlocks': 0}


def load_state(root: str, session_id) -> dict:
    f = state_file(root, session_id)
    if not os.path.exists(f):
        return _empty_state()
    try:
        with open(f, encoding='utf-8') as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        return _empty_state()
    if not isinstance(state, dict):
        return _empty_state()
    for key, default in _empty_state().items():
        state.setdefault(key, default)
    if not isinstance(state['rows'], dict):
        state['rows'] = {}
    return state


def save_state(root: str, session_id, state: dict) -> None:
    try:
        with open(state_file(root, session_id), 'w', encoding='utf-8') as fh:
            json.dump(state, fh, indent=2, ensure_ascii=False)
    except OSError:
        pass


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


# Anything that is not prose or an asset counts as code, whatever the language.
_NON_CODE_EXT = {'.md', '.mdx', '.txt', '.rst', '.adoc', '.csv', '.tsv',
                 '.svg', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.pdf', '.lock'}


def is_code_file(rel_path) -> bool:
    if not rel_path:
        return False
    return os.path.splitext(rel_path)[1].lower() not in _NON_CODE_EXT
