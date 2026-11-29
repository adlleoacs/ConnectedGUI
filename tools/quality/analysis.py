"""Pure static-analysis functions for Section 14 software metrics.

All functions operate on source files statically (stdlib only) without importing
target project modules, making them safe to run against historical git worktrees.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.metadata
import io
import re
import sys
import tokenize
import tomllib
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from pathlib import Path

SOURCE_LAYERS: tuple[str, ...] = (
    "domain",
    "application",
    "data_access",
    "presentation",
    "infrastructure",
)

ALLOWED_LAYER_TARGETS: dict[str, set[str]] = {
    "presentation": {"application"},
    "application": {"domain"},
    "domain": set(),
    "data_access": {"application", "domain"},
    "infrastructure": {"application", "domain", "data_access"},
    "main": {"infrastructure", "presentation"},
}

LAYER_RINGS: dict[str, int] = {
    "domain": 0,
    "application": 1,
    "presentation": 2,
    "data_access": 2,
    "infrastructure": 3,
    "main": 4,
}

FORBIDDEN_EXTERNAL_PREFIXES: dict[str, tuple[str, ...]] = {
    "domain": ("sqlite3", "PySide6"),
    "application": ("sqlite3", "PySide6"),
    "presentation": ("sqlite3", "PySide6.QtNetwork"),
}

_DEBT_TAG_RE = re.compile(r"\b(TODO|FIXME|XXX|HACK)\b")
_TYPE_IGNORE_RE = re.compile(r"#\s*type:\s*ignore\b")
_NOQA_RE = re.compile(r"#\s*noqa\b")
_PRAGMA_NO_COVER_RE = re.compile(r"#\s*pragma:\s*no\s+cover\b")
_REQ_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


@dataclass(frozen=True, slots=True)
class ModuleSource:
    """In-memory representation of a discovered Python source module."""

    module: str
    layer: str
    path: Path
    source: str


@dataclass(frozen=True, slots=True)
class ImportReference:
    """A single AST import reference resolved from a module."""

    source_module: str
    source_layer: str
    target: str
    lineno: int


@dataclass(frozen=True, slots=True)
class LayerViolation:
    """Classified forbidden inter-layer or external dependency edge."""

    source_module: str
    target: str
    kind: str
    lineno: int


@dataclass(frozen=True, slots=True)
class FunctionCognitiveMetric:
    """Cognitive complexity metric for a single function or method."""

    module: str
    qualname: str
    lineno: int
    cognitive_complexity: int


@dataclass(frozen=True, slots=True)
class ClassCohesionMetric:
    """LCOM4 cohesion metric for a single class with >= 2 non-init methods."""

    module: str
    class_name: str
    method_count: int
    lcom4: int


@dataclass(frozen=True, slots=True)
class DuplicateBlock:
    """Merged duplicate logical-line sequence between two source locations."""

    file_a: str
    start_line_a: int
    file_b: str
    start_line_b: int
    logical_line_count: int


def module_name_for_path(py_file: Path, root: Path) -> str:
    """Convert a source path relative to root into a dotted module name."""
    rel = py_file.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def discover_source_modules(root: Path) -> list[ModuleSource]:
    """Discover all first-party Python modules across source layers and main.py."""
    modules: list[ModuleSource] = []
    for layer in SOURCE_LAYERS:
        layer_dir = root / layer
        if not layer_dir.is_dir():
            continue
        for py_file in sorted(layer_dir.rglob("*.py")):
            modules.append(
                ModuleSource(
                    module=module_name_for_path(py_file, root),
                    layer=layer,
                    path=py_file,
                    source=py_file.read_text(encoding="utf-8"),
                )
            )
    main_file = root / "main.py"
    if main_file.is_file():
        modules.append(
            ModuleSource(
                module="main",
                layer="main",
                path=main_file,
                source=main_file.read_text(encoding="utf-8"),
            )
        )
    return modules


def _resolve_relative_import(
    py_file: Path,
    root: Path,
    level: int,
    module: str | None,
) -> str | None:
    """Resolve a relative AST import to an absolute dotted module path."""
    rel_parts = list(py_file.relative_to(root).parts[:-1])
    if level > len(rel_parts):
        return None
    base_parts = rel_parts[: len(rel_parts) - (level - 1)]
    if module:
        base_parts.extend(module.split("."))
    return ".".join(base_parts) if base_parts else None


def extract_import_targets(mod: ModuleSource, root: Path) -> list[tuple[int, str]]:
    """Extract imported module targets, including `from pkg import name` forms."""
    tree = ast.parse(mod.source, filename=str(mod.path))
    results: list[tuple[int, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                results.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            base = (
                node.module
                if node.level == 0
                else _resolve_relative_import(mod.path, root, node.level, node.module)
            )
            if not base:
                continue
            emitted = False
            for alias in node.names:
                if alias.name != "*":
                    results.append((node.lineno, f"{base}.{alias.name}"))
                    emitted = True
            if not emitted:
                results.append((node.lineno, base))

    return results


def _resolve_known_module(target: str, known_modules: set[str]) -> str | None:
    """Return target if known, else its longest known module prefix."""
    candidate = target
    while candidate:
        if candidate in known_modules:
            return candidate
        if "." not in candidate:
            return None
        candidate = candidate.rsplit(".", 1)[0]
    return None


def build_import_graph(
    modules: list[ModuleSource],
    root: Path,
) -> tuple[dict[str, set[str]], list[ImportReference]]:
    """Build first-party module dependency graph and full import reference list."""
    known_modules = {m.module for m in modules}
    graph: dict[str, set[str]] = {m.module: set() for m in modules}
    all_refs: list[ImportReference] = []

    for mod in modules:
        for lineno, raw_target in extract_import_targets(mod, root):
            all_refs.append(
                ImportReference(
                    source_module=mod.module,
                    source_layer=mod.layer,
                    target=raw_target,
                    lineno=lineno,
                )
            )
            resolved = _resolve_known_module(raw_target, known_modules)
            if resolved and resolved != mod.module:
                graph[mod.module].add(resolved)

    return graph, all_refs


def find_strongly_connected_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Return strongly connected components with > 1 node using Tarjan's algorithm."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    def strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)

        for neighbor in sorted(graph.get(node, ())):
            if neighbor not in indices:
                strongconnect(neighbor)
                lowlink[node] = min(lowlink[node], lowlink[neighbor])
            elif neighbor in on_stack:
                lowlink[node] = min(lowlink[node], indices[neighbor])

        if lowlink[node] == indices[node]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node:
                    break
            if len(component) > 1:
                sccs.append(sorted(component))

    for node in sorted(graph):
        if node not in indices:
            strongconnect(node)

    return sccs


def _subpackage_for_module(module: str) -> str:
    """Return second-level package name (or top-level for single-segment modules)."""
    parts = module.split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 else parts[0]


def _compute_group_coupling(
    graph: dict[str, set[str]],
    group_by_module: dict[str, str],
) -> dict[str, dict[str, object]]:
    """Compute Ca, Ce, and Instability I = Ce / (Ca + Ce) per module group."""
    groups: dict[str, set[str]] = defaultdict(set)
    for mod, grp in group_by_module.items():
        groups[grp].add(mod)

    results: dict[str, dict[str, object]] = {}
    for grp in sorted(groups):
        members = groups[grp]
        afferent: set[str] = set()
        efferent: set[str] = set()
        for src, targets in graph.items():
            if src in members:
                efferent.update(t for t in targets if t not in members)
            elif any(t in members for t in targets):
                afferent.add(src)
        ca = len(afferent)
        ce = len(efferent)
        instability: float | None = round(ce / (ca + ce), 4) if (ca + ce) > 0 else None
        results[grp] = {
            "ca": ca,
            "ce": ce,
            "instability": instability,
        }
    return results


def analyze_coupling(
    modules: list[ModuleSource],
    graph: dict[str, set[str]],
) -> dict[str, object]:
    """Compute layer coupling, subpackage coupling, and top module fan-in/fan-out."""
    layer_map = {m.module: m.layer for m in modules}
    subpkg_map = {m.module: _subpackage_for_module(m.module) for m in modules}

    fan_out = {mod: len(targets) for mod, targets in graph.items()}
    fan_in: dict[str, int] = dict.fromkeys(graph, 0)
    for targets in graph.values():
        for target in targets:
            if target in fan_in:
                fan_in[target] += 1

    top_fan_in = [
        {"module": mod, "fan_in": count}
        for mod, count in sorted(fan_in.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]
    top_fan_out = [
        {"module": mod, "fan_out": count}
        for mod, count in sorted(fan_out.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]

    return {
        "by_layer": _compute_group_coupling(graph, layer_map),
        "by_subpackage": _compute_group_coupling(graph, subpkg_map),
        "top_fan_in": top_fan_in,
        "top_fan_out": top_fan_out,
    }


def _classify_inter_layer_edge(src_layer: str, dst_layer: str) -> str:
    """Classify an inter-layer edge against the permitted dependency matrix."""
    if dst_layer in ALLOWED_LAYER_TARGETS.get(src_layer, set()):
        return "allowed"
    src_ring = LAYER_RINGS[src_layer]
    dst_ring = LAYER_RINGS[dst_layer]
    if dst_ring > src_ring:
        return "back-call"
    if dst_ring == src_ring:
        return "lateral"
    if src_ring - dst_ring >= 2:
        return "skip-call"
    return "forbidden"


def analyze_architecture(
    modules: list[ModuleSource],
    graph: dict[str, set[str]],
    all_refs: list[ImportReference],
) -> dict[str, object]:
    """Evaluate layer dependency compliance, BCVI, SCVI, cycles, and forbidden externals."""
    layer_by_mod = {m.module: m.layer for m in modules}
    first_lineno: dict[tuple[str, str], int] = {}
    for ref in all_refs:
        resolved = _resolve_known_module(ref.target, set(layer_by_mod))
        if resolved and (ref.source_module, resolved) not in first_lineno:
            first_lineno[(ref.source_module, resolved)] = ref.lineno

    total_inter_layer = 0
    allowed_count = 0
    back_calls = 0
    laterals = 0
    skip_calls = 0
    gui_to_db_rest = 0
    app_to_concrete_infra = 0
    violations: list[LayerViolation] = []

    for src in sorted(graph):
        src_layer = layer_by_mod[src]
        for dst in sorted(graph[src]):
            dst_layer = layer_by_mod[dst]
            if src_layer == dst_layer:
                continue
            total_inter_layer += 1
            kind = _classify_inter_layer_edge(src_layer, dst_layer)
            if kind == "allowed":
                allowed_count += 1
                continue

            lineno = first_lineno.get((src, dst), 0)
            violations.append(LayerViolation(src, dst, kind, lineno))
            if kind == "back-call":
                back_calls += 1
            elif kind == "lateral":
                laterals += 1
            elif kind == "skip-call":
                skip_calls += 1

            if src_layer == "presentation" and dst_layer == "data_access":
                gui_to_db_rest += 1
            if src_layer == "application" and dst_layer in {"data_access", "infrastructure"}:
                app_to_concrete_infra += 1

    seen_external: set[tuple[str, str, int]] = set()
    external_violations: list[LayerViolation] = []
    for ref in all_refs:
        prefixes = FORBIDDEN_EXTERNAL_PREFIXES.get(ref.source_layer, ())
        if any(ref.target == p or ref.target.startswith(p + ".") for p in prefixes):
            key = (ref.source_module, ref.target, ref.lineno)
            if key not in seen_external:
                seen_external.add(key)
                external_violations.append(
                    LayerViolation(ref.source_module, ref.target, "forbidden-external", ref.lineno)
                )
                if ref.source_layer == "presentation":
                    gui_to_db_rest += 1

    cycles = find_strongly_connected_cycles(graph)
    forbidden_inter_layer = total_inter_layer - allowed_count
    bcvi = round(back_calls / total_inter_layer, 4) if total_inter_layer else 0.0
    scvi = round(skip_calls / total_inter_layer, 4) if total_inter_layer else 0.0
    compliance_pct = (
        round((allowed_count / total_inter_layer) * 100.0, 2) if total_inter_layer else 100.0
    )

    return {
        "total_inter_layer_edges": total_inter_layer,
        "allowed_edges": allowed_count,
        "back_call_edges": back_calls,
        "lateral_edges": laterals,
        "skip_call_edges": skip_calls,
        "bcvi": bcvi,
        "scvi": scvi,
        "layer_compliance_pct": compliance_pct,
        "dependency_violation_count": forbidden_inter_layer + len(external_violations),
        "circular_dependency_count": len(cycles),
        "cycles": cycles,
        "gui_to_db_or_rest_count": gui_to_db_rest,
        "application_to_concrete_infra_count": app_to_concrete_infra,
        "violations": [asdict(v) for v in violations + external_violations],
    }


def _count_bool_op_sequences(node: ast.BoolOp) -> int:
    """Count SonarSource-style boolean operator sequence transitions."""
    score = 1
    op_type = type(node.op)
    for value in node.values:
        if isinstance(value, ast.BoolOp):
            if type(value.op) is op_type:
                # Same operator chained in a sub-parenthesis adds no extra switch,
                # but inspect grandchildren in case of nested different ops.
                score += _count_bool_op_sequences(value) - 1
            else:
                score += _count_bool_op_sequences(value)
    return score


def _is_recursive_call(node: ast.Call, func_name: str, is_method: bool) -> bool:
    """Return True if an AST call invokes func_name directly on itself or via self."""
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == func_name
    return bool(
        is_method
        and isinstance(func, ast.Attribute)
        and func.attr == func_name
        and isinstance(func.value, ast.Name)
        and func.value.id == "self"
    )


def compute_function_cognitive_complexity(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    is_method: bool = False,
) -> int:
    """Compute SonarSource-style cognitive complexity for a function AST node."""
    score = 0
    fn_name = fn_node.name

    def walk_stmt_list(stmts: list[ast.stmt], nesting: int) -> None:
        for stmt in stmts:
            walk_node(stmt, nesting)

    def walk_if(node: ast.If, nesting: int, *, is_elif: bool) -> None:
        nonlocal score
        if is_elif:
            score += 1
        else:
            score += 1 + nesting

        walk_node(node.test, nesting)
        walk_stmt_list(node.body, nesting + 1)

        if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
            walk_if(node.orelse[0], nesting, is_elif=True)
        elif node.orelse:
            score += 1
            walk_stmt_list(node.orelse, nesting + 1)

    def walk_node(node: ast.AST, nesting: int) -> None:
        nonlocal score
        if isinstance(node, ast.If):
            walk_if(node, nesting, is_elif=False)
            return
        if isinstance(node, ast.For | ast.AsyncFor | ast.While):
            score += 1 + nesting
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.stmt):
                    walk_node(child, nesting + 1)
                else:
                    walk_node(child, nesting)
            return
        if isinstance(node, ast.Try | ast.TryStar):
            walk_stmt_list(node.body, nesting)
            for handler in node.handlers:
                score += 1 + nesting
                walk_stmt_list(handler.body, nesting + 1)
            walk_stmt_list(node.orelse, nesting)
            walk_stmt_list(node.finalbody, nesting)
            return
        if isinstance(node, ast.IfExp):
            score += 1 + nesting
            walk_node(node.test, nesting)
            walk_node(node.body, nesting + 1)
            walk_node(node.orelse, nesting + 1)
            return
        if isinstance(node, ast.BoolOp):
            score += _count_bool_op_sequences(node)
            for val in node.values:
                if not isinstance(val, ast.BoolOp):
                    walk_node(val, nesting)
            return
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            for child in ast.iter_child_nodes(node):
                walk_node(child, nesting + 1)
            return
        if isinstance(node, ast.Call) and _is_recursive_call(node, fn_name, is_method):
            score += 1

        for child in ast.iter_child_nodes(node):
            walk_node(child, nesting)

    walk_stmt_list(fn_node.body, 0)
    return score


def analyze_cognitive_complexity(modules: list[ModuleSource]) -> list[FunctionCognitiveMetric]:
    """Compute cognitive complexity for every top-level function and class method."""
    results: list[FunctionCognitiveMetric] = []

    def visit_body(
        stmts: list[ast.stmt],
        module_name: str,
        prefix: str,
        *,
        in_class: bool,
    ) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.ClassDef):
                visit_body(
                    stmt.body,
                    module_name,
                    f"{prefix}.{stmt.name}" if prefix else stmt.name,
                    in_class=True,
                )
            elif isinstance(stmt, ast.FunctionDef | ast.AsyncFunctionDef):
                qualname = f"{prefix}.{stmt.name}" if prefix else stmt.name
                score = compute_function_cognitive_complexity(stmt, is_method=in_class)
                results.append(
                    FunctionCognitiveMetric(
                        module=module_name,
                        qualname=qualname,
                        lineno=stmt.lineno,
                        cognitive_complexity=score,
                    )
                )

    for mod in modules:
        tree = ast.parse(mod.source, filename=str(mod.path))
        visit_body(tree.body, mod.module, "", in_class=False)

    return results


def _collect_self_usage(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    method_names: set[str],
) -> tuple[set[str], set[str]]:
    """Return (self_attributes, called_self_methods) accessed within a method."""
    attrs: set[str] = set()
    calls: set[str] = set()

    for node in ast.walk(fn_node):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "self"
            and node.func.attr in method_names
        ):
            calls.add(node.func.attr)
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "self"
            and node.attr not in method_names
        ):
            attrs.add(node.attr)

    return attrs, calls


def compute_class_lcom4(class_node: ast.ClassDef) -> int | None:
    """Compute LCOM4 connected components for classes with >= 2 non-init methods."""
    methods = [
        stmt
        for stmt in class_node.body
        if isinstance(stmt, ast.FunctionDef | ast.AsyncFunctionDef) and stmt.name != "__init__"
    ]
    if len(methods) < 2:
        return None

    method_names = {m.name for m in methods}
    attrs_by_method: dict[str, set[str]] = {}
    adj: dict[str, set[str]] = {m.name: set() for m in methods}

    for method in methods:
        attrs, called = _collect_self_usage(method, method_names)
        attrs_by_method[method.name] = attrs
        for target in called:
            if target != method.name:
                adj[method.name].add(target)
                adj[target].add(method.name)

    names = [m.name for m in methods]
    for i, m_a in enumerate(names):
        for m_b in names[i + 1 :]:
            if attrs_by_method[m_a] & attrs_by_method[m_b]:
                adj[m_a].add(m_b)
                adj[m_b].add(m_a)

    visited: set[str] = set()
    components = 0
    for name in names:
        if name in visited:
            continue
        components += 1
        queue: deque[str] = deque([name])
        visited.add(name)
        while queue:
            current = queue.popleft()
            for neighbor in adj[current]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)

    return components


def analyze_cohesion(modules: list[ModuleSource]) -> dict[str, object]:
    """Compute LCOM4 across all classes in source modules."""
    classes: list[ClassCohesionMetric] = []
    for mod in modules:
        tree = ast.parse(mod.source, filename=str(mod.path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                lcom4 = compute_class_lcom4(node)
                if lcom4 is not None:
                    method_count = sum(
                        1
                        for s in node.body
                        if isinstance(s, ast.FunctionDef | ast.AsyncFunctionDef)
                        and s.name != "__init__"
                    )
                    classes.append(
                        ClassCohesionMetric(
                            module=mod.module,
                            class_name=node.name,
                            method_count=method_count,
                            lcom4=lcom4,
                        )
                    )

    avg_lcom4 = round(sum(c.lcom4 for c in classes) / len(classes), 2) if classes else 0.0
    split_candidates = [asdict(c) for c in classes if c.lcom4 > 1]
    split_candidates.sort(key=lambda item: (-int(item["lcom4"]), str(item["module"])))

    return {
        "evaluated_classes": len(classes),
        "average_lcom4": avg_lcom4,
        "classes_with_lcom4_gt_1": len(split_candidates),
        "details": [asdict(c) for c in sorted(classes, key=lambda c: (-c.lcom4, c.module))],
    }


def _docstring_lines(tree: ast.Module) -> set[int]:
    """Return line numbers occupied by module, class, and function docstrings."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            if not node.body:
                continue
            first = node.body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                end_lineno = first.end_lineno or first.lineno
                lines.update(range(first.lineno, end_lineno + 1))
    return lines


