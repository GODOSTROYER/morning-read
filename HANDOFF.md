# morning-read: handoff for the next build session

Written on 27 December 2026 by the owner's main session. That session wrote the specification, ran two independent audits of the build, and passed on the owner's decisions. It did not write the code.

The build session writes its own handoff on the build branch. **Where the two differ about the state of the code, the build session's document wins.** It sees commits and files this session cannot. This note covers what the build session could not know, and what must be true before work resumes.

## 1. Where the work is

| Thing | Where |
|---|---|
| Repository | `GODOSTROYER/morning-read` (private) |
| Build branch | `claude/clever-euler-03n21n` |
| Pull request | number 1, draft, into `main` |
| `main` | the specification as first written, plus this note. No code |

- Last commit on GitHub when this was written: `3dee485` (25 December), 288 commits.
- The previous build session reported a newer local head, `f9b27c5`, with 15 commits not yet pushed. It was asked to push them with its own handoff.
- **Do not start until that work is on GitHub.** Check it:

```
git fetch origin
git merge-base --is-ancestor f9b27c5 origin/claude/clever-euler-03n21n && echo pushed
```

- If that prints nothing, stop and tell the owner. Starting from `3dee485` would fork the build and lose a day of fixes.
- Never branch from `main`. All work continues from the tip of the build branch.

## 2. Two things to settle with the owner before any other work

**The licence scan blocks every push.** It fails on three long texts of the project's own that are in git history: a note in `reports/power.json`, a script in a test, and long lines in `report.md`. The scan reads history, so shortening them later does not clear it.

- While it is red, `make check` stops before its tests, `CLAUDE.md` allows no push, and `make verify` cannot pass.
- The scan clears a text through an entry in its own list in `scripts/check_license.py` (`LONG_TEXT`, or a cleared file version by blob id). Second-audit finding 102 recommends such an entry.
- The previous session left this to the owner. Do not add an entry without the owner's word.
- Ask the owner first: either to allow the three entries, with a test and a line in the build log, or to allow pushes while these three are the scan's sole findings. Until then commit locally, do not push, and do not start judging, which needs a push after every 10 packs.
- The previous session records that the owner allowed one push while the scan was red. That covered that push. It is not a standing rule.

**The raw posting texts are not in git.** Section 6 says how to get them back. Judging, the labelling kit and the hand-check sheet cannot be made without them.

## 3. Read in this order

1. `CLAUDE.md` on the build branch. It holds the rules and the "Never" list. Every line applies.
2. The build session's own handoff on the build branch. The pull request text and the last commits name the file.
3. `docs/HANDOVER.md`, the table under "Status". It is the one place that says how far the build is.
4. `docs/SPEC.md`, then `docs/MILESTONES.md` (section 2 for each milestone, section 3 for the definition of done, sections 5 and 6 for procedures).
5. `docs/BUILD_LOG.md`. Start with "Changes to the specification made on the owner's instruction", then the section of the milestone you are on.
6. The five comments on pull request 1 (section 5 below).
7. `docs/EVAL_PLAN.md`, `ARCHITECTURE.md`, `DATA.md`, `SCHEMAS.md` and `DEMO.md` when a task needs them.

## 4. State of the build, and what is left

What is certain, from commit `3dee485`:

- `make check` covers milestones M1 to M7b and M9 (`IN_CHECK` in the `Makefile`). M8, the full demo, is listed under `BEING_BUILT`.
- Every row of the status table in `docs/HANDOVER.md` says "Not yet":
  the freeze, the self-test on planted changes, judging by a model, the scored run on the 120 evaluation people, the full demo, and `make verify`.
- Both CI jobs fail on `3dee485`. The `check` job stops at the licence scan. The `container` job has one failing test.
- No result about any rule change exists. No one has scored the evaluation people.

What the previous build session reported, not checked by this session:

