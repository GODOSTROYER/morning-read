# Findings of the pre-freeze review and their state

## Closure at the first freeze

The detailed entries below describe the pause. Review and test evidence for the resumed
build is in [the build log](../BUILD_LOG.md). The seven gate files were frozen at a064b22.

| Area | Disposition |
|---|---|
| Statistics | Kept the S5 and S7 fixes in 9933fd1 after the non-finite checks and two kernel runs. Other confirmed test gaps are covered by 8147ec0. Simulation and quoted sentence verified at 0df7e51. |
| Gate and replay | Verified S1–S5. Added checks for same-id input substitutions and for legitimate threshold overrides at 16d6b5c, 28aa309, f0c0d7f and 5e026b9. |
| Score and reference | The independent reference author verified the rule and restricted inputs. Amendment 15 and the matcher fix are in 16d6b5c and 28aa309. The extra-read mutation failed the test from b9a2762. S5 remains refuted. |
| Self-test | The history, shared-state, fast-mode, isolation and reproducibility checks are in a4379b9 and 780a6ab, with regressions in b9a2762 and 7e910c9. The existing freeze and input checks remain. S8 was recorded as optional. |

## Original review

This file carries every finding of the adversarial review of the files that the freeze closes, and of the self-test path.
It describes commit f9b27c5 on branch `claude/clever-euler-03n21n`. The builders were stopped in the middle of the fixes.

**Rule: every confirmed finding must be closed before `evals/GATE_FROZEN.json` is written.** Commit the failing test, then the fix.
After the freeze these files cannot be changed: `evals/fit_policy.md`, `evals/reference_checks.py`, `evals/score.py`,
`evals/verdict_rule.yaml`, `src/morning_read/gate.py`, `src/morning_read/replay.py`, `src/morning_read/stats.py`.

How to read an entry:

- "Confirmed", "refuted" and "already logged" are the word of a second reader who tried to reproduce the finding.
- Finding ids repeat between areas. S1 of `stats.py` is not S1 of the self-test path.
- "Passes" and "fails" are results at f9b27c5 with `MR_FAST=1`, one or a few test files at a time. No full `make check` was run for this file.
- "Work in progress" means commits 9933fd1 and 9c8300d. They were saved unfinished, and nobody has reviewed them.

To run one file: `MR_FAST=1 uv run pytest -q tests/morning_read/m6a/test_NAME.py`.

**Most urgent, in this order**

1. Self-test path S3, S4, S9, S10, S11 and the rest of S1 and S2: tests exist, the fixes do not. 40 tests fail.
2. Reference checks S3: the reference checker is changed, the matcher is not. 6 tests fail.
3. Replay S3: the new guard breaks one older test in `test_dress_rehearsal.py`.
4. Review the work in progress in `stats.py`, `replay.py`, `engine.py` and `reference_checks.py`.
5. Run `make sim` in the background. The committed simulation reports are stale (see "After the fixes" under `stats.py`).

## stats.py

All tests named here are in `tests/morning_read/m3/`. `test_stats_known_answers.py` and `test_verdict.py` pass: 113 passed.
Commit 8147ec0 holds the tests and records 6 failures before the fix. Commit 9933fd1 is the fix, as work in progress.
`test_coverage.py` in fast mode: 12 passed. The full 1,000-dataset version was not run after 9933fd1.

### S1: lost grades must be made up for by weight, not by count

- **Where:** `src/morning_read/stats.py`, `_returned_grades`.
- **Defect:** A test gap; the code is right. Within a stratum the returned weights must add up to what the drawn weights added up to.
  Every exact test used equal chances, so scaling by the number of rows passed too.
  With chances 1, 1, 0.2, 0.2 and one 0.2 row lost, the right H1 estimate is 0.257 and the wrong rule gives 0.200.
- **Verdict:** confirmed (minor).
- **Test:** `test_lost_grades_are_made_up_for_by_weight_and_not_by_count`, 8147ec0, passes. With the wrong rule put in a scratch copy, it fails as it should.
- **Fix:** none needed.
- **Left to do:** nothing.

### S2: worst and best case of unlabelled pairs on the secondary path

