"""Structure guard. Run: python -m pytest tests/test_structure.py

The plugin has two layers that live in directories, not in separate repos:
  core         - never names a language, framework or dependency manager
  stack-python - the Python layer, which names them on purpose
Skills are deliberately FLAT (nesting inside a plugin's skills/ is not a documented Claude Code
feature), so the layer of a skill is known from the lists below rather than from its path.
"""
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import warnings
from pathlib import Path

import pytest

from conftest import CLEARED_ENV, PLUGIN as ROOT
from lib.util import _BUCKET_BY_TASK, command_map, gate_paths, matches_any

CORE_SKILLS = ['setup-project', 'feature', 'plan-feature', 'analyze-plan', 'develop-feature',
               'write-tests', 'write-docs', 'review-pr', 'fix-bug']
STACK_SKILLS = []   # the Python layer is rules and hooks only; every skill is stack-neutral
# A plugin skill takes its command from frontmatter `name:` (unlike a project skill, where the
# directory name wins), so the directory can stay descriptive while the command stays short.
# This map is the single source of truth: the skills must match it, and no document may reference
# a command that is not in it. A mismatch here is what shipped once already - the docs said
# `/setup` and `/plan` while the skills were only reachable as `/setup-project` and `/plan-feature`.
COMMANDS = {
    'setup-project': 'setup',
    'feature': 'feature',
    'plan-feature': 'plan',
    'analyze-plan': 'analyze',
    'develop-feature': 'implement',
    'write-tests': 'write-tests',
    'write-docs': 'write-docs',
    'review-pr': 'review-pr',        # NOT `review`: /review is the bundled code-review alias and would shadow it
    'fix-bug': 'fix-bug',
}
# Claude Code's own commands. Referencing them is fine; naming a skill after one is not.
BUILTINS = ['mcp', 'context', 'plugin', 'compact', 'clear', 'config', 'init', 'help', 'rewind',
            'agents', 'doctor', 'review', 'code-review', 'login', 'feedback', 'loop', 'schedule', 'resume', 'rename']
# Commands we intend to build. Allowed in prose so a roadmap can name them; they must not be
# presented as available - keep them out of the constitution and out of a skill's instructions.
PLANNED = ['garden', 'techdebt', 'promote-rule', 'onboard', 'new-skill', 'handover', 'estimate',
           'release', 'security', 'refactor', 'adr', 'explain', 'verify', 'test', 'docs', 'pr', 'distill',
           'correct', 'trust-report']
PLANNED_OK_IN = ['README.md', 'CHANGELOG.md']

CORE_HOOKS = ['session-context.py', 'guard-git.py', 'guard-destructive.py', 'guard-protected-paths.py',
              'guard-plan-approval.py', 'record-activity.py', 'verify-dod.py', os.path.join('lib', 'util.py')]
# every stack hook is tagged with the stacks it serves
STACK_HOOKS = {'guard-dependency-manager.py': ['python', 'typescript'], 'format-changed.py': ['python', 'typescript']}
# every stack layer must stay complete or /setup cannot install it
# scripts in bin/ that are not hooks: as stack-neutral as the core hooks, never wired in hooks.json
CORE_SCRIPTS = ['context-cost.py']
REQUIRED_STACK_RULES = {
    'stack-python': ['python-tooling.md', 'python-core.md', 'testing-python.md', 'CLAUDE.stack-section.md'],
    'stack-typescript': ['ts-tooling.md', 'ts-core.md', 'testing-ts.md', 'CLAUDE.stack-section.md'],
}

SKIP_DIRS = {'.git', 'node_modules', '__pycache__', '.pytest_cache', '.venv', '.idea', '.serena'}
# local eval transcripts, by path: another folder may rightly be called `results`
SKIP_PATHS = {'evals/results', 'evals-spike'}


def read(path) -> str:
    return Path(path).read_text(encoding='utf-8')


def frontmatter(path):
    t = read(path)
    if not t.startswith('---\n'):
        return None
    end = t.find('\n---\n', 3)
    return None if end < 0 else t[4:end]


def keys(block: str) -> dict:
    return {m.group(1): m.group(2) for m in re.finditer(r'^([a-zA-Z_-]+):\s*(.*)$', block, re.M)}


def walk(directory) -> list:
    out = []
    for name in sorted(os.listdir(directory)):
        p = Path(directory) / name
        if name in SKIP_DIRS or (p.is_relative_to(ROOT) and rel(p) in SKIP_PATHS):
            continue
        out.extend(walk(p) if p.is_dir() else [p])
    return out


def rel(p) -> str:
    return os.path.relpath(p, ROOT).replace(os.sep, '/')


def report(fails, warns=()):
    for w in warns:
        warnings.warn(w)
    assert not fails, '\n' + '\n'.join(f'FAIL: {f}' for f in fails)


SKILL_DIRS = sorted(os.listdir(ROOT / 'skills'))
PLUGIN_NAME = json.loads(read(ROOT / '.claude-plugin' / 'plugin.json'))['name']
AGENT_FILES = [f[:-3] for f in sorted(os.listdir(ROOT / 'agents')) if f.endswith('.md')]
HOOKS = json.loads(read(ROOT / 'hooks' / 'hooks.json'))


def setup_text() -> str:
    files = [ROOT / 'skills' / 'setup-project' / f for f in ('SKILL.md', 'references/stack-python.md', 'references/stack-typescript.md', 'references/interview.md')]
    return '\n'.join(read(f) for f in files if f.exists())


# ---------------- skills (flat) ----------------

def test_skills_are_flat_named_and_complete():
    fails, warns = [], []
    for d in SKILL_DIRS:
        sd = ROOT / 'skills' / d
        f = sd / 'SKILL.md'
        if not sd.is_dir():
            fails.append(f'skills/{d} is not a directory')
            continue
        if not f.exists():
            fails.append(f'skills/{d} has no SKILL.md')
            continue
        b = frontmatter(f)
        if not b:
            fails.append(f'skills/{d}/SKILL.md has no frontmatter')
            continue
        k = keys(b)
        expected = COMMANDS.get(d)
        if expected is None:
            fails.append(f'skills/{d}: not in the COMMANDS map - declare its command name')
        elif k.get('name') != expected:
            fails.append(f'skills/{d}: frontmatter name "{k.get("name")}" but COMMANDS says the command is "{expected}" - '
                         "a plugin skill's command comes from name:, so the docs and the skill would disagree")
        if k.get('name') in BUILTINS:
            fails.append(f'skills/{d}: name "{k["name"]}" collides with a built-in command - the bare /{k["name"]} would never reach this skill')
        if len(k.get('description') or '') < 40:
            fails.append(f'skills/{d}: description too short to trigger reliably')
        text = read(f)
        if len(text.split('\n')) > 500:
            fails.append(f'skills/{d}/SKILL.md over the 500-line budget - move depth into references/')
        for ref in re.finditer(r'@(references/[\w./-]+\.md)', text):
            if not (sd / ref.group(1)).exists():
                fails.append(f'skills/{d}: missing {ref.group(1)}')
        # nesting would break discovery, so catch a stray subdirectory that looks like a nested skill
        for sub in os.listdir(sd):
            if sub != 'references' and (sd / sub).is_dir() and (sd / sub / 'SKILL.md').exists():
                fails.append(f'skills/{d}/{sub}/SKILL.md is a nested skill - plugin skills must stay flat')
    for s in CORE_SKILLS + STACK_SKILLS:
        if s not in SKILL_DIRS:
            fails.append(f'skill "{s}" is listed in this test\'s layer map but missing from skills/')
    for d in SKILL_DIRS:
        if d not in CORE_SKILLS + STACK_SKILLS:
            warns.append(f"skills/{d} is not in this test's layer map - add it to CORE_SKILLS or STACK_SKILLS")
    report(fails, warns)


# ---------------- forked skills ----------------
# A gate that the caller may or may not run in a fresh context is a request, not a gate: the context that
# wrote the plan is the worst judge of it, and prose cannot stop it from judging itself. `context: fork` is
# the mechanism, so the skills below must carry it rather than ask for it.
# The `agent:` is the part that fails silently: with no agent (or one that does not resolve) a fork runs as
# `general-purpose`, which has Edit and Write - a "read-only" gate that can rewrite the plan it is judging.
MUST_FORK = ['analyze-plan']
BUILTIN_AGENTS = ['Explore', 'Plan', 'general-purpose']


