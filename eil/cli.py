import argparse
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from engineering_incident_lab.manifest import ManifestError
from engineering_incident_lab.manifest import load_manifest as validate_manifest

ROOT_DIR = Path(__file__).resolve().parents[1]
SCENARIOS_DIR = ROOT_DIR / "scenarios"
SCENARIO_ID_PATTERN = re.compile(r"[a-z][a-z0-9-]*\Z")
COMPOSE_TIMEOUT_SECONDS = 300
VERIFY_TIMEOUT_SECONDS = 120

SCENARIO_WORKING_FILES = {
    "py-001": (("worker.py", "workspace/worker.py"),),
}

ALLOWED_VERIFICATION_COMMANDS = {
    "py-001": (
        "uv",
        "run",
        "pytest",
        "tests/scenarios/test_py001_verifier.py",
        "-v",
        "-m",
        "integration",
    )
}


class CLIError(Exception):
    def __init__(
        self,
        message: str,
        *,
        exit_code: int = 2,
        stdout: str = "",
        stderr: str = "",
    ) -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr


def _scenario_directory(scenario_id: str) -> Path:
    if not SCENARIO_ID_PATTERN.fullmatch(scenario_id):
        raise CLIError(f"Invalid scenario ID: {scenario_id!r}")

    scenarios_root = SCENARIOS_DIR.resolve()
    candidates = dict.fromkeys((scenario_id.replace("-", ""), scenario_id))
    for folder_name in candidates:
        candidate = SCENARIOS_DIR / folder_name
        if not candidate.is_dir():
            continue

        scenario_dir = candidate.resolve()
        if scenario_dir.parent != scenarios_root:
            raise CLIError(f"Scenario directory is outside {scenarios_root}")
        return scenario_dir

    raise CLIError(f"Scenario '{scenario_id}' not found.")


def _load_manifest_file(scenario_dir: Path) -> dict[str, Any]:
    manifest_files = sorted(scenario_dir.glob("*.yaml"))
    if not manifest_files:
        manifest_files = sorted(scenario_dir.glob("*.yml"))
    if len(manifest_files) != 1:
        raise CLIError(
            f"Expected exactly one YAML manifest in {scenario_dir}, found {len(manifest_files)}."
        )

    manifest_path = manifest_files[0].resolve()
    if not manifest_path.is_relative_to(scenario_dir):
        raise CLIError(f"Manifest file is outside the scenario directory: {manifest_path}")

    return validate_manifest(manifest_path)


def load_scenario(scenario_id: str) -> tuple[dict[str, Any], Path]:
    scenario_dir = _scenario_directory(scenario_id)
    manifest = _load_manifest_file(scenario_dir)
    allowed_ids = {manifest["id"], manifest["id"].replace("-", "")}
    if scenario_id not in allowed_ids:
        raise CLIError(
            f"Scenario ID '{scenario_id}' does not match manifest ID '{manifest['id']}'."
        )
    return manifest, scenario_dir


def _compose_file(manifest: dict[str, Any], scenario_dir: Path) -> Path:
    configured_path = Path(manifest["runtime"]["file"])
    if configured_path.is_absolute():
        raise CLIError("Runtime file must be a relative path inside the scenario directory.")

    compose_file = (ROOT_DIR / configured_path).resolve()
    if not compose_file.is_relative_to(scenario_dir) or not compose_file.is_file():
        raise CLIError(f"Runtime file must exist inside the scenario directory: {configured_path}")
    if compose_file.suffix.lower() not in {".yaml", ".yml"}:
        raise CLIError("Runtime file must be a YAML Compose file.")

    return compose_file


def _copy_working_files(
    manifest: dict[str, Any],
    scenario_dir: Path,
    *,
    overwrite: bool,
) -> None:
    for source_name, target_name in SCENARIO_WORKING_FILES.get(manifest["id"], ()):
        source_file = (scenario_dir / source_name).resolve()
        target_file = (scenario_dir / target_name).resolve()
        if not source_file.is_relative_to(scenario_dir) or not target_file.is_relative_to(
            scenario_dir
        ):
            raise CLIError("Scenario working files must stay inside the scenario directory.")
        if not source_file.is_file():
            raise CLIError(f"Scenario source file not found: {source_file}")
        if target_file.exists():
            if not target_file.is_file():
                raise CLIError(f"Scenario working path is not a file: {target_file}")
            if not overwrite:
                continue

        try:
            target_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_file, target_file)
        except OSError as exc:
            raise CLIError(
                f"Unable to prepare scenario working file: {target_file}: {exc}"
            ) from exc