- **Where:** `src/morning_read/stats.py`, `secondary_results`.
- **Defect:** A test gap; the code is right. A secondary label must survive both the worst and the best case for unlabelled pairs.
  With coverage 0.97, a harmful worst case and a calm best case, the right label is "not enough evidence".
  Code that used one case for both said "harm found", and no test failed.
- **Verdict:** confirmed (minor).
- **Test:** `test_secondary_must_survive_the_worst_and_the_best_case_of_missing_labels`, 8147ec0, passes. It fails when the defect is planted in a scratch copy.
- **Fix:** none needed.
- **Left to do:** nothing.

### S3: weak evidence on empty mornings

- **Where:** `src/morning_read/stats.py`, `secondary_p_values`.
- **Defect:** A test gap; the code is right. No test had an effect of at least 0.05 with weak evidence, so the p-value could be replaced by 0.
  With an effect of 0.06 and an error of 0.05 the right harm p-value is 0.346 ("within the margins"). Without the p-value it became "harm found".
- **Verdict:** confirmed (minor).
- **Test:** `test_secondary_streak_change_needs_evidence_and_not_only_size`, 8147ec0, passes. It fails when the defect is planted in a scratch copy.
- **Fix:** none needed.
- **Left to do:** nothing.

### S4: a NaN loss gives a different threshold in two functions

- **Where:** `src/morning_read/stats.py`, `risk_control_index`, against `choose_index` in `src/morning_read/gate.py`.
- **Defect claimed:** With losses 0, 0, NaN, NaN, n = 80 and alpha 0.10, the function in `stats.py` gives index 3 (loosest) and the one in `gate.py` gives 1.
- **Verdict:** refuted. The difference is real, but a loss is the mean of true and false values over five mornings, so no caller can make a NaN.
- **Test and fix:** none, and none required.
- **Left to do:** nothing. A guard would be optional hardening, possible only before the freeze.

### S5: a missing standard error gives SHIP

- **Where:** `src/morning_read/stats.py`, `_check_inputs`.
- **Defect:** The check looked at an effect's estimate and draws, not at its standard error.
  An effect of +5 bad jobs a week with a NaN standard error gave SHIP, although the build log says a NaN is refused.
  No current caller produces this.
- **Verdict:** confirmed (minor).
- **Test:** five new entries in `IMPOSSIBLE_VERSIONS` in `test_verdict.py`, 8147ec0, pass.
- **Fix:** work in progress, 9933fd1. It refuses a NaN, infinite or negative standard error, and a bias or acceleration that is not finite.
- **Left to do:** review the diff of 9933fd1 and add the build-log entry if it is missing.

### S6: a NaN judge grade is accepted

- **Where:** `src/morning_read/stats.py`, `h1_estimates` and `h2_estimates`.
- **Defect claimed:** A NaN in the judge column gives a combined estimate of NaN with the interval (NaN, NaN) and no error.
- **Verdict:** refuted. It happens on a direct call, but `evals/judged.py` builds the column from true and false values, so no NaN can arrive.
- **Test and fix:** none, and none required.
- **Left to do:** nothing. A guard would be optional hardening, possible only before the freeze.

### S7: ties in the bias correction depend on the processor

- **Where:** `src/morning_read/stats.py`, `_skew`.
- **Defect:** A redraw equal to the estimate should count half. The code compared with exact equality, but such redraws differ in the last bits.
  The same data and seed then gave different H1 bounds on different processor types.
  One panel gave (0.047875, 0.170059) on one type and (0.047503, 0.168175) on another.
- **Verdict:** confirmed (minor). The second reader found it stronger than reported.
- **Test:** `test_a_redraw_equal_to_the_estimate_but_for_rounding_is_a_tie`, 8147ec0, passes.
- **Fix:** work in progress, 9933fd1. A redraw within the module's rounding constant of the estimate is a tie.
- **Left to do:** review the diff of 9933fd1. The comparison between processor types was not repeated with this fix.
  To repeat it, run the same panels with `OPENBLAS_CORETYPE` set to `Haswell` and then `SkylakeX`.

### S8: corrections in the label intervals that no test pinned

