"""Raw Python source measurements based on AST and lexical tokens.

The caller selects the production files. Analysis only reads their source.
"""
from __future__ import annotations

import ast
from collections import deque
import io
from pathlib import Path, PurePosixPath
import re
import tokenize

METRIC_VERSION = "decision_complexity_v1"


def parse_runtime_source(source, filename='<unknown>'):
    """Parse runtime syntax; comment-only type hints are outside these metrics.

    In particular, a prose ``# type: ...`` on an augmented assignment is a
    valid Python comment. Do not enable the stricter type-comment grammar or
    rewrite source bytes to accommodate it. Real syntax errors still propagate.
    """
    return ast.parse(source, filename=filename, type_comments=False)


def production_line_numbers(source):
    """Nonempty physical lines containing production tokens, excluding genuine docstrings."""
    tree = parse_runtime_source(source)
    lines = io.StringIO(source).readlines()
    def character_column(line, byte_column):
        return len(lines[line-1].encode('utf-8')[:byte_column].decode('utf-8'))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstrings.add((first.lineno, character_column(first.lineno, first.col_offset),
                                first.end_lineno, character_column(first.end_lineno, first.end_col_offset)))
    result = set()
    ignored = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
               tokenize.ENDMARKER, tokenize.ENCODING}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in ignored:
            continue
        if any((a, b) <= token.start and token.end <= (c, d) for a, b, c, d in docstrings):
            continue
        result.update(i for i in range(token.start[0], token.end[0] + 1)
                      if i <= len(lines) and lines[i - 1].strip())
    return sorted(result)


def _docstring(node):
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)


class _Analyzer:
    def __init__(self, source, filename, line_map):
        self.lines = io.StringIO(source).readlines()
        self.filename = filename
        self.line_map = line_map
        self.units = []
        self.current = None
        self.qualname = []

    def new_unit(self, node, kind, name):
        old, old_names = self.current, self.qualname
        self.qualname = old_names + [name]
        line = getattr(node, 'lineno', 1)
        unit = {'id': f'{self.filename}:{line}:{".".join(self.qualname)}', 'path': self.filename,
                'name': name, 'qualname': '.'.join(self.qualname), 'kind': kind,
                'line': line, 'original_line': self.line_map.get(str(line), line),
                'end_line': getattr(node, 'end_lineno', len(self.lines)),
                'statements': 0, 'decision_complexity': 1, 'nesting': 0}
        self.units.append(unit)
        self.current = unit
        for i, statement in enumerate(node.body):
            if i == 0 and _docstring(statement):
                continue
            self.walk(statement, 0)
        if not unit['statements']:
            unit['decision_complexity'] = None
        self.current, self.qualname = old, old_names

    def walk_list(self, nodes, depth):
        for node in nodes:
            self.walk(node, depth)

    def walk(self, node, depth):
        if node is None:
            return
        if isinstance(node, ast.stmt):
            self.current['statements'] += 1
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            self.walk_list(node.decorator_list, depth)
            if isinstance(node, ast.ClassDef):
                self.walk_list(node.bases, depth)
                self.walk_list(node.keywords, depth)
            else:
                self.walk(node.args, depth)
                self.walk(node.returns, depth)
            self.walk_list(getattr(node, 'type_params', []), depth)
            self.new_unit(node, type(node).__name__, node.name)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            level = depth
            for generator in node.generators:
                self.current['decision_complexity'] += 1 + len(generator.ifs)
                self.walk(generator.iter, level)
                level += 1
                self.walk(generator.target, level)
                for condition in generator.ifs:
                    level += 1
                    self.walk(condition, level)
            self.current['nesting'] = max(self.current['nesting'], level)
            if isinstance(node, ast.DictComp):
                self.walk(node.key, level)
                self.walk(node.value, level)
            else:
                self.walk(node.elt, level)
            return
        if isinstance(node, ast.BoolOp):
            self.current['decision_complexity'] += len(node.values) - 1
        elif isinstance(node, ast.Assert):
            self.current['decision_complexity'] += 1
        elif isinstance(node, ast.MatchOr):
            self.current['decision_complexity'] += len(node.patterns) - 1
        if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.IfExp)):
            self.current['decision_complexity'] += 1
        if isinstance(node, ast.If):
            level = depth + 1
            self.current['nesting'] = max(self.current['nesting'], level)
            self.walk(node.test, level)
            self.walk_list(node.body, level)
            for child in node.orelse:
                # AST encodes elif as nested If. Source spelling distinguishes else: if.
                is_elif = isinstance(child, ast.If) and re.match(r'^elif\b', self.lines[child.lineno - 1].lstrip()) is not None
                self.walk(child, depth if is_elif else level)
            return
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.IfExp)):
            level = depth + 1
            self.current['nesting'] = max(self.current['nesting'], level)
            for child in ast.iter_child_nodes(node):
                self.walk(child, level)
            return
        if isinstance(node, (ast.Try, ast.TryStar)):
            level = depth + 1
            self.current['nesting'] = max(self.current['nesting'], level)
            self.walk_list(node.body, level)
            for handler in node.handlers:
                self.current['decision_complexity'] += 1
                self.walk(handler.type, level)
                self.walk_list(handler.body, level)
            self.walk_list(node.orelse, level)
            self.walk_list(node.finalbody, level)
            return
        if isinstance(node, ast.Match):
            level = depth + 1
            self.current['nesting'] = max(self.current['nesting'], level)
            self.walk(node.subject, level)
            for case in node.cases:
                default = isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None and case.guard is None
                if not default:
                    self.current['decision_complexity'] += 1
                if case.guard is not None:
                    self.current['decision_complexity'] += 1
                self.walk(case.pattern, level)
                self.walk(case.guard, level)
                self.walk_list(case.body, level)
            return
        for child in ast.iter_child_nodes(node):
            self.walk(child, depth)


