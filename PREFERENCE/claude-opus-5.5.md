# PREFERENCE (claude-opus-5.5)

- 2026-11-28: CI fixes must not change code behavior; change only what the checks need.
- 2026-11-28: Do not use `Any` to silence mypy. Follow the logic and give the narrowest correct type; keep any unavoidable `Any` to the smallest scope.
- 2026-11-28: Keep net LoC growth minimal; prefer inline fixes over added lines.
- 2026-11-28: Do multi-part fixes in steps, with one commit per step.
- 2026-11-29: Module storage: use an in-memory cache with a scheduled refresh. Add a DB only for data that the source cannot give back.
- 2026-11-29: Shared context: keep only the latest version of each document. No drafts, old versions or change logs. Tell the user when a shared file changes.
- 2026-12-11: Changes must be strictly better than the status quo: additive only, never overwrite stored source observations, and a revert must restore the old behavior.
- 2026-12-11: Name derived metrics by what they are (e.g. "Street P/E", not "Core P/E"). Every displayed ratio gets a provenance popup.
- 2026-12-11: Implementation plans must state the intent and philosophy behind the design, not just the steps.