- Four of its last commits are unfinished work saved at a pause: `9933fd1` (statistics), `9c8300d` (replay, engine, reference checks and four tests), `2c0d4ef` (web pages and first-release tests), `f9b27c5` (log entries). Treat them as unreviewed.
- Some failing tests were committed on purpose ahead of their fixes. Expect red tests in statistics, replay, the simulation report and M8 until those fixes land.
- The last rebuild of the frozen fields is done (commit `456a990`). The files that depend on the fields still have to be made again (step 2 below).
- The container fix is commit `fb9222f`.

What is left, in order. The order comes from `docs/MILESTONES.md` and from the previous session's notes.

Confirm each command from its module's docstring or argument parser before you run it. Not every module has `--help`: `python -m evals.after_removal --help` runs the whole refit and overwrites files.

1. **Get the tree clean.** Finish the unfinished commits. Make every on-purpose failing test pass by fixing the code, never by changing the test.
2. **Make the numbers current after the fields rebuild.** Run in this order:
   `uv run mr build-db`, then `uv run python -m` with each of `evals.build_labels`, `evals.fields_report`, `evals.score dev --write`, `evals.pipeline fit-risk` and `evals.pipeline variances`.
   Then `make sim` once, in the background. If the test of quoted plan sentences then fails, print the sentence with `uv run python -m tests.morning_read.m3.test_plan_quotes` and paste it into `docs/EVAL_PLAN.md` section 5.3; the owner allowed that edit.
   Then `make report`. Commit every changed file by name.
3. **Export a new hand-check sheet for the owner** with `uv run mr refcheck export`. The fields rebuild changed 1 of its 50 rows. Never fill a cell of it.
4. **Pass M6a in a clean clone,** close the findings of the pre-freeze review, then freeze: `python -m evals.freeze --reason "M6a passed" --at DATE`, and commit `evals/GATE_FROZEN.json`.
5. **Later planted changes.** After the freeze is committed, a fresh agent writes nine: six harmful, at least four of which break no rule, and three harmless. It must not have seen `evals/faults/` or any result. Give it `evals/planted_changes.md`, which lists what it may read, and not this note. Commit the nine.
   Then run `uv run python -m evals.selftest wide` and `power`, and commit `reports/wide.json` and `reports/power_by_change.json`.
   Only then run `uv run python -m evals.selftest run --date YYYY-MM-DD`, and commit `reports/selftest.json` and `evals/panel_use.jsonl`. Then `make m6b`.
6. **Judging (M7).** This needs the raw texts of section 6.
   `uv run python -m evals.judge_plan draw`, and commit the plan before any pack exists.
   `uv run python -m evals.judge_plan items --first`, then `uv run mr packs plan --task judge_fit`. Put its output in the build log and the pull request.
   `uv run mr packs export --task judge_fit`, then one `judge` agent for each pack, then `uv run mr packs import --task judge_fit`. Commit and push after every 10 packs.
   When groups 1 to 4 are done, run `items` without `--first` and repeat.
7. **The scored run:** `uv run python -m evals.run --reason "First scored report"`, when judging is complete and not before. Commit `report.json`, `report.md`, `docs/RESULTS.md`, `evals/panel_use.jsonl` and `evals/label_sample.json`.
8. **The full demo (M8).** Move `m8` into `IN_CHECK` when it passes. Run `make r1` again.
9. **Handover (M9) and `make verify`.** Then check every line of the definition of done in `docs/MILESTONES.md` section 3.
10. After each milestone, update the pull request text with the output of its `make` target, missed targets, and what is not done.

A missed quality target is a normal result. Print it as MISSED. A hidden miss is the one bad result.

## 5. Audits and owner decisions

All five are comments on pull request 1. Read them with:

```
gh api repos/GODOSTROYER/morning-read/issues/1/comments --jq '.[] | .body'
```

| Comment | What it is |
|---|---|
| 1 | First audit, of commit `e1f2dca`: 53 confirmed findings |
| 2 | Six owner decisions on the first audit |
| 3 | The build session's note on the failed CI of `9884c85` |
| 4 | Second audit, of commit `9884c85`: 79 confirmed findings, none critical, 21 major |
| 5 | Six owner decisions on the second audit |

**State of the findings.**