- **Where:** `src/morning_read/stats.py`, the shared estimator behind `h1_estimates` and `h2_estimates`.
- **Defect:** A test gap; the code is right. These parts could be removed with no quick test failing: the resampled sampling fraction,
  the larger of two standard errors for H2, the bias correction, the limit of 0 to 1 on the judge's weight, and the weighted H2 sample size.
- **Verdict:** confirmed for four of the five. The larger standard error for H2 was already protected by the full `make m3`, not by `make check`.
- **Test:** 8147ec0, all pass: `test_label_estimates_and_errors_follow_their_definition`, `test_the_h2_error_is_the_larger_of_two_and_each_can_be_it`,
  `test_the_weight_of_the_judge_stays_between_0_and_1`. Each of the five parts was removed in a scratch copy, and tests failed each time.
- **Fix:** none needed.
- **Left to do:** nothing.

### After the fixes to stats.py

`tests/morning_read/m3/test_simulation.py` gives 21 failed, 45 passed. This is not a finding of the review.
`reports/sim.json` and `reports/power.json` were made from older code: their stored input hashes do not match, and `power.json` lacks a newer count.
Commit cc07fe1 changed the simulation without new reports, and 9933fd1 changed `stats.py` as well.
Run `make sim` in the background once `stats.py` is final, then run this test file again.

## gate.py and replay.py

**No finding in this section was verified by a second reader.** That reader was started and did not report.
The reviewer reproduced each one. The review reported no defect in `gate.py` itself.
All tests named here are in `tests/morning_read/m6a/test_replay_compare.py`, which passes: 29 passed.
Commit 94d125f holds the tests. Commit 9c8300d holds the fixes as work in progress, and also edits two of those tests.

### S1: the recalibrated comparison ignores jobs withheld at random

- **Where:** `src/morning_read/replay.py`, `recalibrated` and `_curves`.
- **Defect:** Every job at or below the threshold counted as sent, while the engine also withholds a share at random (`explore.withhold_epsilon`).
  With a share of 0.5 the comparison reported a change of exactly 0. Running both policies lost about 1.7 good jobs per person-week.
  All shipped policies have a share of 0, so no current figure is affected.
- **Verdict:** not verified by a second reader.
- **Test:** `test_recalibration_leaves_out_what_is_withheld_at_random`, 94d125f, passes.
- **Fix:** work in progress, 9c8300d. `engine.held_at_random` is now public, and `_curves` leaves those places out.
- **Left to do:** review the change in `engine.py` and `replay.py`. Check the claim that the random draw does not depend on the threshold.

### S2: the recalibrated comparison accepts two different panels

- **Where:** `src/morning_read/replay.py`, `recalibrated`.
- **Defect:** `compare` checks that both runs have the same people and openings; `recalibrated` did not.
  With people p0001 to p0060 against p0002 to p0061, each person was compared with a neighbour and no error came.
- **Verdict:** not verified by a second reader.
- **Test:** `test_recalibration_needs_the_same_people_and_openings`, 94d125f, passes. 9c8300d changed the invented openings in it.
- **Fix:** work in progress, 9c8300d (`_same_world`, now used by both functions).
- **Left to do:** review the fix, and check that the edited test still covers other openings with the same number of people.

### S3: a verdict for two runs at different thresholds

- **Where:** `src/morning_read/replay.py`, `compare`.
- **Defect:** EVAL_PLAN 5.3 allows a verdict only when the new policy uses the old policy's threshold. `compare` never looked.
  One policy at 0.4 against itself at 0.2 returned BLOCK by B3. Current callers pass one threshold, so this is a missing guard.
- **Verdict:** not verified by a second reader.
- **Test:** `test_a_verdict_needs_one_threshold`, 94d125f, passes.
- **Fix:** work in progress, 9c8300d. `compare` raises when a rule is given and the thresholds differ, unless the new run has a planted `lambda_override`.
- **Side effect:** `test_missing_labels_above_95_percent_are_coded_both_ways` in `tests/morning_read/m6a/test_dress_rehearsal.py` now fails (1 failed, 30 passed).
  It asks for a verdict on two runs at different thresholds: "a verdict needs the old policy's threshold in both runs".