def _extract_logical_lines(mod: ModuleSource) -> list[tuple[int, str]]:
    """Return normalized (start_lineno, token_text) logical lines, excluding docstrings/imports."""
    tree = ast.parse(mod.source, filename=str(mod.path))
    doc_lines = _docstring_lines(tree)
    logical: list[tuple[int, str]] = []
    current_tokens: list[str] = []
    current_start: int | None = None

    skip_tokens = {
        tokenize.ENCODING,
        tokenize.COMMENT,
        tokenize.NL,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENDMARKER,
    }

    for tok in tokenize.generate_tokens(io.StringIO(mod.source).readline):
        if tok.type in skip_tokens:
            continue
        if tok.type == tokenize.NEWLINE:
            if current_tokens and current_start is not None:
                if current_tokens[0] not in {"import", "from"}:
                    logical.append((current_start, " ".join(current_tokens)))
                current_tokens = []
                current_start = None
            continue
        if tok.start[0] in doc_lines:
            continue
        if current_start is None:
            current_start = tok.start[0]
        current_tokens.append(tok.string)

    return logical


def analyze_duplication(
    modules: list[ModuleSource],
    *,
    window_size: int = 6,
    root: Path | None = None,
) -> dict[str, object]:
    """Detect duplicated logical-line blocks (>= window_size) across source modules."""
    file_lines: dict[str, list[tuple[int, str]]] = {}
    total_logical_lines = 0
    for mod in modules:
        lines = _extract_logical_lines(mod)
        key = mod.path.relative_to(root).as_posix() if root is not None else mod.path.as_posix()
        file_lines[key] = lines
        total_logical_lines += len(lines)

    buckets: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for file_key, lines in file_lines.items():
        if len(lines) < window_size:
            continue
        for idx in range(len(lines) - window_size + 1):
            window_text = "\n".join(text for _, text in lines[idx : idx + window_size])
            digest = hashlib.sha256(window_text.encode("utf-8")).hexdigest()
            buckets[digest].append((file_key, idx))

    pair_matches: dict[tuple[str, str], set[tuple[int, int]]] = defaultdict(set)
    for occurrences in buckets.values():
        if len(occurrences) < 2:
            continue
        sorted_occ = sorted(occurrences)
        for i, (file_a, idx_a) in enumerate(sorted_occ):
            for file_b, idx_b in sorted_occ[i + 1 :]:
                if file_a == file_b and abs(idx_a - idx_b) < window_size:
                    continue
                pair_matches[(file_a, file_b)].add((idx_a, idx_b))

    blocks: list[DuplicateBlock] = []
    duplicated_line_positions: set[tuple[str, int]] = set()

    for (file_a, file_b), idx_pairs in sorted(pair_matches.items()):
        sorted_pairs = sorted(idx_pairs)
        visited: set[tuple[int, int]] = set()
        for start_a, start_b in sorted_pairs:
            if (start_a, start_b) in visited:
                continue
            length = window_size
            cur_a, cur_b = start_a + 1, start_b + 1
            while (cur_a, cur_b) in idx_pairs:
                visited.add((cur_a, cur_b))
                length += 1
                cur_a += 1
                cur_b += 1
            visited.add((start_a, start_b))
            line_a = file_lines[file_a][start_a][0]
            line_b = file_lines[file_b][start_b][0]
            blocks.append(
                DuplicateBlock(
                    file_a=file_a,
                    start_line_a=line_a,
                    file_b=file_b,
                    start_line_b=line_b,
                    logical_line_count=length,
                )
            )
            for offset in range(length):
                duplicated_line_positions.add((file_a, start_a + offset))
                duplicated_line_positions.add((file_b, start_b + offset))

    blocks.sort(key=lambda b: (-b.logical_line_count, b.file_a, b.start_line_a))
    dup_count = len(duplicated_line_positions)
    dup_pct = round((dup_count / total_logical_lines) * 100.0, 2) if total_logical_lines else 0.0

    return {
        "window_size": window_size,
        "total_logical_lines": total_logical_lines,
        "duplicated_logical_lines": dup_count,
        "duplication_pct": dup_pct,
        "block_count": len(blocks),
        "blocks": [asdict(b) for b in blocks[:20]],
    }