- At `9884c85`, 41 of the first 53 were fixed and 12 partly fixed.
- The commits after `9884c85` answer many of the 79. The build session keeps a list of what happened to each; its handoff should hold that list.
- Before the freeze, confirm that second-audit findings 113, 114, 115, 124, 125, 138, 139 and 153 are fixed and tested.
- Before the freeze, also confirm that the six second-set decisions are applied. They cover findings 111, 112, 116, 123, 136, 141, 168, 172 and 174.
- Before any page is shown to a reader, confirm 101 to 110.

**The twelve owner decisions are binding.** They permit the specification edits they name and no others.

First set:
1. The promise sentence says the average runs over repeated draws of the 80 calibration people and over new people. The share of thresholds above 10% is printed beside it, from the simulation.
2. A human grade that was drawn but never returned is never counted as good. Estimates use returned grades, reweighted. The numbers drawn, returned and lost are printed.
3. The secondary harm test multiplies by three.
4. The third harm limit is disclosed as having no control on false SHIP. The rule is unchanged.
5. A supporting quote is at least one whole word. A judge's quote is at least three.
6. The H2 interval is disclosed as allowing for people but not employers. The method is unchanged.

Second set:
1. The earlier hand edit of the frozen fields is accepted, and one last rebuild by a tested command was allowed. It is done. From now on `mr remove` is the one way to change frozen fields.
2. After a removal: fit again before a scored run. After a scored run, keep the scored risk model and thresholds and say so.
3. A job is asked about only if a "pass" would send it that morning.
4. Both shares are printed beside the promise: with assumed variances and with measured ones, each labelled.
5. Three corrections of fact in the specification were allowed, and no others.
6. The format note added to `docs/SCHEMAS.md` is approved.

**Nothing after `9884c85` has been read by an independent auditor.** The two audits confirmed 53 and 79 findings, some carried from the first to the second. Most had not been caught by the builders' own tests. So before the freeze, and again before the first release, have the work reviewed by agents that did not write it:

- one reviewer for each area, told to find defects with a file, a line and a failing case;
- a second reader for each area, told to refute every finding;
- one reviewer that makes small wrong changes to a copy and reports which ones no test notices;
- for the statistics, one reviewer that writes its own version from the plan before reading the code, then compares the two on the same inputs.

Reviewers work on a separate clone and never push.

## 6. What exists outside git

By rule, raw posting text and packs are never committed. On 27 December they were on the previous build session's disk:

- `data/raw/`: about 388 MB, about 20,000 files. The text of the 700 frozen postings.
- `work/`: packs, answers, the pack state and the hand-check sheets.

A new session starts without them. Before any step that needs posting text:

1. Ask the owner for the raw snapshot that the previous session was to hand over as a zip. List the zip first. Unzip it at the top of the checkout, so that the files land in `data/raw/text/` and `data/raw/structured/`. Never commit it.
2. After unzipping, run `uv run mr corpus-verify --require-all`. It fails if any text is missing or is not the text of the frozen corpus.
3. If there is no zip, run `uv run mr refetch`. It restores the text of postings that are still online and unchanged. The others cannot be read or judged again. Then run `uv run mr corpus-verify --texts`, which lists the missing texts without failing on them.

`docs/HANDOVER.md` describes the zip and these commands in full.

Recorded answers are in git under `fixtures/`. The frozen corpus, fields and people are in git under `data/frozen/` and `evals/`. `work/` is not in a new session, so the questions for a pack are written again by the `items` step before each export.

## 7. Other open points that are the owner's

Raise these with the owner. Do not settle them.

- **About 41 commits carry no signature,** because they were made with `git commit-tree`. Signing them again would need a rebase and a force-push, which the rules forbid. The previous session recommends leaving them and signing new ones.
- **Rulings the previous build session made where the specification was silent.** It lists them in its handoff and in the build log, marked as open to the owner's overrule.
- **Work that is the owner's alone:** the hand check of 50 fields, about 240 grades from three independent people, where the demo is hosted, and who may see the repository. No code or agent may do, fill or simulate the first two.

## 8. Rules that are easiest to break

