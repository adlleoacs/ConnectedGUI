"""CLI collector aggregating Radon, static AST, coverage, JUnit, and benchmark metrics."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from radon.complexity import cc_rank, cc_visit
from radon.metrics import mi_rank, mi_visit
from radon.raw import analyze as raw_analyze

from tools.quality.analysis import (
    SOURCE_LAYERS,
    ModuleSource,
    analyze_architecture,
    analyze_cognitive_complexity,
    analyze_cohesion,
    analyze_coupling,
    analyze_debt_indicators,
    analyze_dependencies,
    analyze_duplication,
    analyze_type_annotations,
    build_import_graph,
    discover_source_modules,
)

_TRACKED_TOOLS: tuple[str, ...] = (
    "radon",
    "xenon",
    "import-linter",
    "ruff",
    "mypy",
    "coverage",
    "pytest",
    "pytest-qt",
    "pytest-benchmark",
    "memray",
)


def _git_short_sha(root: Path) -> str:
    """Return the short git commit SHA for root, or 'unknown' if unavailable."""
    try:
        output = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return output.strip()
    except (subprocess.SubprocessError, OSError):
        return "unknown"


def _collect_tool_versions() -> dict[str, str]:
    """Return installed versions for the quality toolchain."""
    versions: dict[str, str] = {}
    for pkg in _TRACKED_TOOLS:
        try:
            versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            versions[pkg] = "not-installed"
    return versions


def _collect_radon_metrics(
    modules: list[ModuleSource],
    cognitive_by_key: dict[tuple[str, str, int], int],
) -> dict[str, Any]:
    """Compute Radon CC, MI, and raw LOC metrics across discovered modules."""
    all_blocks: list[dict[str, Any]] = []
    rank_counts: Counter[str] = Counter()
    module_mi: list[dict[str, Any]] = []
    raw_totals = {
        "loc": 0,
        "lloc": 0,
        "sloc": 0,
        "comments": 0,
        "multi": 0,
        "blank": 0,
        "single_comments": 0,
    }
    raw_by_layer: dict[str, dict[str, int]] = {}

    for mod in modules:
        raw = raw_analyze(mod.source)
        layer_bucket = raw_by_layer.setdefault(
            mod.layer,
            {"files": 0, "loc": 0, "sloc": 0, "lloc": 0, "comments": 0},
        )
        layer_bucket["files"] += 1
        layer_bucket["loc"] += raw.loc
        layer_bucket["sloc"] += raw.sloc
        layer_bucket["lloc"] += raw.lloc
        layer_bucket["comments"] += raw.comments

        raw_totals["loc"] += raw.loc
        raw_totals["lloc"] += raw.lloc
        raw_totals["sloc"] += raw.sloc
        raw_totals["comments"] += raw.comments
        raw_totals["multi"] += raw.multi
        raw_totals["blank"] += raw.blank
        raw_totals["single_comments"] += raw.single_comments

        mi_score = round(float(mi_visit(mod.source, multi=True)), 2)
        module_mi.append(
            {
                "module": mod.module,
                "layer": mod.layer,
                "mi": mi_score,
                "rank": mi_rank(mi_score),
                "sloc": raw.sloc,
            }
        )

        for block in cc_visit(mod.source):
            if block.letter not in {"F", "M"}:
                continue
            qualname = f"{block.classname}.{block.name}" if block.classname else block.name
            rank = cc_rank(block.complexity)
            rank_counts[rank] += 1
            cog = cognitive_by_key.get((mod.module, qualname, block.lineno), 0)
            all_blocks.append(
                {
                    "module": mod.module,
                    "layer": mod.layer,
                    "qualname": qualname,
                    "lineno": block.lineno,
                    "cc": block.complexity,
                    "rank": rank,
                    "cognitive_complexity": cog,
                }
            )

    total_blocks = len(all_blocks)
    avg_cc = round(sum(b["cc"] for b in all_blocks) / total_blocks, 2) if total_blocks else 0.0
    max_cc = max((b["cc"] for b in all_blocks), default=0)
    hotspots = sorted(
        (b for b in all_blocks if b["cc"] > 10),
        key=lambda b: (-b["cc"], -b["cognitive_complexity"], b["module"], b["lineno"]),
    )
    cc_gt_10 = len(hotspots)
    cc_gt_20 = sum(1 for b in hotspots if b["cc"] > 20)

    avg_mi = round(sum(m["mi"] for m in module_mi) / len(module_mi), 2) if module_mi else 0.0
    min_mi_entry = min(module_mi, key=lambda m: m["mi"], default=None)
    low_mi = sorted((m for m in module_mi if m["mi"] < 65.0), key=lambda m: m["mi"])

    return {
        "complexity": {
            "total_functions": total_blocks,
            "average_cc": avg_cc,
            "max_cc": max_cc,
            "cc_gt_10_count": cc_gt_10,
            "cc_gt_20_count": cc_gt_20,
            "rank_distribution": {r: rank_counts.get(r, 0) for r in ("A", "B", "C", "D", "E", "F")},
            "hotspots": hotspots,
        },
        "maintainability": {
            "module_count": len(module_mi),
            "average_mi": avg_mi,
            "min_mi": min_mi_entry,
            "low_mi_modules": low_mi,
            "by_module": sorted(module_mi, key=lambda m: m["mi"]),
        },
        "raw": {
            "totals": raw_totals,
            "by_layer": raw_by_layer,
        },
    }


def _layer_for_coverage_path(filepath: str) -> str:
    """Resolve architecture layer name from a coverage JSON file path."""
    norm = filepath.replace("\\", "/")
    if norm == "main.py" or norm.endswith("/main.py"):
        return "main"
    for layer in SOURCE_LAYERS:
        if norm.startswith(f"{layer}/") or f"/{layer}/" in norm:
            return layer
    return "other"


def _summarize_coverage_bucket(
    covered_lines: int,
    num_statements: int,
    covered_branches: int,
    num_branches: int,
) -> dict[str, Any]:
    """Compute line, branch, and combined coverage percentages for an aggregate bucket."""
    line_pct = round((covered_lines / num_statements) * 100.0, 2) if num_statements else 100.0
    branch_pct = round((covered_branches / num_branches) * 100.0, 2) if num_branches else 100.0
    denom = num_statements + num_branches
    combined_pct = (
        round(((covered_lines + covered_branches) / denom) * 100.0, 2) if denom else 100.0
    )
    return {
        "covered_lines": covered_lines,
        "num_statements": num_statements,
        "covered_branches": covered_branches,
        "num_branches": num_branches,
        "line_pct": line_pct,
        "branch_pct": branch_pct,
        "combined_pct": combined_pct,
    }


def _parse_coverage_json(coverage_path: Path) -> dict[str, Any]:
    """Parse coverage.py JSON output into overall, per-layer, and critical metrics."""
    payload = json.loads(coverage_path.read_text(encoding="utf-8"))
    totals = payload.get("totals", {})
    cov_lines = int(totals.get("covered_lines", 0))
    num_stmts = int(totals.get("num_statements", 0))
    cov_branches = int(totals.get("covered_branches", 0))
    num_branches = int(totals.get("num_branches", 0))

    layer_acc: dict[str, list[int]] = {}
    for filepath, entry in payload.get("files", {}).items():
        summary = entry.get("summary", {})
        layer = _layer_for_coverage_path(filepath)
        acc = layer_acc.setdefault(layer, [0, 0, 0, 0])
        acc[0] += int(summary.get("covered_lines", 0))
        acc[1] += int(summary.get("num_statements", 0))
        acc[2] += int(summary.get("covered_branches", 0))
        acc[3] += int(summary.get("num_branches", 0))

    by_layer = {
        layer: _summarize_coverage_bucket(*vals) for layer, vals in sorted(layer_acc.items())
    }
    dom = layer_acc.get("domain", [0, 0, 0, 0])
    app = layer_acc.get("application", [0, 0, 0, 0])
    critical = _summarize_coverage_bucket(
        dom[0] + app[0],
        dom[1] + app[1],
        dom[2] + app[2],
        dom[3] + app[3],
    )

    overall = _summarize_coverage_bucket(cov_lines, num_stmts, cov_branches, num_branches)
    overall["reported_percent_covered"] = round(float(totals.get("percent_covered", 0.0)), 2)

    return {
        "overall": overall,
        "critical_business_logic": critical,
        "by_layer": by_layer,
    }


def _parse_junit_xml(junit_path: Path) -> dict[str, Any]:
    """Parse pytest JUnit XML results into test counts and pass rate."""
    tree = ET.parse(junit_path)
    root = tree.getroot()
    suites = root.findall(".//testsuite") if root.tag != "testsuite" else [root]

    total = 0
    failures = 0
    errors = 0
    skipped = 0
    duration_s = 0.0
    for suite in suites:
        total += int(suite.attrib.get("tests", 0))
        failures += int(suite.attrib.get("failures", 0))
        errors += int(suite.attrib.get("errors", 0))
        skipped += int(suite.attrib.get("skipped", 0))
        duration_s += float(suite.attrib.get("time", 0.0))

    passed = max(0, total - failures - errors - skipped)
    executed = max(0, total - skipped)
    pass_rate = round((passed / executed) * 100.0, 2) if executed else 0.0

    return {
        "total": total,
        "passed": passed,
        "failed": failures,
        "errors": errors,
        "skipped": skipped,
        "pass_rate_pct": pass_rate,
        "duration_s": round(duration_s, 3),
    }


def _parse_benchmark_json(bench_path: Path) -> list[dict[str, Any]]:
    """Extract summary statistics from a pytest-benchmark JSON report."""
    payload = json.loads(bench_path.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    for item in payload.get("benchmarks", []):
        stats = item.get("stats", {})
        results.append(
            {
                "name": item.get("name", ""),
                "fullname": item.get("fullname", ""),
                "mean_ms": round(float(stats.get("mean", 0.0)) * 1000.0, 4),
                "median_ms": round(float(stats.get("median", 0.0)) * 1000.0, 4),
                "stddev_ms": round(float(stats.get("stddev", 0.0)) * 1000.0, 4),
                "rounds": int(stats.get("rounds", 0)),
                "extra_info": item.get("extra_info", {}),
            }
        )
    return results


def collect_snapshot(
    root: Path,
    *,
    label: str,
    coverage_json: Path | None = None,
    junit_xml: Path | None = None,
    benchmark_json: Path | None = None,
) -> dict[str, Any]:
    """Collect a full Section 14 software quality metric snapshot for root."""
    modules = discover_source_modules(root)
    graph, all_refs = build_import_graph(modules, root)
    cognitive_metrics = analyze_cognitive_complexity(modules)
    cognitive_by_key = {
        (m.module, m.qualname, m.lineno): m.cognitive_complexity for m in cognitive_metrics
    }
    radon_data = _collect_radon_metrics(modules, cognitive_by_key)

    max_cog = max((m.cognitive_complexity for m in cognitive_metrics), default=0)
    avg_cog = (
        round(
            sum(m.cognitive_complexity for m in cognitive_metrics) / len(cognitive_metrics),
            2,
        )
        if cognitive_metrics
        else 0.0
    )
    top_cognitive = [
        {
            "module": m.module,
            "qualname": m.qualname,
            "lineno": m.lineno,
            "cognitive_complexity": m.cognitive_complexity,
        }
        for m in sorted(
            cognitive_metrics,
            key=lambda m: (-m.cognitive_complexity, m.module, m.lineno),
        )[:15]
    ]

    cc_gt_10 = int(radon_data["complexity"]["cc_gt_10_count"])
    first_party_roots = set(SOURCE_LAYERS) | {"main"}

    snapshot: dict[str, Any] = {
        "meta": {
            "label": label,
            "commit_sha": _git_short_sha(root),
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "root": str(root.resolve()),
            "python_version": platform.python_version(),
            "tool_versions": _collect_tool_versions(),
        },
        "complexity": {
            **radon_data["complexity"],
            "cognitive_average": avg_cog,
            "cognitive_max": max_cog,
            "top_cognitive": top_cognitive,
        },
        "maintainability": radon_data["maintainability"],
        "raw": radon_data["raw"],
        "coupling": analyze_coupling(modules, graph),
        "architecture": analyze_architecture(modules, graph, all_refs),
        "cohesion": analyze_cohesion(modules),
        "duplication": analyze_duplication(modules, root=root),
        "typing": analyze_type_annotations(modules),
        "debt": analyze_debt_indicators(modules, cc_over_10_count=cc_gt_10),
        "dependencies": analyze_dependencies(root, all_refs, first_party_roots),
    }

    if coverage_json is not None and coverage_json.is_file():
        snapshot["coverage"] = _parse_coverage_json(coverage_json)
    if junit_xml is not None and junit_xml.is_file():
        snapshot["tests"] = _parse_junit_xml(junit_xml)
    if benchmark_json is not None and benchmark_json.is_file():
        snapshot["benchmarks"] = _parse_benchmark_json(benchmark_json)

    return snapshot


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for metric collection."""
    parser = argparse.ArgumentParser(
        description="Collect Section 14 software metrics statically into JSON."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository or worktree root directory to analyze.",
    )
    parser.add_argument(
        "--label",
        required=True,
        help="Snapshot label (e.g., phase-1-8, section-14-final).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output JSON path.",
    )
    parser.add_argument("--coverage-json", type=Path, default=None)
    parser.add_argument("--junit", type=Path, default=None)
    parser.add_argument("--benchmark-json", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run metric collection CLI and write JSON snapshot."""
    args = build_arg_parser().parse_args(argv)
    snapshot = collect_snapshot(
        args.root,
        label=args.label,
        coverage_json=args.coverage_json,
        junit_xml=args.junit,
        benchmark_json=args.benchmark_json,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
