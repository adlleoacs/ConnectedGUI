"""Packaging helper for building wheels, editable installs, or standalone bundles."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def build_command(mode: str, output_dir: Path) -> list[str]:
    """Construct the packaging command for the requested distribution mode."""
    python_exe = sys.executable
    if mode == "editable":
        return [
            python_exe,
            "-m",
            "pip",
            "install",
            "--no-build-isolation",
            "--no-deps",
            "-e",
            str(PROJECT_ROOT),
        ]
    if mode == "wheel":
        output_dir.mkdir(parents=True, exist_ok=True)
        return [
            python_exe,
            "-m",
            "pip",
            "wheel",
            "--no-build-isolation",
            "--no-deps",
            "--wheel-dir",
            str(output_dir),
            str(PROJECT_ROOT),
        ]
    if mode == "pyside6-deploy":
        deploy_bin = Path(python_exe).with_name("pyside6-deploy")
        executable = (
            str(deploy_bin)
            if deploy_bin.exists()
            else (shutil.which("pyside6-deploy") or "pyside6-deploy")
        )
        return [
            executable,
            str(PROJECT_ROOT / "main.py"),
            "--name",
            "DataManager",
        ]
    raise ValueError(f"Unsupported packaging mode: {mode}")


def main(argv: list[str] | None = None) -> int:
    """Run or preview a packaging workflow."""
    parser = argparse.ArgumentParser(description="Build or install Data Manager.")
    parser.add_argument(
        "--mode",
        choices=("editable", "wheel", "pyside6-deploy"),
        default="wheel",
        help="Packaging mode to execute.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "dist",
        help="Destination directory for wheel artifacts.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the resolved command without executing it.",
    )
    args = parser.parse_args(argv)

    cmd = build_command(args.mode, args.output_dir)
    if args.dry_run:
        print("DRY_RUN:", " ".join(cmd))
        return 0

    completed = subprocess.run(cmd, cwd=PROJECT_ROOT, check=False)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
