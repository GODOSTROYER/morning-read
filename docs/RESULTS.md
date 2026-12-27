# Results

Written by `make report` from the files in `reports/`. No figure is typed by hand. The people are synthetic, the postings are real and public, and the mornings are rebuilt from one capture. Ranges are 95% intervals. All rows are in `reports/report.md`.

## 1. Does the check catch planted changes?

- Harmful changes blocked: MISSED. 11 of 12. a count of 12 planted changes, so no interval; target: at least 9 blocked and none passed
- Harmful changes let through: MISSED. 1 of 12. a count of 12 planted changes, so no interval; target: 0
- Later harmful changes that break no rule, blocked by statistics alone: 4 of 4. a count of 4 planted changes, so no interval; target: at least 3 of the later changes that break no rule
- Harmless changes blocked: MISSED. 2 of 6. a count of 6 planted changes, so no interval; target: 0

## 2. How often is its verdict wrong by chance?

- Harmless change blocked: 2.1% [1.6% to 2.9%] (2000 simulated panels, simulation, Wilson). allowed: at most 7%; 3.1 changed jobs per person-week; rests on assumed variances
- Change let through with bad jobs exactly at the margin: 0.1% [0.0% to 0.3%] (2000 simulated panels, simulation, Wilson). allowed: at most 5%; 1.2 changed jobs per person-week; rests on assumed variances
- Change let through with lost good jobs exactly at the margin: 1.0% [0.6% to 1.5%] (2000 simulated panels, simulation, Wilson). allowed: at most 5%; 1.2 changed jobs per person-week; rests on assumed variances
- Change let through with empty mornings exactly at the limit, which has no target: 30.1% [28.1% to 32.1%] (2000 simulated panels, simulation, Wilson). the third condition for SHIP, mornings with nothing, has no limit on this rate

These rates rest on assumed variances. The same limits with the variances measured on this project's people:

- Harmless change blocked: not run (at most 7% could not be confirmed with measured variances (dev and calibration people): harmless@3.1: with 21.1% of slots sent, swaps change at most 2.11 jobs a week, and this case needs 3.10)
- Change let through with harm exactly at a margin: not run (at most 5% could not be confirmed with measured variances (dev and calibration people): good_at_margin@1.2: too few jobs are open to the added harm in 5 of 2000 panels)
- `power.good_at_margin.1.2`: not run (this case could not be built with measured variances (dev and calibration people): good_at_margin@1.2: too few jobs are open to the added harm in 5 of 2000 panels)
- `power.good_at_margin_judge_errors.1.2`: not run (this case could not be built with measured variances (dev and calibration people): good_at_margin_judge_errors@1.2: too few jobs are open to the added harm in 59 of 2000 panels)
- `power.harmless.3.1`: not run (this case could not be built with measured variances (dev and calibration people): harmless@3.1: with 21.1% of slots sent, swaps change at most 2.11 jobs a week, and this case needs 3.10)

What the simulation with assumed variances says about its own limits:

- BLOCK verdicts on harmless changes, by the rule that fired: 1 by B2, 91 by B4.
- The interval for bad jobs comes from bootstrap B in 100.0% of harmless panels and is on average 1.83 times as wide as bootstrap A. That is cautious.
- Under these settings bootstrap A alone would give at most 6.0% false BLOCK and at most 0.1% false SHIP, so this simulation does not show that B is needed for the gates.
- The cost of caution is power: a harmless change of 3.1 jobs a week gets SHIP in 32% of panels, against 75% with A alone.
- Human-label intervals cover too rarely in the check h1_half_the_labels: a nominal 95% interval holds the truth in 87.7% of datasets for humans alone and 85.8% combined.
- Human-label intervals cover too rarely in the check h1_rate_near_2_percent: a nominal 95% interval holds the truth in 92.1% of datasets for humans alone and 91.9% combined.
- The promise about bad mornings holds on average over calibration draws, not for each threshold: 18.1% of 2,000 drawn thresholds have a true rate above 10%, typically by 0.7 points. The mean rate is 8.7%.
- The false BLOCK and false SHIP rates assume correct grades. With the lowest judge quality the plan accepts, false BLOCK is 1.5%; harm exactly at the margin for bad jobs gets SHIP in 1.6% and BLOCK in 76% of panels, against 92%; harm exactly at the margin for good jobs gets SHIP in 1.5% and BLOCK in 88% of panels, against 89%.
- The limit on people with three empty mornings in a row has no controlled error. A change that truly leaves 5 in 100 more people there gets SHIP in 30.1% of panels. These people also lose good jobs, which blocks some of the changes. The third condition alone is met in 43.6%.
- The interval for H2 is made for one fixed set of employers. When employers vary too, with no true harm, a nominal 95% interval holds the truth in 93.8% of datasets for humans alone and 94.9% combined.
- The interval for H2 is made for one fixed set of employers. When employers vary too, with harm at the margin, a nominal 95% interval holds the truth in 92.1% of datasets for humans alone and 91.4% combined.
- With three harmless secondary policies, at least one is wrongly labelled harm found in 1.7% of panels. One policy judged alone is in 1.2%. The rule takes three times the smallest of three p-values, which pays for choosing among three.

