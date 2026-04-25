"""Runtime path policy for deterministic AI_BVAR phase runs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from aibvar._config import read_required


@dataclass(frozen=True)
class RuntimePaths:
    """Resolved filesystem locations used by deterministic workflow runs."""

    project_root: Path
    artifacts_root: Path
    run_dir: Path
    run_artifact_dirs: dict[str, Path]
    tvp_models_dir: Path
    tvp_persistence_dir: Path
    run_metadata_path: Path
    config_snapshot_path: Path


def resolve_project_root() -> Path:
    """Resolve repository root from current module location."""
    module_path = Path(__file__).resolve()
    candidate = module_path.parents[3]
    if (candidate / "AGENTS.md").exists() and (candidate / ".agent").exists():
        return candidate
    raise FileNotFoundError(
        "Unable to resolve project root from runtime_paths.py location."
    )


def resolve_runtime_paths(config: Mapping[str, Any], run_id: str) -> RuntimePaths:
    """Resolve deterministic runtime paths for the provided run identifier."""
    normalized_run_id = run_id.strip()
    if not normalized_run_id:
        raise ValueError("run_id must be a non-empty string.")

    project_root = resolve_project_root()
    root_dir = read_required(config, "artifacts.root_dir")
    if not isinstance(root_dir, str) or not root_dir.strip():
        raise ValueError("Config key 'artifacts.root_dir' must be a non-empty string.")
    configured_path = Path(root_dir)
    artifacts_root = (
        configured_path
        if configured_path.is_absolute()
        else (project_root / configured_path).resolve()
    )

    subdirs = read_required(config, "artifacts.subdirs")
    if not isinstance(subdirs, list) or not subdirs:
        raise ValueError("Config key 'artifacts.subdirs' must be a non-empty list.")
    normalized_subdirs: list[str] = []
    for subdir in subdirs:
        if not isinstance(subdir, str) or not subdir.strip():
            raise ValueError(
                "Config key 'artifacts.subdirs' must contain non-empty strings."
            )
        normalized_subdirs.append(subdir)

    run_dir = artifacts_root / "runs" / normalized_run_id
    run_artifact_dirs = {subdir: run_dir / subdir for subdir in normalized_subdirs}

    return RuntimePaths(
        project_root=project_root,
        artifacts_root=artifacts_root,
        run_dir=run_dir,
        run_artifact_dirs=run_artifact_dirs,
        tvp_models_dir=run_dir / "tvp_models",
        tvp_persistence_dir=run_dir / "tvp_persistence",
        run_metadata_path=run_dir / "run_metadata.json",
        config_snapshot_path=run_dir / "config_snapshot.yaml",
    )
