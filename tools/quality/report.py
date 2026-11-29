"""Markdown table rendering and phase-comparison helpers for metric snapshots."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _load_json(path: Path) -> dict[str, Any]:
    """Load a JSON file as a dictionary."""
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    """Format a plain GitHub-flavored markdown table."""
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def render_snapshot_markdown(snapshot: dict[str, Any]) -> str:
    """Render key tables from a single metric snapshot JSON."""
    meta = snapshot["meta"]
    comp = snapshot["complexity"]
    maint = snapshot["maintainability"]
    arch = snapshot["architecture"]
    coh = snapshot["cohesion"]
    dup = snapshot["duplication"]
    typing = snapshot["typing"]
    raw = snapshot["raw"]["totals"]
    debt = snapshot["debt"]
    deps = snapshot["dependencies"]

    sections: list[str] = [
        f"## Snapshot: `{meta['label']}` (`{meta['commit_sha']}`)",
        "",
        "### Summary",
        _md_table(
            ["Metric", "Value"],
            [
                ["Source SLOC / LOC", f"{raw['sloc']} / {raw['loc']}"],
                ["Functions analyzed", str(comp["total_functions"])],
                ["Average CC / Max CC", f"{comp['average_cc']} / {comp['max_cc']}"],
                [
                    "Functions CC > 10 / > 20",
                    f"{comp['cc_gt_10_count']} / {comp['cc_gt_20_count']}",
                ],
                [
                    "Average / Max Cognitive",
                    f"{comp['cognitive_average']} / {comp['cognitive_max']}",
                ],
                ["Average MI", str(maint["average_mi"])],
                [
                    "Layer Compliance %",
                    f"{arch['layer_compliance_pct']}% "
                    f"({arch['allowed_edges']}/{arch['total_inter_layer_edges']})",
                ],
                [
                    "BCVI / SCVI / Cycles",
                    f"{arch['bcvi']} / {arch['scvi']} / {arch['circular_dependency_count']}",
                ],
                ["LCOM4 > 1 Classes", str(coh["classes_with_lcom4_gt_1"])],
                ["Duplication % (Blocks)", f"{dup['duplication_pct']}% ({dup['block_count']})"],
                [
                    "Type Annotations (Fn / Param)",
                    f"{typing['function_annotation_pct']}% / {typing['parameter_annotation_pct']}%",
                ],
                [
                    "Debt Markers (TODO/ignore/noqa/broad except)",
                    f"{sum(debt['todo_fixme_xxx_hack'].values())} / "
                    f"{debt['type_ignore_count']} / {debt['noqa_count']} / "
                    f"{debt['broad_except_count']}",
                ],
                [
                    "Runtime Deps (Unused / Undeclared)",
                    f"{len(deps['runtime_declared'])} "
                    f"({len(deps['declared_but_unused'])} / {len(deps['used_but_undeclared'])})",
                ],
            ],
        ),
    ]

    if "coverage" in snapshot:
        cov = snapshot["coverage"]
        ov = cov["overall"]
        crit = cov["critical_business_logic"]
        sections.extend(
            [
                "",
                "### Coverage",
                _md_table(
                    ["Scope", "Line %", "Branch %", "Combined %", "Statements"],
                    [
                        [
                            "Overall",
                            f"{ov['line_pct']}%",
                            f"{ov['branch_pct']}%",
                            f"{ov['combined_pct']}%",
                            str(ov["num_statements"]),
                        ],
                        [
                            "Critical (domain + application)",
                            f"{crit['line_pct']}%",
                            f"{crit['branch_pct']}%",
                            f"{crit['combined_pct']}%",
                            str(crit["num_statements"]),
                        ],
                        *[
                            [
                                layer,
                                f"{vals['line_pct']}%",
                                f"{vals['branch_pct']}%",
                                f"{vals['combined_pct']}%",
                                str(vals["num_statements"]),
                            ]
                            for layer, vals in cov["by_layer"].items()
                        ],
                    ],
                ),
            ]
        )

    if comp["hotspots"]:
        sections.extend(
            [
                "",
                "### Complexity Hotspots (CC > 10)",
                _md_table(
                    ["Module", "Function", "Line", "CC", "Rank", "Cognitive"],
                    [
                        [
                            str(h["module"]),
                            str(h["qualname"]),
                            str(h["lineno"]),
                            str(h["cc"]),
                            str(h["rank"]),
                            str(h["cognitive_complexity"]),
                        ]
                        for h in comp["hotspots"]
                    ],
                ),
            ]
        )

    coupling_rows = [
        [
            layer,
            str(vals["ca"]),
            str(vals["ce"]),
            "N/A" if vals["instability"] is None else str(vals["instability"]),
        ]
        for layer, vals in snapshot["coupling"]["by_layer"].items()
    ]
    sections.extend(
        [
            "",
            "### Layer Coupling",
            _md_table(["Layer", "Ca", "Ce", "Instability (I)"], coupling_rows),
        ]
    )

    return "\n".join(sections)


_COMPARISON_SPECS: list[tuple[str, Callable[[dict[str, Any]], float | int | None], str]] = [
    ("Source SLOC", lambda s: s["raw"]["totals"]["sloc"], "neutral"),
    ("Functions analyzed", lambda s: s["complexity"]["total_functions"], "neutral"),
    ("Average CC", lambda s: s["complexity"]["average_cc"], "lower"),
    ("Max CC", lambda s: s["complexity"]["max_cc"], "lower"),
    ("Functions CC > 10", lambda s: s["complexity"]["cc_gt_10_count"], "lower"),
    ("Functions CC > 20", lambda s: s["complexity"]["cc_gt_20_count"], "lower"),
    ("Average Cognitive Complexity", lambda s: s["complexity"]["cognitive_average"], "lower"),
    ("Max Cognitive Complexity", lambda s: s["complexity"]["cognitive_max"], "lower"),
    ("Average Maintainability Index", lambda s: s["maintainability"]["average_mi"], "higher"),
    ("Layer Compliance (%)", lambda s: s["architecture"]["layer_compliance_pct"], "higher"),
    ("Dependency Violations", lambda s: s["architecture"]["dependency_violation_count"], "lower"),
    ("Circular Dependencies", lambda s: s["architecture"]["circular_dependency_count"], "lower"),
    ("Duplication (%)", lambda s: s["duplication"]["duplication_pct"], "lower"),
    ("Fn Type Annotation (%)", lambda s: s["typing"]["function_annotation_pct"], "higher"),
    ("Evaluated LCOM4 > 1 Classes", lambda s: s["cohesion"]["classes_with_lcom4_gt_1"], "lower"),
    (
        "Overall Line Coverage (%)",
        lambda s: s.get("coverage", {}).get("overall", {}).get("line_pct"),
        "higher",
    ),
    (
        "Critical Line Coverage (%)",
        lambda s: s.get("coverage", {}).get("critical_business_logic", {}).get("line_pct"),
        "higher",
    ),
]


def compare_snapshots_markdown(old: dict[str, Any], new: dict[str, Any]) -> str:
    """Render a delta markdown table comparing two metric snapshots."""
    rows: list[list[str]] = []
    for label, getter, preference in _COMPARISON_SPECS:
        v_old = getter(old)
        v_new = getter(new)
        if v_old is None or v_new is None:
            rows.append(
                [
                    label,
                    "N/A" if v_old is None else str(v_old),
                    "N/A" if v_new is None else str(v_new),
                    "N/A",
                    "-",
                ]
            )
            continue

        delta = round(float(v_new) - float(v_old), 2)
        if delta == 0:
            direction = "unchanged"
            delta_str = "0"
        else:
            sign = "+" if delta > 0 else ""
            delta_str = f"{sign}{int(delta) if delta.is_integer() else delta}"
            if preference == "neutral":
                direction = "changed"
            elif (preference == "higher" and delta > 0) or (preference == "lower" and delta < 0):
                direction = "improved"
            else:
                direction = "regressed"
        rows.append([label, str(v_old), str(v_new), delta_str, direction])

    old_tag = f"{old['meta']['label']} ({old['meta']['commit_sha']})"
    new_tag = f"{new['meta']['label']} ({new['meta']['commit_sha']})"
    header = f"### Comparison: `{old_tag}` -> `{new_tag}`\n\n"
    return header + _md_table(["Metric", "Previous", "Current", "Delta", "Direction"], rows)


def render_benchmarks_markdown(bench_payload: dict[str, Any]) -> str:
    """Render pytest-benchmark JSON results into a markdown table."""
    rows: list[list[str]] = []
    for item in bench_payload.get("benchmarks", []):
        stats = item.get("stats", {})
        extra = item.get("extra_info", {})
        extra_str = ", ".join(f"{k}={v}" for k, v in sorted(extra.items())) if extra else "-"
        rows.append(
            [
                str(item.get("name", "")),
                f"{float(stats.get('mean', 0.0)) * 1000.0:.3f}",
                f"{float(stats.get('median', 0.0)) * 1000.0:.3f}",
                f"{float(stats.get('stddev', 0.0)) * 1000.0:.3f}",
                str(stats.get("rounds", 0)),
                extra_str,
            ]
        )
    return _md_table(
        ["Benchmark", "Mean (ms)", "Median (ms)", "StdDev (ms)", "Rounds", "Extra Info"],
        rows,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    """Create CLI parser for markdown metric reporting."""
    parser = argparse.ArgumentParser(description="Render markdown tables from quality snapshots.")
    sub = parser.add_subparsers(dest="command", required=True)

    render_cmd = sub.add_parser("render-markdown")
    render_cmd.add_argument("snapshot", type=Path)

    compare_cmd = sub.add_parser("compare")
    compare_cmd.add_argument("old", type=Path)
    compare_cmd.add_argument("new", type=Path)

    bench_cmd = sub.add_parser("benchmarks")
    bench_cmd.add_argument("bench", type=Path)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute report CLI subcommand and print markdown to stdout."""
    args = build_arg_parser().parse_args(argv)
    if args.command == "render-markdown":
        print(render_snapshot_markdown(_load_json(args.snapshot)))
    elif args.command == "compare":
        print(compare_snapshots_markdown(_load_json(args.old), _load_json(args.new)))
    elif args.command == "benchmarks":
        print(render_benchmarks_markdown(_load_json(args.bench)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