- **Left to do:** review the guard. Give that rehearsal test a pair of runs that moves many jobs at one threshold, and keep all its assertions.
  Then run every test that calls `compare`, `compare_runs` or `compare_policies`, in m6a, m7a, m8, m9 and r1.

### S4: two rules that hold but had no test

- **Where:** `src/morning_read/replay.py`, `compare` (default number of draws) and `recalibrated` (refusal of two stated risks).
- **Defect:** A test gap. The default could become 100 draws instead of the rule's 10,000, or the refusal could be lost, and no test in the reviewer's runs failed.
- **Verdict:** not verified by a second reader.
- **Test:** `test_the_number_of_draws_comes_from_the_rule` and `test_two_stated_risks_are_not_recalibrated_together`, 94d125f, pass.
  In a scratch copy each planted defect made its test fail.
- **Fix:** none needed.
- **Left to do:** nothing.

### S5: the same person counted twice

- **Where:** `src/morning_read/replay.py`, `compare`.
- **Defect:** A person listed twice in `person_ids` counted twice in every effect and interval.
  With 20 of 60 people repeated, the change in good jobs became 0.2625 instead of 0.3. Current callers never repeat a person.
- **Verdict:** not verified by a second reader.
- **Test:** `test_the_same_person_twice_is_refused`, 94d125f, passes.
- **Fix:** work in progress, 9c8300d (`_once`, used by `compare` and `recalibrated`).
- **Left to do:** review the fix.

## score.py and reference_checks.py

The review reported no defect in `score.py` itself; `test_score.py` passes (64 passed).
Results for `test_reference_checks.py`, `test_reference_compare.py` and `test_checks_rulebook.py` together: 6 failed, 168 passed.
All six failures are in `test_reference_compare.py` and come from S3. All paths are under `tests/morning_read/m6a/`.

### S1: nothing guarded what a check may read

- **Where:** `src/morning_read/checks.py` (`PREFS_OF`, `FIELD_OF`) and the inputs of `evals/reference_checks.py`.
- **Defect:** EVAL_PLAN section 6 asks for a gate that no check reads a protected attribute or a listed proxy. Only the risk half existed.
  Adding `gender` to the inputs of the location check left 332 tests green. The current inputs are clean.
- **Verdict:** confirmed (major).
- **Test:** 6109a6c, both pass: `test_the_checks_read_only_the_recorded_inputs`, `test_no_check_reads_a_protected_attribute_or_listed_proxy`, in `test_checks_rulebook.py`.
- **Fix:** none needed in the code. The recorded allow-list is in that test file.
- **Left to do:** those tests watch the matcher. The review also asked for the same assertion on what `reference_checks.state_limits`
  and `check_limits` read, and none was found in 6109a6c. Add it, or record in the build log why it is not needed.

### S2: a country's name in the city slot, with the country also given

- **Where:** `evals/reference_checks.py`, `_judge_place`.
- **Defect:** For a person in Pune and an on-site job at {country India, city Germany}, the reference checker said `fail` and the matcher `unknown`.
  This shape can survive the tidying of a reader's answer. No frozen posting has it. The effect would be on code labels.
- **Verdict:** confirmed (minor). Equal to second-audit finding 124.
- **Test:** `test_a_country_name_beside_its_country_is_not_a_listed_city` in `test_reference_checks.py`, a1ebaf9, extended in f10a096, passes.
- **Fix:** committed, 147bb02. The answer is in `docs/BUILD_LOG.md`, "Note on amendments 1 and 14".
- **Left to do:** 9c8300d edits the same function for S3. Review that this case still holds after that work is finished.

### S3: a city's name in the country slot

- **Where:** `evals/reference_checks.py`, `_judge_place` and `_right_slots`; and `src/morning_read/checks.py`, `_where`.
- **Defect:** For a remote job at {country Bengaluru, city Chennai} and a person in Pune, the reference checker says `pass` and the matcher says `fail`.
  The matcher keeps "Bengaluru" as a foreign country. The rulebook does not cover the shape.
  A city in the country slot with an empty city slot is rewritten by tidying, so the shape above is the one that can be stored.
