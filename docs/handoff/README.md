# Handoff between build sessions

Written on 27 December 2026 (UTC) by the session that built the project up to here. The owner
paused that session on 25 December and asked for this handoff. A new cloud session continues
from it. Read this file to the end before you start anything.

This folder is working material for the build. It is not part of the specification, and it is
not the owner's handover (`docs/HANDOVER.md`), which is a deliverable of milestone M9.

| File | What it holds |
|---|---|
| `README.md` | This file: state, rules, what is red, the order from here |
| `AUDIT_STATUS.md` | Every finding of the owner's two audits, with its status and commit |
| `PREFREEZE_REVIEW.md` | Every finding of the review of the files the freeze closes, with its state |
| `BUILDER_RULES.md` | The rules that were given to every builder agent |
| `NEXT_SESSION_PROMPT.md` | The prompt the owner gives to the next session |
| `TEST_STATE.md` | Output of every check and test at the commit this handoff describes |

## 1. State in short

- **Branch and pull request.** All work is on `claude/clever-euler-03n21n`. Draft pull request 1 of
  `GODOSTROYER/morning-read` is the single pull request. `main` holds the specification alone.
- **Nothing is frozen and nothing is scored.** `evals/GATE_FROZEN.json`, `reports/wide.json`,
  `reports/selftest.json` and `docs/RESULTS.md` do not exist. `evals/panel_use.jsonl` has lines
  with policy `none` and no other. Nobody has run, scored or looked at the 120 evaluation people.
- **Built and green on their own before the pause:** M1, M2, M4, M5, the engine and pipeline of
  M6a, the report path of M7 (`make m7a` exits non-zero on purpose, see section 5), M7b, M9's
  documents, and the first-release pages. See `TEST_STATE.md` for what passes now.
- **Unfinished:** the fixes from the review before the freeze, part of the second audit, the
  full demo (M8), `make verify`. Then everything after the freeze: the nine later planted
  changes, the self-test, the judging, the scored report.
- **Four commits hold unfinished work.** `9933fd1`, `9c8300d`, `2c0d4ef` and `f9b27c5` were saved
  when the builders were stopped mid-edit. Treat their content as unreviewed (section 6).
- **`make check` is red at the licence step**, and a build agent may not make it green (section 4).
- **The one last rebuild of the frozen fields is done** (`456a990`). The frozen fields are closed
  from now on; `mr remove` is the single way to change them. A second
  `mr fields rebuild --write` is refused.

## 2. What is not in git, and how to get it back

A fresh clone has none of these. The earlier session's disk is gone.

| Missing | Why it matters | How to get it |
|---|---|---|
| `data/raw/` (posting text) | Judging packs, a new hand-check export and `mr labels export` read it | See below |
| `work/` (packs, answers, items) | Scratch of the recording roles. Imported answers are in `fixtures/` | Made again by `mr packs plan` and `mr packs export` |
| `.venv` | | `make setup` |
| The earlier session's notes | | Carried into this folder |

**Raw text.** The owner holds a zip, `morning-read-raw-text-700.zip`, given outside git. It has
the text and the listing record of each of the 700 frozen postings. If the owner has attached it
to your session, unzip it at the top of the clone and run:

```
uv run mr corpus-verify --texts --require-all
```

In a fresh clone with that zip this printed `raw texts: 700 match, 0 missing, 0 altered` and
`corpus-verify: passed`. Never commit the zip or anything under `data/raw/`.

Without the zip, follow MILESTONES section 5: run `uv run mr refetch` (needs the job boards),
record how many hashes still match, and commit `data/refetch_status.jsonl`. Postings that are
gone or changed stay unlabelled and count as EVAL_PLAN 2.2 says. Ask the owner for the zip before
you settle for that: the zip gives every text, the boards give fewer each day.

**Network.** MILESTONES section 1 lists the hosts. Your first action is still the network and
path checks of that section (`uv run mr preflight`).

## 3. Rules that bind you

`CLAUDE.md` at the top of the repository is in force as written. So are the hard rules of the
owner's launch message, which are repeated word for word in `NEXT_SESSION_PROMPT.md`. On top of
those, the owner added these in the two audits (pull request comments `8059281343` and
`8065015867`), and they still hold:

- Fix real defects by the procedure in MILESTONES section 5. Never weaken, skip or delete a test
  to get green. Where a finding says a test is weak, add the missing test.
