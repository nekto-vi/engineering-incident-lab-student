import json
import sys
from pathlib import Path

import pytest
import yaml

import eil.cli as cli


def completed(command, *, returncode=0, stdout="", stderr=""):
    return cli.subprocess.CompletedProcess(
        command,
        returncode,
        stdout=stdout,
        stderr=stderr,
    )


def configure_scenario(monkeypatch, tmp_path):
    scenario_dir = (tmp_path / "scenarios" / "py001").resolve()
    scenario_dir.mkdir(parents=True)
    compose_file = scenario_dir / "docker-compose.yml"
    compose_file.write_text("services: {}\n", encoding="utf-8")
    (scenario_dir / "worker.py").write_text("broken starter\n", encoding="utf-8")
    manifest = {
        "id": "py-001",
        "runtime": {"file": "scenarios/py001/docker-compose.yml"},
    }

    monkeypatch.setattr(cli, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(cli, "load_scenario", lambda _: (manifest, scenario_dir))
    return manifest, scenario_dir, compose_file


def test_list_shows_scenario_metadata(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["eil.cli", "list"])

    cli.main()

    output = capsys.readouterr().out
    assert "ID: py-001" in output
    assert "Version: 1.0.0" in output
    assert "Description: Investigate and fix an order-processing worker" in output
    assert "Title: None" not in output


def test_start_creates_working_copy_and_starts_scenario(monkeypatch, tmp_path, capsys) -> None:
    _, scenario_dir, compose_file = configure_scenario(monkeypatch, tmp_path)
    commands = []

    def fake_run(command, **kwargs):
        commands.append((command, kwargs))
        return completed(command)

    monkeypatch.setattr(sys, "argv", ["eil.cli", "start", "py001"])
    monkeypatch.setattr(cli.subprocess, "run", fake_run)

    cli.main()

    compose_args = ["docker", "compose", "-f", str(compose_file)]
    assert [command for command, _ in commands] == [
        [*compose_args, "ps", "--services", "--status", "running"],
        [*compose_args, "up", "-d", "--build"],
    ]
    assert commands[0][1]["timeout"] == 30
    assert commands[1][1]["timeout"] == cli.COMPOSE_TIMEOUT_SECONDS
    assert (scenario_dir / "workspace" / "worker.py").read_text(encoding="utf-8") == (
        "broken starter\n"
    )
    assert "Scenario 'py-001' is up and running!" in capsys.readouterr().out


def test_start_does_not_restart_an_active_scenario(monkeypatch, tmp_path, capsys) -> None:
    _, scenario_dir, _ = configure_scenario(monkeypatch, tmp_path)
    commands = []

    def fake_run(command, **kwargs):
        commands.append(command)
        return completed(command, stdout="localstack\nworker\n")

    monkeypatch.setattr(sys, "argv", ["eil.cli", "start", "py001"])
    monkeypatch.setattr(cli.subprocess, "run", fake_run)

    cli.main()

    assert len(commands) == 1
    assert commands[0][-4:] == ["ps", "--services", "--status", "running"]
    assert "already running; skipping start" in capsys.readouterr().out
    assert (scenario_dir / "workspace" / "worker.py").is_file()


def test_stop_runs_compose_down(monkeypatch, capsys) -> None:
    commands = []

    def fake_run(command, **kwargs):
        commands.append((command, kwargs))
        return completed(command)

    monkeypatch.setattr(sys, "argv", ["eil.cli", "stop", "py-001"])
    monkeypatch.setattr(cli.subprocess, "run", fake_run)

    cli.main()

    assert commands[0][0][-3:] == ["down", "--volumes", "--remove-orphans"]
    assert commands[0][1]["timeout"] == cli.COMPOSE_TIMEOUT_SECONDS
    assert "Scenario 'py-001' stopped." in capsys.readouterr().out


def test_restart_rebuilds_environment_and_preserves_working_copy(
    monkeypatch,
    tmp_path,
    capsys,
) -> None:
    _, scenario_dir, compose_file = configure_scenario(monkeypatch, tmp_path)
    working_file = scenario_dir / "workspace" / "worker.py"
    working_file.parent.mkdir()
    working_file.write_text("participant fix\n", encoding="utf-8")

    commands = []

    def fake_run(command, *, timeout):
        commands.append((command, timeout))
        return completed(command)

    monkeypatch.setattr(cli, "_run_command", fake_run)
    monkeypatch.setattr(sys, "argv", ["eil.cli", "restart", "py001"])

    cli.main()

    compose_args = ["docker", "compose", "-f", str(compose_file)]
    assert commands == [
        (
            [*compose_args, "down", "--volumes", "--remove-orphans"],
            cli.COMPOSE_TIMEOUT_SECONDS,
        ),
        ([*compose_args, "up", "-d", "--build"], cli.COMPOSE_TIMEOUT_SECONDS),
    ]
    assert working_file.read_text(encoding="utf-8") == "participant fix\n"
    assert "participant changes will be preserved" in capsys.readouterr().out


def test_reset_restores_working_copy_before_rebuilding(monkeypatch, tmp_path, capsys) -> None:
    _, scenario_dir, compose_file = configure_scenario(monkeypatch, tmp_path)
    working_file = scenario_dir / "workspace" / "worker.py"
    working_file.parent.mkdir()
    working_file.write_text("participant fix\n", encoding="utf-8")

    commands = []

    def fake_run(command, *, timeout):
        commands.append((command, timeout))
        if command[-3:] == ["down", "--volumes", "--remove-orphans"]:
            assert working_file.read_text(encoding="utf-8") == "participant fix\n"
        elif command[-3:] == ["up", "-d", "--build"]:
            assert working_file.read_text(encoding="utf-8") == "broken starter\n"
        return completed(command)

    monkeypatch.setattr(cli, "_run_command", fake_run)
    monkeypatch.setattr(sys, "argv", ["eil.cli", "reset", "py001"])

    cli.main()

    compose_args = ["docker", "compose", "-f", str(compose_file)]
    assert commands == [
        (
            [*compose_args, "down", "--volumes", "--remove-orphans"],
            cli.COMPOSE_TIMEOUT_SECONDS,
        ),
        ([*compose_args, "up", "-d", "--build"], cli.COMPOSE_TIMEOUT_SECONDS),
    ]
    assert "participant changes will be overwritten" in capsys.readouterr().out


def test_verify_runs_only_the_bundled_command(monkeypatch, capsys) -> None:
    commands = []

    def fake_run(command, **kwargs):
        commands.append((command, kwargs))
        return completed(command, stdout="3 passed")

    monkeypatch.setattr(sys, "argv", ["eil.cli", "verify", "py001"])
    monkeypatch.setattr(cli.subprocess, "run", fake_run)

    cli.main()

    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "passed"
    assert result["scenario_id"] == "py-001"
    assert result["stdout"] == "3 passed"
    assert commands[0][0] == list(cli.ALLOWED_VERIFICATION_COMMANDS["py-001"])
    assert commands[0][1]["cwd"] == cli.ROOT_DIR
    assert commands[0][1]["timeout"] == cli.VERIFY_TIMEOUT_SECONDS


def test_verify_reports_test_failure(monkeypatch, capsys) -> None:
    def fake_run(command, **kwargs):
        return completed(command, returncode=1, stdout="1 failed", stderr="assertion failed")

    monkeypatch.setattr(sys, "argv", ["eil.cli", "verify", "py001"])
    monkeypatch.setattr(cli.subprocess, "run", fake_run)

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    result = json.loads(capsys.readouterr().out)
    assert exc_info.value.code == 1
    assert result["status"] == "failed"
    assert result["exit_code"] == 1


def test_verify_reports_timeout_as_an_execution_error(monkeypatch, capsys) -> None:
    def fake_run(command, **kwargs):
        raise cli.subprocess.TimeoutExpired(command, kwargs["timeout"], output=b"partial")

    monkeypatch.setattr(sys, "argv", ["eil.cli", "verify", "py001"])
    monkeypatch.setattr(cli.subprocess, "run", fake_run)

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    result = json.loads(capsys.readouterr().out)
    assert exc_info.value.code == 124
    assert result["status"] == "error"
    assert result["exit_code"] == 124
    assert result["stdout"] == "partial"


def test_verify_rejects_an_unapproved_manifest_command(monkeypatch, capsys) -> None:
    manifest, scenario_dir = cli.load_scenario("py001")
    manifest["verification"] = "python some-user-script.py"
    monkeypatch.setattr(cli, "load_scenario", lambda _: (manifest, scenario_dir))
    monkeypatch.setattr(sys, "argv", ["eil.cli", "verify", "py001"])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("unapproved command must not execute"),
    )

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    assert exc_info.value.code == 2
    assert "not an allowed bundled command" in capsys.readouterr().err