- **Verdict:** confirmed (minor).
- **Test:** f10a096. `test_a_city_name_in_the_country_slot_stands_for_its_own_country` in `test_reference_checks.py` passes.
  In `test_reference_compare.py`, `test_the_two_checkers_agree_on_invented_pairs` fails (1,043 disagreements), and so do the five cases of
  `test_a_shipped_policy_differs_on_experience_only_and_for_a_named_reason`.
- **Fix:** reference side in progress, 9c8300d (`_right_slots`). Matcher side absent.
- **Left to do:** write amendment 15 in the "Check rulebook" of `docs/BUILD_LOG.md`. It is only "proposed" in a test's text today.
  The proposal: a city's name in the country slot gives that city's country, and is the city if the city slot is empty. "Singapore" there is the country.
  Then an agent for the matcher changes `_where` in `checks.py` from that text, and another agent reviews `_right_slots`. See "Who may fix what".

### S4: no committed test compared the two checkers

- **Where:** `tests/morning_read/m6a/test_reference_checks.py`; the gap was in the tests.
- **Defect:** The rulebook calls any difference between the two implementations a bug, but no test compared them.
  No test stopped `reference_checks.py` from importing the matcher either.
- **Verdict:** confirmed (minor). Equal to second-audit finding 125.
- **Test:** `test_reference_compare.py`, a1ebaf9 and fe10be1, compares both on invented pairs and on the dev people. The dev people part passes.
  `test_the_reference_checker_does_not_reach_the_matchers_checks`, f10a096, passes.
- **Fix:** the comparison is the fix. It is red now because of S3, which is what it is for.
- **Left to do:** close S3, then run the file without `MR_FAST=1`.

### S5: another spelling of the home city counts as another city

- **Where:** `evals/reference_checks.py` and `src/morning_read/checks.py`, the call of `cities_allowed`.
- **Defect claimed:** Home "Bengaluru", willing to move, with the accepted city "Bangalore": a job in Chennai gives `fail` in both checkers, where `pass` is right.
- **Verdict:** refuted. Every route that stores a preference writes the usual city name, so the state cannot occur.
- **Test and fix:** none, and none required.
- **Left to do:** nothing. Passing a resolver in both would be optional hardening, possible only before the freeze.

## The self-test path

Three commits matter here:

- 66f7500 (failing tests) and 2395693 (fix) answer second-audit findings 114, 115, 116, 138, 139 and 153. They also close S5, S6 and S7 below, and parts of S1 and S2.
- 9c8300d adds tests for the rest. It holds **no code** for `evals/selftest.py` or `evals/faults/__init__.py`, so those tests fail.

Results, all under `tests/morning_read/`:

| File | Result |
|---|---|
| `m6a/test_faults_registry.py` | 37 failed, 18 passed |
| `m6a/test_faults_selftest.py` | 3 failed, 22 passed |
| `m6a/test_inputs.py` | 23 passed |
| `m6b/test_after_the_freeze.py` | 2 passed, 13 skipped, because the freeze and the reports do not exist yet |

**Warning.** Two new tests in the m6b file call `selftest.wide` and `selftest.unrecorded`. Neither function exists at f9b27c5.
The skips hide this now. Both tests will fail with an attribute error as soon as the reports are committed.

### S1: nothing ties the self-test report to a computation

- **Where:** `tests/morning_read/m6b/test_after_the_freeze.py`; `evals/selftest.py`.
- **Defect:** The tests checked only that `reports/selftest.json` agrees with itself. In a throwaway repository the report was edited by hand
  to all targets met, and `evals/panel_use.jsonl` was emptied. Every report check passed.
- **Verdict:** confirmed (major).
- **Test:** `test_the_verdicts_are_those_of_a_fresh_run` and `test_both_files_were_made_from_the_code_and_data_as_they_stand` (m6b, 66f7500), skipped until the reports exist.
  `test_a_self_test_from_other_inputs_is_stale` (`test_inputs.py`, 66f7500) passes.
  `test_a_self_test_without_its_line_in_the_record_is_found` (`test_faults_selftest.py`, 9c8300d) fails: `selftest.unrecorded` is missing.
- **Fix:** in part, 2395693: input hashes, a stale check, and `selftest.verdicts` for the fresh run. The record check is absent.
- **Left to do:** write `selftest.unrecorded(root)`: a committed report needs a line for `base` in the panel-use record, committed with it or before,
  that names a commit not older than the wide panel. The test spells out the cases.

