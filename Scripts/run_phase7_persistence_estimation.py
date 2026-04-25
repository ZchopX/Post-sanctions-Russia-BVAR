"""Thin Windows-friendly wrapper for the Phase 7 persistence workflow."""

from __future__ import annotations

import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    """Delegate to workflow module entrypoint in Phase 7 mode."""
    src_dir = Path(__file__).resolve().parents[1] / "src"
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    from aibvar.workflow.run_full_pipeline import main as workflow_main

    forwarded_args = ["--phase7-persistence-estimation"]
    forwarded_args.extend(sys.argv[1:] if argv is None else argv)
    return workflow_main(forwarded_args)


if __name__ == "__main__":
    raise SystemExit(main())