def test_scenario_id_cannot_escape_scenarios(monkeypatch, capsys) -> None:
    monkeypatch.setattr(sys, "argv", ["eil.cli", "start", "../py001"])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("invalid scenario must not execute"),
    )

    with pytest.raises(SystemExit) as exc_info:
        cli.main()

    assert exc_info.value.code == 2
    assert "Invalid scenario ID" in capsys.readouterr().err


def test_runtime_file_cannot_escape_scenario_directory() -> None:
    manifest, scenario_dir = cli.load_scenario("py001")
    manifest["runtime"]["file"] = "scenarios/py001/../../Dockerfile"

    with pytest.raises(cli.CLIError, match="inside the scenario directory"):
        cli._compose_file(manifest, scenario_dir)


def test_manifest_loader_rejects_unsupported_runtime_profile(tmp_path: Path, monkeypatch) -> None:
    scenario_dir = tmp_path / "scenarios" / "py001"
    scenario_dir.mkdir(parents=True)
    manifest_path = scenario_dir / "py001.yaml"
    manifest_path.write_text(
        yaml.safe_dump(
            {
                "id": "py-001",
                "version": "1.0.0",
                "description": "test",
                "runtime": {"profile": "shell", "file": "scenarios/py001/docker-compose.yml"},
                "setup": "setup",
                "readiness": "ready",
                "verification": "verify",
                "reset": "reset",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "SCENARIOS_DIR", tmp_path / "scenarios")

    with pytest.raises(cli.ManifestError, match="runtime.profile"):
        cli.load_scenario("py001")
