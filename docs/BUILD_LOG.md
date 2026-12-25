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

## M3

## M5

## M2

## M4

## M6

## R1

## M7

## M8

## M9