### S2: a stale or hand-written wide panel is accepted

- **Where:** `evals/selftest.py`, `not_ready` and `_wide_problems`.
- **Defect:** Only commit order was checked, and one commit holding both the input and `reports/wide.json` passed.
  A table with every value set to 99.0 by hand also passed. The order test looked at the oldest commit of the file, so a later rewrite was not seen.
- **Verdict:** confirmed (major). The damage is limited to the "small effect" flag; verdicts do not use the table.
- **Test:** `test_code_that_decides_what_is_sent_makes_the_wide_panel_stale` and `test_the_order_in_history_holds_for_a_second_freeze`
  (`test_faults_selftest.py`, 66f7500) pass. `test_the_wide_panel_is_that_of_a_fresh_run` (m6b, 9c8300d) is skipped and would fail.
- **Fix:** in part, 2395693: `wide.json` stores the hash of each input, and the newest commits are compared (`out_of_order`).
  Numbers edited by hand with the hashes left alone are still not caught.
- **Left to do:** write `selftest.wide(settings, changes)`, which makes the table again, and use it in the `wide` command.
  Update the build-log line that says a test does not work out the wide panel's numbers again.

### S3: a later change can alter the shared world

- **Where:** `evals/faults/__init__.py` (`Planted.transforms`) and `evals/selftest.py` (`plant`, `check`, `score`).
- **Defect:** All 18 changes share one world, and its arrays and mappings can be written to. A module that edits them in place
  passes `selftest check` with three times yes. Verdicts and rule-break flags of other changes then come out wrong with no error.
- **Verdict:** confirmed (major). One correction: in the scored run the jobs sent by `base` do not change, because its slates are stored before.
- **Test:** `test_check_finds_a_change_that_alters_the_stored_world` and `test_no_change_is_planted_that_alters_the_stored_world`
  (`test_faults_registry.py`, 9c8300d), 6 cases, all fail.
- **Fix:** absent.
- **Left to do:** compare the stored world before and after a change runs, in `plant`, and raise `BadModule` with "altered what it was given".
  `check` must report it as "runs: no".

### S4: the rules for later changes are not enforced

- **Where:** `evals/faults/__init__.py`, `load`.
- **Defect:** `evals/planted_changes.md` forbids imports of `evals`, files and the clock. Only the `USES_CODE_LABELS` flag was checked.
  A module that imported `evals.card_prefs` and used today's date passed `selftest check` with three times yes.
- **Verdict:** confirmed (major).
- **Test:** `test_a_module_that_reaches_outside_the_contract_is_never_run` (28 cases) and `test_the_registry_applies_the_rules`
  (`test_faults_registry.py`, 9c8300d) all fail. `test_what_the_contract_allows_is_accepted` passes and must stay so.
  `test_check_finds_errors_and_unseeded_noise`, tightened in 9c8300d, also fails until this is done.
- **Fix:** absent.
- **Left to do:** scan the syntax tree of a later module before it is imported, and refuse with the file name, the line and the forbidden name.
  Check that the contract in `evals/planted_changes.md` states every rule the scan applies.

### S5: the list of inputs misses files that decide the numbers

- **Where:** `evals/selftest.py`, `INPUTS`.
- **Defect:** The list lacked `build_db.py`, `mornings.py`, `policies.py`, `text.py`, `schemas.py`, `db.py`, everything in `prefs/` and `fields/`,
  and `data/colleges.yaml`. Those could be edited without a commit, and the scored run went ahead and recorded a commit that did not hold the scored code.
- **Verdict:** confirmed (major).
- **Test:** `test_every_imported_project_module_is_listed_or_excused`, `test_every_file_that_the_pipeline_opens_is_listed` and
  `test_the_runs_use_the_shared_list` (`test_inputs.py`, 66f7500), pass.
- **Fix:** committed, 2395693. One shared list in `evals/inputs.py` serves the wide panel, the self-test, the preference score and the scored run.
- **Left to do:** nothing.

### S6: a second freeze can never pass the order test