def analyze_source(source: str, filename: str = 'module.py', line_map: dict | None = None) -> dict:
    tree = parse_runtime_source(source, filename=filename)
    analyzer = _Analyzer(source, filename, line_map or {})
    analyzer.new_unit(tree, 'Module', '<module>')
    return {'units': analyzer.units, 'production_lines': production_line_numbers(source), 'tree': tree}


def _graph_summary(nodes, edges):
    adj = {n: set() for n in nodes}
    reverse = {n: set() for n in nodes}
    for a, b in edges:
        adj[a].add(b)
        reverse[b].add(a)
    visited, finish = set(), []
    for start in sorted(nodes):
        if start in visited:
            continue
        stack = [(start, False)]
        while stack:
            node, done = stack.pop()
            if done:
                finish.append(node)
                continue
            if node in visited:
                continue
            visited.add(node)
            stack.append((node, True))
            stack.extend((x, False) for x in sorted(adj[node], reverse=True) if x not in visited)
    visited, components = set(), []
    for start in reversed(finish):
        if start in visited:
            continue
        component, stack = [], [start]
        visited.add(start)
        while stack:
            node = stack.pop()
            component.append(node)
            for target in sorted(reverse[node], reverse=True):
                if target not in visited:
                    visited.add(target)
                    stack.append(target)
        components.append(sorted(component))
    components.sort()
    membership = {node: i for i, part in enumerate(components) for node in part}
    condensed = sorted({(membership[a], membership[b]) for a, b in edges if membership[a] != membership[b]})
    outgoing = {i: [] for i in range(len(components))}
    indegree = dict.fromkeys(outgoing, 0)
    depth = dict.fromkeys(outgoing, 0)
    for a, b in condensed:
        outgoing[a].append(b)
        indegree[b] += 1
    queue = deque(sorted(i for i, count in indegree.items() if not count))
    while queue:
        node = queue.popleft()
        for target in outgoing[node]:
            depth[target] = max(depth[target], depth[node] + 1)
            indegree[target] -= 1
            if not indegree[target]:
                queue.append(target)
    return {'scc': components, 'cyclic_scc': [p for p in components if len(p) > 1 or (p[0], p[0]) in edges],
            'condensation_edges': condensed, 'condensation_depth_edges': max(depth.values(), default=0)}