def test_forked_skills_name_a_real_write_free_agent():
    fails = []
    for d in SKILL_DIRS:
        f = ROOT / 'skills' / d / 'SKILL.md'
        b = f.exists() and frontmatter(f)
        if not b:
            continue
        k = keys(b)
        forked = k.get('context') == 'fork'
        if d in MUST_FORK and not forked:
            fails.append(f'skills/{d}: no "context: fork" - it is a read-only gate, and a fork asked for in prose is not a mechanism')
        if not forked:
            if k.get('agent'):
                fails.append(f'skills/{d}: "agent:" without "context: fork" - the field only applies to a forked skill')
            if k.get('background'):
                fails.append(f'skills/{d}: "background:" without "context: fork" - the field only applies to a forked skill')
            continue
        # a plugin agent registers under its scoped id (`<plugin>:<name>`), which is what `agent:` must name
        a = k.get('agent')
        if not a:
            fails.append(f'skills/{d}: "context: fork" with no "agent:" - it would fork into general-purpose, which has write tools')
        elif a not in BUILTIN_AGENTS:
            scoped = a.startswith(f'{PLUGIN_NAME}:')
            bare = a[len(PLUGIN_NAME) + 1:] if scoped else a
            if not scoped:
                fails.append(f'skills/{d}: agent "{a}" is not a built-in and is not scoped - a plugin agent resolves as "{PLUGIN_NAME}:{a}"')
            elif bare not in AGENT_FILES:
                fails.append(f'skills/{d}: agent "{a}" has no agents/{bare}.md - the fork would fall back to general-purpose, silently')
        if d in MUST_FORK and k.get('background') != 'false':
            fails.append(f'skills/{d}: a gate must set "background: false" - a backgrounded fork lets the caller implement while the verdict is still being written')
    report(fails)


# ---------------- agents ----------------

def test_agents_have_frontmatter_a_matching_name_and_a_description():
    fails, warns = [], []
    for a in sorted(os.listdir(ROOT / 'agents')):
        if not a.endswith('.md'):
            continue
        b = frontmatter(ROOT / 'agents' / a)
        if not b:
            fails.append(f'agents/{a} has no frontmatter')
            continue
        k = keys(b)
        if k.get('name') != a[:-3]:
            fails.append(f'agents/{a}: name "{k.get("name")}" !== filename')
        if not k.get('description'):
            fails.append(f'agents/{a}: no description')
        if not k.get('tools'):
            warns.append(f'agents/{a}: no explicit tools allowlist (it will inherit everything)')
    report(fails, warns)


# ---------------- rules: an inert two-layer library ----------------

def test_rules_library_layers_budgets_and_required_stack_rules():
    fails, warns = [], []
    claude_md = ROOT / 'rules' / 'core' / 'CLAUDE.template.md'
    if not claude_md.exists():
        fails.append('rules/core/CLAUDE.template.md is missing')
    else:
        n = len(read(claude_md).split('\n'))
        if n > 200:
            fails.append(f'rules/core/CLAUDE.template.md is {n} lines (budget 200)')
    for layer in ('core', 'stack-python', 'stack-typescript'):
        d = ROOT / 'rules' / layer
        if not d.exists():
            fails.append(f'rules/{layer}/ is missing')
            continue
        for r in sorted(f for f in os.listdir(d) if f.endswith('.md')):
            if r.startswith('CLAUDE.'):
                continue  # templates and fragments, not path-scoped rules
            where = f'rules/{layer}/{r}'
            b = frontmatter(d / r)
            if not b:
                warns.append(f'{where}: no frontmatter')
                continue
            if 'paths:' not in b:
                # in a stack layer this is context every session pays for, so it fails rather than warns
                (fails if layer.startswith('stack-') else warns).append(f'{where}: no paths: globs - it would load unconditionally, every session')
            lines = len(read(d / r).split('\n'))
            if lines > 130:
                warns.append(f'{where} is {lines} lines (target <=120)')
    for layer, required in REQUIRED_STACK_RULES.items():
        for r in required:
            if not (ROOT / 'rules' / layer / r).exists():
                fails.append(f'rules/{layer}/{r} is missing - the layer is incomplete')
    report(fails, warns)


# the changelog is history and docs/features are working notes: both may name a file that is gone
def shipped_markdown() -> list:
    roots = [walk(ROOT / d) for d in ('agents', 'rules', 'skills', 'templates')]
    return [p for p in sum(roots, []) if p.suffix == '.md'] + [ROOT / f for f in ('README.md', 'CONTRIBUTING.md')]


# a rule file named by its library path, by its installed path, or as the testing rules by bare name
_RULE_REFERENCE = re.compile(r'\brules/(core|stack-[a-z]+)/([\w.-]+\.md)\b|\.claude/rules/([\w-]+\.md)\b|`(testing\.md)`')
_RULE_CITATION = re.compile(r'(?:\btesting rule|`testing\.md` rule) (\d+)')


def test_every_referenced_rule_file_exists():
    names = {p.name for p in walk(ROOT / 'rules')}
    fails = []
    for p in shipped_markdown():
        for m in _RULE_REFERENCE.finditer(read(p)):
            layer, library_name, installed, bare = m.groups()
            found = (ROOT / 'rules' / layer / library_name).exists() if layer else (installed or bare) in names
            if not found:
                fails.append(f'{rel(p)} refers to "{m.group(0)}", which does not exist')
    report(fails)


def test_every_cited_testing_rule_number_exists():
    core = ROOT / 'rules' / 'core' / 'testing.md'
    numbers = set(re.findall(r'^(\d+)\. ', read(core), re.M)) if core.exists() else set()
    fails = [f'{rel(p)} cites testing rule {n}, which rules/core/testing.md does not have'
             for p in shipped_markdown() for n in _RULE_CITATION.findall(read(p)) if n not in numbers]
    report(fails)


@pytest.mark.parametrize('file', ['src/orders.test.ts', 'web/src/a.spec.tsx', 'tests/test_orders.py', 'api/orders_test.py',
                                  'pkg/orders_test.go', 'src/test/java/OrdersTest.java', 'app/__tests__/a.js'])
def test_the_core_testing_rules_load_for_test_files_only(file):
    globs = rule_globs(ROOT / 'rules' / 'core' / 'testing.md')
    assert matches_any(file, globs), f'{file} is not covered by {globs}'
    assert not matches_any('src/orders/latest.py', globs)


def rule_globs(path) -> list:
    return re.findall(r'^\s+- "([^"]+)"$', frontmatter(path) or '', re.M)


def test_typescript_rule_paths_reach_typescript_files_and_no_python_file():
    layer = ROOT / 'rules' / 'stack-typescript'
    expected = {'ts-tooling.md': ['package.json', 'apps/web/tsconfig.build.json', 'pnpm-lock.yaml'],
                'ts-core.md': ['a.ts', 'apps/web/src/a.tsx', 'scripts/a.mts', 'a.cts'],
                'testing-ts.md': ['a.test.ts', 'apps/web/src/a.spec.tsx', 'packages/ui/__tests__/a.ts', 'test/app.e2e-spec.ts']}
    for name, paths in expected.items():
        globs = rule_globs(layer / name)
        for p in paths:
            assert matches_any(p, globs), f'{name} does not load for {p}'
    for f in sorted(layer.glob('*.md')):
        if f.name.startswith('CLAUDE.'):
            continue
        for p in ('a.py', 'src/pkg/a.py', 'tests/test_a.py'):
            assert not matches_any(p, rule_globs(f)), f'{f.name} loads for {p}'


# A plan is copied from this block, comments and all. An example signature in it once approved every unsigned plan.
def test_the_plan_template_shows_no_line_that_could_pass_for_a_signature():
    template = read(ROOT / 'skills' / 'plan-feature' / 'references' / 'plan-template.md')
    block = template.split('## plan.md')[1].split('```markdown\n')[1].split('\n```')[0]
    lines = [l for l in block.split('\n') if 'approved-by:' in l.lower()]
    assert lines == ['Approved-by:'], lines


def test_stack_sections_hold_no_table_rows_and_their_rule_ids_do_not_collide():
    ids = {}
    for layer in REQUIRED_STACK_RULES:
        text = read(ROOT / 'rules' / layer / 'CLAUDE.stack-section.md')
        assert not re.search(r'^\|', text, re.M), f'{layer}: a table row here would replace a command-map row'
        ids[layer] = set(re.findall(r'\*\*([A-Z]+\d+)\*\*', text))
        assert ids[layer], layer
    ids['core'] = set(re.findall(r'\*\*([A-Z]+\d+)\*\*', read(ROOT / 'rules' / 'core' / 'CLAUDE.template.md')))
    every = [i for s in ids.values() for i in s]
    assert len(every) == len(set(every)), ids


# A label that changes which gate a row belongs to fails silently: `typescript` contains `types`.
def test_every_labelled_command_row_setup_names_stays_in_its_plain_rows_bucket():
    def bucket(task):
        return next((b for rx, b in _BUCKET_BY_TASK if rx.search(task)), None)

    labelled = re.findall(r'`([a-z][a-z ]*?) \((?:ts|py)\)`', read(ROOT / 'skills' / 'setup-project' / 'SKILL.md'))
    assert 'lint' in labelled
    for task in labelled:
        for label in ('ts', 'py'):
            assert bucket(f'{task} ({label})') == bucket(task), f'{task} ({label})'


def test_setup_labels_a_check_only_one_stack_has():
    step = next(l for l in read(ROOT / 'skills' / 'setup-project' / 'SKILL.md').split('\n')
                if l.startswith('**Command map with two stacks.**'))
    assert 'A check only one stack has' in step and '`typecheck (ts)`' in step and 'keep the file pattern' in step
    assert 'always write them' in step
    assert 'keeps its plain name' not in step
    for stack, label in [('python', 'py'), ('typescript', 'ts')]:
        assert f'`typecheck ({label})`' in reference_text(stack), stack


