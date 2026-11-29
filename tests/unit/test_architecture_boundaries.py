"""Static AST and import checks enforcing layered architecture boundaries."""

from __future__ import annotations

import ast
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LAYER_DIRS = ("domain", "application", "data_access", "presentation", "infrastructure")

FORBIDDEN_IMPORTS_BY_LAYER: dict[str, set[str]] = {
    "domain": {
        "application",
        "data_access",
        "presentation",
        "infrastructure",
        "PySide6",
        "sqlite3",
    },
    "application": {
        "data_access",
        "presentation",
        "infrastructure",
        "PySide6",
        "sqlite3",
    },
    "data_access": {
        "presentation",
        "infrastructure",
    },
    "presentation": {
        "infrastructure",
        "data_access",
        "domain",
    },
    "infrastructure": {
        "presentation",
    },
}

FORBIDDEN_MODULE_PREFIXES_BY_LAYER: dict[str, set[str]] = {
    "presentation": {"sqlite3", "PySide6.QtNetwork"},
    "application": {"PySide6.QtNetwork"},
}


def _module_name_for_path(py_file: Path) -> str:
    """Convert a project file path to its dotted Python module name."""
    rel = py_file.relative_to(PROJECT_ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _iter_layer_files(layer: str) -> list[Path]:
    """Return sorted Python files within a given architecture layer directory."""
    layer_dir = PROJECT_ROOT / layer
    assert layer_dir.is_dir(), f"Expected layer directory {layer_dir} to exist"
    files = sorted(layer_dir.rglob("*.py"))
    assert files, f"Expected Python files under {layer_dir}"
    return files


def _resolve_relative_import(
    source_file: Path,
    level: int,
    module: str | None,
) -> str | None:
    """Resolve a relative AST import to an absolute dotted module path."""
    rel_parts = list(source_file.relative_to(PROJECT_ROOT).parts[:-1])
    if level > len(rel_parts):
        return None
    base_parts = rel_parts[: len(rel_parts) - (level - 1)]
    if module:
        base_parts.extend(module.split("."))
    return ".".join(base_parts) if base_parts else None


def _extract_imported_modules(py_file: Path) -> list[tuple[int, str]]:
    """Extract (line_number, dotted_module_name) pairs from a Python file using AST."""
    return _extract_import_entries(py_file, include_from_aliases=False)


def _extract_imported_targets(py_file: Path) -> list[tuple[int, str]]:
    """Extract imported modules and qualified `from X import Y` targets using AST."""
    return _extract_import_entries(py_file, include_from_aliases=True)


def _extract_import_entries(
    py_file: Path,
    *,
    include_from_aliases: bool,
) -> list[tuple[int, str]]:
    """Walk AST imports and optionally include `module.alias` targets."""
    source = py_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_file))
    imports: list[tuple[int, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            base = (
                node.module
                if node.level == 0
                else _resolve_relative_import(py_file, node.level, node.module)
            )
            if base:
                imports.append((node.lineno, base))
                if include_from_aliases:
                    for alias in node.names:
                        if alias.name != "*":
                            imports.append((node.lineno, f"{base}.{alias.name}"))

    return imports


@pytest.mark.parametrize("layer", sorted(FORBIDDEN_IMPORTS_BY_LAYER))
def test_layer_import_boundaries(layer: str) -> None:
    """Verify each layer only imports allowed dependencies."""
    forbidden = FORBIDDEN_IMPORTS_BY_LAYER[layer]
    violations: list[str] = []

    for py_file in _iter_layer_files(layer):
        rel_path = py_file.relative_to(PROJECT_ROOT)
        for lineno, imported in _extract_imported_modules(py_file):
            top_level = imported.split(".")[0]
            if top_level in forbidden:
                violations.append(f"{rel_path}:{lineno} imports forbidden '{imported}'")

    assert not violations, "Architecture boundary violations:\n" + "\n".join(violations)


@pytest.mark.parametrize("layer", sorted(FORBIDDEN_MODULE_PREFIXES_BY_LAYER))
def test_forbidden_module_prefixes_by_layer(layer: str) -> None:
    """Verify layers do not import forbidden submodules (e.g., PySide6.QtNetwork, sqlite3)."""
    forbidden_prefixes = FORBIDDEN_MODULE_PREFIXES_BY_LAYER[layer]
    violations: list[str] = []

    for py_file in _iter_layer_files(layer):
        rel_path = py_file.relative_to(PROJECT_ROOT)
        for lineno, imported in _extract_imported_targets(py_file):
            if any(
                imported == prefix or imported.startswith(prefix + ".")
                for prefix in forbidden_prefixes
            ):
                violations.append(f"{rel_path}:{lineno} imports forbidden '{imported}'")

    assert not violations, "Forbidden module prefix violations:\n" + "\n".join(violations)


def test_main_entrypoint_import_boundaries() -> None:
    """Verify main.py never imports domain or data_access directly."""
    main_file = PROJECT_ROOT / "main.py"
    assert main_file.is_file(), f"Expected entry point {main_file} to exist"

    forbidden_layers = set(LAYER_DIRS) - {"infrastructure", "presentation"}
    violations: list[str] = []
    for lineno, imported in _extract_imported_modules(main_file):
        top_level = imported.split(".")[0]
        if top_level in forbidden_layers:
            violations.append(f"main.py:{lineno} imports forbidden '{imported}'")

    assert not violations, "Entry point boundary violations:\n" + "\n".join(violations)


def test_all_layer_files_parse_cleanly() -> None:
    """Ensure every Python file across all five layers is valid Python syntax."""
    for layer in LAYER_DIRS:
        for py_file in _iter_layer_files(layer):
            ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))


