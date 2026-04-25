"""Quick runtime check for RJDemetra TRAMO-SEATS backend availability."""

from __future__ import annotations

import argparse
import subprocess
import sys
from typing import Tuple


R_TRAMOSEATS_EXPRESSION = (
    "suppressPackageStartupMessages(library(RJDemetra)); "
    "model <- tramoseats(AirPassengers); "
    "classes <- class(model); "
    "cat(paste(classes, collapse='|'), '\\n'); "
    "if (!('TRAMO_SEATS' %in% classes)) stop('Expected TRAMO_SEATS class.')"
)


def run_tramoseats_check(rscript_cmd: str = "Rscript") -> Tuple[bool, str]:
    """Execute an Rscript TRAMO-SEATS smoke check and return status plus details."""
    command = [rscript_cmd, "-e", R_TRAMOSEATS_EXPRESSION]
    try:
        result = subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        return (
            False,
            f"Rscript executable not found: '{rscript_cmd}'. Ensure R is installed and on PATH.",
        )

    if result.returncode != 0:
        details = (result.stderr or result.stdout).strip()
        return (
            False,
            "RJDemetra TRAMO-SEATS runtime check failed. "
            f"Command: {' '.join(command)}. Details: {details}",
        )

    output = (result.stdout or "").strip()
    return True, f"RJDemetra TRAMO-SEATS runtime check passed. Class output: {output}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Check RJDemetra TRAMO-SEATS runtime backend availability."
    )
    parser.add_argument(
        "--rscript-cmd",
        default="Rscript",
        help="Rscript executable name or full path.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run TRAMO-SEATS backend check and return process exit code."""
    args = parse_args(argv)
    ok, details = run_tramoseats_check(rscript_cmd=args.rscript_cmd)
    if ok:
        print(f"[PASS] {details}")
        return 0
    print(f"[FAIL] {details}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