## 3. How many mornings contain a bad job?

**Who judged the jobs**

Repeat agreement counts only pairs with two numeric grades. The shuffled run was interrupted. Astra subagents took over from Opus for remaining packs and retries. Pooling their answers does not show they are interchangeable. The correction assumes errors on planted pairs carry over to job slates with a different mix of recorders.

- All questions, GPT-6.3 Astra (high): 2306 of 3048
- All questions, missing: 0 of 3048
- All questions, Claude Opus 5.5 (medium): 742 of 3048
- Graded repeats with different recorders: 52 of 100
- Planted pairs, GPT-6.3 Astra (high): 73 of 160
- Planted pairs, missing: 0 of 160
- Planted pairs, Claude Opus 5.5 (medium): 87 of 160

Stated beforehand: no more than 1 morning in 10 should contain a bad job. On average over repeated draws of the 80 calibration people and over new people drawn from the same generator, on these same postings and these same five mornings, for this label source, not counting closed jobs. The published threshold comes from one draw of the 80, and in simulation some thresholds have a true rate above
10%.

- Drawn thresholds whose true rate is above the stated one, with assumed variances: 18.1% [16.4% to 19.8%] (2000 simulated thresholds, simulation, Wilson). with assumed variances; the published threshold comes from one draw of the calibration people; this share of such thresholds has a true rate of bad mornings above the stated risk
- Drawn thresholds whose true rate is above the stated one, with measured variances: 21.5% [19.8% to 23.4%] (2000 simulated thresholds, simulation, Wilson). with measured variances (dev and calibration people); the published threshold comes from one draw of the calibration people; this share of such thresholds has a true rate of bad mornings above the stated risk

**Judged by a model.** Not a meaningful test: almost nothing was sent. Sending 9.4% of slots and keeping 16.1% of good slate jobs. Same postings and same five mornings; new postings or new days are not covered.

- Mornings with a bad job: 8.7% [5.8% to 11.5%] (120 people, model, bootstrap by person)
- Range allowing for judge errors: 8.7% [5.8% to 11.6%] (120 people, model, judge-error correction). the value is as observed; the range is what it would be if the judge errs as it did on planted pairs; 5 jobs sent were never judged and count as certainly bad; 0 of 10000 draws skipped
- Bad jobs among those sent: 38.2% [29.7% to 46.4%] (170 jobs sent, model, bootstrap by person)
- Places filled: 9.4% [6.9% to 12.3%] (1800 places, model, bootstrap by person)
- Mornings with no job: 82.3% [78.0% to 86.5%] (600 mornings, model, bootstrap by person)

**Scored by code, not by a person or a model judge.** Held: stated 10%, observed 6.7% [4.3% to 9.3%], while sending 26.1% of slots and keeping 42.2% of good slate jobs. Same postings and same five mornings; new postings or new days are not covered.

- Mornings with a bad job: 6.7% [4.3% to 9.3%] (120 people, code, bootstrap by person)
- Bad jobs among those sent: 9.8% [6.6% to 13.3%] (470 jobs sent, code, bootstrap by person)
- Places filled: 26.1% [21.0% to 31.5%] (1800 places, code, bootstrap by person)
- Mornings with no job: 60.8% [54.5% to 67.0%] (600 mornings, code, bootstrap by person)

- Mornings with a bad job, graded by people: not run (model-judged; human labels 0 of 240 planned)
- Mornings with a bad job, people and the model judge together: not run (model-judged; human labels 0 of 240 planned)

## 4. What does `stretch-1y` change?

**Judged by a model:** **SHIP** (harm, if any, is within the allowed margin).

Employers behind the changed jobs: 9. Every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is.

- Bad jobs sent, per person and week: 0.008333 [-0.03333 to 0.05833]. uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.008 to +0.008
  - with any one morning left out: -0.01042 to 0.02083
  - with any one company left out: 0 to 0.01667
- Good jobs sent, per person and week: 0.05 [-0.008333 to 0.1583]. uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.050 to +0.050
  - with any one morning left out: 0.03125 to 0.0625
  - with any one company left out: 0.03333 to 0.05833

**Scored by code, not by a person or a model judge:** **BLOCK** (measurable harm). Rule fired: B2.

Employers behind the changed jobs: 18. Every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is.