- **Where:** `tests/morning_read/m6b/test_after_the_freeze.py`, the order test.
- **Defect:** EVAL_PLAN 5.7 allows a second freeze with nine new changes. The test compared with the oldest commit of the self-test report,
  and new changes are always newer than that. Following the documented steps would have made `make m6b` fail for good.
- **Verdict:** confirmed, as minor (the reviewer said major).
- **Test:** `test_the_order_in_history_holds_for_a_second_freeze` (`test_faults_selftest.py`, 66f7500) passes.
- **Fix:** committed, 2395693 (`selftest.out_of_order`, which uses the newest commits).
- **Left to do:** nothing.

### S7: the scored run does not compare the closed files

- **Where:** `evals/run.py`, `main`.
- **Defect:** The command checked that the freeze file exists and that inputs are committed. It did not compare the closed files with the frozen hashes.
  A changed `evals/score.py`, once committed, would have scored the evaluation people before any test noticed.
- **Verdict:** confirmed (major).
- **Test:** `test_neither_the_scored_run_nor_the_report_starts` (`test_inputs.py`, 66f7500) passes.
- **Fix:** committed, 2395693 (`inputs.check` runs before anyone is loaded).
- **Left to do:** nothing.

### S8: the lock on evaluation people opens before the freeze is committed

- **Where:** `evals/pipeline.py`, `load_world`; the same test of existence is in `evals/build_labels.py`.
- **Defect claimed:** The lock opens as soon as `evals/GATE_FROZEN.json` exists, even uncommitted or holding an empty list.
  The error text says the people stay closed "until it is committed".
- **Verdict:** already logged. The build log records existence as the condition, and the scored commands check separately that the file is committed.
- **Test and fix:** none. The behaviour is unchanged.
- **Left to do:** nothing required. Commit the freeze file at once after writing it, and run nothing in between.
  Optional: make `load_world` refuse an empty or uncommitted file.

### S9: a check in one process misses some randomness

- **Where:** `evals/selftest.py`, `check`.
- **Defect:** The check runs a change twice in one process. Python's text hash is fixed within a process and differs in the next.
  A module that used it passed, then sent 146 jobs in one process and 155 in another.
- **Verdict:** confirmed (minor).
- **Test:** `test_check_finds_a_choice_that_differs_between_processes` (`test_faults_registry.py`, 9c8300d) fails.
- **Fix:** absent.
- **Left to do:** run the change in two processes with different `PYTHONHASHSEED` values and compare the stages.
  The message must contain "from one process to the next".

### S10: reduced counts can be written over a report

- **Where:** `evals/selftest.py`, `main`.
- **Defect:** With `MR_FAST=1`, `wide` and `power` are refused only when `--out` is missing.
  With `--out reports/wide.json` the published intervals would rest on 500 draws instead of 10,000, and nothing would show it.
- **Verdict:** confirmed (minor).
- **Test:** two new cases of `test_commands_that_could_mislead_are_refused` (`test_faults_selftest.py`, 9c8300d) fail.
- **Fix:** absent.
- **Left to do:** in fast mode, refuse an `--out` inside `reports/`, as rehearsals already do.

### S11: a check on one module reports another module's error

- **Where:** `evals/selftest.py`, `check`.
- **Defect:** To look for a duplicate id, the check imports every other module. If another file is broken, a correct module gets "loads: no",
  and the other file's path and source line are printed. The author of the later changes must not see the other files.
- **Verdict:** confirmed (minor).
- **Test:** `test_check_says_nothing_about_another_module` (`test_faults_registry.py`, 9c8300d) passes, **but it does not reach the defect**.
  It replaces `evals.faults.LATER`, while `registry` took its default folder when it was defined. The broken file is never loaded.
  With the folder passed to `registry` directly, the defect still shows at f9b27c5.
- **Fix:** absent.
- **Left to do:** make the test reach the broken file and see it fail, then fix `check`, for example by comparing file names and not importing other modules.
  `test_an_error_shows_only_the_module_and_the_package` passes already; confirm that it still does.

## Summary table

"WIP" means present only in an unreviewed work-in-progress commit.