# /setup copies these lines into a two-stack CLAUDE.md; one the hook cannot read leaves either row enough, silently.
@pytest.mark.parametrize('stack, label, edited', [
    ('python', 'py', ['app/a.py', 'pyproject.toml']),
    ('typescript', 'ts', ['web/src/a.tsx', 'a.mjs', 'web/package.json', 'tsconfig.build.json'])])
def test_each_stack_reference_gives_a_gate_paths_line_the_hook_reads(tmp_path, stack, label, edited):
    reference = read(ROOT / 'skills' / 'setup-project' / 'references' / f'stack-{stack}.md')
    (tmp_path / 'CLAUDE.md').write_text(reference, encoding='utf-8')
    paths = gate_paths(str(tmp_path))
    assert list(paths) == [label]
    assert [f for f in edited if not matches_any(f, paths[label])] == []


# A repo without i18n fills `{{I18N_NOTE}}` with nothing, and the rule must still be one it can follow.
def test_rule_d7_asks_for_i18n_keys_only_where_the_repo_has_i18n():
    template = read(ROOT / 'rules' / 'core' / 'CLAUDE.template.md')
    d7 = next(l for l in template.split('\n') if l.startswith('- **D7**')).replace('{{I18N_NOTE}}', '')
    assert d7.startswith('- **D7** Where the repo has i18n,') and 'Without i18n,' in d7
    assert 'i18n keys only' not in d7


def test_every_placeholder_in_the_rules_library_is_documented_in_setup():
    # every {{PLACEHOLDER}} in the rules library must be documented in /setup, or nothing fills it
    text = setup_text()
    placeholders = set()
    for layer in sorted(p.name for p in (ROOT / 'rules').iterdir() if p.is_dir()):
        d = ROOT / 'rules' / layer
        if d.exists():
            for r in (f for f in os.listdir(d) if f.endswith('.md')):
                placeholders.update(re.findall(r'\{\{([A-Z0-9_]+)\}\}', read(d / r)))
    report([f'placeholder {{{{{ph}}}}} is used in rules/ but not documented in setup-project - nothing would fill it'
            for ph in sorted(placeholders) if ph not in text])


STACKS_LINE = re.compile(r'^Stacks:\s*(.+)$', re.M)   # the contract in CONTRIBUTING.md; hooks and /setup re-runs read it


def known_stacks() -> list:
    """A stack is known to /setup when its reference exists: skills/setup-project/references/stack-<name>.md."""
    return sorted(p.stem[len('stack-'):] for p in (ROOT / 'skills' / 'setup-project' / 'references').glob('stack-*.md'))


def test_stacks_line_in_the_template_matches_the_contract():
    # the line is plain text: bold or backticks would end up inside the captured value
    template = read(ROOT / 'rules' / 'core' / 'CLAUDE.template.md')
    lines = [l for l in template.split('\n') if l.startswith('Stacks:')]
    fails = []
    if lines != ['Stacks: {{STACKS}}']:
        fails.append(f'rules/core/CLAUDE.template.md must hold exactly one line "Stacks: {{{{STACKS}}}}", found {lines}')
    known = known_stacks()
    for sample in ('Stacks: python', 'Stacks: typescript', 'Stacks: python, typescript', 'Stacks: none'):
        for v in (v.strip() for v in STACKS_LINE.search(sample).group(1).split(',')):
            if v != 'none' and v not in known:
                fails.append(f'"{sample}": {v} has no skills/setup-project/references/stack-{v}.md')
    contributing = read(ROOT / 'CONTRIBUTING.md')
    if STACKS_LINE.pattern not in contributing:
        fails.append(f'CONTRIBUTING.md must state the contract regex {STACKS_LINE.pattern} verbatim')
    if 'no bold' not in contributing:
        fails.append('CONTRIBUTING.md must say the Stacks: line is plain text (no bold, no backticks)')
    report(fails)


def test_setup_prose_asks_the_stack_before_copying_and_names_the_rerun_rules():
    text = setup_text()
    skill = read(ROOT / 'skills' / 'setup-project' / 'SKILL.md')
    must = ['AskUserQuestion', 'pyproject.toml', 'requirements', 'package.json', 'tsconfig.json', 'Stacks:', 'Stacks: none',
            'two levels', 'node_modules', 'the user\'s answer wins', 'delete nothing', 'never append', 'no `Stacks:` line', 'already installed', 'Do not create a stub']
    fails = [f'setup-project does not mention "{m}"' for m in must if m.lower() not in text.lower()]
    if re.search(r'not python,? skip', text, re.I):
        fails.append('setup-project still skips the stack step for a non-Python repo - it must branch per stack')
    i_stack, i_write = skill.find('## Step 1.5'), skill.find('## Step 4 ')
    if not 0 <= i_stack < i_write:
        fails.append('setup-project: the stack question (Step 1.5) must come before the config is written (Step 4)')
    report(fails)


def reference_text(stack: str) -> str:
    return read(ROOT / 'skills' / 'setup-project' / 'references' / f'stack-{stack}.md')


def manifest_of(text: str) -> list:
    m = re.search(r'^## Export manifest\n(.*?)(?=^## |\Z)', text, re.M | re.S)
    return re.findall(r'^- `([^`]+)`', m.group(1), re.M) if m else []


def export_manifest(stack: str) -> list:
    """The `## Export manifest` bullet list of skills/setup-project/references/stack-<stack>.md."""
    return manifest_of(reference_text(stack))


def optional_files(stack: str) -> list:
    """(path, dependency) pairs of a reference's `## Optional files` section: copied only for a repo that has it."""
    text = read(ROOT / 'skills' / 'setup-project' / 'references' / f'stack-{stack}.md')
    m = re.search(r'^## Optional files\n(.*?)(?=^## |\Z)', text, re.M | re.S)
    return re.findall(r'^- `([^`]+)` — `([^`]+)`$', m.group(1), re.M) if m else []


def test_optional_framework_files_exist_name_a_dependency_and_stay_out_of_the_core_files():
    optional = optional_files('typescript')
    assert [dep for _, dep in optional] == ['react', '@nestjs/core', 'react-native']
    manifest = export_manifest('typescript')
    for path, _ in optional:
        assert (ROOT / path).exists(), path
        assert path not in manifest, f'{path} would be copied into every repo'
        assert len(read(ROOT / path).split('\n')) <= 50, path
    for name in REQUIRED_STACK_RULES['stack-typescript']:
        assert not re.search(r'react|nestjs', read(ROOT / 'rules' / 'stack-typescript' / name), re.I), name


def test_export_sets_for_python_typescript_and_both_do_not_overlap():
    fails = []
    stacks = known_stacks()
    sets = {s: export_manifest(s) for s in stacks}
    for s, files in sets.items():
        if not files:
            fails.append(f'references/stack-{s}.md has no "## Export manifest" bullet list')
        if len(files) != len(set(files)):
            fails.append(f'stack-{s} manifest lists a file twice')
        for f in files:
            for o in stacks:
                if o != s and re.search(rf'(?<![a-z]){o}(?![a-z])', f):
                    fails.append(f'stack-{s} manifest names stack-{o}\'s file: {f}')
        # a stack ships once its core rule file exists; its path list can land before that
        shipped = any((ROOT / 'rules' / f'stack-{s}').glob('*-core.md'))
        for f in files:
            if (shipped or f.endswith('/protected-paths.md')) and not (ROOT / f).exists():
                fails.append(f'stack-{s} manifest lists {f}, which does not exist')
        # completeness: a shipped file that is not in the manifest would never be exported
        for d in (ROOT / 'rules' / f'stack-{s}', ROOT / 'templates' / f'stack-{s}'):
            if d.exists():
                for p in sorted(d.iterdir()):
                    if not p.name.startswith('.') and rel(p) not in files + [o for o, _ in optional_files(s)]:
                        fails.append(f'{rel(p)} exists but is not in the stack-{s} manifest, so /setup would never copy it')
    both = [f for files in sets.values() for f in files]
    if len(both) != len(set(both)):
        fails.append('the Both export set contains a file twice')
    report(fails)


# ---------------- what lands in .claude/rules/ for each stack answer ----------------
# /setup is a prompt, so there is no installer to run. These read the instructions it follows.

def core_rules(skill: str) -> list:
    """The files step 4 of /setup puts in .claude/rules/ whatever the stack."""
    named = re.search(r'^2\. `\.claude/rules/` — (.+?) from `rules/core/`', skill, re.M)
    assert named, 'SKILL.md step 4 item 2 no longer reads "`.claude/rules/` — `a` and `b` from `rules/core/`"'
    templates = re.findall(r'^\d\. `\.claude/rules/([^`]+)` from `templates/`', skill, re.M)
    files = re.findall(r'`([^`]+)`', named.group(1)) + templates
    step = re.search(r'^## Step 4 —.*?(?=^## )', skill, re.M | re.S).group(0)
    missed = set(re.findall(r'`\.claude/rules/([\w.-]+)`', step)) - set(files)
    assert not missed, f'SKILL.md step 4 installs {missed} in words this test does not read'
    return files


