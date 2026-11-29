"""Unit tests for Section 14 static analysis and metric reporting utilities."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tools.quality.analysis import (
    ModuleSource,
    analyze_architecture,
    analyze_cohesion,
    analyze_coupling,
    analyze_duplication,
    analyze_type_annotations,
    build_import_graph,
    compute_class_lcom4,
    compute_function_cognitive_complexity,
    find_strongly_connected_cycles,
)
from tools.quality.report import compare_snapshots_markdown


def _mod(module: str, layer: str, source: str, root: Path) -> ModuleSource:
    rel = Path(*module.split("."))
    path = root / rel.with_suffix(".py")
    return ModuleSource(module=module, layer=layer, path=path, source=source)


def test_cognitive_complexity_branches_elif_nesting_bool_and_recursion() -> None:
    """Verify cognitive complexity increments for nesting, elif, bool ops, and recursion."""
    code = """
def sample(a: int, b: bool, c: bool, d: bool) -> int:
    if a > 0:                     # +1 (nesting=0)
        for i in range(a):        # +2 (1 + nesting=1)
            if b and c or d:      # +3 (1 + nesting=2) + 2 (bool sequence change) = +5
                return i
    elif a < 0:                   # +1 (elif has no nesting penalty)
        return sample(-a, b, c, d)  # +1 (recursion)
    else:                         # +1
        return 0
    return 0
"""
    tree = ast.parse(code)
    fn = tree.body[0]
    assert isinstance(fn, ast.FunctionDef)
    assert compute_function_cognitive_complexity(fn, is_method=False) == 11


def test_lcom4_cohesive_and_split_classes() -> None:
    """Verify LCOM4 returns 1 for connected methods and 2 for disjoint components."""
    code = """
class Cohesive:
    def __init__(self) -> None:
        self.value = 1

    def read(self) -> int:
        return self.value

    def write(self, v: int) -> None:
        self.value = v

class Split:
    def a(self) -> int:
        return self.x

    def b(self) -> int:
        return self.a() + 1

    def c(self) -> int:
        return self.y

    def d(self, v: int) -> None:
        self.y = v

class SingleMethod:
    def only(self) -> int:
        return 1
