import json
from pathlib import Path

import pytest

from engineering_incident_lab.manifest import ManifestError, load_manifest

ROOT_DIR = Path(__file__).resolve().parent.parent


def test_py001_manifest_matches_scenario_contract() -> None:
    manifest = load_manifest(ROOT_DIR / "scenarios/py001/py001.yaml")

    assert manifest["id"] == "py-001"
    assert manifest["runtime"]["profile"] == "docker-compose"
    assert all(manifest[field] for field in ("setup", "readiness", "verification", "reset"))


def test_json_manifest_uses_the_same_contract(tmp_path: Path) -> None:
    manifest = {
        "id": "test-scenario",
        "version": "1.2.3",
        "description": "A test scenario.",
        "runtime": {"profile": "docker-compose", "file": "compose.yml"},
        "setup": "start",
        "readiness": "check",
        "verification": "verify",
        "reset": "reset",
    }
    manifest_path = tmp_path / "scenario.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    assert load_manifest(manifest_path) == manifest


def test_invalid_manifest_reports_missing_and_unsupported_fields(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "invalid.yaml"
    manifest_path.write_text("id: Broken_ID\nunsupported: true\n", encoding="utf-8")

    with pytest.raises(ManifestError) as error:
        load_manifest(manifest_path)

    message = str(error.value)
    assert str(manifest_path) in message
    assert "'version' is a required property" in message
    assert "Additional properties are not allowed" in message
    assert "does not match" in message


def test_manifest_syntax_error_includes_path(tmp_path: Path) -> None:
    manifest_path = tmp_path / "broken.yaml"
    manifest_path.write_text("id: [unterminated\n", encoding="utf-8")

    with pytest.raises(ManifestError, match="invalid YAML/JSON syntax"):
        load_manifest(manifest_path)