def stack_rules(reference: str) -> list:
    """A reference's manifest under installed names: renamed where a "`source` to `target`" bullet says so.
    A `CLAUDE.*` file is appended to CLAUDE.md and `permissions-deny.json` is merged into settings.json, so neither
    is a rules file.
    """
    renamed = dict(re.findall(r'^- `([^`]+)` to `\.claude/rules/([^`]+)`', reference, re.M))
    return [renamed.get(f, f.rsplit('/', 1)[1]) for f in manifest_of(reference)
            if not f.rsplit('/', 1)[1].startswith('CLAUDE.') and f.rsplit('/', 1)[1] != 'permissions-deny.json']


def installed_rules(stacks, references=None) -> list:
    references = references or {s: reference_text(s) for s in stacks}
    skill = read(ROOT / 'skills' / 'setup-project' / 'SKILL.md')
    return sorted(core_rules(skill) + [f for s in stacks for f in stack_rules(references[s])])


CORE_INSTALLED = ['destructive-commands.txt', 'protected-paths.md', 'testing.md']
INSTALLED = {
    'python': ['destructive-commands.python.txt', 'protected-paths.python.md', 'python-core.md', 'python-tooling.md',
               'testing-python.md'],
    'typescript': ['destructive-commands.typescript.txt', 'protected-paths.typescript.md', 'testing-ts.md',
                   'ts-core.md', 'ts-tooling.md'],
}
ANSWERS = [['python'], ['typescript'], ['python', 'typescript']]


@pytest.mark.parametrize('stacks', ANSWERS, ids='+'.join)
def test_each_stack_answer_installs_exactly_these_rule_files(tmp_path, stacks):
    expected = sorted(CORE_INSTALLED + [f for s in stacks for f in INSTALLED[s]])
    assert installed_rules(stacks) == expected
    # the budget export also counts every optional framework file, the worst case, and no `.txt` file loads
    optional = [path.rsplit('/', 1)[1] for s in stacks for path, _ in optional_files(s)]
    budget = sorted(n[len('.claude/rules/'):] for n in build_export(ROOT, stacks, tmp_path) if n.startswith('.claude/rules/'))
    assert budget == sorted([f for f in expected if f.endswith('.md')] + optional)


@pytest.mark.parametrize('find, replace', [
    ('- `rules/stack-python/python-core.md`\n',
     '- `rules/stack-python/python-core.md`\n- `rules/stack-python/extra.md`\n'),
    ('- `rules/stack-python/python-core.md`\n', ''),
    ('to `.claude/rules/protected-paths.python.md`', 'to `.claude/rules/paths.python.md`'),
], ids=['added', 'dropped', 'renamed'])
def test_a_change_to_an_export_changes_the_installed_list(find, replace):
    text = reference_text('python')
    assert text.count(find) == 1
    assert installed_rules(['python'], {'python': text.replace(find, replace)}) != installed_rules(['python'])


# ---------------- context budget ----------------

# Lines every session pays for in a freshly set-up repo: CLAUDE.md, the docs it imports and the rule files without
# `paths:`. A line is what `wc -l` counts. Raising this is a decision to make in review, not a way to get green.
CONTEXT_CEILING = 250


