# Changelog

## 0.2.0 (unreleased)

- Require matching start and verified Git fingerprints for test-backed approval across all providers. Existing runs can be revalidated in place.
- Seed a test-only verify workflow on initialization and show how to configure its trusted command.
- Preview workflow steps, roles and writable paths. Explain saved assessments on resume and expose review and approval in the activity stream.
- Group task and other workspace changes, identify untracked paths and show test freshness, duration and handoff state.
- Query run history summaries directly in SQLite. Skip background polling while the tab is hidden.
- Document offline setup, provider coverage and the release verification process.
