# MILESTONES

Each milestone ends with a command that exits 0. `make mN` runs that milestone's tests; `make check` runs everything finished so far. Unless stated, commands run with no network and no API key.

Order: M1; then M2 and M3 in parallel; then M4 and M5 in parallel; then M6a; the freeze; then M6b and R1 in parallel; then M7, M8 and M9 in sequence.

## 1. Before launch

Steps 1 to 3 are done. Steps 4 and 6 are the owner's.

1. **Private and unrelated material stays out of git.** The owner's local checkout also holds private notes (`research/`) and a separate workstream (`docs/literature/`, `docs/reviews/`, `src/elip_match/`, `src/elip_match.egg-info/`, `bench/`, `tests/elip_match/`, test files directly under `tests/`, `data/cache/`, `pyproject.elip-match.toml`). All are git-ignored and never tracked, so a GitHub clone does not contain them. Do not move, edit or delete them, and never `git add` a folder wholesale.
2. **`.gitignore` lists those paths**, plus `work/`, `data/raw/`, `data/build/`, `data/licensed/` and `reports/private/`. `scripts/check_license.py` denies any tracked path containing `elip_match`, `docs/literature` or `docs/reviews`, and the string `djinni`.
3. **`CLAUDE.md` and `docs/*.md` are committed and pushed.** A cloud session clones from GitHub and sees only what is pushed.
4. **Set the cloud environment (owner).** Network access: **Limited**, with **Allow package managers** checked. Under **Allowed domains** add:

   ```
   boards-api.greenhouse.io
   api.lever.co
   api.ashbyhq.com
   cdn.playwright.dev
   ```

   The last is the browser download host; confirm it with `playwright install --dry-run chromium`. Optionally set `BASH_MAX_TIMEOUT_MS` above the default 10 minutes.
5. **One build branch, no merges needed.** The whole build lands on the single branch the session works on, with one draft pull request opened early and updated as milestones finish. Each milestone is a run of commits whose messages start with its id (`M4: ...`). The owner merges that pull request at the end, with a merge commit.
6. **Check the plan's usage limits (owner)** can carry about 560 subagent runs.

**The session's first action** is one request to each host above, with `curl`, before any M1 code. If a host is blocked, say so at once, naming the host and the setting in step 4. Then build the milestones that need no network (M1, M3 and M5), push them, and stop before M2 until the owner has changed the setting. Go to section 5 only if the owner says it cannot be changed. If any path in step 1 is tracked by git, stop and tell the owner. (M1 creates `pyproject.toml`.)

## 2. Milestones

### M1. Skeleton, schemas and model client

**Deliver:** `pyproject.toml` (package `morning_read`, CLI `mr`, `uv.lock`), `Makefile`, `.github/workflows/ci.yml` with `fetch-depth: 0`, `.env.example`, `NOTICE`, `schemas` for every record in SCHEMAS.md with one valid and one invalid example each, `config`, `text`, `model_client`, `packs`, `prompts/LOCK.json`, `.claude/agents/` (one definition per recording role in section 6), `scripts/check_license.py`, `scripts/check_claims.py`, `prices.yaml`, `docs/BUILD_LOG.md`, `mr preflight`.

**Accept:** `make m1`

- The suite passes with sockets blocked and `ANTHROPIC_API_KEY` unset.
- Every valid example parses and every invalid one is rejected.
- A missing fixture raises `FixtureMissing` with the task and key.
- The same key is computed with and without raw text on disk.
- Two replicates of one request give two keys, and both replay. A duplicate key with a different response is rejected.
- Changing a template without a new version fails the prompt lock test.
- Each task's request contains exactly its allowed blocks. A planted canary in a request is caught.
- Two replays of a sample task are byte-identical.
- `check_license` fails on each planted breach: a 26-word span; two files that each hold 4 different spans of one posting; 101 span words for one posting; quote text in a judge fixture; a file under `data/raw/`; a denied path; a JTH column name.
- Boundary tests from ARCHITECTURE section 2 pass, including indirect imports.

**Then run** `mr preflight` with network on. It writes `reachable` or `blocked` for each host to `reports/preflight.json`.

### M2. Capture and freeze (needs network once)

**Deliver:** `sources/*`, `capture`, `data/boards.yaml`, `data/cities.yaml`, `data/frozen/openings.jsonl`, `LOCK.json`, `mr remove`, `.github/workflows/capture.yml` (manual start only).

**Accept:** `make m2`