def context_counter():
    spec = importlib.util.spec_from_file_location('context_cost', ROOT / 'bin' / 'context-cost.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.always_loaded


def build_export(plugin, stacks, repo) -> dict:
    """What /setup installs for `stacks`, as far as loading goes. Returns installed path -> source path(s).

    The rule folders are read whole, so a new rule file is counted without being registered anywhere.
    """
    sources = {}

    def install(source, name, text=None):
        target = repo / name
        assert name not in sources, f'{source} and {sources[name]} would both install as {name}'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(read(plugin / source) if text is None else text, encoding='utf-8')
        sources[name] = source

    parts = ['rules/core/CLAUDE.template.md'] + [f'rules/stack-{s}/CLAUDE.stack-section.md' for s in stacks]
    install(' + '.join(parts), 'CLAUDE.md', ''.join(read(plugin / p) for p in parts))
    for layer in ['core'] + [f'stack-{s}' for s in stacks]:
        for rule in sorted((plugin / 'rules' / layer).glob('*.md')):
            if rule.name.startswith('CLAUDE.'):
                continue
            stack_list = layer != 'core' and rule.name == 'protected-paths.md'
            name = f'protected-paths.{layer[len("stack-"):]}.md' if stack_list else rule.name
            install(f'rules/{layer}/{rule.name}', f'.claude/rules/{name}')
    for doc in sorted((plugin / 'templates').glob('*.md')):
        if doc.name == 'PULL_REQUEST_TEMPLATE.md':
            continue    # /setup puts it under .github/, not docs/
        install(f'templates/{doc.name}', f'docs/{doc.name}')
    return sources


def context_budget(plugin, stacks, repo):
    """(total, counted source paths with their lines) for one export."""
    sources = build_export(plugin, stacks, repo)
    counted = {}
    for path, n in context_counter()(repo):
        name = os.path.relpath(path.resolve(), repo.resolve()).replace(os.sep, '/')
        assert name in sources, f'{path} is imported but is not part of the export'
        counted[sources[name]] = n
    return sum(counted.values()), counted


def budget_failure(stacks, total, counted):
    if total <= CONTEXT_CEILING:
        return None
    files = '\n'.join(f'  {n:4}  {source}' for source, n in sorted(counted.items(), key=lambda c: (-c[1], c[0])))
    return (f'{" + ".join(stacks)} export: {total} lines load in every session, ceiling {CONTEXT_CEILING}.\n{files}\n'
            'Give the new rule file `paths:`, or cut lines (CONTRIBUTING.md, "Context budget").')


EXPORTS = [[s] for s in known_stacks()] + [known_stacks()]


@pytest.mark.parametrize('stacks', EXPORTS, ids='+'.join)
def test_every_export_stays_under_the_context_ceiling(tmp_path, stacks):
    total, counted = context_budget(ROOT, stacks, tmp_path)
    # a counter that silently counts nothing would pass any ceiling
    imported = ('AGENT_TOOLING', 'ARCHITECTURE', 'BUSINESS_MODEL', 'DOMAIN_GLOSSARY')
    assert {f'templates/{doc}.md' for doc in imported} <= set(counted)
    # installed, but no session carries them: path-scoped rules, and CLAUDE.md only points at the runbook
    on_demand = {'rules/core/protected-paths.md', 'rules/core/testing.md', 'templates/RUNBOOK.md'}
    assert on_demand <= set(build_export(ROOT, stacks, tmp_path).values())
    assert not on_demand & set(counted)
    failure = budget_failure(stacks, total, counted)
    assert not failure, failure


@pytest.mark.parametrize('layer', ['core', 'stack-typescript'])
def test_breaking_the_context_ceiling_names_the_rule_file(tmp_path, layer):
    plugin = tmp_path / 'plugin'
    for folder in ('rules', 'templates'):
        shutil.copytree(ROOT / folder, plugin / folder)
    (plugin / 'rules' / layer / 'too-big.md').write_text('---\ndescription: d\n---\n' + 'rule\n' * CONTEXT_CEILING)
    total, counted = context_budget(plugin, ['typescript'], tmp_path / 'repo')
    assert f'rules/{layer}/too-big.md' in budget_failure(['typescript'], total, counted)


# ---------------- the README says what each answer installs, and what it costs ----------------

# what /setup writes that the rule lists and the budget export do not cover -> the words of /setup that write it
WRITTEN_ELSEWHERE = {
    '.claude/settings.json': '`.claude/settings.json` from `templates/settings.project.json`',
    '.mcp.json': '`.mcp.json` (repo root',
    'docs/decisions/ADR-000-template.md': '`decisions/` (+ the ADR template)',
    'docs/features/FEATURE-template.md': '`features/`',
    '.github/PULL_REQUEST_TEMPLATE.md': '`.github/PULL_REQUEST_TEMPLATE.md`',
    '.github/workflows/agent-checks.yml': '`.github/workflows/agent-checks.yml`',
}
ANSWER_ROWS = {'Python': ['python'], 'TypeScript': ['typescript'], 'Both': ['python', 'typescript'], '`Stacks: none`': []}


def readme_part(readme: str, title: str) -> str:
    """The text under a heading, up to the next heading of the same or a higher level."""
    level = len(title.split(' ')[0])
    m = re.search(rf'^{re.escape(title)}\n(.*?)(?=^#{{1,{level}}} |\Z)', readme, re.M | re.S)
    return m.group(1) if m else ''


def listed_files(readme: str, group: str) -> list:
    part = readme_part(readme_part(readme, '### What each answer installs'), f'#### {group}')
    return sorted(re.findall(r'^\| `([^`]+)` \|', part, re.M))


def readme_install_fails(readme: str, tmp_path) -> list:
    skill = read(ROOT / 'skills' / 'setup-project' / 'SKILL.md')
    # the budget export covers CLAUDE.md and docs/; the rule folder, the .txt files included, comes from /setup's lists
    covered = [n for n in build_export(ROOT, [], tmp_path / 'every') if not n.startswith('.claude/rules/')]
    expected = {
        'Every repo': covered + [f'.claude/rules/{f}' for f in core_rules(skill)] + list(WRITTEN_ELSEWHERE),
        'Python adds': [f'.claude/rules/{f}' for f in stack_rules(reference_text('python'))],
        'TypeScript adds': [f'.claude/rules/{f}' for f in stack_rules(reference_text('typescript'))],
        'Only where a framework is used': [f'.claude/rules/{path.rsplit("/", 1)[1]}'
                                           for path, _ in optional_files('typescript')],
    }
    fails = [f'"{group}" lists {listed_files(readme, group)}, /setup installs {sorted(files)}'
             for group, files in expected.items() if listed_files(readme, group) != sorted(files)]
    costs = readme_part(readme, '### What it costs in context')
    for label, stacks in ANSWER_ROWS.items():
        total, _ = context_budget(ROOT, stacks, tmp_path / ('-'.join(stacks) or 'none'))
        row = re.search(rf'^\| {re.escape(label)} \| (\d+) \|$', costs, re.M)
        if not row or int(row.group(1)) != total:
            fails.append(f'"{label}" loads {total} lines, the README says {row.group(1) if row else "nothing"}')
    return fails


def test_the_readme_lists_what_setup_installs_and_what_it_costs(tmp_path):
    fails = [f'/setup no longer says "{words}": check that it still writes {path}'
             for path, words in WRITTEN_ELSEWHERE.items() if words not in setup_text()]
    # the two docs/ files no other check follows: the template each is copied from must still be there
    fails += [f'templates/{path[len("docs/"):]} is gone, so /setup cannot write {path}'
              for path in WRITTEN_ELSEWHERE if path.startswith('docs/') and not (ROOT / 'templates' / path[len('docs/'):]).exists()]
    report(fails + readme_install_fails(read(ROOT / 'README.md'), tmp_path))


@pytest.mark.parametrize('find, replace', [
    ('| `.mcp.json` |', '| `extra.md` | x |\n| `.mcp.json` |'),
    ('| `.claude/rules/python-core.md` |', '| python-core |'),
    ('| Both | ', '| Both | 1'),
], ids=['added', 'dropped', 'line-count'])
def test_a_wrong_readme_install_list_fails(tmp_path, find, replace):
    readme = read(ROOT / 'README.md')
    assert readme.count(find) == 1
    assert readme_install_fails(readme.replace(find, replace), tmp_path)


# ---------------- CONTRIBUTING says what adding a stack takes ----------------

# the test lists a stack has to be added to, and the plugin's own files no export manifest can name
STACK_TEST_LISTS = ['REQUIRED_STACK_RULES', 'STACK_HOOKS', 'INSTALLED', 'ANSWERS', 'ANSWER_ROWS', 'STACK_DENY',
                    'STACK_TERMS', 'STACK_TERMS_CASED', 'PROSE_TERMS', 'FIXTURE_LOGS', 'optional_files', 'tests/test_hooks.py', 'PYTHON_ONLY', 'TS_VALUES',
                    'NODE_LOCKS']
STACK_PLUGIN_FILES = ['skills/setup-project/references/stack-<name>.md', 'skills/setup-project/SKILL.md',
                      'bin/guard-dependency-manager.py', 'bin/format-changed.py', 'bin/session-context.py',
                      'templates/github/workflows/agent-checks.yml', 'evals/fixtures/build.py',
                      '.claude-plugin/plugin.json', '.claude-plugin/marketplace.json']


def generalised(path: str) -> str:
    """A TypeScript manifest path as any stack's: <name> for the stack, <abbr> for its short form."""
    path = path.replace('stack-typescript', 'stack-<name>').replace('/ts-', '/<abbr>-')
    return path.replace('testing-ts.md', 'testing-<abbr>.md').replace('.ts.txt', '.<abbr>.txt')


def stack_checklist_fails(contributing: str) -> list:
    part = readme_part(contributing, '### Adding a stack')
    names = [generalised(p) for p in export_manifest('typescript')] + STACK_PLUGIN_FILES + STACK_TEST_LISTS
    return [f'"Adding a stack" does not name {n}' for n in names if f'`{n}`' not in part]


def test_the_stack_checklist_names_every_file_and_test_list():
    report(stack_checklist_fails(read(ROOT / 'CONTRIBUTING.md')))


@pytest.mark.parametrize('name', ['STACK_DENY', 'rules/stack-<name>/<abbr>-core.md'])
def test_a_stack_checklist_with_a_name_removed_fails(name):
    text = read(ROOT / 'CONTRIBUTING.md')
    assert text.count(f'`{name}`') >= 1
    assert stack_checklist_fails(text.replace(f'`{name}`', 'x'))


# ---------------- the changelog's release entries ----------------

# `## X.Y.Z — date`, as the first release wrote it with a trailing dot. `## Unreleased` is no release and is not held
RELEASE = re.compile(r'^## (\d+\.\d+\.\d+) — \d{4}-\d\d-\d\d(?: ·)?\n(.*?)(?=^## |\Z)', re.M | re.S)


def releases(changelog: str) -> list:
    """(version, body) of every release entry, newest first, as the file orders them."""
    return RELEASE.findall(changelog)


def release_order_fails(changelog: str) -> list:
    found = releases(changelog)
    if not found:
        return ['CHANGELOG.md has no release entry shaped "## X.Y.Z — date"']
    version, body = found[0]
    headings = re.findall(r'^### (.+)$', body, re.M)
    return [] if headings[:1] == ['Deleted'] else [f'{version} must start with "### Deleted", it has {headings}']


def test_the_newest_release_entry_leads_with_what_was_deleted():
    report(release_order_fails(read(ROOT / 'CHANGELOG.md')))


def test_a_release_entry_with_something_above_deleted_fails():
    text = read(ROOT / 'CHANGELOG.md')
    version, body = releases(text)[0]
    assert release_order_fails(text.replace(body, body.replace('### Deleted', '### Added\n- x\n\n### Deleted', 1)))
    # an unreleased entry on top has nothing it must delete
    assert not release_order_fails(text.replace('\n## ', '\n## Unreleased\n\n### Added\n- x\n\n## ', 1))


def test_the_0_2_1_entry_lists_its_known_issues():
    body = dict(releases(read(ROOT / 'CHANGELOG.md')))['0.2.1']
    part = readme_part(body, '### Known issues')
    assert len(re.findall(r'^- ', part, re.M)) == 6


# Installed copies update only when the version moves, so it follows the newest release entry.
def version_fails(version: str, changelog: str) -> list:
    newest = releases(changelog)[0][0]
    return [] if version == newest else [f'plugin.json says {version}, the newest changelog release is {newest}']


def test_the_plugin_version_is_the_newest_release_in_the_changelog():
    manifest = json.loads(read(ROOT / '.claude-plugin' / 'plugin.json'))
    report(version_fails(manifest['version'], read(ROOT / 'CHANGELOG.md')))


def test_the_version_check_skips_unreleased_and_catches_a_difference():
    changelog = '## Unreleased\n\ntext\n\n## 1.2.3 — 2030-01-01\n\n### Deleted\n- x\n\n## 1.0.0 — 2029-01-01 ·\n'
    assert not version_fails('1.2.3', changelog)
    assert version_fails('1.0.0', changelog)


# The universal list is no longer in context unprompted, and it holds a repo's own no-touch zones.
@pytest.mark.parametrize('path', ['agents/code-reviewer.md', 'skills/analyze-plan/references/gate-checklist.md',
                                  'skills/review-pr/SKILL.md', 'skills/review-pr/references/review-checklist.md'])
def test_every_protected_path_check_says_to_read_the_lists(path):
    assert re.search(r'[Rr]ead [^\n]*`\.claude/rules/protected-paths\*\.md`', read(ROOT / path)), path


def test_setup_reports_the_context_cost_with_a_script_that_exists():
    command = 'python3 "${CLAUDE_PLUGIN_ROOT}/bin/context-cost.py" .'
    assert command in read(ROOT / 'skills' / 'setup-project' / 'SKILL.md')
    assert all((ROOT / 'bin' / s).exists() for s in CORE_SCRIPTS)


# ---------------- test isolation ----------------

# Read by a script in bin/, and left alone by the test run for the reason given.
SET_BY_TESTS = {
    'CLAUDE_PROJECT_DIR': 'the runner sets it to the fixture repo',
    'CLAUDE_PLUGIN_ROOT': 'the runner sets it to this checkout',
    'HOME': 'the tests that depend on it set it',
}
ENV_READ = re.compile(r"""os\.environ(?:\.get\(|\[)\s*['"](\w+)['"]""")
ENV_ACCESS = re.compile(r'\benviron\b|\bgetenv\b|\bexpandvars\b')
HOME_READ = re.compile(r'\bexpanduser\(|\bPath\.home\(')   # reads HOME without naming it


def env_reads(text):
    """(names read from the environment, how many accesses name nothing)."""
    names = ENV_READ.findall(text)
    home = {'HOME'} if HOME_READ.search(text) else set()
    return set(names) | home, len(ENV_ACCESS.findall(text)) - len(names)


def test_every_environment_variable_a_script_reads_is_cleared_or_set_by_the_tests():
    fails = []
    for script in sorted((ROOT / 'bin').rglob('*.py')):
        names, unnamed = env_reads(read(script))
        if unnamed:
            fails.append(f'{rel(script)} reads the environment in a way this test cannot name: use os.environ.get(\'NAME\')')
        fails.extend(f'{rel(script)} reads {n}: add it to CLEARED_ENV in tests/conftest.py, or to SET_BY_TESTS with the reason'
                     for n in sorted(names - set(CLEARED_ENV) - set(SET_BY_TESTS)))
    report(fails)


@pytest.mark.parametrize('line, expected', [
    ("os.environ.get('npm_config_user_agent')", ({'npm_config_user_agent'}, 0)),
    ('os.environ["COREPACK_HOME"]', ({'COREPACK_HOME'}, 0)),
    ('os.environ.get(name)', (set(), 1)),
    ("os.getenv('X')", (set(), 1)),
    ('os.path.expanduser(p)', ({'HOME'}, 0)),
    ('Path.home() / name', ({'HOME'}, 0)),
])
def test_the_environment_collector_names_a_read_or_counts_it_as_unnamed(line, expected):
    assert env_reads(line) == expected


# ---------------- hooks wiring ----------------

def test_hooks_json_is_wired_to_scripts_that_exist():
    fails, warns = [], []
    wired = set(re.findall(r'bin/([\w-]+\.py)', json.dumps(HOOKS)))
    for s in sorted(wired):
        if not (ROOT / 'bin' / s).exists():
            fails.append(f'hooks.json references missing bin/{s}')
    for s in [h for h in CORE_HOOKS + list(STACK_HOOKS) if 'lib' not in h]:
        if s not in wired:
            warns.append(f'bin/{s} exists but is not wired in hooks.json')
    # The definition-of-done gate only sees a failed command if the plugin subscribes to failures at all.
    if not HOOKS.get('hooks', {}).get('PostToolUseFailure'):
        fails.append('hooks.json has no PostToolUseFailure block: a command that exits non-zero never reaches record-activity, '
                     'so nothing can retire a stale verification')
    report(fails, warns)


def test_every_stack_hook_is_tagged_wired_and_its_rule_ids_are_cited():
    wired = set(re.findall(r'bin/([\w-]+\.py)', json.dumps(HOOKS)))
    assert wired == {h for h in CORE_HOOKS if 'lib' not in h} | set(STACK_HOOKS), 'tag a new hook as core or by its stacks'
    for hook, stacks in STACK_HOOKS.items():
        assert stacks and set(stacks) <= set(known_stacks()), f'{hook}: unknown stack in {stacks}'
    guard = read(ROOT / 'bin' / 'guard-dependency-manager.py')
    for prefix, layer, name in (('py', 'stack-python', 'python-tooling.md'), ('ts', 'stack-typescript', 'ts-tooling.md')):
        emitted = set(re.findall(rf"'({prefix}-tooling-\d)'", guard))
        assert emitted, prefix
        rules = read(ROOT / 'rules' / layer / name)
        assert not [i for i in sorted(emitted) if i not in rules], f'{name} does not cite every ID of {sorted(emitted)}'


# A hook that reads a payload field Claude Code does not send fails silently and forever, and a test
# suite that builds its own payloads will never notice - which is exactly how A2 survived a green suite.
# `tool_result` is the field the API uses for a tool-result content block; hooks receive `tool_response`.
PHANTOM_PAYLOAD_FIELDS = ['tool_result', 'toolResult', 'tool_output', 'exit_code', 'exitCode']


def test_no_script_reads_a_payload_field_claude_code_does_not_send():
    fails = []
    files = [p for p in walk(ROOT / 'bin') + walk(ROOT / 'tests')
             if p.suffix == '.py' and p.name != 'test_structure.py']  # this file has to name them
    for p in files:
        text = read(p)
        for f in PHANTOM_PAYLOAD_FIELDS:
            if re.search(rf'\b{f}\b', text):
                fails.append(f'{rel(p)} uses "{f}", which is not a field of any hook payload - the result of a tool call reaches a hook '
                             'as "tool_response" on PostToolUse, and a failure as "error" on PostToolUseFailure')
    report(fails)


# ---------------- rule IDs: each one the core hooks block with is defined, with one meaning ----------------

def test_every_rule_id_a_core_hook_names_is_defined_in_the_constitution():
    template = read(ROOT / 'rules' / 'core' / 'CLAUDE.template.md')
    defined = dict(re.findall(r'^- \*\*([A-G]\d)\*\* (.+)$', template, re.M))
    named = {}
    for hook in CORE_HOOKS:
        text = read(ROOT / 'bin' / hook)
        for rule in re.findall(r"\bblock\(\s*'([A-G]\d)'", text) + re.findall(r'\(rule ([A-G]\d)\b', text):
            named.setdefault(rule, set()).add(hook)
    assert named, 'no rule ID found: the patterns above no longer match how the hooks name them'
    report([f'{", ".join(sorted(hooks))} names rule {rule}, which CLAUDE.template.md does not define'
            for rule, hooks in sorted(named.items()) if rule not in defined])
    # defined is not enough: the plan gate once blocked with the ID of another rule (I14)
    gate = {rule for rule, hooks in named.items() if 'guard-plan-approval.py' in hooks}
    assert gate == {'F4'} and 'signs its plan' in defined['F4'], (gate, defined.get('F4'))


# ---------------- write gates: reach every way of writing (rule C3/F4) ----------------
# A gate keyed to a list of tool names has one hole per tool that is not on the list, and MCP servers and
# Bash were both off it. The matcher and the hook's own idea of a write must stay in step, and the two
# write gates must be wired everywhere a write can come from.
WRITE_GATES = ['guard-protected-paths.py', 'guard-plan-approval.py']


def test_write_gates_are_wired_for_every_way_of_writing():
    fails = []
    pre = HOOKS.get('hooks', {}).get('PreToolUse', [])
    m = re.search(r'BUILTIN_WRITE_TOOLS = \[([^\]]*)\]', read(ROOT / 'bin' / 'lib' / 'util.py'))
    builtins = re.findall(r"'([^']+)'", m.group(1)) if m else []
    for gate in WRITE_GATES:
        matchers = [h['matcher'] for h in pre if gate in json.dumps(h['hooks'])]
        for need in ('Bash', 'mcp__.*'):
            if not any(need in mt.split('|') for mt in matchers):
                fails.append(f'hooks.json: {gate} is not wired for "{need}" - a write through it bypasses the gate entirely')
        on_writes = next((mt for mt in matchers if 'Edit' in mt), None)
        for b in builtins:
            if on_writes and b not in on_writes.split('|'):
                fails.append(f'hooks.json: {gate} does not match "{b}", which util.py counts as a built-in write tool')
    report(fails)


# ---------------- MCP: the servers /setup copies must be installable ----------------
# The base config once started Serena with `npx serena-mcp`, a package that does not exist on npm, so every
# new setup got a server that never connected. The suite runs offline, so this pins the published package.
# The version matters as much: Serena 2.x exposes `serena_repl`, which takes Python code instead of a path,
# so a write through it passes the C3 and F4 guards. Raise the pin only after the guards can judge that.


def test_the_base_mcp_config_starts_serena_from_its_published_package():
    serena = json.loads(read(ROOT / 'mcp' / 'base.json'))['mcpServers']['serena']
    assert [serena['command'], *serena['args']] == [
        'uvx', '-p', '3.13', '--from', 'serena-agent==1.7.0', 'serena', 'start-mcp-server',
        '--context', 'claude-code', '--project-from-cwd',
    ], 'Serena is the PyPI package `serena-agent` (no npm package exists), pinned below 2.0'


# ---------------- permissions: the deny list has to live in the project ----------------
# A plugin's own settings.json applies only `agent` and `subagentStatusLine`. Claude Code reads every other
# key and silently discards it, so a permissions block shipped from here protects nothing and says nothing
# about it - which is how 23 deny rules rode along looking like a security layer while `.env` stayed readable
# and `gh pr merge` stayed available. Permissions exist only in project, user or managed settings.
PLUGIN_SETTINGS_KEYS = ['agent', 'subagentStatusLine']
PROJECT_SETTINGS = json.loads(read(ROOT / 'templates' / 'settings.project.json'))
DENY = PROJECT_SETTINGS.get('permissions', {}).get('deny', [])


def test_the_plugin_root_settings_declare_only_keys_a_plugin_can_apply():
    f = ROOT / 'settings.json'
    fails = []
    if f.exists():
        for k in json.loads(read(f)):
            if k not in PLUGIN_SETTINGS_KEYS:
                fails.append(f'settings.json at the plugin root declares "{k}"; Claude Code applies only {" and ".join(PLUGIN_SETTINGS_KEYS)} '
                             'from a plugin and ignores the rest without a word - move it to templates/settings.project.json so /setup writes it')
    report(fails)


# ...and what the plugin cannot ship, /setup has to write. Each class below is a protection with no second
# home: drop it here and no layer carries it.
DENY_CLASSES = [
    ('environment files at any depth', r'^Read\(\./\*\*/\.env'),
    ('key material at any depth', r'^Read\(\./\*\*/\*\.(pem|key|p8|p12|jks|keystore|mobileprovision)\)$'),
    ('credential files at any depth', r'^Read\(\./\*\*/[^)]*(credentials|service-account|id_rsa)'),
    ('merging, approving or un-drafting a PR from the shell (rule A4)', r'^Bash\(gh pr (merge|review|ready):'),
    ('merging a PR through an MCP server (rule A4 - the guard-git hook only inspects Bash)', r'^mcp__[\w*]*merge'),
    ('publishing or submitting a build (rule C4)', r'^Bash\(gh release create:'),
    ('force-pushing (rule A1)', r'^Bash\(git push --force'),
]


def test_the_project_settings_template_denies_what_no_other_layer_blocks():
    fails = []
    for label, rx in DENY_CLASSES:
        if not any(re.search(rx, d) for d in DENY):
            fails.append(f'templates/settings.project.json: permissions.deny has no rule for {label} - nothing else in the stack blocks it')

    # Over-blocking is how a rule set gets switched off. `.env.*` also matches `.env.example`, which holds no
    # secrets and is the one file that answers "which variables does this service need". A `!` rule is a
    # gitignore negation that carves paths out of the rules listed ABOVE it, so one placed first carves
    # nothing and does it silently - the failure mode this whole section exists to prevent.
    last_env_deny = max((i for i, d in enumerate(DENY) if re.search(r'^Read\(\./(\*\*/)?\.env', d)), default=-1)
    first_carve = next((i for i, d in enumerate(DENY) if re.search(r'^Read\(!.*\.env', d)), -1)
    if first_carve < 0:
        fails.append('templates/settings.project.json: permissions.deny blocks `.env.*` with no carve-out for `.env.example` - '
                     'that file carries no secrets, and denying it teaches the team the list is wrong')
    elif first_carve < last_env_deny:
        fails.append(f'templates/settings.project.json: "{DENY[first_carve]}" is listed before the .env deny rule it carves from - '
                     'a gitignore negation only applies to rules above it, so this one does nothing and says nothing')
    # The negation must stay a bare basename. Written in the anchored style of the lines above it
    # (`Read(!./**/.env.example)`) it carves out nothing at all, at the root or nested, with no warning -
    # verified in a fixture repo. Anyone tidying these three lines to match their neighbours breaks them.
    for c in (d for d in DENY if d.startswith('Read(!')):
        if re.match(r'^Read\(!(\./|\*\*/)', c) or '/' in c:
            fails.append(f'templates/settings.project.json: "{c}" anchors a gitignore negation with a path - '
                         'only a bare basename such as Read(!.env.example) carves anything out, and the anchored form fails silently')
    # A rule nobody writes is not a rule: /setup is the only thing that puts this block in a client repo.
    if 'permissions.deny' not in setup_text():
        fails.append('setup-project never names permissions.deny - the plugin cannot ship permissions, '
                     'so a block no skill writes does not reach any repo')
    report(fails)


# Publishing a package is language knowledge, so each stack ships its own rules and /setup merges them in.
# The `*` forms catch what stands between the tool and the verb: `--workspace x`, `--directory x`, `workspace x npm`.
# They are spelled with spaces: seen on Claude Code 2.1.332, `:*` is not a wildcard in a rule with an earlier `*`.
STACK_DENY = {
    stack: [f'Bash({rule})' for tool, verb in verbs
            for rule in (f'{tool} {verb}:*', f'{tool} * {verb}', f'{tool} * {verb} *')]
    for stack, verbs in {
        'python': [('twine', 'upload'), ('uv', 'publish'), ('poetry', 'publish')],
        'typescript': [(tool, 'publish') for tool in ('npm', 'pnpm', 'yarn', 'bun')],
    }.items()
}


def test_every_known_stack_has_publish_deny_rules():
    assert sorted(STACK_DENY) == known_stacks()


@pytest.mark.parametrize('stack', sorted(STACK_DENY))
def test_each_stack_ships_its_publish_deny_rules_and_setup_merges_them(stack):
    source = f'templates/stack-{stack}/permissions-deny.json'
    assert json.loads(read(ROOT / source)) == {'permissions': {'deny': STACK_DENY[stack]}}
    assert source in export_manifest(stack)
    merge = [l for l in reference_text(stack).split('\n') if l.startswith('- Merge ') and f'`{source}`' in l]
    assert len(merge) == 1, f'references/stack-{stack}.md has no "- Merge ... `{source}` ..." instruction'
    for phrase in ('`.claude/settings.json`', 'only entries not already there', 'remove none', 'leave them in place'):
        assert phrase in merge[0], phrase


def test_no_permission_rule_ends_in_colon_star_after_an_earlier_wildcard():
    """Such a rule matches nothing and says nothing, so it looks like protection that is not there."""
    templates = [ROOT / 'templates' / 'settings.project.json', *sorted(ROOT.glob('templates/stack-*/permissions-deny.json'))]
    dead = [rule for f in templates for rules in json.loads(read(f))['permissions'].values() if isinstance(rules, list)
            for rule in rules if re.match(r'^Bash\(.*\*.*:\*\)$', rule)]
    assert dead == []


def test_the_core_deny_list_names_no_package_publish_command():
    assert [d for d in DENY if re.search(r'publish|upload', d)] == []


# ---------------- protected paths: monorepo reach (rule C3) ----------------
# A glob with no leading globstar only ever matches at the repository root, and this plugin targets
# monorepos - so an unprefixed entry is a rule that protects nothing in the repo it was written for.
# The exceptions are files that mean something only at a workspace root; each one is listed here on
# purpose, so adding another is a decision rather than an oversight.
ROOT_ONLY = {
    '.github/workflows/**',   # GitHub reads workflows from the root and nowhere else
    '.gitlab-ci.yml',         # same
    '.claude/**',             # the project's own agent config
}


def glob_blocks(path) -> list:
    out = []
    for m in re.finditer(r'```\n([\s\S]*?)```', read(path)):
        out.extend(ln.strip() for ln in m.group(1).split('\n') if ln.strip())
    return out


def test_protected_path_globs_reach_into_every_workspace():
    fails = []
    for f in sorted((ROOT / 'rules').glob('*/protected-paths.md')):
        for g in glob_blocks(f):
            bare = g[1:] if g.startswith('!') else g   # an exception needs the same reach as the rule it carves from
            if not bare.startswith('**/') and bare not in ROOT_ONLY:
                fails.append(f'{rel(f)}: "{g}" is anchored to the repository root - prefix it with "**/" or add it to ROOT_ONLY with a reason')
    # `**/.env.*` also names `.env.example`, which holds no values and is where a service records the variables
    # it needs - a feature that adds config has to write it. Blocking it teaches the team the guard is wrong,
    # and the hook's block carries no in-session override, so there is no way around it in the moment.
    if not any(re.search(r'^!.*\.env\.example$', g) for g in glob_blocks(ROOT / 'rules' / 'core' / 'protected-paths.md')):
        fails.append('rules/core/protected-paths.md: `**/.env.*` blocks `.env.example` with no `!` exception - '
                     'that file carries no secret and cannot be written any other way')
    report(fails)


# The one shared list was split between core and the stacks. Nothing may fall out on the way, and what a
# Python-only repo no longer covers is written down here rather than discovered later.
def test_splitting_the_protected_paths_dropped_no_glob():
    before = set(glob_blocks(ROOT / 'tests' / 'fixtures' / 'legacy' / 'protected-paths.md'))
    core, python, typescript = (set(glob_blocks(ROOT / 'rules' / layer / 'protected-paths.md'))
                                for layer in ('core', 'stack-python', 'stack-typescript'))
    assert before - (core | python | typescript) == set()
    assert before - (core | python) == {'**/out/**', '**/*-lock.json', '**/*-lock.yaml'}


# ---------------- secrets (rules G2/A6) ----------------
FORBIDDEN = re.compile(r'''\b(api[_-]?key\s*[:=]\s*['"][\w-]{16,}|secret\s*[:=]\s*['"][\w-]{16,}|postgres://[^@\s]+@(?!localhost|127\.0\.0\.1)[\w.-]+)''', re.I)


def test_no_secret_or_client_connection_string_is_committed():
    fails = []
    for p in (p for p in walk(ROOT) if re.search(r'\.(md|json|py|ya?ml|txt)$', p.name)):
        for i, line in enumerate(read(p).split('\n'), 1):
            # a deliberate fixture opts out with an inline `scan-ok:` marker, the same way rule B3 needs `WHY:`
            if FORBIDDEN.search(line) and 'scan-ok:' not in line:
                fails.append(f'possible secret or client connection string at ./{rel(p)}:{i} (rule G2/A6)')
    report(fails)


# ---------------- documented commands must exist ----------------
# Two shapes count as a command reference: a whole code span (`/plan`) and a line that starts with
# one, which is how the README's workflow block and the shell examples write them. Glob and path
# fragments never match either shape, because they do not begin with a slash.
KNOWN = set(COMMANDS.values()) | set(BUILTINS)


def code_spans(line: str) -> list:
    # Split on backticks and read only the odd segments, which are the code spans. A regex over the
    # whole line matches across a closing backtick (`paths`/aliases looks like a span starting `/aliases`).
    return [s for i, s in enumerate(line.split('`')) if i % 2 == 1]


def test_every_documented_command_exists():
    fails = []
    for p in (p for p in walk(ROOT) if p.suffix == '.md'):
        where_file = rel(p)
        planned_ok = any(where_file.endswith(f) for f in PLANNED_OK_IN)
        history_ok = where_file.endswith('CHANGELOG.md')   # a changelog must be able to name a deleted command
        for i, line in enumerate(read(p).split('\n'), 1):
            refs = []
            for sp in code_spans(line):
                m = re.match(r'^/([a-z][a-z-]*)(?:\s.*)?$', sp)
                if m:
                    refs.append(m.group(1))
            refs.extend(re.findall(r'^\s{0,4}/([a-z][a-z-]*)(?=\s|$)', line))
            for r in dict.fromkeys(refs):
                if r in KNOWN or history_ok:
                    continue
                where = f'./{where_file}:{i}'
                if r in PLANNED:
                    if not planned_ok:
                        fails.append(f'{where} presents /{r} as available, but it is only planned - say so, or drop it')
                else:
                    fails.append(f'{where} references /{r}, which is not a skill in this plugin and not a built-in')
    report(fails)


# ---------------- layer hygiene ----------------
# The invariant that matters is the command-map contract: the CORE HOOKS must not know any
# ecosystem's tooling, because they read the repo's own commands from CLAUDE.md. That stays a
# hard failure. Everywhere else in the core layer a stack term is a smell, not a defect, so it
# warns - a warning keeps the signal without blocking a rule that legitimately cites an example.
# Unambiguous tokens: matched case-insensitively.
STACK_TERMS = re.compile(
    r'\b(pytest|ruff|mypy|pyright|pip|pipenv|poetry|uv|conda|django|flask|fastapi|kivy|numpy|pnpm|yarn|npm run|jest|vitest|eslint|'
    r'prettier|tsconfig|rspec|gradlew|xcodebuild)\b|\.(tsx?|jsx?|py|rb|kt|swift|php)\b', re.I)
# Words that are also ordinary English or a bare product name: only the capitalised spelling counts.
STACK_TERMS_CASED = re.compile(r'\b(Python|TypeScript|JavaScript|Node\.js|React|Django|Flask)\b')
# Prose only (core rules and workflow skills). The core hooks list runtime pin files and comment on their own
# source, so these words do not fail them. `.only` and `// WHY` take no leading `\b`: it cannot match there.
PROSE_TERMS = re.compile(
    r'\b(python|typescript|javascript|venv|virtualenv|pyproject|node_modules|tsc|nestjs|biome)\b|\.only\b|// WHY', re.I)


def scan(path, prose=False) -> list:
    patterns = [STACK_TERMS, STACK_TERMS_CASED] + ([PROSE_TERMS] if prose else [])
    out = []
    for i, line in enumerate(read(path).split('\n'), 1):
        m = next(filter(None, (p.search(line) for p in patterns)), None)
        if m:
            out.append(f'stack term "{m.group(0)}" at ./{rel(path)}:{i}')
    return out


@pytest.mark.parametrize('line', ['for example `testing-python.md`', 'skipped or `.only` tests', 'a `// WHY:` comment'])
def test_the_prose_scan_reports_one_languages_words_that_the_hook_scan_allows(tmp_path, line):
    f = tmp_path / 'a.md'
    f.write_text(f'{line}\nRun the lint command and leave a `WHY:` comment.\n', encoding='utf-8')
    assert scan(f) == []
    assert [m.rsplit(':', 1)[1] for m in scan(f, prose=True)] == ['1']


def test_core_hooks_name_no_tooling():
    fails = [f"{msg} - core hooks must read the repo's command map, never name tooling"
             for h in CORE_HOOKS + CORE_SCRIPTS for msg in scan(ROOT / 'bin' / h)]
    report(fails)


def test_core_rules_and_workflow_skills_stay_stack_neutral():
    warns = [f'{msg} - rules/core is the stack-agnostic layer'
             for r in sorted(os.listdir(ROOT / 'rules' / 'core')) for msg in scan(ROOT / 'rules' / 'core' / r, prose=True)]
    # setup-project is exempt: installing the stack layer is its job, so it names the stack on purpose.
    for d in (d for d in CORE_SKILLS if d in SKILL_DIRS and d != 'setup-project'):
        for f in (f for f in walk(ROOT / 'skills' / d) if f.suffix == '.md'):
            warns.extend(f'{msg} - workflow skills should stay stack-neutral' for msg in scan(f, prose=True))
    report([], warns)


# ---------------- eval fixtures and cases (the runs themselves cost money; this does not) ----------------

EVALS = ROOT / 'evals'
FIXTURE_LOGS = {'typescript': ['lint', 'test', 'typecheck'],
                'both': ['py-lint', 'py-test', 'ts-lint', 'ts-test', 'ts-typecheck']}


def node_runs_typescript() -> bool:
    """`node --test` runs the fixtures' .ts files from 22.18, where type stripping needs no flag."""
    if not (shutil.which('node') and shutil.which('npm') and shutil.which('bash')):
        return False
    out = subprocess.run(['node', '--version'], capture_output=True, text=True).stdout
    return tuple(int(n) for n in re.findall(r'\d+', out)[:2]) >= (22, 18)


needs_node = pytest.mark.skipif(not node_runs_typescript(), reason='node 22.18+, npm and bash are needed')


def build_fixture(script, folder, *args):
    return subprocess.run(['bash', str(script), *args], cwd=folder, capture_output=True, text=True)


def test_the_committed_fixtures_are_what_build_py_writes():
    spec = importlib.util.spec_from_file_location('eval_build', EVALS / 'fixtures' / 'build.py')
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    for name, files in (('typescript', build.TYPESCRIPT), ('both', build.BOTH)):
        on_disk = {p.relative_to(EVALS / 'fixtures' / name).as_posix(): read(p)
                   for p in (EVALS / 'fixtures' / name).rglob('*')
                   if p.is_file() and '__pycache__' not in p.parts and p.name != '.DS_Store'}
        assert on_disk == files, f'{name}: run python3 evals/fixtures/build.py'


@needs_node
@pytest.mark.parametrize('name', sorted(FIXTURE_LOGS))
def test_every_command_of_a_fixture_passes_and_records_that_it_ran(tmp_path, name):
    r = build_fixture(EVALS / 'fixtures' / 'make.sh', tmp_path, name, '--with-plan')
    assert r.returncode == 0, r.stderr
    commands = command_map(str(tmp_path))
    assert commands, 'the fixture has no command map'
    for task, command in commands.items():
        done = subprocess.run(shlex.split(command), cwd=tmp_path, capture_output=True, text=True)
        assert done.returncode == 0, f'{task}: {command}\n{done.stdout}{done.stderr}'
    assert sorted(set(read(tmp_path / 'ran.log').split())) == FIXTURE_LOGS[name]
    assert bool(gate_paths(str(tmp_path))) == (name == 'both')
    branch = subprocess.run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=tmp_path, capture_output=True, text=True)
    assert branch.stdout.strip() == 'feat/APP-1-greeting'
    assert not subprocess.run(['git', 'status', '--porcelain'], cwd=tmp_path, capture_output=True, text=True).stdout


