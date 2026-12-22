import argparse
from pathlib import Path

from engineering_incident_lab.manifest import ManifestError, load_manifest


def main() -> None:
    parser = argparse.ArgumentParser(prog="engineering-incident-lab")
    commands = parser.add_subparsers(dest="command")
    validate_command = commands.add_parser(
        "validate-manifest",
        help="validate a scenario manifest against the scenario contract",
    )
    validate_command.add_argument("path", type=Path, help="path to a YAML or JSON manifest")

    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return

    try:
        manifest = load_manifest(args.path)
    except ManifestError as exc:
        parser.exit(2, f"error: {exc}\n")

    print(f"Valid scenario manifest: {manifest['id']} ({manifest['version']})")