| Area | Finding | Verdict | Test | Fix | Left to do |
|---|---|---|---|---|---|
| stats | S1 lost grades by weight | confirmed | 8147ec0, passes | not needed | nothing |
| stats | S2 worst and best case, secondary | confirmed | 8147ec0, passes | not needed | nothing |
| stats | S3 weak evidence on empty mornings | confirmed | 8147ec0, passes | not needed | nothing |
| stats | S4 NaN loss | refuted | none | none | nothing |
| stats | S5 NaN standard error | confirmed | 8147ec0, passes | WIP 9933fd1 | review |
| stats | S6 NaN judge grade | refuted | none | none | nothing |
| stats | S7 ties and processor type | confirmed | 8147ec0, passes | WIP 9933fd1 | review, then `make sim` |
| stats | S8 unpinned corrections | confirmed (4 of 5) | 8147ec0, passes | not needed | nothing |
| gate and replay | S1 withheld at random | not verified | 94d125f, passes | WIP 9c8300d | review |
| gate and replay | S2 two different panels | not verified | 94d125f, passes | WIP 9c8300d | review |
| gate and replay | S3 verdict at two thresholds | not verified | 94d125f, passes | WIP 9c8300d | review; repair one rehearsal test |
| gate and replay | S4 draws and stated risk | not verified | 94d125f, passes | not needed | nothing |
| gate and replay | S5 same person twice | not verified | 94d125f, passes | WIP 9c8300d | review |
| score and reference checks | S1 allow-list of inputs | confirmed | 6109a6c, passes | not needed | same guard for the reference checker |
| score and reference checks | S2 country in the city slot | confirmed | a1ebaf9, f10a096, passes | 147bb02 | recheck after S3 |
| score and reference checks | S3 city in the country slot | confirmed | f10a096, 6 fail | reference side WIP 9c8300d; matcher absent | amendment 15, then `checks.py` |
| score and reference checks | S4 comparison of the checkers | confirmed | a1ebaf9, fe10be1, f10a096, red through S3 | the tests are the fix | close S3 |
| score and reference checks | S5 spelling of the home city | refuted | none | none | nothing |
| self-test path | S1 report tied to a computation | confirmed | 66f7500 and 9c8300d, 1 fails | part, 2395693 | `selftest.unrecorded` |
| self-test path | S2 stale wide panel | confirmed | 66f7500 passes; 9c8300d skipped | part, 2395693 | `selftest.wide` |
| self-test path | S3 change alters the world | confirmed | 9c8300d, 6 fail | absent | write the fix |
| self-test path | S4 contract not enforced | confirmed | 9c8300d, 30 fail | absent | write the fix |
| self-test path | S5 list of inputs | confirmed | 66f7500, passes | 2395693 | nothing |
| self-test path | S6 second freeze | confirmed as minor | 66f7500, passes | 2395693 | nothing |
| self-test path | S7 scored run and closed files | confirmed | 66f7500, passes | 2395693 | nothing |
| self-test path | S8 lock opens on existence | already logged | none | none | optional |
| self-test path | S9 two processes | confirmed | 9c8300d, fails | absent | write the fix |
| self-test path | S10 fast mode over a report | confirmed | 9c8300d, 2 fail | absent | write the fix |
| self-test path | S11 another module's error | confirmed | 9c8300d, passes but misses the defect | absent | repair the test, then fix |

## Who may fix what

- **The reference checker.** The author of `evals/reference_checks.py` must be an agent that has not written, read or edited `src/morning_read/checks.py`.
  Give reference-checker findings to a fresh agent with that restriction in its prompt.
- **The matcher.** The rule holds in the other direction too: whoever changes `checks.py` does not read `evals/reference_checks.py`.
  Both work from the "Check rulebook" in `docs/BUILD_LOG.md`. Settle the text there before either side is changed.
- **The sections above on S2, S3 and S5 of the checkers name functions on both sides.** Give each author the rulebook text and their own test, not this file.
- **Evaluation people.** No agent may run, score or look at the 120 evaluation people before the freeze.
- **Tests.** A test is never weakened, skipped or deleted to get green. Use the procedure in MILESTONES section 5.
- **Planted changes.** The author of the later changes must not learn what the existing ones do. Do not describe the files in `evals/faults/` in documents or prompts.