`CLAUDE.md` holds most of them. Two are added here from experience: do not amend, and run the licence scan before each commit.

- Merge commits only. Never squash, rebase, amend or force-push. Tests read git history.
- Write the failing test first. Never weaken, skip or delete a test to get green. Use `docs/MILESTONES.md` section 5 when stuck.
- Once `evals/GATE_FROZEN.json` exists, the files it lists are closed.
- Tune only on the 40 dev people. Every scored run on evaluation people adds a line to `evals/panel_use.jsonl`.
- Change no margin, threshold, prompt, policy text or person after seeing evaluation results.
- Type no figure into a document, page or report by hand. Quote what the code prints.
- One fresh agent for each pack, given its pack path and answer path and nothing else. Push after every 10 packs.
- Run the licence scan before each commit, as a command of its own. A text over 400 characters under `data/`, `fixtures/`, `reports/` or `tests/` that reaches any commit stays a finding for good.
- Commit your own paths by name. Never `git add` a folder.
- Start each commit message with the milestone id.

## 9. In a new cloud session

- Check out the build branch before reading anything else. A cloud session starts on `main`, which has no code.
- Do the network and path checks in `docs/MILESTONES.md` section 1. The corpus is already frozen, so a blocked host no longer stops the build: tell the owner and go on.
  The three job-board hosts (`boards-api.greenhouse.io`, `api.lever.co`, `api.ashbyhq.com`) are needed for `mr refetch`, when there is no zip. `cdn.playwright.dev` is needed if no Chromium is installed; `MR_CHROMIUM` can name one.
- Push to the existing build branch if the session may. If it can push to a branch of its own and no other, create that branch from the tip of the build branch, say so in pull request 1, and ask the owner how to join the two. Do not open a second pull request without the owner's word.
- `gh pr` can be refused in a cloud session. Use the built-in GitHub tools or `gh api`.
- The earlier cloud session had no Docker daemon. The container test ran in CI.

## 10. In the owner's local folder (Windows)

- The owner's checkout is shared with a separate workstream that is in use. Its files are ignored by `.gitignore` or `.git/info/exclude`:
  `src/elip_match/`, `src/elip_match.egg-info/`, `bench/`, `tests/elip_match/`, `tests/test_*.py`, `docs/literature/`, `docs/reviews/`,
  `docs/matching-at-scale/`, `pyproject.elip-match.toml`, `.venv/`, `venv/` and `data/cache/`. Never move, edit, delete or track them.
- `research/` is the owner's private notes. Nothing in the build may depend on it.
- Do not switch the branch of that checkout and do not run `uv sync` in it. Both would disturb the other workstream.
- Work in a git worktree inside the folder:

```
echo ".worktrees/" >> .git/info/exclude
git fetch origin
git worktree add --track -b claude/clever-euler-03n21n .worktrees/morning-read origin/claude/clever-euler-03n21n
cd .worktrees/morning-read
uv sync
```

- If git says the branch exists, do not force it. Look at its unpushed commits first.
- Use Git Bash. `make` is not on the path there. Read the `Makefile` and run the commands of a target by hand, or install `make`.
- **`make verify` cannot pass on native Windows.** Its script calls `make` itself and uses Linux process and network calls. Run it, and `make r1` and `make m8`, in WSL or a Linux container on a fresh clone of the pushed branch. If neither is available, tell the owner at the start: item 1 of the definition of done cannot be shown from this folder. CI does not run `make verify`.
- Linux CI is the reference. At `9884c85` the second audit ran the tests on Windows: six still failed for Windows reasons (finding 165), and `make r1` reported success on Windows even when tests failed (finding 164). Fixes made after that commit have not been confirmed on Windows.
- A test that fails on Windows and passes in CI is a finding to log, not a reason to change the test.
- Push to the build branch from the worktree. Fetch first and see whether the branch has moved.

## 11. How to report

State what works, what failed and what was not run, with the command output. Put it in the pull request text and in `docs/BUILD_LOG.md`. When a milestone is done, change its row in the status table of `docs/HANDOVER.md`; a test fails if a row says "Done" without its evidence.