def analyze_type_annotations(modules: list[ModuleSource]) -> dict[str, object]:
    """Compute explicit type annotation coverage for functions and parameters."""
    total_functions = 0
    fully_annotated_functions = 0
    total_params = 0
    annotated_params = 0

    def visit(stmts: list[ast.stmt], *, in_class: bool) -> None:
        nonlocal total_functions, fully_annotated_functions, total_params, annotated_params
        for stmt in stmts:
            if isinstance(stmt, ast.ClassDef):
                visit(stmt.body, in_class=True)
            elif isinstance(stmt, ast.FunctionDef | ast.AsyncFunctionDef):
                total_functions += 1
                args = stmt.args
                params: list[ast.arg] = list(args.posonlyargs) + list(args.args)
                if in_class and params and params[0].arg in {"self", "cls"}:
                    params = params[1:]
                params.extend(args.kwonlyargs)
                if args.vararg is not None:
                    params.append(args.vararg)
                if args.kwarg is not None:
                    params.append(args.kwarg)

                total_params += len(params)
                fn_annotated = sum(1 for p in params if p.annotation is not None)
                annotated_params += fn_annotated
                if stmt.returns is not None and fn_annotated == len(params):
                    fully_annotated_functions += 1

    for mod in modules:
        tree = ast.parse(mod.source, filename=str(mod.path))
        visit(tree.body, in_class=False)

    fn_pct = (
        round((fully_annotated_functions / total_functions) * 100.0, 2)
        if total_functions
        else 100.0
    )
    param_pct = round((annotated_params / total_params) * 100.0, 2) if total_params else 100.0

    return {
        "total_functions": total_functions,
        "fully_annotated_functions": fully_annotated_functions,
        "function_annotation_pct": fn_pct,
        "total_parameters": total_params,
        "annotated_parameters": annotated_params,
        "parameter_annotation_pct": param_pct,
    }


