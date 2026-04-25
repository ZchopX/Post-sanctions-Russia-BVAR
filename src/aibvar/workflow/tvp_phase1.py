"""TVP Phase 1 backend readiness workflow and subprocess boundary checks."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from aibvar._config import read_required
from aibvar.workflow.runtime_paths import (
    RuntimePaths,
    resolve_project_root,
    resolve_runtime_paths,
)


TVP_PHASE1_PHASE_NAME = "tvp_phase1_backend_check"
TVP_PHASE1_STATUS_PASSED = "PASSED"
TVP_PHASE1_STATUS_FAILED_RUNTIME_BACKEND = "FAILED_RUNTIME_BACKEND"
TVP_PHASE1_DEFAULT_BACKEND = "bvarsv_rscript"
TVP_REQUIRED_R_PACKAGES: tuple[str, ...] = ("bvarsv", "coda")


@dataclass(frozen=True)
class TVPPhase1Result:
    """Materialized Phase 1 result for runner-level failure handling."""

    status: str
    failure_reason: str | None
    backend: str
    artifact_paths: dict[str, Path]


def run_tvp_backend_check(
    *,
    rscript_cmd: str,
    backend: str = TVP_PHASE1_DEFAULT_BACKEND,
    probe_script_path: Path | None = None,
) -> dict[str, Any]:
    """Run the file-based TVP backend probe and normalize subprocess failures."""
    if not isinstance(rscript_cmd, str) or not rscript_cmd.strip():
        raise ValueError("rscript_cmd must be a non-empty string.")
    if not isinstance(backend, str) or not backend.strip():
        raise ValueError("backend must be a non-empty string.")

    resolved_probe_script_path = (
        resolve_project_root() / "Scripts" / "tvp_bvarsv_backend_check.R"
        if probe_script_path is None
        else Path(probe_script_path).resolve()
    )
    if not resolved_probe_script_path.exists():
        raise FileNotFoundError(
            "TVP backend probe script not found: "
            f"{resolved_probe_script_path}"
        )

    command = [rscript_cmd, str(resolved_probe_script_path), backend]
    unknown_packages = {
        package_name: {"available": None, "version": None}
        for package_name in TVP_REQUIRED_R_PACKAGES
    }

    try:
        result = subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        return {
            "status": TVP_PHASE1_STATUS_FAILED_RUNTIME_BACKEND,
            "failure_reason": (
                f"Rscript executable not found: '{rscript_cmd}'. "
                "Ensure R is installed and the executable is on PATH, or set "
                "tvp.rscript_cmd to the full Rscript path."
            ),
            "packages": unknown_packages,
            "backend_details": {
                "command": command,
                "returncode": None,
                "stdout": "",
                "stderr": "",
                "probe_payload": None,
            },
            "probe_script_path": resolved_probe_script_path,
        }

    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    parsed_probe_payload: dict[str, Any] | None = None
    invalid_json_reason: str | None = None
    if stdout:
        try:
            parsed_candidate = json.loads(stdout)
            if not isinstance(parsed_candidate, dict):
                invalid_json_reason = "TVP backend probe stdout JSON root must be an object."
            else:
                parsed_probe_payload = parsed_candidate
        except json.JSONDecodeError as exc:
            invalid_json_reason = f"TVP backend probe returned invalid JSON: {exc}"

    packages = unknown_packages
    if (
        parsed_probe_payload is not None
        and isinstance(parsed_probe_payload.get("packages"), dict)
    ):
        packages = dict(parsed_probe_payload["packages"])

    if result.returncode != 0:
        unavailable_packages = [
            package_name
            for package_name, package_payload in packages.items()
            if isinstance(package_payload, Mapping)
            and package_payload.get("available") is False
        ]
        failure_reason = (
            "TVP backend probe failed while executing the Rscript boundary. "
            f"Command: {' '.join(command)}. "
            f"Details: {(stderr or stdout or 'No stderr/stdout captured.')}"
        )
        if unavailable_packages:
            failure_reason += (
                " Unavailable packages: " + ", ".join(unavailable_packages) + "."
            )
        return {
            "status": TVP_PHASE1_STATUS_FAILED_RUNTIME_BACKEND,
            "failure_reason": failure_reason,
            "packages": packages,
            "backend_details": {
                "command": command,
                "returncode": result.returncode,
                "stdout": stdout,
                "stderr": stderr,
                "probe_payload": parsed_probe_payload,
            },
            "probe_script_path": resolved_probe_script_path,
        }

    if invalid_json_reason is not None or parsed_probe_payload is None:
        return {
            "status": TVP_PHASE1_STATUS_FAILED_RUNTIME_BACKEND,
            "failure_reason": (
                f"{invalid_json_reason or 'TVP backend probe returned empty stdout.'} "
                f"Command: {' '.join(command)}. Raw stdout: {stdout or '<empty>'}"
            ),
            "packages": packages,
            "backend_details": {
                "command": command,
                "returncode": result.returncode,
                "stdout": stdout,
                "stderr": stderr,
                "probe_payload": parsed_probe_payload,
            },
            "probe_script_path": resolved_probe_script_path,
        }

    return {
        "status": TVP_PHASE1_STATUS_PASSED,
        "failure_reason": None,
        "packages": packages,
        "backend_details": {
            "command": command,
            "returncode": result.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "probe_payload": parsed_probe_payload,
        },
        "probe_script_path": resolved_probe_script_path,
    }


def write_tvp_phase1_artifacts(
    *,
    config: Mapping[str, Any],
    paths: RuntimePaths,
    run_id: str,
) -> TVPPhase1Result:
    """Materialize Phase 1 backend-check artifacts before any failure propagates."""
    backend = str(read_required(config, "tvp.backend"))
    rscript_cmd = str(read_required(config, "tvp.rscript_cmd"))
    lag_order = int(read_required(config, "tvp.lag_order"))
    enabled = bool(read_required(config, "tvp.enabled"))
    mcmc_seed = int(read_required(config, "tvp.mcmc.seed"))

    paths.run_dir.mkdir(parents=True, exist_ok=True)
    paths.tvp_models_dir.mkdir(parents=True, exist_ok=True)
    paths.tvp_persistence_dir.mkdir(parents=True, exist_ok=True)

    backend_result = run_tvp_backend_check(
        rscript_cmd=rscript_cmd,
        backend=backend,
    )
    probe_script_path = Path(backend_result["probe_script_path"])
    try:
        probe_script_value = probe_script_path.relative_to(paths.project_root).as_posix()
    except ValueError:
        probe_script_value = str(probe_script_path)

    backend_check_payload = {
        "phase": TVP_PHASE1_PHASE_NAME,
        "run_id": run_id,
        "backend": backend,
        "rscript_cmd": rscript_cmd,
        "probe_script": probe_script_value,
        "status": backend_result["status"],
        "failure_reason": backend_result["failure_reason"],
        "packages": backend_result["packages"],
        "backend_details": backend_result["backend_details"],
    }
    backend_check_path = paths.tvp_models_dir / "tvp_backend_check.json"
    backend_check_path.write_text(
        json.dumps(backend_check_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )

    run_metadata_payload = {
        "run_id": run_id,
        "dry_run": False,
        "phase": TVP_PHASE1_PHASE_NAME,
        "project_root": str(paths.project_root),
        "artifacts_root": str(paths.artifacts_root),
        "run_dir": str(paths.run_dir),
        "artifact_subdirectories": ["tvp_models", "tvp_persistence"],
        "tvp_enabled": enabled,
        "tvp_backend": backend,
        "tvp_lag_order": lag_order,
        "tvp_mcmc_seed": mcmc_seed,
        "tvp_backend_status": backend_result["status"],
    }
    paths.run_metadata_path.write_text(
        json.dumps(run_metadata_payload, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    paths.config_snapshot_path.write_text(
        yaml.safe_dump(dict(config), sort_keys=False),
        encoding="utf-8",
    )

    return TVPPhase1Result(
        status=str(backend_result["status"]),
        failure_reason=(
            None
            if backend_result["failure_reason"] is None
            else str(backend_result["failure_reason"])
        ),
        backend=backend,
        artifact_paths={
            "tvp_backend_check_json": backend_check_path,
            "run_metadata_json": paths.run_metadata_path,
            "config_snapshot_yaml": paths.config_snapshot_path,
        },
    )


def run_tvp_phase1_backend_check(
    *,
    config_path: Path,
    run_id: str,
) -> TVPPhase1Result:
    """Load config, resolve runtime paths, and materialize the Phase 1 backend check."""
    resolved_config_path = Path(config_path).resolve()
    if not resolved_config_path.exists():
        raise FileNotFoundError(f"Config file not found: {resolved_config_path}")

    config = yaml.safe_load(resolved_config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("Config root must be a YAML mapping.")

    runtime_paths = resolve_runtime_paths(config=config, run_id=run_id)
    runtime_paths.artifacts_root.mkdir(parents=True, exist_ok=True)
    runtime_paths.run_dir.mkdir(parents=True, exist_ok=True)
    runtime_paths.tvp_models_dir.mkdir(parents=True, exist_ok=True)
    runtime_paths.tvp_persistence_dir.mkdir(parents=True, exist_ok=True)
    return write_tvp_phase1_artifacts(
        config=config,
        paths=runtime_paths,
        run_id=run_id,
    )
