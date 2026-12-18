# Maintainer handoff

AgentNexus 0.2.0 was published on GitHub on December 17, 2026. The application service in `application/operations.py` is the common entry point for CLI and web operations. Keep approval, workspace locking and continuation policy there or in the shared run engine.

## Evidence contract

Before the harness starts a test, it saves a checkpoint and a test attempt with the same fingerprint. It grants a verified digest only after a successful exit against a matching workspace. Approval compares both digests, the latest checkpoint and the configured command. Older JSON records load without a schema migration and require a new test before approval. Restricted providers additionally check assigned paths, HEAD and index and discard raw test output.

## Workflow and persistence

Repository YAML defines steps and explicit permissions. The verify recipe delegates only to the configured test command. Resume checks the saved recipe and preserves completed edits. A saved assessment avoids a new model call. The SQLite run, checkpoint and evidence records remain authoritative. Markdown is a projection that preserves user-owned handoff files. Alembic revisions 0001 through 0010 cover the relational schema.

## Release checks

Run the full Python suite, including Chromium with Playwright, in disposable Git repositories. Exercise the wheel from a separate environment, confirm web assets and migrations are packaged and run the TaskFlow demo. Provider doubles and historical live results are identified in the README. Publication and licensing decisions remain with the maintainer.

## Verified for 0.2.0

On Windows, the regression suite passed all 110 tests, including three Chromium scenarios and the mobile layout check. Starlette emitted one TestClient deprecation warning. The original 106 tests passed on the baseline across the main run and a separate Chromium run.

The offline TaskFlow demo ran five passing tests from both a clean editable installation and an installed wheel built from the source distribution. The wheel contained all three web assets and ten Alembic revisions, and pip check passed. A fresh Git repository completed the failed-test, handoff, external edit, resume and approval sequence under one run ID in Chromium. No live provider account was used in these checks.