- Bad jobs sent, per person and week: 0.1 [0.008333 to 0.25]
  - with any one morning left out: 0.09375 to 0.1146
  - with any one company left out: 0.08333 to 0.1
- Good jobs sent, per person and week: 0.01667 [-0.09167 to 0.15]
  - with any one morning left out: -0.02083 to 0.09375
  - with any one company left out: -0.008333 to 0.025

- Bad jobs sent, per person and week, graded by people: not run (model-judged; human labels 0 of 240 planned)
- Bad jobs sent, per person and week, people and the model judge together: not run (model-judged; human labels 0 of 240 planned)
- Good jobs sent, per person and week, graded by people: not run (model-judged; human labels 0 of 240 planned)
- Good jobs sent, per person and week, people and the model judge together: not run (model-judged; human labels 0 of 240 planned)

## 5. What do the secondary policies change?

Each is compared with `base` alone. Their labels are corrected for three policies, and none of them is a verdict.

**`stretch-1y-opt-in`, scored by code, not by a person or a model judge:** **Secondary: within the margins** (both margins hold).

- Bad jobs sent, per person and week: 0 [0 to 0]
- Good jobs sent, per person and week: 0.01667 [-0.05833 to 0.1083]
- Mornings with a bad job: 6.8% [4.3% to 9.7%] (120 people, code, bootstrap by person)
- Bad jobs among those sent: 9.7% [6.5% to 13.3%] (472 jobs sent, code, bootstrap by person)
- Places filled: 26.2% [21.1% to 31.6%] (1800 places, code, bootstrap by person)
- Mornings with no job: 60.8% [54.5% to 67.0%] (600 mornings, code, bootstrap by person)

**`pay-unstated-holds`, scored by code, not by a person or a model judge:** **Secondary: harm found** (measurable harm).

- Bad jobs sent, per person and week: -0.3 [-0.6083 to -0.1]
- Good jobs sent, per person and week: -2.292 [-3.717 to -1.183]
- Mornings with a bad job: 1.2% [0.3% to 2.2%] (120 people, code, bootstrap by person)
- Bad jobs among those sent: 6.3% [1.4% to 13.4%] (159 jobs sent, code, bootstrap by person)
- Places filled: 8.8% [5.4% to 12.4%] (1800 places, code, bootstrap by person)
- Mornings with no job: 85.7% [80.7% to 90.3%] (600 mornings, code, bootstrap by person)

**`panel-cap-12`, scored by code, not by a person or a model judge:** **Secondary: within the margins** (no job changed; both margins hold).

- Bad jobs sent, per person and week: 0 [0 to 0]
- Good jobs sent, per person and week: 0 [0 to 0]
- Mornings with a bad job: 6.7% [4.3% to 9.3%] (120 people, code, bootstrap by person)
- Bad jobs among those sent: 9.8% [6.6% to 13.3%] (470 jobs sent, code, bootstrap by person)
- Places filled: 26.1% [21.0% to 31.5%] (1800 places, code, bootstrap by person)
- Mornings with no job: 60.5% [54.2% to 66.7%] (600 mornings, code, bootstrap by person)

**`stretch-1y-opt-in`, judged by a model:** **Secondary: within the margins** (both margins hold).

- Bad jobs sent, per person and week: 0.008333 [0 to 0.05]. uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.008 to +0.008
- Good jobs sent, per person and week: 0.025 [0 to 0.1]. uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.025 to +0.025
- Mornings with a bad job: 8.8% [6.0% to 11.8%] (120 people, model, bootstrap by person)
- Bad jobs among those sent: 37.9% [29.5% to 45.9%] (174 jobs sent, model, bootstrap by person)
- Places filled: 9.7% [6.9% to 12.7%] (1800 places, model, bootstrap by person)
- Mornings with no job: 82.2% [77.7% to 86.3%] (600 mornings, model, bootstrap by person)

**`pay-unstated-holds`, judged by a model:** **Secondary: harm found** (measurable harm).

- Bad jobs sent, per person and week: -0.2917 [-0.5917 to -0.09167]. uncertain labels are read in the way that is worst for the new policy; over the 4 ways to read them the estimate runs from -0.350 to -0.292; 3 of 103 changed jobs have no label
- Good jobs sent, per person and week: -0.5667 [-0.9667 to -0.2583]. uncertain labels are read in the way that is worst for the new policy; over the 4 ways to read them the estimate runs from -0.567 to -0.508; 3 of 103 changed jobs have no label
- Mornings with a bad job: 3.2% [1.5% to 5.2%] (120 people, model, bootstrap by person)
- Bad jobs among those sent: 34.3% [20.0% to 49.2%] (67 jobs sent, model, bootstrap by person)
- Places filled: 3.7% [1.9% to 5.8%] (1800 places, model, bootstrap by person)
- Mornings with no job: 92.5% [88.8% to 95.7%] (600 mornings, model, bootstrap by person)

