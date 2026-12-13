# TaskFlow

TaskFlow is a small Python API that creates task records.

From the AgentNexus project root, run this demo with the Python environment that has AgentNexus and pytest installed.

```powershell
.\.venv\Scripts\python.exe examples\taskflow\run_demo.py
```

The demo makes a temporary Git repository from this fixture and prints its location. It asks AgentNexus to add a TaskFlow priority field. The orchestrator resolves the recipe, Backend updates `taskflow/api.py`, QA creates `tests/test_priority.py`, the harness runs pytest, and Reviewer records checks before the task reaches `waiting_for_approval`. Inspect `HANDOFF.md` or `git diff` in the temporary repository.

On an initialized demo copy, `agentnexus run "Update README only"` selects the documentation workflow. It uses the additional agent from `.agentnexus/agents/documentation.yaml`.