def analyze_dependencies(trees: dict[str, ast.AST]) -> dict:
    aliases = {}
    canonical = {}
    for path in sorted(trees):
        parts = list(Path(path).with_suffix('').parts)
        if parts[-1] == '__init__':
            parts.pop()
        module = '.'.join(parts)
        canonical[path] = module
        for candidate in {module, module.removeprefix('src.')}:
            if candidate:
                aliases.setdefault(candidate, set()).add(path)
    records, unresolved = [], []
    edges = set()
    for path, tree in sorted(trees.items()):
        module = canonical[path].removeprefix('src.')
        package = module if Path(path).name == '__init__.py' else module.rpartition('.')[0]
        type_names, typing_names, dynamic_names, importlib_names = set(), set(), {'__import__'}, set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == 'typing':
                        typing_names.add(alias.asname or alias.name)
                    if alias.name == 'importlib':
                        importlib_names.add(alias.asname or alias.name)
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if node.module == 'typing' and alias.name == 'TYPE_CHECKING':
                        type_names.add(alias.asname or alias.name)
                    if node.module == 'importlib' and alias.name == 'import_module':
                        dynamic_names.add(alias.asname or alias.name)
        # Only unshadowed typing bindings establish a proven type-only guard.
        # A similarly named ordinary boolean must not erase a runtime edge.
        shadowed = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
                    and isinstance(node.ctx, (ast.Store, ast.Del))}
        shadowed.update(node.arg for node in ast.walk(tree) if isinstance(node, ast.arg))
        shadowed.update(node.name for node in ast.walk(tree)
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    bound = alias.asname or alias.name.split('.')[0]
                    valid_typing = ((isinstance(node, ast.Import) and alias.name == 'typing')
                        or (isinstance(node, ast.ImportFrom) and node.module == 'typing' and alias.name == 'TYPE_CHECKING'))
                    if not valid_typing and bound in type_names | typing_names:
                        shadowed.add(bound)
        type_names -= shadowed
        typing_names -= shadowed
        def resolve(target, line, context, dynamic=False):
            matches = aliases.get(target, set())
            record = {'source': path, 'target_module': target, 'line': line,
                      'context': 'dynamic_literal' if dynamic else context, 'targets': sorted(matches)}
            records.append(record)
            if len(matches) > 1:
                unresolved.append(dict(record, reason='module_collision'))
            elif matches and context != 'type_only' and not dynamic:
                edges.add((path, next(iter(matches))))
            elif not matches:
                prefix = target + '.'
                namespace = any(alias.startswith(prefix) for alias in aliases)
                record['resolution'] = 'namespace' if namespace else 'external_or_unresolved'
        def walk(node, context='top_level'):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Defaults/decorators are evaluated by the containing unit.
                for child in [*node.decorator_list, node.args, *getattr(node, 'type_params', [])]:
                    walk(child, context)
                if node.returns:
                    walk(node.returns, context)
                for child in node.body:
                    walk(child, 'type_only' if context == 'type_only' else 'function')
                return
            if isinstance(node, ast.If):
                test = node.test
                type_only = (isinstance(test, ast.Name) and test.id in type_names) or (
                    isinstance(test, ast.Attribute) and test.attr == 'TYPE_CHECKING' and
                    isinstance(test.value, ast.Name) and test.value.id in typing_names)
                walk(test, context)
                for child in node.body:
                    walk(child, 'type_only' if type_only else context)
                for child in node.orelse:
                    walk(child, context)
                return
            if isinstance(node, ast.Import):
                for alias in node.names:
                    # Importing a child also initializes each actual package prefix.
                    parts = alias.name.split('.')
                    for i in range(1, len(parts) + 1):
                        target = '.'.join(parts[:i])
                        if i == len(parts) or target in aliases:
                            resolve(target, node.lineno, context)
                return
            if isinstance(node, ast.ImportFrom):
                base = node.module or ''
                if node.level:
                    parts = package.split('.') if package else []
                    if node.level > len(parts):
                        unresolved.append({'source': path, 'line': node.lineno, 'reason': 'relative_import_above_root'})
                        return
                    base = '.'.join(parts[:len(parts) - node.level + 1] + ([base] if base else []))
                if base:
                    resolve(base, node.lineno, context)
                for alias in node.names:
                    target = '.'.join(filter(None, [base, alias.name]))
                    if target in aliases:
                        resolve(target, node.lineno, context)
                return
            if isinstance(node, ast.Call):
                function = node.func
                dynamic = (isinstance(function, ast.Name) and function.id in dynamic_names) or (
                    isinstance(function, ast.Attribute) and function.attr == 'import_module' and
                    isinstance(function.value, ast.Name) and function.value.id in importlib_names)
                if dynamic:
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        resolve(node.args[0].value, node.lineno, context, dynamic=True)
                    else:
                        unresolved.append({'source': path, 'line': node.lineno, 'reason': 'dynamic_import_unknown'})
            for child in ast.iter_child_nodes(node):
                walk(child, context)
        walk(tree)
    return {'state': 'diagnostic', 'nodes': sorted(trees), 'edges': sorted(edges),
            'imports': sorted(records, key=lambda x: (x['source'], x['line'], x['target_module'], x['context'])),
            'unresolved': unresolved, **_graph_summary(sorted(trees), edges)}


def _source_file(root: Path, name: str) -> Path:
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or ".." in path.parts
            or "\\" in name or ":" in name or path.as_posix() != name):
        raise ValueError("source file must be a relative POSIX path")
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise ValueError("source file resolves outside the selected source tree")
    return target


def analyze_view(view_root: Path, files: list[str]) -> dict:
    """Measure the caller's selected UTF-8 Python files without importing them."""
    root = Path(view_root).resolve()
    units, trees, line_counts, failures = [], {}, {}, []
    for name in sorted(set(files)):
        try:
            path = _source_file(root, name)
            result = analyze_source(path.read_text(encoding="utf-8"), name)
            units.extend(result["units"])
            trees[name] = result["tree"]
            line_counts[name] = result["production_lines"]
        except (OSError, SyntaxError, UnicodeError, ValueError, RuntimeError, tokenize.TokenError) as error:
            reason = (error.strerror or str(error)) if isinstance(error, OSError) else str(error)
            failures.append({"path": name, "error_type": type(error).__name__, "reason": reason})

    output = {
        "metric_version": METRIC_VERSION,
        "units": units,
        "production_line_map": line_counts,
        "production_lines": sum(map(len, line_counts.values())),
        "production_statements": sum(unit["statements"] for unit in units),
    }
    if failures:
        return {"state": "undetermined", "reason": "invalid_analysis_source", "failures": failures, **output}
    state, reason = ("valid", None) if output["production_statements"] else (
        "not_applicable", "no_production_statements"
    )
    return {"state": state, "reason": reason, **output, "dependency": analyze_dependencies(trees)}