def _run_command(command: list[str], *, timeout: int) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            command,
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = (
            exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout
        )
        stderr = (
            exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
        )
        raise CLIError(
            f"Command timed out after {timeout} seconds.",
            exit_code=124,
            stdout=stdout or "",
            stderr=stderr or "",
        ) from exc
    except FileNotFoundError as exc:
        raise CLIError(f"Command executable not found: {command[0]}", exit_code=127) from exc


def _require_success(result: subprocess.CompletedProcess, command_name: str) -> None:
    if result.returncode == 0:
        return
    details = (result.stderr or result.stdout).strip()
    message = f"{command_name} failed with exit code {result.returncode}."
    if details:
        message = f"{message} {details}"
    raise CLIError(message, exit_code=result.returncode)


def cmd_list(args) -> None:
    print("Available Engineering Incidents:\n")
    found = False

    if SCENARIOS_DIR.exists():
        for scenario_dir in sorted(SCENARIOS_DIR.iterdir()):
            if not scenario_dir.is_dir():
                continue
            if not list(scenario_dir.glob("*.yaml")) and not list(scenario_dir.glob("*.yml")):
                continue

            manifest, _ = load_scenario(scenario_dir.name)
            found = True
            print(f"  ID: {manifest['id']}")
            print(f"  Version: {manifest['version']}")
            print(f"  Description: {manifest['description']}")
            print("-" * 40)

    if not found:
        print("  (No scenarios found)")


def cmd_start(args) -> None:
    manifest, scenario_dir = load_scenario(args.scenario_id)
    compose_file = _compose_file(manifest, scenario_dir)
    _copy_working_files(manifest, scenario_dir, overwrite=False)
    compose_args = ["docker", "compose", "-f", str(compose_file)]

    status = _run_command(
        [*compose_args, "ps", "--services", "--status", "running"],
        timeout=30,
    )
    _require_success(status, "Checking scenario status")
    if status.stdout.strip():
        print(f"Scenario '{manifest['id']}' is already running; skipping start.")
        return

    print(f"Starting scenario: {manifest['id']}...")
    result = _run_command(
        [*compose_args, "up", "-d", "--build"],
        timeout=COMPOSE_TIMEOUT_SECONDS,
    )
    _require_success(result, "Starting scenario")
    print(f"\nScenario '{manifest['id']}' is up and running!")


def cmd_stop(args) -> None:
    manifest, scenario_dir = load_scenario(args.scenario_id)
    compose_file = _compose_file(manifest, scenario_dir)
    print(f"Stopping scenario: {manifest['id']}...")
    result = _run_command(
        [
            "docker",
            "compose",
            "-f",
            str(compose_file),
            "down",
            "--volumes",
            "--remove-orphans",
        ],
        timeout=COMPOSE_TIMEOUT_SECONDS,
    )
    _require_success(result, "Stopping scenario")
    print(f"\nScenario '{manifest['id']}' stopped.")


def cmd_restart(args) -> None:
    manifest, scenario_dir = load_scenario(args.scenario_id)
    compose_file = _compose_file(manifest, scenario_dir)
    _copy_working_files(manifest, scenario_dir, overwrite=False)
    compose_args = ["docker", "compose", "-f", str(compose_file)]

    print(f"Restarting scenario: {manifest['id']} (participant changes will be preserved)...")
    teardown = _run_command(
        [*compose_args, "down", "--volumes", "--remove-orphans"],
        timeout=COMPOSE_TIMEOUT_SECONDS,
    )
    _require_success(teardown, "Restarting scenario")

    result = _run_command(
        [*compose_args, "up", "-d", "--build"],
        timeout=COMPOSE_TIMEOUT_SECONDS,
    )
    _require_success(result, "Starting scenario after restart")
    print(f"\nScenario '{manifest['id']}' restarted.")


