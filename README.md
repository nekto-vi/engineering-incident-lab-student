# Engineering Incident Lab: PY-001

Welcome! This is a hands-on sandbox for practicing debugging, recovery, and engineering judgment. 

## The Incident: PY-001 (Missing Customer Orders)

An e-commerce order-processing pipeline is losing orders under load. Customers report missing purchases while the SQS queue appears completely empty. Your task is to investigate, fix the bug, and recover the system.

## Prerequisites

- **Python 3.12+**
- **uv** package manager
- **Docker & Docker Compose**

## Quick Start

1. Install dependencies:
   ```bash
   uv sync
   ```

2. List available scenarios:
   ```bash
   uv run python eil/cli.py list
   ```

3. Start the incident scenario:
   ```bash
   uv run python eil/cli.py start py001
   ```

4. Investigate the worker code and logs, implement your fix in:
   `scenarios/py001/workspace/worker.py`

The minimal CLI workflow is:

```bash
python eil/cli.py list
python eil/cli.py start py001
python eil/cli.py restart py001
python eil/cli.py verify py001
python eil/cli.py stop py001
python eil/cli.py reset py001
```

`verify` requires the LocalStack stack to be running. It prints a JSON result and
the captured verifier output. `restart` recreates the Docker environment and its
state, rebuilds the image, and preserves the participant's code. `stop` removes the
containers. Use `reset` for a clean rerun: it restores the original broken worker,
recreates the environment, and overwrites the participant's working copy.