# AgentNexus

AgentNexus runs repository-defined workflows in a local Git workspace. It records the steps, test results and human approval under one run ID, even when work moves between coding tools.

## What problem does AgentNexus solve?

After a coding session, it can be hard to tell which changes were tested or where the next person should resume. AgentNexus ties a test command to the workspace it verified, records unfinished steps and packages that context for a handoff. Use it alongside the editor or coding agent that makes your changes.

## Web UI

![TaskFlow changes and approval evidence](docs/screenshots/taskflow-changes.png)

[Saved test results](docs/screenshots/taskflow-tests.png) · [Handoff](docs/screenshots/taskflow-handoff.png) · [Completed task](docs/screenshots/taskflow-completed.png) · [Mobile layout](docs/screenshots/taskflow-mobile.png)

## Key features

- Verify existing edits with a built-in test-only workflow.
- Run ordered, permission-checked recipes with explicit writable paths.
- Pause at a checkpoint, inspect changes and resume the same run.
- Share a SQLite history between the CLI and the loopback web UI.
- Review a passing test against the current Git state before approving it.

## Give this repository to your coding agent

Copy this message into a coding tool with Git and terminal access.

> Help me set up AgentNexus from
> https://github.com/enesskaracay/AgentNexus.
> Use my existing local copy or clone the repository, then read
> the README. Ask whether I want to try the offline TaskFlow demo
> or use my own Git repository. Guide me through setup, running
> a workflow, reviewing tests, creating a handoff, and approval.
> If I choose my own repository, ask for its path and test command
> and explain the files that initialization will create. Preserve
> existing work and explain any errors.

## Quick start

From this checkout, use Python 3.11 or newer and Git. In PowerShell:

```powershell
python -m venv .venv
$python = (Resolve-Path .venv/Scripts/python.exe).Path
& $python -m pip install -e '.[dev,mcp,ui]'
& $python -B examples/taskflow/run_demo.py
```

The demo prints the path to its temporary repository. Open the web UI on that path with the same environment:

```powershell
.venv/Scripts/agentnexus ui --workspace '<printed demo repository>'
```

Open the loopback address printed in the terminal (default port 8765). Select the task from history, choose **Review & approve**, inspect the evidence and approve when ready.

## Offline demo without API keys

TaskFlow adds a priority field, runs five pytest tests and stops for approval. The fake provider records an offline assessment. The recipe applies the edits. To try a different workflow, select **New task** and inspect its steps before running it.

The extended Windows guide covers the manual-to-fake handoff, the optional Codex-to-Antigravity demo, local MCP status and the README skill. [Windows demo commands](docs/windows-demos.md) · [TaskFlow examples](examples/taskflow/README.md)

## Using AgentNexus with your own repository

Select a trusted Git repository with an initial commit. Install the test dependencies that repository needs, then initialize it. Repeating initialization adds missing templates and preserves existing files.

```powershell
.venv/Scripts/agentnexus init --workspace '<repo>'
```

Edit the existing tests section in the target's `.agentnexus/config.toml`. Use the target project's interpreter or executable. For a Python project with pytest available on PATH through its Python environment:

```toml
[tests]
command = ["python", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
```

Run `agentnexus ui --workspace '<repo>'` from the activated environment. Choose **verify**, review the workflow details and select **Fake · Offline demo**. The test-only recipe has no writable source paths. Configure build outputs, bytecode and test caches in the project's Git ignore rules if its test command generates them.

## Typical workflow

1. Make changes in your editor. Run **Verify current changes**.
2. If tests fail, inspect **Tests** and create a package under **Handoff**. Give its continuation prompt to the external coding tool.
3. After the fix, select **Resume** on the original task. A saved assessment is reused while the tests run again.
4. Open **Review & approve**. Inspect the checkpoint, changes and test result, then confirm **Approve**. Approval records a timestamp. Git commits remain under your control.

The same path is available from the CLI. Run these commands inside the initialized repository with AgentNexus on PATH:

```shell
agentnexus run "Verify current changes" --workflow verify --provider fake
agentnexus handoff
agentnexus resume
agentnexus review
agentnexus approve
```

Continuation commands accept a run ID. Omitting it selects the most recently checkpointed run.

## Architecture

The CLI and Starlette UI share workspace operations. The application layer drives deterministic workflow stages, validates provider assessments and saves checkpoints. The harness performs authorized edits and invokes the configured test executable.

```mermaid
flowchart TD
  CLI[CLI] --> Service[Workspace service and lease]
  Web[Local web UI] --> Service
  Service --> Run[Run and continuation]
  Run --> Model[BudgetGuard and provider adapters]
  Run --> Plan[Workflow planner and agent registry]
  Plan --> Tools[ToolGateway]
  Tools --> Repo[Git workspace and test process]
  Run --> Store[SQLite checkpoints and evidence]
  Store --> Handoff[Markdown handoff]
```

## Provider support matrix

| Profile | Supported use | Verification |
| --- | --- | --- |
| Fake | Deterministic offline assessment | Real TaskFlow and browser runs |
| Manual | Pause for external work and export context through the CLI | Same-run manual-to-fake continuation |
| OpenAI-compatible | Configured endpoint, model and structured assessment | Local HTTP doubles for responses, errors and fallback |
| Codex CLI | Assessment and checkpoint-based continuation | Adapter tests and historical live Windows handoff |
| Antigravity CLI | Assessment, portable handoff and supported native continuation | Doubles and historical live Windows portable handoff |
| Claude Code | Restricted assessment, probe and session options | Subprocess doubles |
| Cursor Agent | Restricted assessment and probe | Subprocess doubles |
| GitHub Copilot CLI | Restricted assessment and probe | Subprocess doubles |

The historical Windows handoff used Codex 0.177.4 and Antigravity 1.5.30 with a 25,000-token demo budget. The current release checks use offline providers and local doubles. Availability shown from a saved probe is dated. Reported token usage can be incomplete. [Historical demo details](docs/windows-demos.md)

## Cross-provider handoff

Creating a package saves the checkpoint, completed and remaining work and a continuation prompt. The recipient uses it in the existing workspace. Resume calls a provider when the assessment is still pending. A real change between consecutive provider attempts appears as **Context Handoff**. [Browser example](docs/screenshots/context-handoff.png)

## Security and permission model

Run only in a trusted repository. The local test command executes with the user's OS permissions. Agent manifests and task assignments constrain workflow writes. The Reviewer has read/report permissions. Coding adapters retain their own tool restrictions and private-output rules.

The web server binds to 127.0.0.1. Browser actions require the local session, with Host, Origin, body-size and content-policy checks. A workspace lease serializes execution. Approval checks HEAD, index, file evidence and the configured command. A successful exit code from a changed workspace requires revalidation. Historical test records without a start fingerprint also require revalidation.

## Testing

```shell
python -m pytest -q
```

The suite creates temporary Git repositories. Chromium scenarios require Node.js with Playwright and a Chromium executable. Set `NODE_PATH` if needed and `AGENTNEXUS_TEST_CHROMIUM` to select an installed browser. To regenerate screenshots, set `AGENTNEXUS_UI_SCREENSHOTS` to the screenshots directory and run `python -m pytest -q tests/test_web_browser.py`.

## Current limitations

- One workspace and one active execution per server. A task description selects or labels a predefined workflow.
- Test evidence compares snapshots at the command boundaries. Ignored and managed runtime files are outside its scope. Fingerprinting reads workspace files and can take time in large repositories.
- The Changes panel shows paths and a Git summary. Inspect individual patches with your local Git tools.
- Provider-specific live coverage varies. Private test output remains unavailable for inspection.

## Future roadmap

Broader live adapter verification and measurements on larger repositories are candidates for future releases. See the [changelog](CHANGELOG.md) and [maintainer handoff](HANDOFF.md).
