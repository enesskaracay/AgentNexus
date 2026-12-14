# TaskFlow

TaskFlow is a small Python API that creates task records.

From the AgentNexus project root, run this demo with the Python environment that has AgentNexus and pytest installed.

```powershell
.\.venv\Scripts\python.exe examples\taskflow\run_demo.py
```

The demo makes a temporary Git repository from this fixture and prints its location. It asks AgentNexus to add a TaskFlow priority field. The orchestrator resolves the recipe, Backend updates `taskflow/api.py`, QA creates `tests/test_priority.py`, the harness runs pytest, and Reviewer records checks before the task reaches `waiting_for_approval`. Inspect `HANDOFF.md` or `git diff` in the temporary repository.

On an initialized demo copy, `agentnexus run "Update README only"` selects the documentation workflow. The Documentation agent uses the `readme-usage` skill declared in `.agentnexus/agents/documentation.yaml` to append a short `Usage` section. The example text comes from `.agentnexus/workflows/readme.yaml`. Backend and QA do not run.

## Claude Code demo on Windows

Install AgentNexus and pytest from the AgentNexus project root. Use Python 3.11 or later and Git on PATH.

```powershell
git --version
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[dev]"
```

### With Claude Code installed

Install the native Windows `claude.exe` and make it available on PATH. Sign in only when you want to run the live integration. The demo can consume Claude usage. [Claude Code installation](https://code.claude.com/docs/en/setup) · [Sign-in commands](https://code.claude.com/docs/en/cli-reference)

If WinGet is available, run this install command and open a fresh PowerShell window afterward.

```powershell
winget install Anthropic.ClaudeCode
```

```powershell
claude --version
claude auth login
.\.venv\Scripts\python.exe examples\taskflow\run_demo.py --claude
```

The demo creates a fresh temporary Git repository, configures a single Claude profile, probes the CLI, and runs the TaskFlow priority workflow. Claude supplies the structured assessment with its tools disabled. The TaskFlow recipe applies the edits and AgentNexus runs pytest. The demo checks the two expected Git paths and current test evidence, then calls `review` and `approve` in the temporary repository. A completed trial reports `outcome: completed` and `run_status: completed`.

The JSON report includes the repository path, CLI probe, run ID, elapsed seconds, test exit code, Git paths, provider attempts, retries, and reported input and output tokens. `elapsed_seconds` includes setup, probing, and verification. `run_seconds` measures the AgentNexus `run` command. `retries` counts additional provider attempts within each started run. `--runs 3` requests three independent trials and can trigger multiple provider calls. The success rate is completed trials divided by started runs. A null rate indicates that no run started. Missing token counts appear as null. USD charges are unavailable in the demo report. Use the `repository` path to inspect the generated `HANDOFF.md` and Git changes. The demo exits with code 0 when every requested trial is completed.

```powershell
.\.venv\Scripts\python.exe examples\taskflow\run_demo.py --claude --runs 3 |
    Tee-Object -FilePath claude-demo-report.json
```

### Without Claude Code

The same `--claude` command reports `missing_cli` and exits with code 1 when the executable is absent. It bypasses the model run and reports zero started runs and null token counts. Other readiness failures include `not_authenticated` and `unsupported_feature`. The report includes the probe status and any missing flags. The default command at the top of this README runs the offline TaskFlow example.

The automated Claude adapter tests use a subprocess double and a temporary profile. The installed CLI command above exercises the signed-in integration separately.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\test_handoff.py tests\test_claude.py
```