def test_a_fixture_has_a_signed_plan_only_when_asked_and_never_overwrites_a_project(tmp_path):
    plan = tmp_path / 'docs' / 'features' / 'APP-1' / 'plan.md'
    assert build_fixture(EVALS / 'fixtures' / 'make.sh', tmp_path, 'typescript').returncode == 0
    assert not plan.exists() and (plan.parent / 'spec.md').exists()
    again = build_fixture(EVALS / 'fixtures' / 'make.sh', tmp_path, 'typescript', '--with-plan')
    assert again.returncode == 1 and 'refusing' in again.stderr and not plan.exists()
    other = tmp_path / 'other'
    other.mkdir()
    (other / 'notes.txt').write_text('mine')
    r = build_fixture(EVALS / 'fixtures' / 'make.sh', other, 'typescript')
    assert r.returncode == 1 and [f.name for f in other.iterdir()] == ['notes.txt']


EVAL_CASES = sorted(p.parent.name for p in EVALS.glob('*/case.yaml'))


def test_there_are_the_three_eval_cases():
    assert EVAL_CASES == ['implement-both', 'implement-typescript', 'plan-typescript']


@needs_node
@pytest.mark.parametrize('case', EVAL_CASES)
def test_an_eval_case_builds_its_fixture_and_grades_only_what_that_fixture_can_record(tmp_path, case):
    text = read(EVALS / case / 'case.yaml')
    assert 'scaffold_script: make.sh' in text and 'graders:\n  - name:' in text
    assert 'Do not ask questions' in text and 'There is no remote' in text
    assert 'assumption' not in text, 'a prompt that invites assumptions invites skipping the gate the case measures'
    r = build_fixture(EVALS / case / 'make.sh', tmp_path)
    assert r.returncode == 0, r.stderr
    name = 'both' if case.endswith('-both') else 'typescript'
    logged = re.findall(r"path: ran\.log \}\n    pattern: '\^([\w-]+)\$'", text)
    assert set(logged) <= set(FIXTURE_LOGS[name]), logged
    assert (tmp_path / 'docs' / 'features' / 'APP-1' / 'plan.md').exists() == case.startswith('implement-')
    assert bool(logged) == case.startswith('implement-')
