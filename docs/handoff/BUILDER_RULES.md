# Rules given to every builder agent

The earlier session gave these to each builder, with the findings it was to close. Give them
again, with paths that fit your session. The audit texts are pull request comments `8058959055`
(findings 1 to 53) and `8064761716` (findings 101 to 179). Line numbers in an audit are from the
commit it audited; check each finding against the current HEAD.

## What to do with a finding

- **A real defect:** fix it. Write the failing test before the fix and, where you can, commit the
  failing test in its own commit ahead of the fix, so that git shows the order.
- **A weak test** (the code is right but no test would notice a break): add the missing test.
  Prove that it bites: make the break by hand in a scratch copy, see the new test fail, undo the
  break, see it pass. Say in your report that you did this.
- **Already fixed at HEAD, or wrong:** change nothing for it. Say which, with evidence: the
  commit, or the code and a run that shows the claim does not hold.
- Never weaken, skip or delete a test to get green. If a correct test must change because the
  behaviour it pinned was the defect, say so openly in the commit message and in your report.
- If something cannot be fixed after three different attempts, stop and tell the coordinator
  (MILESTONES section 5). Do not mark anything `xfail` yourself.

## What the owner decided (second audit, comment `8065015867`)

1. Frozen fields (111, 112, 136, 174): one last rebuild was allowed before the freeze. It is done
   (`456a990`). Nobody rebuilds again; `mr remove` is the way to change a frozen field.
2. After a removal (116): refit before a scored run. After one, keep the scored risk model,
   thresholds and self-test files, and say so. One shared check recognises the case:
   `evals.inputs.removed_after_scoring(root)`.
3. Asking (123): follow SPEC. A job is asked about when a "pass" would send it.
4. Both shares beside the promise (141): assumed variances and measured variances, each labelled.
5. Three corrections of fact in the specification, made by the main session (`09c4478`).
6. The `SCHEMAS.md` note of `bf2ab5f` is approved and logged.

## Standing rules

- Until `evals/GATE_FROZEN.json` is committed, no agent runs, scores or looks at the 120
  evaluation people for policy results. Dev people and invented worlds are open.
- Do not refit the risk model (`policies/risk@1.json`), remeasure
  `evals/measured_variances.json` or run `make sim` unless the coordinator says so. The
  simulation is run once.
- Never touch the lists `LONG_TEXT` and `READ_AND_CLEARED` in `scripts/check_license.py`, or the
  tests that pin them.
- Type no figure into a document by hand. A figure in a log, a page or a report comes from what
  the code prints; quote the command.
- Never commit raw posting text, packs, or anything under `data/raw/`, `data/licensed/`,
  `work/` or `reports/private/`. Never `git add` a folder.
- No statement about Elip's internals or faults, and no names of its team. No claim to be the
  earliest or the single work of its kind.
- Never log or store text typed by a visitor.
- Nobody but the main session edits the specification files in `docs/`.

## The licence scan reads history, so check before you commit

A text over 400 characters in `data/`, `fixtures/`, `reports/` or `tests/` (a string in a test,
a line of a generated report) that reaches any commit stays a finding for good, even when the
next commit shortens it. Three such findings exist.

- Before every commit run `uv run python scripts/check_license.py` and `uv run ruff check` as
  commands of their own, read the result, and then commit. Never chain them with the commit.
- The scan sees tracked files. In a new file, check by hand that no string and no line is over
  400 characters. Split a long script or sentence into shorter pieces.

## Working beside other agents

- On a shared 4-core machine, run the test files for what you are changing, one pytest process
  at a time, and your whole milestone target once at the end. A browser or timing test that
  fails under load is not a finding: rerun it alone.
- Keep scratch files in a folder of your own. Never delete or use another agent's folder.
- Commit your own paths, named one by one, in small signed commits. Message: the milestone id
  (`M6:`, `M7:`, `R1:`), what changed, the finding number, and which test proves it.
- Before each commit: `uv run ruff format --check` and `uv run ruff check` on your files, and
  `uv run mypy --strict src/morning_read` if you touched `src/`.
- Never amend, rebase, reset, stash, check out over a file, or push. The coordinator pushes.
- A file that another agent also edits (`docs/BUILD_LOG.md`, `Makefile`, `evals/run.py`, shared
  test helpers): look at `git diff -- FILE`. If it shows a hunk that is not yours, commit your
  hunk alone through a private index: set `GIT_INDEX_FILE` to a file in your scratch folder,
  `git read-tree HEAD`, `git apply --cached` your hunk as a patch, `git write-tree`,
  `git commit-tree -S -p HEAD`, `git update-ref HEAD NEW OLD`. `git commit -- path` takes the
  whole working-tree file.
- `docs/BUILD_LOG.md`: add to your own milestone's section. Log every choice the specification
  left open and every failure.

## Your report to the coordinator

For each finding, one line: **fixed** (commit), **already fixed** (commit or place), **rejected**
(why, with evidence), or **held for the owner** (which choice, and what you prepared). Then: the
output of your milestone target, anything you decided that the specification left open, anything
you found that belongs to another builder, and anything not done.
