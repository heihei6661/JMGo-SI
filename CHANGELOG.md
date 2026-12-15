# Changelog

## 1.5 (2026-12-15)

- Added the complete robot metacognition skeleton under `skeleton/`:
  - symbolic reasoning core: `logic/`, `think/`, `ground/`, `emerge/`, `situation/`, `world/`;
  - embodied and robot adapters: `robot/`, `desktop/`, `tools/`, `extract/`;
  - offline perception models and data: ONNX place/scene/pose models, NanoDet repo, `kb.sqlite3`, `geo_base.tsv`, `commonsense_book.json`;
  - local server/UI: `server.py`, `网页端.html`, and regression tests under `skeleton/tests/`.
- Repository version bumped from 0.1.0 to 1.5; existing open framework API and docs are preserved.
- Excluded local deployment scratch scripts, credentials, runtime logs, caches and personal state from the public upload.

## 0.1.0 (unreleased)

- Initial open framework: five-call core API, NullCore, cognitive loop, CLI.
- Plugin protocols for sensors and actuators.
- Contract tests that run without the proprietary core.
- Docs: architecture, API contract, core boundary, rule DSL, vocabulary and
  answer schemas, robot integration.
- Security posture: offline by default, local-only core integrity check,
  core-only self-destruction.
- Optional read-only `reflect()` hook: sandbox self-emotion and quality notes,
  isolated from answer/verdict/actions (with failure containment tests).
- Documented self-evolution: versioned rules/experience/lexicon, no source
  rewriting, offline and reversible.
- Core binary v0.1: JSON Lines `plan`/`reason`/`verify`, Nuitka-compiled,
  public GitHub Release assets + `SHA256SUMS`, installer scripts, `BinaryCore`
  adapter with `NullCore` fallback, and open retrieval in the framework.