def cmd_reset(args) -> None:
    manifest, scenario_dir = load_scenario(args.scenario_id)
    compose_file = _compose_file(manifest, scenario_dir)
    compose_args = ["docker", "compose", "-f", str(compose_file)]

    print(f"Resetting scenario: {manifest['id']} (participant changes will be overwritten)...")
    teardown = _run_command(
        [*compose_args, "down", "--volumes", "--remove-orphans"],
        timeout=COMPOSE_TIMEOUT_SECONDS,
    )
    _require_success(teardown, "Resetting scenario")

    _copy_working_files(manifest, scenario_dir, overwrite=True)
    result = _run_command(
        [*compose_args, "up", "-d", "--build"],
        timeout=COMPOSE_TIMEOUT_SECONDS,
    )
    _require_success(result, "Restarting scenario after reset")
    print(f"\nScenario '{manifest['id']}' reset to its original state and restarted.")


def cmd_verify(args) -> None:
    manifest, _ = load_scenario(args.scenario_id)

    allowed_command = ALLOWED_VERIFICATION_COMMANDS.get(manifest["id"])
    if allowed_command is None:
        raise CLIError(f"No bundled verifier is configured for scenario '{manifest['id']}'.")

    try:
        configured_command = tuple(shlex.split(manifest["verification"]))
    except ValueError as exc:
        raise CLIError(f"Invalid verification command: {exc}") from exc
    if configured_command != allowed_command:
        raise CLIError(
            f"Verification command for '{manifest['id']}' is not an allowed bundled command."
        )

    try:
        result = _run_command(list(allowed_command), timeout=VERIFY_TIMEOUT_SECONDS)
    except CLIError as exc:
        print(
            json.dumps(
                {
                    "status": "error",
                    "scenario_id": manifest["id"],
                    "exit_code": exc.exit_code,
                    "message": str(exc),
                    "stdout": exc.stdout,
                    "stderr": exc.stderr,
                }
            )
        )
        sys.exit(exc.exit_code)

    if result.returncode == 0:
        status = "passed"
        message = "Scenario verification passed."
    else:
        combined_output = (result.stdout + result.stderr).lower()
        if (
            "endpointconnectionerror" in combined_output
            or "connection refused" in combined_output
            or "connecttimeout" in combined_output
            or "errno 61" in combined_output
        ):
            status = "infra_error"
            message = "Infrastructure failure: unable to connect to LocalStack"
        elif result.returncode in (2, 3, 4, 5):
            status = "infra_error"
            message = f"Verifier test runner failure (pytest exit code {result.returncode})."
        else:
            status = "failed"
            message = "Scenario verification failed; see captured test output."

    output = {
        "status": status,
        "scenario_id": manifest["id"],
        "message": message,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
    if result.returncode != 0:
        output["exit_code"] = result.returncode

    print(json.dumps(output))
    if result.returncode != 0:
        sys.exit(result.returncode)


def main() -> None:
    parser = argparse.ArgumentParser(description="Engineering Incidents Lab CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="List available scenarios")
    list_parser.set_defaults(func=cmd_list)

    start_parser = subparsers.add_parser("start", help="Start a scenario environment")
    start_parser.add_argument("scenario_id", help="Scenario ID")
    start_parser.set_defaults(func=cmd_start)

    stop_parser = subparsers.add_parser("stop", help="Stop a scenario environment")
    stop_parser.add_argument("scenario_id", help="Scenario ID")
    stop_parser.set_defaults(func=cmd_stop)

    restart_parser = subparsers.add_parser(
        "restart",
        help="Rebuild and restart the environment, preserving participant changes",
    )
    restart_parser.add_argument("scenario_id", help="Scenario ID")
    restart_parser.set_defaults(func=cmd_restart)

    reset_parser = subparsers.add_parser(
        "reset",
        help="Restore the original scenario code, reset state, and restart the environment",
    )
    reset_parser.add_argument("scenario_id", help="Scenario ID")
    reset_parser.set_defaults(func=cmd_reset)

    verify_parser = subparsers.add_parser("verify", help="Run automated verifier tests")
    verify_parser.add_argument("scenario_id", help="Scenario ID")
    verify_parser.set_defaults(func=cmd_verify)

    args = parser.parse_args()
    try:
        args.func(args)
    except (CLIError, ManifestError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(exc.exit_code if isinstance(exc, CLIError) else 2)


if __name__ == "__main__":
    main()