- Write the failing test before the fix, and commit it before the fix where you can.
- Type no figure into a document by hand. Quote what the code or a committed report prints.
- The specification files (`docs/SPEC.md`, `MILESTONES.md`, `EVAL_PLAN.md`, `ARCHITECTURE.md`,
  `DATA.md`, `SCHEMAS.md`, `DEMO.md`, `PRIOR_ART.md`) are edited by the main session alone, and
  for nothing beyond what the owner's written decisions name. Change no margin, threshold,
  target or person.
- When all edits to `stats.py`, `evals/simulate.py` and their inputs are in, run `make sim`
  once and commit the new reports. It has not been run yet.
- Apply the audit decisions before `evals/GATE_FROZEN.json` is written.

Separation rules, which a new session can break without noticing:

- **Reference checker.** `evals/reference_checks.py` is written by an agent that has not written,
  read or edited `src/morning_read/checks.py`. Give its open finding to a fresh agent with that
  restriction in its prompt.
- **The nine later planted changes** are written after the freeze is committed, by a fresh agent
  that may read `docs/SPEC.md`, `docs/ARCHITECTURE.md`, `docs/SCHEMAS.md`, the contract
  `evals/planted_changes.md`, and the modules `engine`, `world`, `checks`, `schemas` and `hashing`
  in `src/morning_read/` for types. It must not read `evals/faults/`, any other file in `docs/`
  (this folder included), `evals/`, `reports/`, `tests/`, git history or the pull request. It may
  run `python -m evals.selftest check PATH` and nothing else. The freeze commit must be an
  ancestor of its commits.
- **Recording roles** (`writer`, `system-reader`, `reference-reader`, `adjudicator`, `judge`,
  `planted-writer`): a fresh agent per pack, one role per run, given the pack path and the answer
  path and no other word. They answer by reading, never by script.
- **Evaluation people.** No agent runs, scores or looks at the 120 evaluation people before the
  freeze. After it, every scored run adds a line to `evals/panel_use.jsonl`, written by code.
- **Live model mode** was never exercised and no live call was made. Load the `claude-api` skill
  before touching it, and make no live call.

Git rules that caused trouble before:

- Merge commits alone. Never squash, rebase, amend a pushed commit or force-push. Tests and the
  build log refer to commit ids and to the order of history.
- Never `git add` a folder. Name files. When several agents share one working tree, each
  commits its own paths through a private index, and its own hunks of a shared file such as
  `docs/BUILD_LOG.md` with `git apply --cached`. A whole-file add of the log swept in another
  agent's unfinished section three times.
- Sign commits. `git commit` signs here. `git commit-tree` does not unless it gets `-S`; the
  earlier session forgot that, so 41 commits on the branch carry no signature and GitHub marks
  them unverified. Leave them: re-signing rewrites history. Use `git commit-tree -S` from now on.
- Before each push: `make check` and `git ls-files -i --exclude-standard -c` printing nothing.
  The owner allowed pushes while the licence step alone is red ("Push with licence red").

## 4. The licence scan, which a build agent may not turn green

`scripts/check_license.py` allows no text over 400 characters in `data/`, `fixtures/`,
`reports/` and `tests/`, in tracked files and in every version in history. It prints three
findings at this commit. All three are the build's own text, not posting text; the earlier
session read each one.

| Finding | Where | State |
|---|---|---|
| `reports/power.json`, a note of 431 characters | Tracked file, and history at `ee31880` | The code is fixed. The file is written again by the single `make sim`. The old version stays in history |
| `tests/morning_read/m6a/test_inputs.py`, a script of 501 characters | History at `66f7500` | Split in `76fb045`. History finding stays |
| `reports/report.md`, lines up to 3640 characters | History at `056edd2` and `2395693` | Wrapped in `1042874`. History finding stays |

A finding in history can be cleared through the lists `LONG_TEXT` and `READ_AND_CLEARED` in that
script and no other way. Those lists are the owner's. An attempt by the earlier session to widen
them was refused as an action that weakens oversight, and it was right to refuse. **No build
agent edits `LONG_TEXT`, `READ_AND_CLEARED` or the tests that pin them, by any route.** Second
audit finding 102 recommends that edit; it stays an owner action.

What follows from that: `make check`, the `check` job in CI and `make verify` stop at this step
until the owner changes the lists. Run the other steps by hand
(`make lint types check-claims`, then the pytest line of `make check`), report the licence step
as red with its three findings, and list it among the owner's open actions in the final report
and in `docs/HANDOVER.md`. Do not add a fourth: run the scan as a command of its own before
every commit and read it, and keep every string and line in those four folders under 400
characters.