What a limit on people per job costs, scored by code:

- Good jobs lost, no limit: 0. no limit for each job: 424 good jobs sent in the week against 424
- Good jobs lost, limit 12: 0. at most 12 of 240 people a morning for each job: 424 good jobs sent in the week against 424
- Good jobs lost, limit 6: 16. at most 6 of 240 people a morning for each job: 408 good jobs sent in the week against 424
- Good jobs lost, limit 3: 49. at most 3 of 240 people a morning for each job: 375 good jobs sent in the week against 424

## Missed targets

- `experience_reading` (none): 86.9% [80.8% to 91.3%] (160 invented sentences, counted, Wilson). target: at least 152 of 160; bugs found in these sentences were fixed since, so this is not held out
- `experience_reading.held_out` (none): 73.1% [65.8% to 79.4%] (160 invented sentences, counted, Wilson). target: at least 152 of 160; the first run, before any fix
- `h2_interval_coverage.bad_at_margin.combined` (simulation): 91.4% [89.5% to 93.0%] (1000 simulated datasets, simulation, Wilson). target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.bad_at_margin.combined.measured_variances` (simulation): 88.2% [86.1% to 90.1%] (1000 simulated datasets, simulation, Wilson). target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.bad_at_margin.humans_alone` (simulation): 92.1% [90.3% to 93.6%] (1000 simulated datasets, simulation, Wilson). target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.bad_at_margin.humans_alone.measured_variances` (simulation): 89.9% [87.9% to 91.6%] (1000 simulated datasets, simulation, Wilson). target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.harmless.combined` (simulation): 94.9% [93.4% to 96.1%] (1000 simulated datasets, simulation, Wilson). target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.harmless.humans_alone` (simulation): 93.8% [92.1% to 95.1%] (1000 simulated datasets, simulation, Wilson). target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.harmless.humans_alone.measured_variances` (simulation): 94.7% [93.1% to 95.9%] (1000 simulated datasets, simulation, Wilson). target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people
- `open_ended_minimums.held_out` (none): 82.5% [68.0% to 91.3%] (40 invented sentences, counted, Wilson). target: at least 40 of 40; the first run, before any fix
- `rules_prefs.calibrate.people_losing_a_limit_silently` (code): 6.2% [2.7% to 13.8%] (80 people, code, Wilson). 5 of 80 lost a limit without a word
- `rules_prefs.evaluate.people_losing_a_limit_silently` (code): 6.7% [3.4% to 12.6%] (120 people, code, Wilson). 8 of 120 lost a limit without a word
- `rules_prefs.people_losing_a_limit_silently` (code): 5.4% [3.2% to 9.0%] (240 people, code, Wilson). 13 of 240 lost a limit without a word
- `selftest.harmful_caught` (code): 11 of 12. a count of 12 planted changes, so no interval; target: at least 9 blocked and none passed
- `selftest.harmful_shipped` (code): 1 of 12. a count of 12 planted changes, so no interval; target: 0
- `selftest.harmless_blocked` (code): 2 of 6. a count of 6 planted changes, so no interval; target: 0

## Not run or withheld

- Not run: reports/selftest.json does not hold the averages. `averages_only.harmful_caught` (code)
- Not run: model-judged; human labels 0 of 240 planned. `bad_morning_rate` (combined), `bad_morning_rate` (human), `d_bad:stretch-1y` (combined), `d_bad:stretch-1y` (human), `d_good:stretch-1y` (combined), `d_good:stretch-1y` (human)
- Not run: Not measurable here: the mornings are rebuilt from one capture. `closed_when_sent` (none)
- Not run: at most 7% could not be confirmed with measured variances (dev and calibration people): harmless@3.1: with 21.1% of slots sent, swaps change at most 2.11 jobs a week, and this case needs 3.10. `power.gates.false_block` (simulation)
- Not run: at most 5% could not be confirmed with measured variances (dev and calibration people): good_at_margin@1.2: too few jobs are open to the added harm in 5 of 2000 panels. `power.gates.false_ship` (simulation)
- Not run: this case could not be built with measured variances (dev and calibration people): good_at_margin@1.2: too few jobs are open to the added harm in 5 of 2000 panels. `power.good_at_margin.1.2` (simulation)
- Not run: this case could not be built with measured variances (dev and calibration people): good_at_margin_judge_errors@1.2: too few jobs are open to the added harm in 59 of 2000 panels. `power.good_at_margin_judge_errors.1.2` (simulation)
- Not run: this case could not be built with measured variances (dev and calibration people): harmless@3.1: with 21.1% of slots sent, swaps change at most 2.11 jobs a week, and this case needs 3.10. `power.harmless.3.1` (simulation)