- Invented payloads for each ATS parse to the expected openings.
- `canonical_text` matches its golden files for each ATS.
- An edit to `updated_at` alone gives an unchanged content hash.
- An error page or short page closes nothing; two complete polls without an id close it.
- `mr corpus-verify` passes by the table in DATA section 3. Every row has id, URL, date, hash and `last_seen_live_at`; no company exceeds 8% of the corpus; five weekday pools exist; frozen files match `LOCK.json`. Both the `public` and `invented` paths are tested.
- `mr remove` on a test copy leaves no trace of the opening except its id.

**Then:** start the posting reads of M4 at once, while raw text matches.

### M3. Statistics

**Deliver:** `stats`, `gate` threshold choice, `evals/verdict_rule.yaml`, `evals/simulate.py`, `reports/sim.json`. Uses simulated data only.

**Accept:** `make m3`

- `reports/sim.json` was produced by the current code (matching input hash) with `make sim`, on at least 1,000 panels per case. Each panel redraws both people splits, chooses λ, and applies the complete verdict, B2–B4 and company effects included.
- In it, false BLOCK on a harmless change is at most 7%, and false SHIP is at most 5% with true harm exactly at each margin.
- Over 1,000 simulated panels, mean realised loss is at most α plus two Monte Carlo standard errors, for α = 0.05, 0.10 and 0.20.
- Bootstrap A covers the true mean in 92–97% of 1,000 datasets. Bootstrap B covers it in at least 92% when company effects are present. The nested bootstrap for the recalibrated effect covers it in at least 90%.
- Verdict tests: a clear harm gives BLOCK, a clear improvement SHIP, a small noisy sample NOT ENOUGH EVIDENCE, no difference NO CHANGE. Disagreement between the two `cannot_tell` codings, or between worst and best case for missing labels, gives NOT ENOUGH EVIDENCE. B4 above 0.05 without its bound above 0 gives NOT ENOUGH EVIDENCE.
- Random sign flips of paired differences give a mean effect near zero (unit test only).
- The H1 (whole mornings) and H2 (pairs) estimators recover known rates with unequal inclusion probabilities, with coverage of 92–97%.
- `verdict_rule.yaml` matches EVAL_PLAN section 5.4 exactly, or differs only by the one remedy in section 5.6.

### M4. Fields and trace data

**Deliver:** `fields.rules`, `fields.read`, the prompts, 200 invented sentences in `evals/sentences.jsonl`, system reads, two reference reads and adjudication, `data/frozen/fields.jsonl`, `data/frozen/reader_fields.jsonl`, the 50-field hand-check sheet for the owner (`mr refcheck export|import`).

**Accept:** `make m4`

- 40 of 40 open-ended sentences give `max: null`. The score on the other 160 is printed against its target.
- A skill-level minimum never sets the overall minimum.
- Every committed span has a valid hash. With raw text present, every span equals the source at its offsets.
- Merged values recomputed from `reader_fields.jsonl` equal `fields.jsonl` in a clean clone.
- The licence check passes on the real corpus.
- System and reference fixtures come from different pack ids, prompts and agent run ids.
- `reports/fields.json` holds accuracy per field, rules-only accuracy, agreement between reference reads, and "checked by a person: N of 50".

### M5. People and preferences

**Deliver:** `evals/truth/*`, 240 conversations, `prefs.state`, `prefs.rules`, `prefs.read`, 40 change messages, 5 demo messages, 80 texts with an added cue, the 2,000-card wide panel.

**Accept:** `make m5`

- Split is 40 / 80 / 120 with no overlap. The same seed gives the same hashes.
- `people.jsonl`, truth files and `verdict_rule.yaml` entered git history, in any order among themselves, before `reports/selftest.json` and `reports/report.json`. Until those exist, the test passes.
- Every pack in `fixtures/packs_manifest.jsonl` has only allowed blocks and a clean canary scan, and no agent run id appears under two roles.
- Swapping name, pronoun or college gives byte-identical redacted text.
- 10,000 generated event sequences: every surface returns the same `current_state`, undo restores the prior state, and expired changes lapse.
- With a pending change, no sent job fails under either reading.
- No stored `source_quote` contains a health, family or religious reason, on a list of 30 invented sentences.
- The preference report is written against sealed cards.

### M6. Engine, limits, ledger and the self-test

**Deliver:** `checks`, `search`, `risk`, `exposure`, `gate`, `engine`, `replay`, `reasons`, `policies/base.yaml`, `policies/stretch-1y.yaml`, `evals/score.py`, `evals/reference_checks.py`, `evals/fit_policy.md`, `evals/faults/` with the nine first changes in EVAL_PLAN section 5.7.

**Accept, part A:** `make m6a`