def analyze_debt_indicators(
    modules: list[ModuleSource],
    cc_over_10_count: int = 0,
) -> dict[str, object]:
    """Count technical debt markers, lint/type suppressions, and broad exception handlers."""
    tag_counts: dict[str, int] = {"TODO": 0, "FIXME": 0, "XXX": 0, "HACK": 0}
    type_ignores = 0
    noqa_count = 0
    pragma_no_cover = 0
    broad_excepts = 0

    for mod in modules:
        for tok in tokenize.generate_tokens(io.StringIO(mod.source).readline):
            if tok.type == tokenize.COMMENT:
                text = tok.string
                for match in _DEBT_TAG_RE.finditer(text):
                    tag_counts[match.group(1)] += 1
                if _TYPE_IGNORE_RE.search(text):
                    type_ignores += 1
                if _NOQA_RE.search(text):
                    noqa_count += 1
                if _PRAGMA_NO_COVER_RE.search(text):
                    pragma_no_cover += 1

        tree = ast.parse(mod.source, filename=str(mod.path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and (
                node.type is None
                or (isinstance(node.type, ast.Name) and node.type.id == "Exception")
            ):
                broad_excepts += 1

    return {
        "todo_fixme_xxx_hack": tag_counts,
        "type_ignore_count": type_ignores,
        "noqa_count": noqa_count,
        "pragma_no_cover_count": pragma_no_cover,
        "broad_except_count": broad_excepts,
        "functions_cc_gt_10": cc_over_10_count,
    }


def _normalize_dist_name(name: str) -> str:
    """Normalize a Python package distribution name per PEP 503."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _parse_req_names(lines: list[str]) -> list[str]:
    """Extract requirement package names from PEP 508 or requirements.txt lines."""
    names: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("-r"):
            continue
        match = _REQ_NAME_RE.match(stripped)
        if match:
            names.append(match.group(1))
    return names


def analyze_dependencies(
    root: Path,
    all_refs: list[ImportReference],
    first_party_roots: set[str],
) -> dict[str, object]:
    """Compare declared runtime/dev dependencies with third-party imports in source."""
    pyproject_path = root / "pyproject.toml"
    runtime_declared: list[str] = []
    if pyproject_path.is_file():
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        project = data.get("project", {})
        if isinstance(project, dict):
            deps = project.get("dependencies", [])
            if isinstance(deps, list):
                runtime_declared = _parse_req_names([str(d) for d in deps])

    req_dev_path = root / "requirements-dev.txt"
    dev_declared: list[str] = []
    if req_dev_path.is_file():
        dev_declared = _parse_req_names(req_dev_path.read_text(encoding="utf-8").splitlines())

    # Resolve transitive runtime dependencies via importlib.metadata where installed.
    transitive: set[str] = set()
    queue = deque(runtime_declared)
    seen_dists: set[str] = set()
    while queue:
        dist_name = queue.popleft()
        norm = _normalize_dist_name(dist_name)
        if norm in seen_dists:
            continue
        seen_dists.add(norm)
        try:
            reqs = importlib.metadata.requires(dist_name) or []
        except importlib.metadata.PackageNotFoundError:
            continue
        for req in reqs:
            if "; extra ==" in req:
                continue
            parsed = _parse_req_names([req])
            for child in parsed:
                child_norm = _normalize_dist_name(child)
                if child_norm not in seen_dists:
                    transitive.add(child)
                    queue.append(child)

    pkg_to_dists = importlib.metadata.packages_distributions()
    stdlib_names = sys.stdlib_module_names
    used_third_party: set[str] = set()
    for ref in all_refs:
        top = ref.target.split(".")[0]
        if top in first_party_roots or top in stdlib_names:
            continue
        used_third_party.add(top)

    declared_norm = {_normalize_dist_name(d) for d in runtime_declared}
    used_dists_norm: set[str] = set()
    undeclared_used: list[str] = []
    for top in sorted(used_third_party):
        dists = pkg_to_dists.get(top, [])
        norms = {_normalize_dist_name(d) for d in dists}
        used_dists_norm.update(norms)
        if not (norms & declared_norm) and _normalize_dist_name(top) not in declared_norm:
            undeclared_used.append(top)

    unused_declared = [
        d
        for d in runtime_declared
        if _normalize_dist_name(d) not in used_dists_norm
        and _normalize_dist_name(d) not in {_normalize_dist_name(u) for u in used_third_party}
    ]

    return {
        "runtime_declared": runtime_declared,
        "runtime_transitive": sorted(transitive),
        "dev_declared": dev_declared,
        "used_third_party_imports": sorted(used_third_party),
        "declared_but_unused": unused_declared,
        "used_but_undeclared": undeclared_used,
    }
