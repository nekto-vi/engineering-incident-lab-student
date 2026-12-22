import json
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

SCHEMA_PATH = Path(__file__).with_name("scenario.schema.json")


class ManifestError(ValueError):
    """Raised when a scenario manifest cannot be loaded or validated."""


def load_manifest(path: Path) -> dict[str, Any]:
    if path.suffix.lower() not in {".yaml", ".yml", ".json"}:
        raise ManifestError(f"{path}: expected a .yaml, .yml, or .json manifest")

    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ManifestError(f"{path}: manifest file does not exist") from exc
    except OSError as exc:
        raise ManifestError(f"{path}: could not read manifest: {exc}") from exc

    try:
        manifest = yaml.safe_load(content)
    except yaml.YAMLError as exc:
        raise ManifestError(f"{path}: invalid YAML/JSON syntax: {exc}") from exc

    if not isinstance(manifest, dict):
        raise ManifestError(f"{path}: manifest must be a YAML/JSON object")
    if not all(isinstance(key, str) for key in manifest):
        raise ManifestError(f"{path}: manifest object keys must be strings")

    try:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"Could not load scenario schema at {SCHEMA_PATH}: {exc}") from exc

    validator = Draft202012Validator(schema)
    errors = sorted(
        validator.iter_errors(manifest),
        key=lambda error: (list(map(str, error.absolute_path)), error.message),
    )
    if errors:
        details = []
        for error in errors:
            location = ".".join(str(part) for part in error.absolute_path) or "<root>"
            details.append(f"  - {location}: {error.message}")
        raise ManifestError(f"{path}: invalid scenario manifest:\n" + "\n".join(details))

    return manifest