"""
    tree = ast.parse(code)
    cohesive_cls, split_cls, single_cls = tree.body
    assert isinstance(cohesive_cls, ast.ClassDef)
    assert isinstance(split_cls, ast.ClassDef)
    assert isinstance(single_cls, ast.ClassDef)

    assert compute_class_lcom4(cohesive_cls) == 1
    assert compute_class_lcom4(split_cls) == 2
    assert compute_class_lcom4(single_cls) is None


def test_coupling_instability_and_architecture_violation_classification(tmp_path: Path) -> None:
    """Verify Ca, Ce, instability I, and back/lateral/skip/allowed edge classification."""
    modules = [
        _mod("domain.ent", "domain", "import application.svc\n", tmp_path),
        _mod("application.svc", "application", "import domain.ent\n", tmp_path),
        _mod(
            "presentation.view",
            "presentation",
            (
                "import application.svc\n"
                "import data_access.repo\n"
                "import domain.ent\n"
                "import sqlite3\n"
                "from PySide6 import QtNetwork\n"
            ),
            tmp_path,
        ),
        _mod("data_access.repo", "data_access", "import application.svc\n", tmp_path),
    ]
    graph, all_refs = build_import_graph(modules, tmp_path)
    coupling = analyze_coupling(modules, graph)
    by_layer = coupling["by_layer"]
    assert isinstance(by_layer, dict)

    # domain: incoming from application.svc, presentation.view (Ca=2);
    # outgoing to application.svc (Ce=1)
    assert by_layer["domain"]["ca"] == 2
    assert by_layer["domain"]["ce"] == 1
    assert by_layer["domain"]["instability"] == pytest.approx(1 / 3, rel=1e-3)

    arch = analyze_architecture(modules, graph, all_refs)
    # Inter-layer edges:
    # domain.ent -> application.svc (back-call)
    # application.svc -> domain.ent (allowed)
    # presentation.view -> application.svc (allowed)
    # presentation.view -> data_access.repo (lateral)
    # presentation.view -> domain.ent (skip-call)
    # data_access.repo -> application.svc (allowed)
    assert arch["total_inter_layer_edges"] == 6
    assert arch["allowed_edges"] == 3
    assert arch["back_call_edges"] == 1
    assert arch["lateral_edges"] == 1
    assert arch["skip_call_edges"] == 1
    assert arch["bcvi"] == pytest.approx(1 / 6, rel=1e-3)
    assert arch["scvi"] == pytest.approx(1 / 6, rel=1e-3)
    assert arch["layer_compliance_pct"] == 50.0
    # 3 forbidden inter-layer edges + sqlite3 + PySide6.QtNetwork = 5 violations
    assert arch["dependency_violation_count"] == 5
    assert arch["gui_to_db_or_rest_count"] == 3
    assert arch["circular_dependency_count"] == 1


def test_cycle_detection_ignores_acyclic_and_finds_sccs() -> None:
    """Verify Tarjan SCC cycle counting on cyclic vs acyclic graphs."""
    acyclic = {"a": {"b"}, "b": {"c"}, "c": set()}
    assert find_strongly_connected_cycles(acyclic) == []

    cyclic = {"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"e"}, "e": set()}
    assert find_strongly_connected_cycles(cyclic) == [["a", "b", "c"]]


def test_duplication_and_type_annotation_coverage(tmp_path: Path) -> None:
    """Verify logical-line duplication block merging and annotation percentages."""
    block_code = (
        "def fn_one(x: int, y: int) -> int:\n"
        "    a = x + 1\n"
        "    b = y + 2\n"
        "    c = a * b\n"
        "    d = c - x\n"
        "    e = d + y\n"
        "    return e\n"
    )
    other_code = (
        "def fn_two(x: int, y) -> int:\n"
        "    a = x + 1\n"
        "    b = y + 2\n"
        "    c = a * b\n"
        "    d = c - x\n"
        "    e = d + y\n"
        "    return e\n"
    )
    modules = [
        _mod("domain.a", "domain", block_code, tmp_path),
        _mod("domain.b", "domain", other_code, tmp_path),
    ]
    dup = analyze_duplication(modules, window_size=6, root=tmp_path)
    assert dup["block_count"] == 1
    assert isinstance(dup["duplication_pct"], float)
    assert dup["duplication_pct"] > 0.0

    typing = analyze_type_annotations(modules)
    assert typing["total_functions"] == 2
    assert typing["fully_annotated_functions"] == 1
    assert typing["function_annotation_pct"] == 50.0
    assert typing["total_parameters"] == 4
    assert typing["annotated_parameters"] == 3
    assert typing["parameter_annotation_pct"] == 75.0

    cohesion = analyze_cohesion(modules)
    assert cohesion["evaluated_classes"] == 0


def test_duplication_three_way_non_alphabetical_modules(tmp_path: Path) -> None:
    """Verify 3-way cross-layer duplicate detection regardless of input module ordering."""
    shared = (
        "def compute(x: int) -> int:\n"
        "    a = x + 1\n"
        "    b = a * 2\n"
        "    c = b - 3\n"
        "    d = c + 4\n"
        "    e = d * 5\n"
        "    return e\n"
    )
    modules = [
        _mod("presentation.v", "presentation", shared, tmp_path),
        _mod("application.s", "application", shared, tmp_path),
        _mod("data_access.r", "data_access", shared, tmp_path),
    ]
    dup = analyze_duplication(modules, window_size=6, root=tmp_path)
    assert dup["block_count"] == 3
    assert dup["total_logical_lines"] == 21
    assert dup["duplicated_logical_lines"] == 21
    assert dup["duplication_pct"] == 100.0


def test_compare_snapshots_markdown_renders_deltas() -> None:
    """Verify compare_snapshots_markdown formats delta and direction correctly."""
    base = {
        "meta": {"label": "old", "commit_sha": "aaa1111"},
        "raw": {"totals": {"sloc": 100}},
        "complexity": {
            "total_functions": 10,
            "average_cc": 4.0,
            "max_cc": 24,
            "cc_gt_10_count": 2,
            "cc_gt_20_count": 1,
            "cognitive_average": 3.0,
            "cognitive_max": 12,
        },
        "maintainability": {"average_mi": 70.0},
        "architecture": {
            "layer_compliance_pct": 100.0,
            "dependency_violation_count": 0,
            "circular_dependency_count": 0,
        },
        "duplication": {"duplication_pct": 2.0},
        "typing": {"function_annotation_pct": 95.0},
        "cohesion": {"classes_with_lcom4_gt_1": 1},
    }
    newer = {
        **base,
        "meta": {"label": "new", "commit_sha": "bbb2222"},
        "complexity": {
            "total_functions": 11,
            "average_cc": 3.5,
            "max_cc": 19,
            "cc_gt_10_count": 1,
            "cc_gt_20_count": 0,
            "cognitive_average": 2.5,
            "cognitive_max": 10,
        },
    }
    md = compare_snapshots_markdown(base, newer)
    assert "Max CC | 24 | 19 | -5 | improved" in md
    assert "Functions CC > 20 | 1 | 0 | -1 | improved" in md