def test_no_circular_imports_in_project_modules() -> None:
    """Detect static import cycles and verify runtime importability of all modules."""
    all_files: list[Path] = []
    for layer in LAYER_DIRS:
        all_files.extend(_iter_layer_files(layer))
    main_file = PROJECT_ROOT / "main.py"
    if main_file.is_file():
        all_files.append(main_file)

    known_modules = {_module_name_for_path(path) for path in all_files}
    dependency_graph: dict[str, set[str]] = {mod: set() for mod in known_modules}

    for py_file in all_files:
        source_mod = _module_name_for_path(py_file)
        for _lineno, imported in _extract_imported_modules(py_file):
            candidate = imported
            while candidate:
                if candidate in known_modules and candidate != source_mod:
                    dependency_graph[source_mod].add(candidate)
                    break
                if "." not in candidate:
                    break
                candidate = candidate.rsplit(".", 1)[0]

    # Depth-first cycle detection across the project module dependency graph.
    unvisited, visiting, visited = 0, 1, 2
    state: dict[str, int] = dict.fromkeys(dependency_graph, unvisited)
    cycles: list[list[str]] = []

    def _dfs(node: str, trail: list[str]) -> None:
        state[node] = visiting
        trail.append(node)
        for neighbor in sorted(dependency_graph[node]):
            if state[neighbor] == visiting:
                cycle_start = trail.index(neighbor)
                cycles.append(trail[cycle_start:] + [neighbor])
            elif state[neighbor] == unvisited:
                _dfs(neighbor, trail)
        trail.pop()
        state[node] = visited

    for mod in sorted(dependency_graph):
        if state[mod] == unvisited:
            _dfs(mod, [])

    assert not cycles, f"Circular import cycle(s) detected: {cycles}"

    # Verify all project modules can be imported at runtime without ImportError.
    for mod in sorted(known_modules):
        importlib.import_module(mod)


def test_top_level_modules_import_in_fresh_interpreter() -> None:
    """Ensure top-level packages and main entry module import cleanly in isolation."""
    top_level_modules = [*LAYER_DIRS, "main"]
    script = "; ".join(f"import {mod}" for mod in top_level_modules)
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (
        f"Fresh interpreter import failed (rc={result.returncode}):\n"
        f"STDOUT: {result.stdout}\nSTDERR: {result.stderr}"
    )
