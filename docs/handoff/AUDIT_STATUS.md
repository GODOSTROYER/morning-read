# Where every audit finding stands

The tables track both audits through the resumed build. The notes below them preserve the decisions and the original handoff at f9b27c5. Use the table for current status and BUILD_LOG.md for the tests.

**Where to read the originals.** They are comments on pull request 1 of `GODOSTROYER/morning-read`. Fetch each with `gh api repos/GODOSTROYER/morning-read/issues/comments/ID`.

| ID | What it holds |
|---|---|
| 8058959055 | First audit, of commit e1f2dca: findings 1 to 53 |
| 8059281343 | The owner's six decisions on the first audit |
| 8064761716 | Second audit, of commit 9884c85: findings 101 to 179 |
| 8065015867 | The owner's six decisions on the second audit |

**Status words**

- **fixed**: the change is in ordinary commits. For a weak test, the missing test is committed. This word does not say that the milestone command passed at f9b27c5; `TEST_STATE.md` has the run of that commit.
- **already fixed**: it was right before the audit was handled, or needed no new code. A test may have been added.
- **partly done**: some of the finding is committed and some is not.
- **code committed and waiting for a run**: code and tests are in; a rebuild or simulation still has to apply them.
- **in progress at the pause**: the code exists in a work-in-progress commit alone. It is unreviewed and passed no milestone command.
- **not done by the build (owner's)**: a build agent must not do it.
- **rejected**: the finding was wrong. No finding of either audit has been rejected so far.

The four interrupted commits were 9933fd1, 9c8300d, 2c0d4ef and f9b27c5. Follow-up tests and fixes are recorded under each milestone in the build log.

**Build stage.** The seven files were frozen at a064b22. The later changes are in 3882808 and the wide panel is in 9879f30. The power and self-test records are in b17b1b6 and 0a72171. The scored report and generated results are in 719288d.

**Recording.** The judge draw is a1bce32. Claude Opus 5.5 medium recorded judge-0001 through judge-0110. The owner chose GPT-6.3 Astra High for the remaining packs and retries. See bc227be and 2464bb9 for replay, manifest checks and disclosure of both recorders. The two plans and per-batch receipts are in [M7](../BUILD_LOG.md#m7). The planted check applies to the combination. No live API call or human grade was used.

**Acceptance.** The scored report and walkthrough passed their milestone checks. The full history is required to check the recorded scoring commit. Finding 102 needs an owner decision. The licence check and M1 still fail on the same three historical file versions, so full verification is red. No owner check was performed.

**Release evidence.** The first scored commit was 719288d. The results-page checks and diagnostic note are in e212950 and 52ac04b. The release display and full-history browser workflow are in 611d7365 and ab009f7. Release verification now requires the generated pages and the inputs of the scored run (8a64ca38 and 279cda4). See [the test log](../BUILD_LOG.md#m8).

**After the scored build.** The [development ranking study](../../experiments/dev-fit/RESULTS.md) compares another ordering on development profiles. It used separate questions and preserved the release, the original misses and all audit dispositions. The ranking locks are 59d4ebe and f3595d2. Follow-up checks and the limits of that evidence are in the [build log](../BUILD_LOG.md#m6-and-m7-development-follow-up).

**Fresh synthetic profiles.** The [independent code-only check](../../experiments/fresh-profiles/RESULTS.md) used the existing ordering on newly drawn cards. The plan and method were signed before the draw. The [explanation by rule](../../experiments/fresh-profiles/diagnostic/reports/report.json) followed the primary result. The [log](../BUILD_LOG.md#m6-follow-up-on-fresh-profiles) gives the chronology. This leaves the release and the audit dispositions unchanged.

**Discovery follow-up.** The new invented examples and the [separate dataset checks](../../experiments/discovery/RESULTS.md) leave the signed release and every audit disposition unchanged. The [protocol](../../experiments/discovery/README.md) was committed at 80896ed. After the optional dependency fix at 8cc8c13, two offline runs produced identical aggregate files, committed at 2a57ec1. Finding 102 remains open for the owner. The original scanner lists and tests have not changed.

## First audit (commit e1f2dca), findings 1 to 53

| No. | What it is about | Status | Commits | What is left |
|---|---|---|---|---|
| 1 | A missing number gave SHIP instead of an error | already fixed | f0c0854, 3dede41, 8147ec0, 9933fd1, de711dc | Separate NaN standard-error gap fixed and verified under review S5 |
| 2 | Drawn grades that never came back counted as good | fixed | 99a542c, 2363389, 7979ee5, 41e9742 | nothing |
| 3 | The promise sentence claimed more than the method gives | fixed | 99a542c, d6bb2c3, 7979ee5, 0df7e51 | threshold promise recomputed in both simulations |
| 4 | A quote could cut or join words and numbers | fixed | 107620d | nothing; departs from the audit's wording, see the decisions below |
| 5 | Licence scan missed posting text under unknown names | fixed | b6aad40 | nothing here; its side effect is 102 |
| 6 | Verdict limits could change with no test failing | fixed | 1d4e855, f71ca05 | nothing |
| 7 | Parts of the secondary-policy rule were untested | fixed | 1d4e855, f71ca05 | nothing |
| 8 | Pack export and import did not run on Windows | fixed | 4bb3d02 | nothing |
| 9 | Windows line endings made correct results look stale | fixed | 83a33a2, 3dede41, 7979ee5 | nothing here; more Windows cases are in 165 |
| 10 | The tests' network block crashed on Windows | fixed | 83a33a2 | nothing |
| 11 | The H2 interval leaves out differences between employers | fixed | 99a542c, 2363389, 41e9742 | nothing here; the report status was 104, the page text is 141 |
| 12 | Build log gave a better coverage range than the test | fixed | ee31880 | nothing |
| 13 | Some log statements cannot be checked from git | fixed | ee31880, c686228 | nothing; continued as 169 |
| 14 | All-good human grades gave an interval of zero width | fixed | 7979ee5 | nothing |
| 15 | One risk-control test accepts a simpler wrong rule | fixed | 1d4e855 | nothing |
| 16 | The third harm limit has no control on false SHIP | fixed | 99a542c, d6bb2c3, 7979ee5 | nothing here; the caveat on the quoted rate is 142 |
| 17 | The plan quoted an early simulation that is not committed | fixed | ee31880, 09c4478, 0df7e51 | After the refit the generated sentence still matched EVAL_PLAN 5.3 |
| 18 | The simulation assumed a perfect judge | fixed | 7979ee5 | nothing here; the page line is 143 |
| 19 | Harm from one to three employers cannot block | fixed | 1d4e855, 7979ee5 | nothing; the printed count is 144 |
| 20 | The secondary harm test was slightly too eager | fixed | 99a542c, d6bb2c3, 7979ee5 | nothing |
| 21 | Rule file step order was not tied to the code | fixed | 1d4e855 | nothing |
| 22 | Other exact-limit cases were untested | fixed | 1d4e855, f71ca05 | nothing |
| 23 | The rules for the word "better" were almost untested | fixed | 1d4e855 | nothing |
| 24 | Nothing checked that judge grades help the combined estimate | fixed | 1d4e855 | nothing |
| 25 | The network block missed two routes | fixed | 83a33a2 | nothing |
| 26 | The judge's two error rates could be swapped unnoticed | fixed | 1d4e855 | nothing |
| 27 | Pairing in the nested bootstrap was untested | fixed | 1d4e855, d1966c5 | nothing |
| 28 | The ratio interval could mix up its two halves | fixed | 1d4e855 | nothing |
| 29 | The sign-flip test never called the project's code | fixed | 1d4e855 | nothing |
| 30 | The simulation report could disagree with itself and pass | fixed | 3dede41, 4c30caf, cc07fe1, 0df7e51 | test_simulation and test_plan_quotes passed |
| 31 | Tests that prove the invented people were missing | already fixed | 0631257, 38f98bb | nothing |
| 32 | The guard around the sealed answers was easy to pass | fixed | 83a33a2, 4bb3d02 | nothing |
| 33 | A rewritten prompt lock could replay old answers | fixed | 83a33a2 | nothing |
| 34 | Live mode returned the old model's answer | fixed | 4bb3d02 | nothing |
| 35 | Live mode reused answers after the fit policy changed | fixed | 4bb3d02, 09c4478 | nothing; the DATA example was corrected by the second commit |
| 36 | A higher schema version made old answers unreadable | fixed | 4bb3d02 | nothing |
| 37 | Hand-edited recorded grades loaded without error | fixed | fb12dcb, 4bb3d02 | nothing; known limit: an edited `response` is still shown by git alone |
| 38 | `.env.example` described a step that does nothing | fixed | 83a33a2 | nothing; see also 168 |
| 39 | Failed live calls lost their token count | fixed | 4bb3d02 | nothing |
| 40 | A finished but broken answer file was never closed | fixed | 4bb3d02 | nothing |
| 41 | A single letter counted as a supporting quote | fixed | 99a542c, 4bb3d02, aeae741 | Import checks the minimum. The required pack answer schema states three words for the judge |
| 42 | Result rows accepted NaN, and withheld results showed ranges | fixed | fb12dcb | nothing |
| 43 | Merged field records accepted contradictions | fixed | e8916be | nothing |
| 44 | Posting text could slip into answers through `skills` | fixed | 4bb3d02 | nothing |
| 45 | A shortened college name was not hidden | fixed | 38f98bb | nothing; continued as 137 |
| 46 | Planted judge packs always got the lowest numbers | fixed | 4bb3d02, f0cbfef | nothing |
| 47 | Duplicate or extra answers were not reported | fixed | 4bb3d02 | nothing |
| 48 | A preference could rest on the interviewer's words | fixed | 38f98bb | nothing |
| 49 | Any earlier "not" excused a forbidden claim | fixed | f0cbfef | nothing; continued as 166 |
| 50 | The claims check missed plain wordings | fixed | f0cbfef | nothing; continued as 167 |
| 51 | Nothing scanned for secret keys | fixed | b6aad40 | nothing |
| 52 | The claims check printed Windows-style paths | fixed | f0cbfef | nothing |
| 53 | The M5 section of the build log was empty | fixed | 38f98bb | nothing |

## Second audit (commit 9884c85), findings 101 to 179

| No. | What it is about | Status | Commits | What is left |
|---|---|---|---|---|
| 101 | A finished page and two menu links gave errors | fixed | cabd1e2, 41ab0ce, 780a6ab | R1 and M8 tested the scored pages and all their navigation links. |
| 102 | `make check` fails on the repository itself | partly done | cabd1e2 | lint, format and types done; the scan's allow-list is the owner's, see below |
| 103 | `/limits` said no target had been checked | fixed | 056edd2, 1042874, 2c0d4ef, b9a2762, b75ec34, 780a6ab, bab2c18, 2662dbc | The scored limits page displays the missed targets from the report. |
| 104 | Two missed H2 coverage targets showed as "ok" | fixed | 4da6ad5, 8fd7c3c, bab2c18, 2662dbc | Both simulation files supply their own coverage rows. The limits test checks both sets. |
| 105 | Report hid cases that measured variances could not build | fixed | 4da6ad5, 8fd7c3c, b814296, 2c0d4ef, 0df7e51 | The measured gates remain unconfirmed and both reasons are visible. |
| 106 | Number 4 misread uncertain labels on removed jobs | fixed | 4da6ad5, 3baf4ee | nothing |
| 107 | Judged comparison shown beside runs with another threshold | fixed | 96f5a55, 2c0d4ef, b9a2762, b75ec34, 611d7365 | Browser and page tests exercise the comparison using its retained threshold. |
| 108 | RESULTS.md dropped drawn, returned and lost counts | fixed | 4da6ad5, b814296 | nothing |
| 109 | README said the verdict rests on 240 people | fixed | 9cdb1ef | nothing |
| 110 | "Raise my minimum by" set the floor to that figure | fixed | 083ee8e, 8754e9b | nothing |
| 111 | A "preferred" minimum became the job's minimum | fixed | 70fefd5, a9a0dfb, 456a990, 06f8d41, 3b9083e | rebuild and count logged, make m4 passed, replacement sheet exported |
| 112 | A skill minimum could set the overall minimum | fixed | 70fefd5, a9a0dfb, 456a990, 06f8d41, 3b9083e | rebuild and count logged, make m4 passed, replacement sheet exported |
| 113 | The same preference question could come every morning | fixed | 30621e5, 71e2e5a, 96f5a55, 3dee485, 2c0d4ef, b9a2762, b75ec34 | Scored M8 checks the follow-up question across mornings. |
| 114 | A stale self-test could be published as number 1 | fixed | 66f7500, 2395693, 25a9d9a, bdaba46, a4379b9, 7e910c9, 780a6ab | Shared-input, computation and history protections passed M6a |
| 115 | The self-test's input list left out deciding code | fixed | 66f7500, 2395693, 7e910c9, 780a6ab | nothing |
| 116 | Documented steps after a removal ended in failure | fixed | 7db915a, 2395693, 4c46e6b, 931e245, 59e209e, 6cfc157, 2c0d4ef, 06f8d41, b9a2762, b75ec34, 780a6ab, 16d6b5c, 28aa309, 7e910c9, 5c01100, 80d9140, 611d7365 | Both removal cases passed. The demo honours a retained null threshold. |
| 117 | Human check of number 4 could be wrong unnoticed | fixed | fcdaf94, c76e3af | nothing |
| 118 | A test of uncertain grades compared 0 with 0 | fixed | a816271 | nothing |
| 119 | The broken-rules gate could look at the wrong run | fixed | fdd5523 | nothing |
| 120 | Three build gates were never shown to fail | fixed | fdd5523 | nothing |
| 121 | Human grade 2 and "cannot tell" were untested | fixed | fcdaf94 | nothing |
| 122 | The page could ask two questions on one morning | fixed | 96f5a55, 2c0d4ef, b9a2762, b75ec34 | The two-question regression test passed on M8. |
| 123 | Jobs were asked about with no free place | fixed | 4637a8f, 69a3ed4, e8726d2, 7470e78, de711dc | rerun after the rebuild, see M6 log |
| 124 | Rule checkers disagreed when a city is a country's name | fixed | a1ebaf9, 147bb02, 2c6becb, 16d6b5c, 28aa309 | nothing |
| 125 | Nothing compared the two rule checkers | fixed | a1ebaf9, fe10be1, 16d6b5c, 28aa309 | nothing; it covers `checks.evaluate`, not the vectorised `checks.tables` |
| 126 | The ledger left out the sentence behind some decisions | fixed | 30621e5, 71e2e5a, b9e953b | nothing |
| 127 | Double negatives were read as the opposite limit | fixed | 083ee8e, 8754e9b | nothing |
| 128 | Some private reasons were kept or shown back | fixed | 083ee8e, 8754e9b, 3dee485, 2c0d4ef, 5e026b9, d0e5434 | Also drops private reasons between dated jobs, with broader reason openers limited to typed text |
| 129 | A recorded message never showed "reason not kept" | fixed | 083ee8e, 8754e9b | nothing |
| 130 | Typed answers could stay in memory over an hour | fixed | 96f5a55, 2c0d4ef, b9a2762, b75ec34, 780a6ab | The expiry and reload tests passed on M8. |
| 131 | One missed poll marked a job as closed | fixed | 92686ef, 66ff3c6, d094a41 | make m2 passed |
| 132 | `mr remove` did not search the documents | fixed | 92686ef, 66ff3c6, d094a41, 7e910c9, 780a6ab | make m2 passed |
| 133 | "+ ESOPs" removed the top of a pay range | fixed | 70fefd5, a9a0dfb, 456a990, 06f8d41, 3b9083e | rebuild and count logged, make m4 passed, replacement sheet exported |
| 134 | A sales target could be read as pay | fixed | 70fefd5, a9a0dfb, 456a990, 06f8d41, 3b9083e | rebuild and count logged, make m4 passed, replacement sheet exported |
| 135 | Denied or occasional arrangements were taken as the job's | fixed | 70fefd5, a9a0dfb, 456a990, 06f8d41, 3b9083e | rebuild and count logged, make m4 passed, replacement sheet exported |
| 136 | A hidden character between digits joined two numbers | fixed | 70fefd5, abdf487, 456a990, 06f8d41, 3b9083e | rebuild and count logged, make m4 passed, replacement sheet exported |
| 137 | Some names, colleges and handles were not hidden | fixed | 083ee8e, 941f537 | nothing; initials, nicknames and misspellings are not caught |
| 138 | A scored run started although a closed file had changed | fixed | 66f7500, 2395693, 25a9d9a | nothing |
| 139 | Lists of scored inputs missed deciding files | fixed | 66f7500, 2395693, 7e910c9, 780a6ab | nothing |
| 140 | Never-judged jobs were treated as judged bad | fixed | 4da6ad5, 6a9fb32 | nothing |
| 141 | Pages did not say that variances are assumed | fixed | 30a5016, 1d1380e, 4c30caf, 96f5a55, 2c0d4ef, 0df7e51, b75ec34, 780a6ab | M8 displays which variance sources were assumed. |
| 142 | The third limit's false-SHIP rate includes another harm | fixed | 4c30caf, cc07fe1, 96f5a55, 2c0d4ef, 0df7e51, b75ec34 | M8 checks the explanation of the third limit. |
| 143 | Number 2 did not say it assumes correct grades | fixed | cc07fe1, 96f5a55, 2c0d4ef, 0df7e51, b75ec34 | M8 checks the assumption about correct grades next to the second number. |
| 144 | The number of employers behind a change was not printed | fixed | 4da6ad5, 3baf4ee, b814296 | nothing |
| 145 | Judged figures linked to rows scored by code | fixed | 96f5a55, 2c0d4ef, b9a2762, b75ec34, 780a6ab, 611d7365 | M8 checks the source and target of figure links, including empty comparisons. |
| 146 | The count of scored runs could never appear | fixed | 9fc1aed, 6aa78b0, 41ab0ce | The scored report supplies the count to the demo. |
| 147 | Harmful simulated cases carried a harmless title | fixed | 96f5a55, 3dee485, 2c0d4ef, b9a2762, b75ec34 | M8 checks the simulated case titles. |
| 148 | Text above "Measured limits" pointed at wrong rows | fixed | 96f5a55, 2c0d4ef, b9a2762, b75ec34 | M8 verifies the measured limits point to the measured rows. |
| 149 | Leave-one-out ranges were not beside the headline effects | fixed | 4da6ad5, b814296, 96f5a55, 2c0d4ef, b9a2762, b75ec34, 780a6ab, 611d7365 | The report and demo show the leave-one-out ranges. |
| 150 | `/limits` worded the lost-grade assumption badly | fixed | 96f5a55, 2c0d4ef, b9a2762, b75ec34 | M8 checks the lost-grade wording. |
| 151 | Two limits promised in the log were missing | fixed | 96f5a55, 2c0d4ef, b9a2762, b75ec34 | The limits page checks both disclosures. |
| 152 | Three exact verdict limits were still untested | fixed | f71ca05 | nothing |
| 153 | The git-order test broke after a second freeze | fixed | 66f7500, 2395693 | nothing |
| 154 | Hand-edited simulation figures could pass | fixed | 4c30caf, cc07fe1, 0df7e51 | test_simulation and test_plan_quotes passed |
| 155 | "Cannot tell" could count as good when choosing the threshold | fixed | 9a9dfa3, a064b22 | Post-refit acceptance passed in the fresh M6a clone |
| 156 | Baselines, stress test and curve were barely checked | fixed | fcdaf94, c76e3af | nothing |
| 157 | Judge-error rows were not checked in the report | fixed | fcdaf94 | nothing |
| 158 | Fairness row and scored run's loader were untested | fixed | f312962 | nothing |
| 159 | Rows about groups could carry another row's numbers | fixed | fcdaf94 | nothing |
| 160 | The ledger's stored values were not compared | fixed | 25ac1df | nothing |
| 161 | Nothing checked which question the engine asks | fixed | 30621e5, 71e2e5a, de711dc | the deliberate mutation failed and the intact test passed |
| 162 | The morning of a changed job could be off by one | fixed | 25ac1df, fcdaf94 | nothing |
| 163 | `make m7a` passed with nothing judged | fixed | bda06dc, d5f2a0b | nothing; it now fails on purpose until the judging exists |
| 164 | `make r1` on Windows reported success after failures | fixed | 96f5a55, 2c0d4ef, b9a2762, b75ec34, 780a6ab, 0f03f96 | Windows and Linux make r1 passed before the scored comparison. The isolation check ran on Linux. |
| 165 | Six tests failed on Windows although the product is right | fixed | 70ffaa7, 7a2ad9b, 2eb99a9, 2c0d4ef, b9a2762, b75ec34, 780a6ab, 0f03f96 | Windows and Linux make r1 passed before the scored comparison. The isolation check ran on Linux. |
| 166 | An unrelated "no" still excused a claim | fixed | 01d0745, f6096d1 | nothing |
| 167 | The claims check missed the `.ai` address | fixed | 01d0745, f6096d1 | nothing |
| 168 | `.env.example` offered a dead setting | fixed | 82dec7e, f98077f, 09c4478 | nothing |
| 169 | Log claim about failing tests before fixes was untrue | fixed | c686228 | nothing |
| 170 | Log said no parser rule changed after the preference run | fixed | d140130 | nothing |
| 171 | Heading over the rulebook amendments was false for some | fixed | a7d12d5 | nothing |
| 172 | SCHEMAS.md was edited outside the permitted points | fixed | 09c4478 | nothing; the owner approved the note |
| 173 | The count of short quotes missed 100 answers | fixed | c686228 | nothing |
| 174 | Frozen files were changed by editing the lock by hand | fixed | 09c4478, 7bac7fd, 456a990, 06f8d41, 3b9083e | rebuild and count logged, make m4 passed, replacement sheet exported |
| 175 | Recorded answers were committed in too large batches | fixed | c686228 | nothing; keep to 10 packs per commit for the judge |
| 176 | Decision record 0003 denied a guard that exists | fixed | eb05e12 | nothing |
| 177 | HANDOVER's list of what was not run was incomplete | fixed | 9cdb1ef, 8894870, 80d9140, ba110fe | the handover records judging, scoring and the demo as done and full verification as open |
| 178 | HANDOVER did not name the shell and `make` | fixed | 9cdb1ef | nothing |
| 179 | HANDOVER overstated which owner actions `/limits` shows | fixed | 9cdb1ef | nothing |

## The owner's decisions

**On the first audit** (comment 8059281343; specification edits and log in 99a542c, which replaced a first wording in ec4d475):

1. Finding 3: the promise is an average over repeated draws of the 80 calibration people and over new people. Publish the share of thresholds above 10% beside it.
2. Finding 2: a lost grade is never good. Use the returned grades with rescaled weights, and print drawn, returned and lost.
3. Finding 20: the multiplier of the secondary harm test becomes 3.
4. Finding 16: the rule stays. Name the two margins that the 5% target covers, and say that the third limit has no control on false SHIP.
5. Finding 41: a quote is at least one whole word, and a judge's quote at least three. Do not edit recorded answers.
6. Finding 11: the method stays. Say beside H2 that the interval does not allow for differences between employers.

**On the second audit** (comment 8065015867; logged in 09c4478):

1. Findings 111, 112, 136, 174: the earlier hand edit of the lock is accepted. One last rebuild of the frozen fields is allowed, by a tested command, with every change counted. After it the fields are closed.
2. Finding 116: before a scored run, refit after a removal. After one, keep the scored risk model and threshold and say so.
3. Finding 123: follow SPEC. Ask about a job only if a "pass" would send it, which needs a free place.
4. Finding 141: print both shares of thresholds above 10%, with assumed and with measured variances, each labelled.
5. Findings 17, 35, 168: three corrections of fact in the specification, and no others (EVAL_PLAN 5.3, DATA section 7, ARCHITECTURE on `/label`).
6. Finding 172: the note in SCHEMAS.md is approved, and the log says how it came in.

## Decisions the build made that the owner may overrule

Repeat this list in the final report.

**From the first audit and the build**

- Rulebook amendment 11: a posting's skill counts when it is in the table that cards are drawn from. `reports/label_rates_dev.json` holds the dev counts under both readings.
- Rulebook amendments 12, 13 and 14: three corners of location, settled before any label on calibration or evaluation people.
- `stretch-1y-opt-in` differs from `base` in two keys (years and who). They count as one setting, for this named pair alone. The owner can drop the policy and judge group 9.
- The planted change `invented-ceiling` uses two hooks, `fields` and `checks`. Power by change has its own file, `reports/power_by_change.json`. The author of later changes may read five engine modules for types.
- Finding 4: the rule on quote edges exempts scripts written without spaces. Digits are held everywhere. This departs from the audit's literal wording.
- After a removal, a drawn morning that is now empty, or a drawn pair that no longer changes, counts as lost but adds no weight to the rescaling. This narrows the owner's rule on lost grades (log, `## M7`).
- The secondary policies are corrected in two Holm families, by label source. `evals/panel_use.jsonl` gets one line per policy and label source.

**From the second audit**

- Choice 1: the last rebuild also carried the reader fixes for 133, 134 and 135, because the fields are closed after it.
- Choice 2: "scored" means a line in `evals/panel_use.jsonl` whose policy is not "none". A removal after the freeze but before such a line needs a refit.
- Choice 2: after a scored run a removal also keeps `reports/wide.json` and `reports/selftest.json` as they were.
- Choice 2: if a posting is removed after the self-test and before the first report, each threshold comes from the newest committed result that used it.
- Choice 5: the DATA example still does not show the hash named `posting_text`, because the decision names `fit_policy` alone.
- Finding 113: a question about an unconfirmed change is remembered by person and change, not by job. This follows SPEC over the rulebook.
- Finding 128: reasons after "as I", "since I" or "because I" are left out of typed messages, not of the recorded conversations. The wider rule would have changed one frozen calibration person.
- Finding 131: the two polls may be on the same day, and a board that really empties never closes its jobs.
- Findings 114, 115, 138, 139: the reports hold a key `scored` that `docs/SCHEMAS.md` does not show. That edit is the owner's to allow.
- Finding 103: a report was committed before any scored run. It holds no verdict and no result about mornings.

**How the report reads uncertain labels** (log, `## M7`, "Second audit: what the report must not hide")

- One cautious reading, the worst for the new policy, serves both effects of number 4. Ties take the reading listed at the top.
- Bad mornings before and after use the reading with the most bad mornings after the change.
- Below 95% labels the row is shown with worst and best fills, for display only. The verdict does not use them.
- `false_block` has no value while a harmless case is missing, unless another is over the limit.
- The count of employers covers all readings.

**Existing tests that were changed** (say so openly in the report)

- 118: `m6a/test_dress_rehearsal.py` uses smaller shares of uncertain and missing grades, so that jobs are sent (a816271). It checks more than before.
- 131: three assertions that expected `gone` after one poll now expect `missed`, since that was the defect (92686ef).
- 153: the order test in `m6b` compares the newest commits (66f7500).
- 103: one line of `r1/test_pages.py` now takes a report with no comparisons as "nothing scored".
- First audit: the judge's quotes in tests have three words, two judge-pack tests no longer expect the lowest group at the front, and one property test uses `\Z` for `$`.
- `m6a` counts the two keys of `stretch-1y-opt-in` as one setting.
- Pages: the count of menu entries, the files copied for the refetch test, a button matched by its exact name, and a wider test of the closest miss (listed in f9b27c5).
- 9c8300d, reviewed before the freeze with regression coverage in 16d6b5c, f0c0d7f and 5e026b9: `m6a/test_replay_compare.py` drops the verdict rule where two thresholds differ, and compares with another corpus.

**Process slips the owner should hear about**

- Commits 056edd2, 1042874 and c268953 took in or dropped another builder's lines. They were repaired in 22cd381, 25a9d9a and e33c94b.
- One builder ran a path-limited `git reset` on the index against the rule. Two builders deleted others' temporary folders. Neither changed the repository.
- One command that would have drawn the judge plan and started a scored run before the freeze was blocked. Nothing ran.
- Commits made with `git commit-tree` carry no signature. History must not be rewritten to add them. Use `git commit-tree -S`, or `git commit`, from now on.

**Choices on resuming**

- Amendment 15 treats a known city in the country slot as evidence of its country. A stated city takes precedence. A name that is a country as well as a city denotes the country in that slot.
- Keep the locked judge prompt. The mandatory answer schema is part of the pack and states the minimum quote length. Only the scored report depends on the judge entries in the prompt lock. An allowed revision of the judge alone cannot invalidate the independent self-test.
- Export a new hand-check sheet if a formal removal changes the draw. A merely unavailable posting in an unchanged population keeps its place. Never fill the sheet automatically.
- Recheck power by change after a removal before scoring if it exists. Keep it as scored after a scored use, even if another edit also makes the input set stale.
- The same ids alone are insufficient for replay. Require the same histories, posting records, dates and live windows while allowing deliberate reader-field transformations.
- The interrupted rehearsal now varies risk at one threshold. The removal help tests cover both scoring states. The neighbour-module test exercises a syntactically valid module beside one that fails. Added assertions cover interrupted rebuilds and row-level checks of later removals.
- Use isolated Linux clones for acceptance and a dedicated local SSH signing key. The kernel comparison uses two instruction sets on one physical host. The Windows interpreter is selected from the active path.
- The later author saw only the approved materials. SCHEMAS includes the example identifier `gate-off`. No existing change implementation or result was shared. Independently chosen changes can have similar themes.

- The Opus judge calls use the CLI alias at medium effort. Accept a written answer only through the importer, even if the final message hit a usage limit. Leave the other packs outstanding.
- Include measured self-test results in the pending report without scoring the panel. For future scored reports check rule breaks at both thresholds and log the policy and label source for published values without a Holm decision.
- Exercise the real server and the network-isolated image in addition to the local and invented M8 servers. Wait for browser navigations before reading results. The rehearsal checks both the absent and present self-test.
- Preserve the complete risk filename in the guide using an HTML character reference. Require its exact source form and its displayed form for each removal case.

- Keep the assumed H2 coverage ids and distinguish the measured rows with a suffix. Label both sources on the page. Use the recorded decisions, including every missed target.

## Handoff at the pause, preserved for context

The following instructions describe the old snapshot. The current status is in the tables above.

Suggested order: review the work-in-progress commits; finish the M4 log and hand-check sheet; refit the risk model and variances; run `make sim` once, when all edits to `stats.py` and `evals/simulate.py` are in; run `make report`; finish the pages; then freeze.

### The frozen fields: 111, 112, 133, 134, 135, 136, 174

- Done: reader fixes (abdf487, a9a0dfb), the command `mr fields rebuild` (7bac7fd), sentence run 5 (1bd5f69), and the rebuild itself (456a990). The fields are closed now. Do not rebuild them again.
- Next, the log under `## M4`. Take the counts from `data/fields_rebuild.json`. The commit gives 5 of 4900 merged values changed, all `experience_years`, 1 third reading not held by its quote, and 0 missing answers.
- Say there for 174 that ecd7158 broke DATA section 1 by a hand edit of the lock, that 87 of 4,900 merged values changed then, and that the owner accepted it afterwards. The table in the log's owner section says part of this already.
- Say there too that "810" was the employer's own typing, so that the reference value became `ambiguous`.
- Then run `uv run mr refcheck export` and send the owner the new sheet. One of its 50 rows changed: f913116d leaves and 8110fc98 enters. Tell the owner to drop the old sheet. The export needs the raw texts of those postings.
- Run `make m4`.
- Then rebuild what depends on the fields: `uv run python -m evals.build_labels`, `uv run python -m evals.score dev --write`, `uv run python -m evals.pipeline fit-risk`, `uv run python -m evals.pipeline variances`. Commit the results before `make sim`.

### The simulation: 30, 141, 142, 143, 154

- Done: failing tests (4c30caf), code (cc07fe1), and both shares in the report (30a5016, 1d1380e). The page parts are in 2c0d4ef, unreviewed.
- Next: close the review items of `stats.py` below, refit as above, then run `make sim` once, in the background, and commit `reports/sim.json` and `reports/power.json`. The 21 red tests of `m3/test_simulation.py` should then pass.
- Run `uv run python -m tests.morning_read.m3.test_plan_quotes` and paste its sentence into EVAL_PLAN 5.3. Take the coverage figures in the log (141) from the new `power.json`.
- Run `make report` and commit both report files. The test that compares the report with its sources fails until then, on purpose.
- With measured variances both gates were "not reachable" before this run, because two cases could not be built. The page must say so if it is still true.

### 102: the licence scan

- Done: lint, format and types (cabd1e2).
- Not done by the build, and a build agent must not do it: widening the scan's allow-list. The lists `LONG_TEXT` and `READ_AND_CLEARED` in `scripts/check_license.py`, and the tests that pin them, are the owner's to change.
- Three findings remain. Each text was read and is the project's own: a note of 431 characters in `reports/power.json` (goes away in the current file after `make sim`), a script in `m6a/test_inputs.py` at 66f7500, and long lines of `reports/report.md` at 056edd2 and 2395693.
- The scan reads history, so all three stay until the owner clears them. Until then `make check` and CI stop before the tests. Ask the owner.

### 116: after a removal

- Done: the list of files a removal may edit (7db915a), the shared check (2395693), the exception for the fresh-fit test (5aded6c, 0efb163, 4c46e6b), the printed steps, `make after-removal` and tests on a copy (c77b079, 931e245, 59e209e), and the log (6cfc157).
- Not done: `docs/HANDOVER.md`, "After a removal", does not name `make after-removal`, `make sim` or the two cases. Write the steps in the order that `mr remove` prints, for both cases.
- The page note about a posting removed after scoring has a failing test in 3dee485 and code in 2c0d4ef, unreviewed. Then run `make m2` and `make m9`.

### The pages: 103, 107, 113, 122, 130, 145, 147, 148, 149, 150, 151, 164, 165

- Failing tests are in 96f5a55 and 3dee485 (`tests/morning_read/m8/test_audit.py`). All code is in 2c0d4ef and the log text in f9b27c5. The builder's last word was that everything but the timing tests passed. That is not confirmed.
- Next for all: read `git show 2c0d4ef`, run `uv run pytest tests/morning_read/m8/test_audit.py`, then `make r1` and `make m8`. Run timing tests alone on a quiet machine. The log text says `FINISHED` for a Makefile list that is now called `IN_CHECK`; correct it.
- 103: `limits.html` now says that without a report missed targets cannot be listed. Check that a committed report lists them by plain names.
- 107: `Demo.run_for` in `web/demo.py` runs the rules at the threshold of the comparison shown, and `/changes` says that mornings and traces use the limit set by code. Test both against invented judged rows.
- 113 and 122: `web/morning.py` keeps one memory of changes asked, by `engine.change_key`, and holds the job's question back when a change is asked about. Check the case of a visitor on a later morning than the engine's.
- 130: `web/visitors.py` ends a session one hour after it began, on every request and by a timer. Check that the timer does not outlive the app in tests.
- 145: `rows_behind` in `web/changes.py` takes the label source and links to the mornings page for `code` alone. Check that every judged and human figure leads to rows that add up to it.
- 147: `web/names.py` names each part of an id, and `unnamed` finds gaps. Run its test again on the new committed report after `make sim`.
- 148: the text above "Measured limits" no longer says "the last two", and each row carries its own note. Check that each note belongs to its row.
- 149: `/changes` prints the range without any one company and any one morning under each effect.
- 150: `web/limits.py` says that the sample has no kinds, that losses from closed or changed postings are not random, and that longer mornings lose more often. Compare it with the three facts in the audit.
- 151: rows for intervals with half the grades, and for listings that contradict their text, are in `web/evidence.py`. The figures are read from committed files. Check that they still have their source after `make sim`.
- 164: `r1/offline.py` returns the exit code of the test process on Windows. The test stands in for Windows; no real Windows run exists. Say so in the log.
- 165: five of the six tests are done. The sixth, `SYSTEMROOT` in `r1/test_start.py`, is in 2c0d4ef.

### Listed as in progress at the pause, but found committed: 101, 131, 132, 146, 155, 161

- Their code or tests are in ordinary commits, as the table says. No unfinished code was found for them.
- Next: run `make r1` and `make m8` (101, 146), `make m2` (131, 132) and `make m6a` (155, 161). For 161, make the audit's break on a copy (offer all jobs where the engine picks one) and see `test_a_question_about_a_job_may_be_asked_again_of_another_job` fail.

### Not audit findings, but open in the same files: the build's own pre-freeze review

The freeze closes these files, so finish these too. The review notes themselves are not in the repository.

- `stats.py`: six tests failed before the fix (8147ec0). The fix is in 9933fd1, unreviewed: refuse a NaN standard error, bias or acceleration (S5), and count draws equal but for rounding as ties (S7). S1, S2, S3 and S8 asked for tests alone, also in 8147ec0.
- `replay.py`: failing tests in 94d125f, code in 9c8300d. A verdict needs one threshold for both runs (S3), nobody is counted twice (S5), a recalibrated comparison needs the same people and openings (S2), and it respects jobs held at random (S1). S4 asked for tests. No second reader had confirmed these five; each was reproduced.
- Reference checker: a city's name in the country slot (failing tests f10a096, code 9c8300d). The recorded allow-list of what a check may read is committed (6109a6c).
- Self-test path: tests alone are in 9c8300d; no code for them was found under `evals/`, so expect them to fail and write it. A later planted change may not reach sealed answers, files or the clock, may not alter the stored world, and must give the same result in two processes. The self-test needs its line in `evals/panel_use.jsonl`, and the wide panel must equal a fresh run.
- Also asked there, and not done: with `MR_FAST=1`, `python -m evals.selftest wide` and `power` must refuse an `--out` inside `reports/`. `main` in `evals/selftest.py` refuses a missing `--out` alone. Write the failing test, then the check.
