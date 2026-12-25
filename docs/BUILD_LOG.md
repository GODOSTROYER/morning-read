# BUILD LOG

Every choice the specification left open, every added dependency, and every failure, in the
order they happened. Each milestone writes under its own heading. Entries are dated in UTC.

## Session start

- **2026-12-25. Network check failed for all four hosts.** One `curl` request each to
  `boards-api.greenhouse.io`, `api.lever.co`, `api.ashbyhq.com` and `cdn.playwright.dev`
  returned `CONNECT tunnel failed, response 403` from the session's proxy ("this session's
  network settings don't allow this host"). The owner was told in the first status message,
  with the setting to change (MILESTONES section 1, step 4). Per that section the session
  builds M1, M3 and M5, pushes them, and stops before M2 until the hosts are reachable.
  The invented-postings fallback is not used unless the owner says the setting cannot change.
- **2026-12-25. No path from MILESTONES section 1, step 1 is tracked by git.** Checked with
  `git ls-files` before any code was written.
- **2026-12-25. A browser is already installed** (Chromium under `/opt/pw-browsers`), so the
  blocked `cdn.playwright.dev` does not stop browser tests in this session.

## Layout and conventions the spec left open

- **Top-level layout.** `src/morning_read/` (the package), `evals/` (a top-level importable
  package, run as `python -m evals.NAME`), `tests/morning_read/<milestone>/`, `scripts/`,
  `prompts/`, `policies/`, `fixtures/`, `data/frozen/`, `reports/`. `pytest` puts the repo
  root on the path so tests can import `evals`; the package itself never does.
- **Build backend.** `hatchling`, a build-time tool only. Not a runtime dependency.
- **Dev tools** (not runtime dependencies): `pytest`, `hypothesis`, `ruff`, `mypy`,
  `types-pyyaml`.
- **`make check` and long tests.** `make check` sets `MR_FAST=1`. A test that needs many
  simulated datasets reads that variable and lowers its counts; `make mN` runs it in full.
- **`data/boards.yaml` format.** Each board is `{board, company}`: the API slug and a display
  name written by hand. People's excluded-company lists use the display name. The file was
  created before M2 because M5 draws excluded companies from it.
- **`agent_run_id`.** The pack exporter assigns one run id per pack (`{role}-run-{pack
  number}`) and the pack tells the agent to echo it. A fresh agent is launched for each pack,
  so one run id means one agent context. The harness's own agent ids are not visible to the
  agent, so they are not used.
- **Removal contact in `NOTICE`.** The repository's issue tracker. The owner may add an
  email address by hand; none is written by the build.
- **Commits by parallel builders.** Builders working at the same time on different
  milestones commit only their own paths, and the orchestrating session pushes.

## M1

- **2026-12-25. Model ids and prices were not rechecked online.** The official docs host is not
  among the hosts this session allows. `prices.yaml` holds the ARCHITECTURE section 5 table,
  read on 2026-12-25, and its `rechecked` field says to recheck before any live run.
- **2026-12-25. Live mode was never run.** Its request was checked once by hand against SDK
  2.25.0 with a stand-in transport and no network: model, effort, schema and the refusal and
  cut-short replies behave as written. The `live` extra now asks for `anthropic>=2.25`, because
  older versions lack `messages.parse`. No fallback model is configured: another model's answer
  under this model's name would be wrong provenance, so a refusal is a recorded failure. So is
  the stop reason `schema_enforcement_failed`, which the specification does not list.
- **2026-12-25. Field and risk records carry a canary.** ARCHITECTURE section 5 asks for one on
  every system-field, risk and decision record; the examples of a merged field and a reader
  field do not show it. ARCHITECTURE outranks SCHEMAS, so `MergedField` and `ReaderField` have a
  `canary` key, and a small `RiskScore` record was added. The four tokens are fixed in `schemas`.
- **2026-12-25. Answer shapes.** Under an item id, an answer is the record of SCHEMAS section 3.
  A judge's is one entry of `items` without `item_id`, as the fixture example shows. The stored
  form changes `quote` to `quote_ref` and nothing else. `write_planted` returns `person_text`,
  `posting_text` and `why_known`. Fixtures of `write_*` tasks have `target_model: null`.
- **2026-12-25. `ats` also allows `invented`,** for the fallback corpus in MILESTONES section 5.
- **2026-12-25. `canonical_text` unescapes first only when the raw text has no tags,** and
  resolves other entities after stripping. Otherwise "&lt;3 years" in a normal HTML posting
  would be taken for a tag and lost. Zero-width characters and lone surrogates are dropped.
- **2026-12-25. Redaction.** Every form of a third-person pronoun, "they" included, becomes one
  token, since "her" stands for both "him" and "his". Verbs are left alone, so a swap that also
  changes grammar ("she has", "they have") is not identical.
- **2026-12-25. Work items travel through `work/items/{task}.jsonl`.** Some item builders need
  sealed cards, and the package may not import `evals`. A builder calls `packs.write_items`;
  `mr packs` reads that file.
- **2026-12-25. Pack numbers count per role, not per task,** so that run ids stay unique:
  `system-reader-0001` may be a person pack and `system-reader-0002` a posting pack. Items share
  a pack only if they share the common blocks, the repeat number and the group.
- **2026-12-25. A manifest row is written at import.** Export refuses a pack with a canary, and
  import checks the pack's hash and scans it again. The count of rejections is kept in
  `work/pack_state.json`; if the disk is lost, an item gets its three tries afresh.
- **2026-12-25. `packs` gets schemas and settings through `model_client`,** because the "May
  import" table gives it only `model_client` and `text`.
- **2026-12-25. Extra commands:** `mr prompts lock` and `mr prompts check`. `preflight` is its own
  module.
- **2026-12-25. Licence check in history.** Limits per posting are applied to each commit, not
  summed over revisions, since a corrected span would otherwise fail for ever. A `content_hash`
  of one repeated digit is a placeholder in an example and counts as invented. A shallow clone
  is reported, because its older history cannot be read.
- **2026-12-25. The socket block had a hole, now closed.** Loopback stays open for local servers,
  and this session's proxy listens on loopback, so one test run of `mr preflight` sent its four
  requests through the proxy, which refused them. `conftest.py` now removes proxy settings.
- **2026-12-25. Commit messages carry the session link and no model name,** as the orchestrating
  session asked. Its own first commits name one.

## M3

## M5

## M2

## M4

## M6

## R1

## M7

## M8

## M9