## 5. What is red on purpose

`TEST_STATE.md` has the full output of a run in a fresh clone of the paused commit, with every
failing test by name. Each failing file there has a known cause:

| Failing file | Cause | Goes green when |
|---|---|---|
| `m1/test_check_license.py` | It runs the licence scan | The owner changes the lists (section 4) |
| `m2/test_commands.py` | `mr remove --help` still prints the older steps; the test was written ahead of the fix (second audit 116) | The help text and `docs/HANDOVER.md` name `make after-removal` |
| `m3/test_simulation.py` | The committed simulation reports are older than the code | The single `make sim` (section 7, step 4) |
| `m6a/test_pipeline_real.py` | Risk model, variances and label rates were fitted before the fields rebuild | The refit (section 7, step 3) |
| `m6a/test_faults_registry.py`, `m6a/test_faults_selftest.py` | Tests of `9c8300d` for rules whose code is not written | The self-test path findings are fixed (`PREFREEZE_REVIEW.md`) |
| `m6a/test_reference_compare.py` | Tests of `f10a096`, committed ahead of the fix | Review finding S3 of the reference checker is fixed on both sides |
| `m6a/test_dress_rehearsal.py` | An unfinished guard in `replay.py` (`9c8300d`) breaks one test | That guard is finished or withdrawn. Decide which; never change the test to fit |
| `m7a/test_report_honest.py` | The committed report is older than the other files | `make report` after `make sim` (step 5) |

Also by design, and not a defect:

- `make m7a` exits non-zero while three tests wait for the plan, the planted pairs and the
  judge's answers (second audit finding 163). In the run of `TEST_STATE.md` those show as skips.
- Two new tests in `m6b` call `selftest.wide` and `selftest.unrecorded`, which do not exist.
  They are skipped now and will fail once the self-test reports are committed.
- `make verify` cannot pass before the freeze, the self-test and the scored report.
- `m8` is listed under `BEING_BUILT` in the `Makefile`, not `IN_CHECK`.
- The main run took longer than the 5 minutes MILESTONES section 4 allows for `make check`.
  That target is still open.

## 6. The unfinished commits, and what each builder still owed

The builders were stopped in the middle of an edit. Their uncommitted files were saved as they
stood so that nothing was lost. Read each diff before you build on it.

| Commit | Area | What it is |
|---|---|---|
| `9933fd1` | M3 | `src/morning_read/stats.py`: fix in progress for review findings S5 and S7 |
| `9c8300d` | M6 | `replay.py`, `engine.py`, `evals/reference_checks.py` and four test files: fixes in progress for the review of the comparison, the reference checker and the self-test path |
| `2c0d4ef` | M8 | Twelve files of the web app and two of `tests/morning_read/r1`: pages for the second audit |
| `f9b27c5` | M8 | Build-log entries of the page builder, describing `2c0d4ef` |

Note that `9c8300d` mixes edits of two authors who must stay apart: the engine builder (who
knows `checks.py`) and the reference author (who must not). Keep that separation when you finish
them.

What each area still owed when it was stopped. For the state of a single finding,
`AUDIT_STATUS.md` and `PREFREEZE_REVIEW.md` are the authority: they were checked against git,
and git showed more committed than the coordinator's notes said.

- **Statistics (M3).** Finish S5 (a standard error that is not a number must not lead to SHIP)
  and S7 (ties in the BCa bias are found by exact equality of floats). Then `make m3`. Later, on
  the main session's word, the single `make sim` (section 7).
- **Engine and comparison (M6).** Review findings of `replay.py` (`PREFREEZE_REVIEW.md`), proof
  that the test of second audit finding 161 catches the audit's break, and a rerun of the
  dev-people check after the rebuild:
  `uv run pytest -q -s tests/morning_read/m6a/test_engine_dev_people.py -k free_place`.
- **Reference checker (M6).** Review finding S3: a city's name in the country slot. Failing
  tests are `f10a096`.
- **Self-test path (M6).** The confirmed review findings, and its build-log entry. `9c8300d`
  holds tests for the rules on the later planted changes; expect them to fail until the code
  under `evals/` exists.
- **Pipeline (M6).** The exception for a file kept after a removal. Its failing tests for that
  case were not committed and are not in the tree: write them again. Then the refit of section 7.
- **Capture (M2).** `make after-removal` exists; a test of its steps was being proved.
  `docs/HANDOVER.md`, "After a removal", still has the older steps: bring it in line with
  `evals/after_removal.py` and the owner's choice 2.