- `unknown` never becomes `pass` in any generated case.
- A stricter λ never adds a send (generated cases).
- Shuffling person order changes no decision, with and without a panel cap.
- Repeat, company and panel limits hold for every person and opening.
- Each shipped policy differs from `base` in one setting.
- Replaying the ledger gives identical decisions; re-running adds no rows.
- `base` against `base` gives exactly zero and NO CHANGE.
- Rule breaks are 0 for all shipped policies.
- Losses by stage sum to the total.
- Each of the six first harmful changes alters at least one decision from `base` in the fixed comparison, tested on dev people. `gate-off` does so because its λ is applied last.
- `fit_policy.md` contains the required sentence.
- `make sim` is rerun with variances from dev and calibration people, and `reports/power.json` holds the new table.
- **Dress rehearsal.** The whole M7 path runs on a small label set marked `synthetic: true`: judge grades, `cannot_tell`, missing labels, coverage below 95%, a failed and a borderline planted set, weighted human labels, both λ modes, and the report writer. It writes to a temporary folder only.

**The freeze:** only after part A passes, commit `evals/GATE_FROZEN.json` (EVAL_PLAN 5.7). A separate agent then writes six more harmful and three more harmless changes and commits them. Only then is part B run.

**Accept, part B:** `make m6b`

- The commit that added the freeze is an ancestor of the commits that added the nine later changes. At least four of the later harmful ones cause no rule break.
- Closed files match the hashes in the freeze.
- `reports/wide.json` was committed before `reports/selftest.json`.
- `reports/selftest.json` holds verdict, rule fired and wide-panel effect for all 18 changes, and the three counts of number 1 with a denominator of 12 harmful and 6 harmless.
- The command exits 0 even if a target is missed. It prints PASS or MISSED.

### R1. First release

The smallest thing worth showing. No fit judging is needed.

**Deliver:** `web` with `/`, `/morning/{person}`, `/changes` for `stretch-1y` only, a short `/limits`, `/healthz`, a `Dockerfile`, and `mr build-db`.

**Accept:** `make r1`

- The container serves all four pages with outbound network blocked.
- Every result says "scored by code, not by a person or a model judge". Numbers 3 and 4 read "not yet run".
- Every number shown equals `reports/report.json`.
- The first three rows in DEMO section 4 pass as browser tests.
- `make demo` works from a fresh clone.

Tell the owner it is ready to host. Everything later improves these pages.

### M7. Judging and results

**Part A: the headline.** Deliver planted pairs, judge fixtures for groups 1–8, `evals/run.py`, `reports/report.json`, `reports/report.md`. Judge groups 1–4 first with the slates they need, import, commit and push; then continue.

**Accept:** `make m7a`

- `mr packs plan` output is in `docs/BUILD_LOG.md` and the pull request, and judged pairs number at most 4,000.
- Every judge pack in the manifest holds only `person_text`, `posting_text` and `fit_policy`, with a clean canary scan.
- Label coverage is printed. If the cap did not bind, every `stretch-1y` pair sent under any λ on the grid is judged or plainly bad.
- Each row of the judge-quality table in EVAL_PLAN 2.3 has a passing test for its page wording.
- Each row of the wording table in EVAL_PLAN section 4 has a passing test.
- `make report` run twice gives identical bytes.
- Every metric in EVAL_PLAN section 3 has a value or an explicit `not_run` with a reason. With `corpus_kind: invented`, numbers 3 and 4 are `not_run`, and that path is tested.

**Part B: secondary work.** Deliver the three secondary policies, judge groups 9–10 if budget remains, Holm-corrected results, the panel-cap curve. **Accept:** `make m7b`: rule breaks are 0 for each, each differs from `base` in one setting, and no secondary result contains the words SHIP or BLOCK.

### M8. The full demo

**Deliver:** `/try`, the five controls, preference editing with recorded examples, secondary policies on `/changes`, full `/limits`, browser tests.

**Accept:** `make m8`

- Playwright completes the walkthrough in DEMO section 2 against the container with outbound network blocked.
- Every row in DEMO section 4 passes as a browser test.
- With recordings removed, the scripted city message and its first three paraphrases each give a pending city change, at least one held job and one question from the rules parser. All five paraphrases change the city or quote the phrase that was not understood.
- After the scripted message is sent, "father" and "unwell" appear nowhere in the response, the "what I know" panel, session state or logs.
- Every number shown equals `reports/report.json`. No control combination shows a verdict word.
- `/api/replay` answers within 5 seconds and a preference edit within 1 second, 95th percentile of 50 runs in CI.
- 200 malformed or hostile pastes give no 5xx response and no unescaped markup.
- Pages work at 390 px and 1,280 px, and by keyboard alone.

### M9. Handover

**Deliver:** labelling page, consent sheet, packet and importer (`mr labels export|import`); `adapters/jth` with its invented fixture; decision records; `README.md`; `docs/RESULTS.md` generated from the report; `docs/HANDOVER.md` listing what only the owner can do.

