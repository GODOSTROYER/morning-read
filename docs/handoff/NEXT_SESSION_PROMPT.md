# Prompt for the next build session

The owner pastes the block below into a new cloud session on the repository
`GODOSTROYER/morning-read`. It stands alone: the new session knows nothing of the earlier one.

```text
Background. I am applying to a startup, and this repository, morning-read, is my proof of work.
An earlier cloud session built most of it from the specification and was paused part-way. Its
work is on the branch claude/clever-euler-03n21n, in draft pull request 1. It left a handoff in
docs/handoff/. You continue that build to the end.

Task. Build the rest of the morning-read project from its specification, milestone by
milestone, until the definition of done in docs/MILESTONES.md section 3 is met.

Start here.
1. Fetch and check out the branch claude/clever-euler-03n21n. It is the single build branch for
   the whole project. You have my permission to commit and push to it, whatever branch this
   session was started on. Do not open a second pull request: keep updating draft pull request 1.
2. Read CLAUDE.md, then docs/handoff/README.md to the end, then docs/handoff/AUDIT_STATUS.md,
   docs/handoff/PREFREEZE_REVIEW.md, docs/handoff/BUILDER_RULES.md and docs/handoff/TEST_STATE.md.
   Then docs/SPEC.md, docs/MILESTONES.md, and the documents of the milestone you work on. Record
   formats are in docs/SCHEMAS.md. Read docs/BUILD_LOG.md for every decision made so far.
3. My two audits and my decisions on them are comments on pull request 1 (ids 8058959055,
   8059281343, 8064761716, 8065015867). Read them with
   gh api repos/GODOSTROYER/morning-read/issues/comments/ID . They are my written instructions.
4. Do the network and path checks of MILESTONES section 1 and tell me at once if one fails.
   Watch pull request 1 for comments and CI results; the earlier session no longer does.
5. Posting text is not in git. If I attached morning-read-raw-text-700.zip, unzip it at the top
   of the clone and run: uv run mr corpus-verify --texts --require-all . If I did not, ask me for
   it once, go on with work that needs no posting text, and use uv run mr refetch as
   MILESTONES section 5 says if I do not answer.
6. Follow the order in docs/handoff/README.md section 7. Nothing is frozen and nothing is scored
   yet. The review fixes, the refit, the single make sim and make report come before the freeze.

How to work.
- Use workflows and parallel subagents on Opus wherever work is independent: one builder per
  area, a fresh agent per pack for the recording roles, and an adversarial review of each
  milestone before you call it finished. Fix what the reviews find.
- Give each builder its own git worktree, or make each commit only its own paths. Never add a
  folder. Sign every commit.
- Write the acceptance test before the code. Each milestone ends when make mN exits 0.
- Start each commit message with the milestone id and say what changed and which test proves it.
  Merge commits only: never squash, rebase, amend a pushed commit or force-push.
- Push after every milestone and after every 10 recorded packs. Run anything over 2 minutes in
  the background.
- Keep docs/handoff/AUDIT_STATUS.md and the pull request description current as you go.
- If a milestone cannot be completed, follow docs/MILESTONES.md section 5 and continue with what
  does not depend on it. Do not stop to ask me about things the specification or the handoff
  already settle.

Hard rules.
- Never access Elip with code, a browser or a scraper, and make no statement about its internals
  or faults.
- Never commit raw posting text, packs, secrets, or anything under data/raw/, data/licensed/,
  work/ or reports/private/. Never download or use the JTH dataset; build only its adapter and
  test it on invented rows.
- Never create, fill or simulate human labels or the owner's hand check. Never write a result by
  hand: every number comes from reports/report.json.
- Never weaken, skip or delete a test, change a margin, threshold, prompt or person after seeing
  evaluation results, or tune on the 120 evaluation people. A missed quality target is published
  as MISSED.
- Never claim to be the earliest or only work of its kind, and never put names or personal
  details of Elip's team in the repository.
- No agent runs, scores or looks at the 120 evaluation people before evals/GATE_FROZEN.json is
  committed.
- Never edit the lists LONG_TEXT and READ_AND_CLEARED in scripts/check_license.py, or the tests
  that pin them. The licence step of make check is red for three known findings in history and
  stays red until I change those lists myself. Report it as red; push with that step red.
- The specification files in docs/ are edited by the main session alone, and for nothing beyond
  what my written decisions name.
- Keep the separation rules of docs/handoff/README.md section 3: the reference checker's
  author, the author of the nine later planted changes, and the recording roles.
- My email address is private. Put no email address in the repository.

What done looks like. docs/MILESTONES.md section 3: make verify passes from a fresh clone with
no key and no network after installation, and make demo serves /healthz; all four numbers of
SPEC section 1 are on the page, each with a result or a stated reason; the unsupervised-use
tests of DEMO section 4 pass and /limits lists every missed target; docs/HANDOVER.md lists my
open actions; docs/RESULTS.md is generated from the report; docs/BUILD_LOG.md records every
decision the specification left open and every failure.

Final report. Say what works, what failed and what was not run, with command output. Give the
four headline numbers as they came out, the missed targets, the pull request link, and my
actions that are still open. Say for each of the 53 findings of my first audit and the 79 of my
second whether it was fixed (with the commit), was already fixed, or was rejected and why. List
every decision you or the earlier session made that I may overrule.
```

## Notes for the owner

- Start the new session on the same repository. If the app lets you pick a branch, pick
  `claude/clever-euler-03n21n`; the prompt works either way.
- The environment needs the network settings of `docs/MILESTONES.md` section 1.
- Attach `morning-read-raw-text-700.zip` to the new session if you can. It is the complete set
  of posting texts and is never committed.
- The licence scan stays red until you change its two lists yourself. That keeps `make check`
  and `make verify` from passing, so the definition of done cannot be fully met without you.