- **Fields (M4).** The rebuild is committed. Still owed: the build-log text under `## M4`
  (acceptance of `ecd7158`, counts by field from `data/fields_rebuild.json`, the "810" answer,
  0 new adjudications, the closed-from-now test, findings 111 and 174), and `make m4`.
- **Pages (M8, R1).** Both labelled shares beside the promise (owner's choice 4), a plain name
  for every new row id, the sentence for `removed_after_scoring`, the `/limits` wording for
  private reasons and for gates that are "not reachable", and the Windows environment fix at
  `tests/morning_read/r1/test_start.py` line 75. Its last word was that every M8 test passed but
  the speed test. Then `make m8` green, `m8` moved from `BEING_BUILT` to `IN_CHECK`.
- **Verify (M9).** `make verify` is real (`479c2d8`) and waits for the steps above. `make check`
  must finish in under 5 minutes on a quiet machine; `TEST_STATE.md` has a timing.
- **CI.** The `container` job failed at `3dee485` because an inner `sudo` dropped uv's cache
  path. `fb9222f` passes it through. It is not proven until CI runs on a commit that has it.

## 7. The order from here

Do not reorder the steps that are numbered. Steps inside one number can run in parallel.

**Before the freeze**

1. Network and path checks (MILESTONES section 1). Get the raw text (section 2).
2. Close every confirmed finding of `PREFREEZE_REVIEW.md` and every open finding of
   `AUDIT_STATUS.md` that touches a file the freeze closes or an input of the simulation:
   `stats.py`, `gate.py`, `replay.py`, `evals/score.py`, `evals/reference_checks.py`,
   `evals/verdict_rule.yaml`, `evals/fit_policy.md`, `evals/simulate.py`, the pipeline, the engine.
   Failing test, then fix. The pages (M8) can go on beside this.
3. Refit what depends on the rebuilt fields, in this order (it is the order of
   `evals/after_removal.py`), and commit the files that change:

   ```
   uv run mr build-db
   uv run python -m evals.build_labels
   uv run python -m evals.fields_report
   uv run python -m evals.score dev --write
   uv run python -m evals.pipeline fit-risk
   uv run python -m evals.pipeline variances
   ```

   These use dev and calibration people as the pipeline defines, never a policy result on
   evaluation people. Files: `reports/fields.json`, `reports/label_rates_dev.json`,
   `policies/risk@1.json`, `evals/measured_variances.json`.
4. The single simulation run, in the background: `make sim`. Commit `reports/sim.json` and
   `reports/power.json` with the output of a script that compares old and new. Then:
   `uv run python -m tests.morning_read.m3.test_plan_quotes` prints the sentence that EVAL_PLAN
   section 5.3 must hold; if it differs from the document, the main session pastes it in. Write
   the log text for second audit finding 141 from the new `reports/power.json`.
5. `make report`, and commit `reports/report.json` and `reports/report.md`. No one is scored by it.
6. `make m6a` green in a fresh clone of the commit you are about to freeze, and `make m1` to
   `make m5` green but for the licence test.
7. The freeze, with the day's real date:

   ```
   uv run python -m evals.freeze --reason "M6a passed" --at YYYY-MM-DD
   ```

   Commit `evals/GATE_FROZEN.json`. From here the seven files it lists are closed. Push.

**After the freeze**

8. A fresh agent, under the separation rule of section 3, writes the nine later planted changes.
   Commit them. The freeze commit must be their ancestor.
9. The self-test, each output committed before the next command:

   ```
   uv run python -m evals.selftest wide          # commit reports/wide.json
   uv run python -m evals.selftest power         # about 40 minutes, in the background; commit reports/power_by_change.json
   uv run python -m evals.selftest run --date YYYY-MM-DD   # commit reports/selftest.json and evals/panel_use.jsonl
   ```

   `wide.json` comes before `selftest.json`. Then `make m6b`. Fewer than nine harmful changes
   blocked, or a harmless one blocked, is published as it is. Do not tune.
10. Judging (M7). `verdict_rule.yaml`, cards and people must be committed before any scored
    report.

    ```
    uv run python -m evals.judge_plan draw        # commit evals/judge_plan.json before any pack
    uv run python -m evals.judge_plan items --first
    uv run mr packs plan --task judge_fit         # paste the output into the log and the pull request
    uv run mr packs export --task judge_fit
    ```

    One fresh `judge` agent per pack. After every 10 packs:
    `uv run mr packs import --task judge_fit`, then commit `fixtures/judge_fit/*.jsonl`,
    `fixtures/packs_manifest.jsonl` and `fixtures/posting_refs.jsonl`, and push. After group 1,
    the read-out of the planted set:

    ```
    uv run python -c "from evals.judge_plan import load_judge; from evals.judge_quality import consequence; from morning_read.config import load_settings; j = load_judge(load_settings()); print(j.quality, consequence(*j.quality)['text'])"
    ```

    If the judge fails the planted set, one prompt revision is allowed, as `judge_fit@2`, on dev
    people alone (MILESTONES section 5). Then `uv run python -m evals.judge_plan items` and the
    rest of the packs. The judge prompt must state the three-word minimum for a quote before
    judging starts.
11. The scored report, when judging is complete (a missing grade counts as bad):

    ```
    uv run python -m evals.run --reason "First scored report"
    ```

    Commit `reports/report.json`, `reports/report.md`, `docs/RESULTS.md`, `evals/panel_use.jsonl`
    and `evals/label_sample.json`. `make report` must then change nothing. Then `make m7`.
12. M8 to `make m8` green, `make r1` on the real report, the status table under `## Status` in
    `docs/HANDOVER.md` (a test fails if a row says Done without its evidence), `make verify`.
13. The pull request description after each milestone: the output of `make mN`, missed targets,
    what is not done. Then the final report (section 9).

If a step cannot be done after three different fixes, follow MILESTONES section 5: log it, mark
the test `xfail` with a link to the log entry, and go on with what does not depend on it.

## 8. How the earlier session worked, for what it is worth

- One coordinating session and up to fifteen Opus agents, one per area, in one working tree.
  That was fast and it caused every commit mistake listed in the build log. Agents with their
  own git worktree, merged by the coordinator, would avoid them.
- `BUILDER_RULES.md` was given to each builder, with its findings.
- Recording roles ran through this workflow script, one fresh agent per pack, with the role's
  committed definition in `.claude/agents/` as the agent type:

  ```js
  export const meta = {
    name: 'record-packs-by-role',
    description: 'Run one fresh recording agent per pack, using the committed role definition as the agent type',
    phases: [{ title: 'Record', detail: 'one fresh agent per pack, one role per run', model: 'opus' }],
  }
  // args: { role, prefix, numbers: [int], dir }
  phase('Record')
  const ids = args.numbers.map(n => `${args.prefix}-${String(n).padStart(4, '0')}`)
  const results = await parallel(ids.map(id => () =>
    agent(`Pack path: ${args.dir}/packs/${id}.json\nAnswer path: ${args.dir}/answers/${id}.json`,
      { label: id, phase: 'Record', model: 'opus', agentType: args.role })
      .then(r => ({ id, ok: r !== null, note: String(r).slice(0, 120) }),
            e => ({ id, ok: false, note: String(e && e.message).slice(0, 160) }))))
  const failed = results.filter(r => !r || !r.ok)
  log(`${results.length - failed.length} of ${results.length} packs answered`)
  return { role: args.role, done: results.filter(r => r && r.ok).length, failed }
  ```

- Near misses worth knowing: a builder put `judge_plan draw` and `evals.run` in one command
  before the freeze "to see them refuse", and the permission check stopped it. Never run a
  scoring command to see what it does. Two builders chained the licence scan with the commit and
  so committed what it would have caught.
- The machine has 4 cores. Ten builders running tests at once pushed timing tests over their
  limits; rerun such a test alone before you call it a failure.

## 9. What the owner expects at the end

Done is MILESTONES section 3. The final report gives: what works, what failed and what was not
run, with command output; the four headline numbers as they came out; missed targets; the pull
request link; the owner's open actions. It also says, for each of the 53 findings of the first
audit and the 79 of the second, whether it was fixed (with the commit), was already fixed, or
was rejected and why. Keep `AUDIT_STATUS.md` current as you close findings, so that the table is
ready.

Things the owner has to hear plainly in that report, whatever else happens:

- The licence scan is red until the owner changes its lists (section 4).
- 41 commits carry no signature (section 3).
- Every decision the build made where the specification or the owner's decisions left a gap
  (`AUDIT_STATUS.md`, "Decisions the build made that the owner may overrule").
- The owner's new hand-check sheet replaces the earlier one in 1 of 50 rows; the other 49 rows
  are the same. It was given to the owner as a zip with this handoff.
