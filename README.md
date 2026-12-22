# Engineering Incident Lab

A hands-on sandbox for practicing real debugging, recovery, and engineering judgment. Developers investigate realistic system failures, diagnose root causes, implement fixes, and verify recovery.

## Prerequisites

- **Python 3.12+**
- **uv** package manager
- **Docker & Docker Compose**

## Quick Start & CLI Workflow

Our CLI tool (`eil/cli.py`) manages all incident scenarios. 

1. Install dependencies:
   ```bash
   uv sync
   ```

2. List all available incident scenarios:
   ```bash
   uv run python eil/cli.py list
   ```

3. General workflow for any scenario (replace `py001` with your target scenario ID):
   - **Start the environment:**
     ```bash
     uv run python eil/cli.py start py001
     ```
   - **Restart (rebuild containers, preserve your code):**
     ```bash
     uv run python eil/cli.py restart py001
     ```
   - **Verify your solution:**
     ```bash
     uv run python eil/cli.py verify py001
     ```
   - **Stop containers:**
     ```bash
     uv run python eil/cli.py stop py001
     ```
   - **Reset (full reset: overwrite code with broken starter, restart env):**
     ```bash
     uv run python eil/cli.py reset py001
     ```

## Project Structure

```text
├── eil/                 # Core CLI orchestration tool
├── scenarios/           # Incident scenarios (py001, py002, etc.)
└── src/                 # Shared lab libraries (AWS helpers, manifest validator)
```