**Accept:** `make m9`

- The packet has the H1 mornings and H2 pairs, 240 slots, with inclusion probabilities and one primary rater each, and shows no judge grade.
- The importer rejects a file without `consent: true` and a date, `synthetic: true` rows, and rows with an agent rater code (`agent-*`).
- An invented label file changes the combined estimate as expected in tests, and never touches the real report.
- `mr jth` exits 3 without its flag. The split, exclusions and past-rate window behave as in EVAL_PLAN section 7. The planted leak is caught. The history scan finds no JTH rows.
- `make check-claims` passes on `README.md`, `docs/PRIOR_ART.md`, `docs/RESULTS.md`, templates and reports.
- At most eight decision records exist.
- `make verify` passes from a fresh clone in a clean container, and `make demo` serves `/healthz` within 10 minutes, including the install.

## 3. Definition of done

1. `make verify` passes from a fresh clone with no key and no network after installation.
2. All four numbers in SPEC section 1 are on the page, each with a result, or a reason it could not be produced.
3. The demo survives the unsupervised-use tests.
4. `/limits` lists every missed target.
5. `docs/HANDOVER.md` lists the open owner actions:
   - find a wrong pick by hand in their own Elip account;
   - hand-check 50 reference fields;
   - recruit three labellers;
   - decide on daily capture;
   - ask the JTH authors before using that data;
   - host the container;
   - record the video and write the message.

Human labels, captured days and the JTH run are **not** required for done. Their status is shown on `/limits`.

## 4. Time

**Budgets.** `make check` finishes in under 5 minutes, with reduced simulation counts. Full simulations and power panels run only in `make sim`, in the background, with committed output that `make verify` checks by hash and does not recompute. A foreground command is cut off after 2 minutes unless a longer timeout is requested, and by default after 10 at most, so run anything longer in the background.

**If time runs short,** cut in this order: JTH beyond the adapter and its tests; the panel-cap curve; judging for `pay-unstated-holds`; judging for `stretch-1y-opt-in`; the change-message set; calibration people from 80 to 60.

Never cut: R1, the 120 evaluation people, the 18 planted changes, the list of gains and losses, the unsupervised-use tests, or `/limits`.

## 5. If a milestone cannot be completed

1. Try at most three different fixes. Do not weaken a test, change a margin, or edit a frozen file.
2. Write in `docs/BUILD_LOG.md`: what failed, the exact output, what was tried, and what now cannot be claimed.
3. Mark the test `xfail` with a link to that entry. Never delete it.
4. Continue with any milestone that does not depend on it.

| Blocker | Do this |
|---|---|
| Job boards blocked | Tell the owner the setting in section 1, finish M1, M3 and M5, then stop before M2. If the setting cannot change, either (a) the owner captures and freezes locally **and** also runs every raw-text task locally (M4 reads, M7 judging: `mr packs export`, answers, `mr packs import`), then commits only frozen files and fixtures; or (b) write 120 invented postings, set `corpus_kind: invented`, show the banner on every page, and withhold numbers 3 and 4 |
| The VM was reclaimed and raw text is gone | `mr refetch`. Record how many hashes still match. Pairs on changed or closed postings stay unlabelled and count as EVAL_PLAN 2.2 says |
| Corpus of 400–599 | Continue. `corpus-verify` passes and prints MISSED |
| Corpus below 400 | Treat as blocked |
| Judge fails the planted set | Revise the prompt **once**, using dev people only, as `judge_fit@2`; never touch `fit_policy.md`. If it fails again, apply the table in EVAL_PLAN 2.3 and lead with numbers 1 and 2 |
| Fewer than 9 harmful changes blocked, or a harmless one blocked | Publish it. Do not tune |
| No browser available for tests | Test the same paths through the HTTP client, and log that browser checks were not run |
| `gh pr` is refused in the cloud session | Use the built-in pull-request tools or `gh api` with REST |

## 6. Recording roles

Each is a separate agent with fresh context. No agent run does two.

| Role | Agent definition | Tools |
|---|---|---|
| Write people and messages | `writer` | Read, Write |
| Read people, messages and postings for the system | `system-reader` | Read, Write |
| Reference reads (one run per replicate) | `reference-reader` | Read, Write |
| Adjudicate reference reads | `adjudicator` | Read, Write |
| Judge fit | `judge` | Read, Write |
| Write planted postings and pairs | `planted-writer` | Read, Write |

Each definition says: read the one pack path you are given, write the one answer path, open nothing else. It does not mention policies, planted changes or what is being tested.

Two build roles need the code and so have no such definition: the author of `evals/reference_checks.py`, who must not be the author of `checks.py`; and the author of the nine later planted changes, who must not have seen the first nine or any result.
