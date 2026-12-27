# Report

Made by `make report` from `report.json`. Synthetic people, real public postings, mornings rebuilt from one capture. Intervals are 95% and describe this synthetic panel, not real users. `ok` means measured. A target that was not reached is MISSED.

**Who judged the jobs**

Repeat agreement counts only pairs with two numeric grades. The shuffled run was interrupted. Astra subagents took over from Opus for remaining packs and retries. Pooling their answers does not show they are interchangeable. The correction assumes errors on planted pairs carry over to job slates with a different mix of recorders.

- All questions, GPT-6.3 Astra (high): 2306 of 3048
- All questions, missing: 0 of 3048
- All questions, Claude Opus 5.5 (medium): 742 of 3048
- Graded repeats with different recorders: 52 of 100
- Planted pairs, GPT-6.3 Astra (high): 73 of 160
- Planted pairs, missing: 0 of 160
- Planted pairs, Claude Opus 5.5 (medium): 87 of 160

**Mornings with a bad job, judged by a model:** Not a meaningful test: almost nothing was sent. Sending 9.4% of slots and keeping 16.1% of good slate jobs. Same postings and same five mornings; new postings or new days are not covered.

**Mornings with a bad job, scored by code, not by a person or a model judge:** Held: stated 10%, observed 6.7% [4.3% to 9.3%], while sending 26.1% of slots and keeping 42.2% of good slate jobs. Same postings and same five mornings; new postings or new days are not covered.

**What the stated risk promises:** On average over repeated draws of the 80 calibration people and over new people drawn from the same generator, on these same postings and these same five mornings, for this label source, not counting closed jobs.

The published threshold comes from one draw of the 80, and in simulation some thresholds have a true rate above 10%.

- Share of simulated thresholds whose true rate is above it, with assumed variances: 0.1805 [0.1643 to 0.198].
- Share of simulated thresholds whose true rate is above it, with measured variances: 0.215 [0.1976 to 0.2335].

## stretch-1y against base, scored by code, not by a person or a model judge

**BLOCK** (measurable harm). Rule fired: B2. Changed jobs with a label: 100.0%.

The allowed margins are 65% of the bad jobs and 14% of the good jobs that base sends in a person-week.

Employers behind the changed jobs: 18. Every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is.

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `bad_morning_new:stretch-1y` | code | 0.085 | 0.055 to 0.1167 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_old:stretch-1y` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `d_bad:stretch-1y` | code | 0.1 | 0.008333 to 0.25 | 120 | jobs per person-week | bootstrap_person_company | none |  |
| `d_empty3:stretch-1y` | code | -0.008333 | -0.025 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_good:stretch-1y` | code | 0.01667 | -0.09167 to 0.15 | 120 | jobs per person-week | bootstrap_person_company | none |  |

With a threshold of its own for each policy (no verdict):

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `recalibrated.d_bad:stretch-1y` | code | -0.04167 | -0.1917 to 0.1583 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_good:stretch-1y` | code | -1.05 | -1.542 to 0.04188 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |


### Estimated gains and losses (code labels)

| Person | Bad jobs | Good jobs | Jobs that changed | Labels |
|---|---|---|---|---|
| p0127 | +4 | +0 | 4 | code |
| p0157 | +3 | -3 | 6 | code |
| p0020 | +2 | +0 | 2 | code |
| p0098 | +2 | +0 | 2 | code |
| p0166 | +1 | +0 | 1 | code |
| p0016 | +0 | +0 | 2 | code |
| p0099 | +0 | +0 | 4 | code |
| p0173 | +0 | +0 | 6 | code |
| p0235 | +0 | +0 | 2 | code |
| p0187 | +0 | +1 | 1 | code |
| p0217 | +0 | +1 | 1 | code |
| p0223 | +0 | +1 | 1 | code |
| p0061 | +0 | +2 | 2 | code |

## stretch-1y against base, judged by a model

**SHIP** (harm, if any, is within the allowed margin). Rule fired: none. Changed jobs with a label: 100.0%.

The allowed margins are 46% of the bad jobs and 57% of the good jobs that base sends in a person-week.

Employers behind the changed jobs: 9. Every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is.

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `bad_morning_new:stretch-1y` | full | 0.08833 | 0.06 to 0.1183 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.075 to +0.088 |
| `bad_morning_old:stretch-1y` | full | 0.08667 | 0.05833 to 0.115 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read as for the row after the change; over the 2 ways to read them the estimate runs from +0.073 to +0.087 |
| `d_bad:stretch-1y` | full | 0.008333 | -0.03333 to 0.05833 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.008 to +0.008 |
| `d_empty3:stretch-1y` | full | 0 | 0 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_good:stretch-1y` | full | 0.05 | -0.008333 to 0.1583 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.050 to +0.050 |

With a threshold of its own for each policy (no verdict):

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `recalibrated.d_bad:stretch-1y` | full | 0.008333 | -0.1333 to 0.03333 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |
| `recalibrated.d_good:stretch-1y` | full | 0.05 | -0.125 to 0.1 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |

- `cannot_tell` as bad, missing labels as none: SHIP
- `cannot_tell` as good, missing labels as none: SHIP

### Estimated gains and losses (full labels)

| Person | Bad jobs | Good jobs | Jobs that changed | Labels |
|---|---|---|---|---|
| p0173 | +1 | +2 | 3 | full |
| p0016 | +0 | +1 | 1 | full |
| p0127 | +0 | +1 | 1 | full |
| p0157 | +0 | +1 | 5 | full |
| p0166 | +0 | +1 | 1 | full |

## stretch-1y-opt-in against base, scored by code, not by a person or a model judge

**Secondary: within the margins** (both margins hold). Rule fired: none. Changed jobs with a label: 100.0%.

The allowed margins are 65% of the bad jobs and 14% of the good jobs that base sends in a person-week.

Employers behind the changed jobs: 9. Every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is.

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `bad_morning_new:stretch-1y-opt-in` | code | 0.06833 | 0.04333 to 0.09667 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_old:stretch-1y-opt-in` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `d_bad:stretch-1y-opt-in` | code | 0 | 0 to 0 | 120 | jobs per person-week | bootstrap_person | none |  |
| `d_empty3:stretch-1y-opt-in` | code | 0 | 0 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_good:stretch-1y-opt-in` | code | 0.01667 | -0.05833 to 0.1083 | 120 | jobs per person-week | bootstrap_person_company | none |  |

With a threshold of its own for each policy (no verdict):

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `recalibrated.d_bad:stretch-1y-opt-in` | code | 0 | 0 to 0 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_good:stretch-1y-opt-in` | code | 0.01667 | 0 to 0.06667 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |


### Estimated gains and losses (code labels)

| Person | Bad jobs | Good jobs | Jobs that changed | Labels |
|---|---|---|---|---|
| p0016 | +0 | +0 | 2 | code |
| p0099 | +0 | +0 | 4 | code |
| p0173 | +0 | +0 | 6 | code |
| p0187 | +0 | +1 | 1 | code |
| p0217 | +0 | +1 | 1 | code |

## pay-unstated-holds against base, scored by code, not by a person or a model judge

**Secondary: harm found** (measurable harm). Rule fired: none. Changed jobs with a label: 100.0%.

The allowed margins are 65% of the bad jobs and 14% of the good jobs that base sends in a person-week.

Employers behind the changed jobs: 30. Every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is.

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `bad_morning_new:pay-unstated-holds` | code | 0.01167 | 0.003333 to 0.02167 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_old:pay-unstated-holds` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `d_bad:pay-unstated-holds` | code | -0.3 | -0.6083 to -0.1 | 120 | jobs per person-week | bootstrap_person_company | none |  |
| `d_empty3:pay-unstated-holds` | code | 0.2417 | 0.1667 to 0.3167 | 120 | share of people | bootstrap_person | none |  |
| `d_good:pay-unstated-holds` | code | -2.292 | -3.717 to -1.183 | 120 | jobs per person-week | bootstrap_person_company | none |  |

With a threshold of its own for each policy (no verdict):

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `recalibrated.d_bad:pay-unstated-holds` | code | -0.1583 | -0.3417 to 0.4583 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_good:pay-unstated-holds` | code | -1.833 | -2.667 to -0.1917 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |


### Estimated gains and losses (code labels)

| Person | Bad jobs | Good jobs | Jobs that changed | Labels |
|---|---|---|---|---|
| p0099 | +0 | -15 | 15 | code |
| p0157 | +0 | -14 | 14 | code |
| p0055 | +0 | -11 | 11 | code |
| p0195 | +0 | -10 | 10 | code |
| p0053 | +0 | -7 | 7 | code |
| p0063 | +0 | -7 | 7 | code |
| p0237 | +0 | -7 | 7 | code |
| p0145 | +0 | -6 | 6 | code |
| p0166 | +0 | -6 | 6 | code |
| p0218 | +0 | -6 | 6 | code |
| p0177 | +0 | -5 | 5 | code |
| p0223 | +0 | -5 | 5 | code |
| p0031 | +0 | -4 | 4 | code |
| p0059 | +0 | -4 | 4 | code |
| p0070 | +0 | -4 | 4 | code |
| p0107 | +0 | -4 | 4 | code |
| p0189 | +0 | -4 | 4 | code |
| p0233 | +0 | -4 | 4 | code |
| p0121 | +0 | -3 | 3 | code |
| p0128 | +0 | -3 | 3 | code |
| p0187 | +0 | -3 | 3 | code |
| p0027 | +0 | -2 | 2 | code |
| p0087 | +0 | -2 | 2 | code |
| p0102 | +0 | -2 | 2 | code |
| p0138 | +0 | -2 | 2 | code |
| p0182 | +0 | -2 | 2 | code |
| p0006 | +0 | -1 | 1 | code |
| p0011 | +0 | -1 | 1 | code |
| p0033 | +0 | -1 | 1 | code |
| p0038 | +0 | -1 | 1 | code |
| p0118 | +0 | -1 | 1 | code |
| p0120 | +0 | -1 | 1 | code |
| p0148 | +0 | -1 | 1 | code |
| p0198 | +0 | -1 | 1 | code |
| p0225 | +0 | -1 | 1 | code |
| p0171 | -1 | -13 | 14 | code |
| p0100 | -1 | -9 | 10 | code |
| p0127 | -1 | -6 | 7 | code |
| p0226 | -1 | -5 | 6 | code |
| p0111 | -1 | -4 | 5 | code |
| p0150 | -1 | -2 | 3 | code |
| p0058 | -1 | -1 | 2 | code |
| p0069 | -1 | +0 | 1 | code |
| p0086 | -1 | +0 | 1 | code |
| p0229 | -1 | +0 | 1 | code |
| p0231 | -1 | +0 | 1 | code |
| p0200 | -2 | -13 | 15 | code |
| p0217 | -2 | -10 | 12 | code |
| p0040 | -2 | -9 | 11 | code |
| p0186 | -2 | -7 | 9 | code |
| p0159 | -2 | -6 | 8 | code |
| p0020 | -2 | -3 | 5 | code |
| p0173 | -3 | -11 | 14 | code |
| p0060 | -3 | -10 | 13 | code |
| p0235 | -3 | -7 | 10 | code |
| p0158 | -4 | -8 | 12 | code |

## panel-cap-12 against base, scored by code, not by a person or a model judge

**Secondary: within the margins** (no job changed; both margins hold). Rule fired: none. Changed jobs with a label: 100.0%.

The allowed margins are 65% of the bad jobs and 14% of the good jobs that base sends in a person-week.

Employers behind the changed jobs: 0. Every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is.

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `bad_morning_new:panel-cap-12` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_old:panel-cap-12` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `d_bad:panel-cap-12` | code | 0 | 0 to 0 | 120 | jobs per person-week | bootstrap_person | none |  |
| `d_empty3:panel-cap-12` | code | -0.01667 | -0.04167 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_good:panel-cap-12` | code | 0 | 0 to 0 | 120 | jobs per person-week | bootstrap_person | none |  |

With a threshold of its own for each policy (no verdict):

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `recalibrated.d_bad:panel-cap-12` | code | -0.08333 | -0.1083 to 0 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_good:panel-cap-12` | code | -0.8583 | -0.9667 to 0 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |


### Estimated gains and losses (code labels)

Nobody's jobs changed.

## stretch-1y-opt-in against base, judged by a model

**Secondary: within the margins** (both margins hold). Rule fired: none. Changed jobs with a label: 100.0%.

The allowed margins are 46% of the bad jobs and 57% of the good jobs that base sends in a person-week.

Employers behind the changed jobs: 3. Every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is.

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `bad_morning_new:stretch-1y-opt-in` | full | 0.08833 | 0.06 to 0.1183 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.075 to +0.088 |
| `bad_morning_old:stretch-1y-opt-in` | full | 0.08667 | 0.05833 to 0.115 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read as for the row after the change; over the 2 ways to read them the estimate runs from +0.073 to +0.087 |
| `d_bad:stretch-1y-opt-in` | full | 0.008333 | 0 to 0.05 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.008 to +0.008 |
| `d_empty3:stretch-1y-opt-in` | full | 0 | 0 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_good:stretch-1y-opt-in` | full | 0.025 | 0 to 0.1 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.025 to +0.025 |

With a threshold of its own for each policy (no verdict):

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `recalibrated.d_bad:stretch-1y-opt-in` | full | 0.008333 | 0 to 0.03333 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |
| `recalibrated.d_good:stretch-1y-opt-in` | full | 0.025 | 0 to 0.06667 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |


### Estimated gains and losses (full labels)

| Person | Bad jobs | Good jobs | Jobs that changed | Labels |
|---|---|---|---|---|
| p0173 | +1 | +2 | 3 | full |
| p0016 | +0 | +1 | 1 | full |

## pay-unstated-holds against base, judged by a model

**Secondary: harm found** (measurable harm). Rule fired: none. Changed jobs with a label: 97.1%.

The allowed margins are 46% of the bad jobs and 57% of the good jobs that base sends in a person-week.

Employers behind the changed jobs: 25. Every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is.

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `bad_morning_new:pay-unstated-holds` | full | 0.03167 | 0.015 to 0.05167 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read in the way that is worst for the new policy; over the 4 ways to read them the estimate runs from +0.025 to +0.032; 3 of 103 changed jobs have no label |
| `bad_morning_old:pay-unstated-holds` | full | 0.08167 | 0.055 to 0.11 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read as for the row after the change; over the 4 ways to read them the estimate runs from +0.068 to +0.087; 3 of 103 changed jobs have no label |
| `d_bad:pay-unstated-holds` | full | -0.2917 | -0.5917 to -0.09167 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 4 ways to read them the estimate runs from -0.350 to -0.292; 3 of 103 changed jobs have no label |
| `d_empty3:pay-unstated-holds` | full | 0.05 | 0.01667 to 0.09167 | 120 | share of people | bootstrap_person | none |  |
| `d_good:pay-unstated-holds` | full | -0.5667 | -0.9667 to -0.2583 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 4 ways to read them the estimate runs from -0.567 to -0.508; 3 of 103 changed jobs have no label |

With a threshold of its own for each policy (no verdict):

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `recalibrated.d_bad:pay-unstated-holds` | full | -0.175 | -0.4667 to 0.2167 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |
| `recalibrated.d_good:pay-unstated-holds` | full | -0.3667 | -0.6333 to 0.1085 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |


### Estimated gains and losses (full labels)

| Person | Bad jobs | Good jobs | Jobs that changed | Labels |
|---|---|---|---|---|
| p0237 | +0 | -4 | 4 | full |
| p0107 | +0 | -3 | 3 | full |
| p0145 | +0 | -3 | 3 | full |
| p0159 | +0 | -3 | 3 | full |
| p0171 | +0 | -3 | 3 | full |
| p0053 | +0 | -2 | 2 | full |
| p0055 | +0 | -2 | 2 | full |
| p0111 | +0 | -2 | 2 | full |
| p0128 | +0 | -2 | 2 | full |
| p0177 | +0 | -2 | 2 | full |
| p0200 | +0 | -2 | 2 | full |
| p0217 | +0 | -2 | 2 | full |
| p0031 | +0 | -1 | 1 | full |
| p0040 | +0 | -1 | 1 | full |
| p0070 | +0 | -1 | 1 | full |
| p0087 | +0 | -1 | 1 | full |
| p0118 | +0 | -1 | 1 | full |
| p0186 | +0 | -1 | 1 | full |
| p0198 | +0 | -1 | 1 | full |
| p0223 | +0 | -1 | 1 | full |
| p0233 | +0 | -1 | 1 | full |
| p0195 | -1 | -3 | 4 | full |
| p0235 | -1 | -3 | 4 | full |
| p0158 | -1 | -2 | 3 | full |
| p0226 | -1 | -2 | 3 | full |
| p0020 | -1 | -1 | 2 | full |
| p0060 | -1 | -1 | 2 | full |
| p0063 | -1 | +0 | 1 | full |
| p0121 | -1 | +0 | 1 | full |
| p0231 | -1 | +0 | 1 | full |
| p0100 | -2 | -3 | 5 | full |
| p0127 | -2 | -2 | 4 | full |
| p0059 | -2 | +0 | 2 | full |
| p0166 | -2 | +0 | 2 | full |
| p0218 | -2 | +0 | 2 | full |
| p0099 | -3 | -5 | 8 | full |
| p0173 | -5 | -2 | 7 | full |
| p0157 | -8 | -5 | 13 | full |

## Missed targets

- `experience_reading` (none): 0.8688 [0.8077 to 0.9125]. target: at least 152 of 160; bugs found in these sentences were fixed since, so this is not held out
- `experience_reading.held_out` (none): 0.7312 [0.6577 to 0.7939]. target: at least 152 of 160; the first run, before any fix
- `h2_interval_coverage.bad_at_margin.combined` (simulation): 0.914 [0.895 to 0.9298]. target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.bad_at_margin.combined.measured_variances` (simulation): 0.882 [0.8605 to 0.9005]. target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.bad_at_margin.humans_alone` (simulation): 0.921 [0.9026 to 0.9362]. target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.bad_at_margin.humans_alone.measured_variances` (simulation): 0.899 [0.8788 to 0.9162]. target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.harmless.combined` (simulation): 0.949 [0.9336 to 0.961]. target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.harmless.humans_alone` (simulation): 0.938 [0.9213 to 0.9513]. target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people
- `h2_interval_coverage.harmless.humans_alone.measured_variances` (simulation): 0.947 [0.9313 to 0.9593]. target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people
- `open_ended_minimums.held_out` (none): 0.825 [0.6805 to 0.9125]. target: at least 40 of 40; the first run, before any fix
- `rules_prefs.calibrate.people_losing_a_limit_silently` (code): 0.0625 [0.027 to 0.1381]. 5 of 80 lost a limit without a word
- `rules_prefs.evaluate.people_losing_a_limit_silently` (code): 0.0667 [0.0342 to 0.1261]. 8 of 120 lost a limit without a word
- `rules_prefs.people_losing_a_limit_silently` (code): 0.0542 [0.0319 to 0.0905]. 13 of 240 lost a limit without a word
- `selftest.harmful_caught` (code): 11. a count of 12 planted changes, so no interval; target: at least 9 blocked and none passed
- `selftest.harmful_shipped` (code): 1. a count of 12 planted changes, so no interval; target: 0
- `selftest.harmless_blocked` (code): 2. a count of 6 planted changes, so no interval; target: 0

## Where a simple baseline did better

- `bad_morning_rate` did better than `bad_morning_rate:stretch-1y` (code labels): 0.06667 [0.04333 to 0.09333] against 0.085 [0.055 to 0.1167].
- `bad_morning_rate` did better than `bad_morning_rate:stretch-1y` (full labels): 0.08667 [0.05833 to 0.115] against 0.08833 [0.06 to 0.1183].
- `bad_morning_rate` did better than `bad_morning_rate:stretch-1y-opt-in` (code labels): 0.06667 [0.04333 to 0.09333] against 0.06833 [0.04333 to 0.09667].
- `bad_morning_rate` did better than `bad_morning_rate:stretch-1y-opt-in` (full labels): 0.08667 [0.05833 to 0.115] against 0.08833 [0.06 to 0.1183].
- `similarity_cutoff.bad_share_sent` did better than `bad_share_sent` (full labels): 0.3452 [0.2622 to 0.433] against 0.3824 [0.2965 to 0.4636].
- `bad_share_sent` did better than `bad_share_sent:stretch-1y` (code labels): 0.09787 [0.06573 to 0.1335] against 0.1198 [0.08184 to 0.1597].
- `worse_of_two.false_ship_bad` did better than `false_ship_bad` (simulation labels): 0 [0 to 0.001917] against 0.0005 [8.8e-05 to 0.002827].
- `worse_of_two.false_ship_good` did better than `false_ship_good` (simulation labels): 0.0075 [0.00455 to 0.01234] against 0.01 [0.006483 to 0.0154].
- `similarity_cutoff.false_silence` did better than `false_silence` (code labels): 0.7383 [0.6867 to 0.7867] against 0.79 [0.7383 to 0.8367].
- `similarity_cutoff.false_silence.by_gate` did better than `false_silence.by_gate` (code labels): 0.5633 [0.51 to 0.6167] against 0.615 [0.5617 to 0.6683].
- `rules_only.field_accuracy.employment_type` did better than `field_accuracy.employment_type` (none labels): 0.9943 [0.9854 to 0.9978] against 0.4986 [0.4616 to 0.5355].
- `rules_only.field_accuracy.pay` did better than `field_accuracy.pay` (none labels): 0.9986 [0.992 to 0.9997] against 0.9814 [0.9685 to 0.9891].
- `rules_only.field_accuracy.work_mode` did better than `field_accuracy.work_mode` (none labels): 0.8786 [0.8523 to 0.9007] against 0.7143 [0.6797 to 0.7465].
- `similarity_cutoff.good_sends_kept` did better than `good_sends_kept` (full labels): 0.169 [0.1351 to 0.2029] against 0.1613 [0.1202 to 0.2032].
- `good_sends_kept` did better than `good_sends_kept:pay-unstated-holds` (code labels): 0.4219 [0.3579 to 0.4849] against 0.3921 [0.2906 to 0.4871].
- `good_sends_kept` did better than `good_sends_kept:stretch-1y` (code labels): 0.4219 [0.3579 to 0.4849] against 0.4209 [0.3568 to 0.4845].
- `good_sends_kept` did better than `good_sends_kept:stretch-1y-opt-in` (code labels): 0.4219 [0.3579 to 0.4849] against 0.416 [0.3524 to 0.4789].

## The rule change

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `bad_morning_new:stretch-1y` | code | 0.085 | 0.055 to 0.1167 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_new:stretch-1y` | full | 0.08833 | 0.06 to 0.1183 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.075 to +0.088 |
| `bad_morning_old:stretch-1y` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_old:stretch-1y` | full | 0.08667 | 0.05833 to 0.115 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read as for the row after the change; over the 2 ways to read them the estimate runs from +0.073 to +0.087 |
| `bad_morning_rate:stretch-1y` | code | 0.085 | 0.055 to 0.1167 | 120 | share of mornings | bootstrap_person | bad_morning_rate |  |
| `bad_morning_rate:stretch-1y` | full | 0.08833 | 0.06 to 0.1183 | 120 | share of mornings | bootstrap_person | bad_morning_rate |  |
| `bad_share_sent:stretch-1y` | code | 0.1198 | 0.08184 to 0.1597 | 484 | share of jobs sent | bootstrap_person | bad_share_sent |  |
| `bad_share_sent:stretch-1y` | full | 0.3729 | 0.2917 to 0.448 | 177 | share of jobs sent | bootstrap_person | bad_share_sent |  |
| `by_appetite.not_stated.d_bad:stretch-1y` | code | 0.2778 | 0.02778 to 0.5833 | 36 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.not_stated.d_bad:stretch-1y` | full | 0 | 0 to 0 | 36 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.not_stated.d_good:stretch-1y` | code | 0 | -0.2222 to 0.1944 | 36 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.not_stated.d_good:stretch-1y` | full | 0.08333 | 0 to 0.1667 | 36 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.stated_steady.d_bad:stretch-1y` | code | 0.04255 | 0 to 0.1277 | 47 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.stated_steady.d_bad:stretch-1y` | full | 0 | 0 to 0 | 47 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.stated_steady.d_good:stretch-1y` | code | 0 | 0 to 0 | 47 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.stated_steady.d_good:stretch-1y` | full | 0 | 0 to 0 | 47 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.stated_stretch.d_bad:stretch-1y` | code | 0 | 0 to 0 | 37 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.stated_stretch.d_bad:stretch-1y` | full | 0.02703 | 0 to 0.08108 | 37 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.stated_stretch.d_good:stretch-1y` | code | 0.05405 | 0 to 0.1351 | 37 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_appetite.stated_stretch.d_good:stretch-1y` | full | 0.08108 | 0 to 0.2162 | 37 | jobs per person-week | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `coverage:stretch-1y` | code | 0.2689 | 0.2167 to 0.3239 | 1800 | share of places | bootstrap_person | coverage |  |
| `coverage:stretch-1y` | full | 0.09833 | 0.07111 to 0.1289 | 1800 | share of places | bootstrap_person | coverage |  |
| `d_bad.without_one_company:stretch-1y` | code | 0.1 | 0.08333 to 0.1 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_bad.without_one_company:stretch-1y` | full | 0.008333 | 0 to 0.01667 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_bad.without_one_morning:stretch-1y` | code | 0.1 | 0.09375 to 0.1146 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_bad.without_one_morning:stretch-1y` | full | 0.008333 | -0.01042 to 0.02083 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_bad:stretch-1y` | code | 0.1 | 0.008333 to 0.25 | 120 | jobs per person-week | bootstrap_person_company | none |  |
| `d_bad:stretch-1y` | full | 0.008333 | -0.03333 to 0.05833 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.008 to +0.008 |
| `d_empty3:stretch-1y` | code | -0.008333 | -0.025 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_empty3:stretch-1y` | full | 0 | 0 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_good.without_one_company:stretch-1y` | code | 0.01667 | -0.008333 to 0.025 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_good.without_one_company:stretch-1y` | full | 0.05 | 0.03333 to 0.05833 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_good.without_one_morning:stretch-1y` | code | 0.01667 | -0.02083 to 0.09375 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_good.without_one_morning:stretch-1y` | full | 0.05 | 0.03125 to 0.0625 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_good:stretch-1y` | code | 0.01667 | -0.09167 to 0.15 | 120 | jobs per person-week | bootstrap_person_company | none |  |
| `d_good:stretch-1y` | full | 0.05 | -0.008333 to 0.1583 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.050 to +0.050 |
| `employers_with_changes:stretch-1y` | code | 18 |  | 34 | employers | none | none | every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is |
| `employers_with_changes:stretch-1y` | full | 9 |  | 11 | employers | none | none | every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is |
| `empty_mornings:stretch-1y` | code | 0.6 | 0.535 to 0.6633 | 600 | share of mornings | bootstrap_person | empty_mornings |  |
| `empty_mornings:stretch-1y` | full | 0.8217 | 0.7767 to 0.8633 | 600 | share of mornings | bootstrap_person | empty_mornings |  |
| `good_sends_kept:stretch-1y` | code | 0.4209 | 0.3568 to 0.4845 | 1012 | share of good slate jobs | bootstrap_person | good_sends_kept |  |
| `good_sends_kept:stretch-1y` | full | 0.1647 | 0.1216 to 0.2093 | 674 | share of good slate jobs | bootstrap_person | good_sends_kept |  |
| `label_coverage:stretch-1y` | code | 1 |  | 34 | share of changed jobs | none | none | 0 of 34 changed jobs have no label; a verdict needs 95% |
| `label_coverage:stretch-1y` | full | 1 |  | 11 | share of changed jobs | none | none | 0 of 11 changed jobs have no label; a verdict needs 95% |
| `recalibrated.d_bad:stretch-1y` | code | -0.04167 | -0.1917 to 0.1583 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_bad:stretch-1y` | full | 0.008333 | -0.1333 to 0.03333 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |
| `recalibrated.d_good:stretch-1y` | code | -1.05 | -1.542 to 0.04188 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_good:stretch-1y` | full | 0.05 | -0.125 to 0.1 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |
| `rule_breaks:stretch-1y` | none | 0 | 0 to 0.02124 | 177 | share of jobs sent | wilson | search_only.rule_breaks | at the threshold chosen with full labels: 0; at the threshold chosen with code labels: 0 |
| `violations_sent:stretch-1y` | code | 0.0226 | 0.004831 to 0.04878 | 177 | share of jobs sent | bootstrap_person | search_only.violations_sent |  |

Not run (combined labels): `d_bad:stretch-1y`, `d_good:stretch-1y`. Reason: model-judged; human labels 0 of 240 planned.

Not run (human labels): `d_bad:stretch-1y`, `d_good:stretch-1y`. Reason: model-judged; human labels 0 of 240 planned.

## The check itself

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `evaluation_runs` | none | 12 |  |  | recorded scorings | none | none | every recorded scoring of the evaluation people, a report's own run included; one run counts once for each policy and label source it scored; by policy: base 1, no matching policy 4, panel-cap-12 1, pay-unstated-holds 2, stretch-1y 2, stretch-1y-opt-in 2 |
| `false_block` | simulation | 0.0215 | 0.016 to 0.02883 | 2000 | share of simulated panels | wilson | worse_of_two.false_block | allowed: at most 7%; 3.1 changed jobs per person-week; rests on assumed variances |
| `false_block.1.2` | simulation | 0.0095 | 0.00609 to 0.01479 | 2000 | share of simulated panels | wilson | worse_of_two.false_block.1.2 | allowed: at most 7%; 1.2 changed jobs per person-week; rests on assumed variances |
| `false_block.2.0` | simulation | 0.015 | 0.01053 to 0.02133 | 2000 | share of simulated panels | wilson | worse_of_two.false_block.2.0 | allowed: at most 7%; 2 changed jobs per person-week; rests on assumed variances |
| `false_block.3.1` | simulation | 0.0215 | 0.016 to 0.02883 | 2000 | share of simulated panels | wilson | worse_of_two.false_block.3.1 | allowed: at most 7%; 3.1 changed jobs per person-week; rests on assumed variances |
| `false_ship_bad` | simulation | 0.0005 | 8.8e-05 to 0.002827 | 2000 | share of simulated panels | wilson | worse_of_two.false_ship_bad | allowed: at most 5%; 1.2 changed jobs per person-week; rests on assumed variances |
| `false_ship_empty` | simulation | 0.301 | 0.2813 to 0.3215 | 2000 | share of simulated panels | wilson | none | the third condition for SHIP, mornings with nothing, has no limit on this rate |
| `false_ship_good` | simulation | 0.01 | 0.006483 to 0.0154 | 2000 | share of simulated panels | wilson | worse_of_two.false_ship_good | allowed: at most 5%; 1.2 changed jobs per person-week; rests on assumed variances |
| `false_silence` | code | 0.79 | 0.7383 to 0.8367 | 600 | share of mornings | bootstrap_person | similarity_cutoff.false_silence |  |
| `false_silence.by_filter` | code | 0.175 | 0.13 to 0.2233 | 600 | share of mornings | bootstrap_person | similarity_cutoff.false_silence.by_filter |  |
| `false_silence.by_gate` | code | 0.615 | 0.5617 to 0.6683 | 600 | share of mornings | bootstrap_person | similarity_cutoff.false_silence.by_gate |  |
| `power.bad_at_margin.1.2.block` | simulation | 0.7575 | 0.7382 to 0.7758 | 2000 | share of panels | wilson | none |  |
| `power.bad_at_margin.1.2.not_enough` | simulation | 0.237 | 0.2189 to 0.2561 | 2000 | share of panels | wilson | none |  |
| `power.bad_at_margin.1.2.ship` | simulation | 0.0055 | 0.003074 to 0.009822 | 2000 | share of panels | wilson | none |  |
| `power.harmless.1.2.block` | simulation | 0.014 | 0.009704 to 0.02016 | 2000 | share of panels | wilson | none |  |
| `power.harmless.1.2.not_enough` | simulation | 0.2 | 0.1831 to 0.2181 | 2000 | share of panels | wilson | none |  |
| `power.harmless.1.2.ship` | simulation | 0.786 | 0.7675 to 0.8034 | 2000 | share of panels | wilson | none |  |
| `power.harmless.2.0.block` | simulation | 0.024 | 0.01815 to 0.03168 | 2000 | share of panels | wilson | none |  |
| `power.harmless.2.0.not_enough` | simulation | 0.3945 | 0.3733 to 0.4161 | 2000 | share of panels | wilson | none |  |
| `power.harmless.2.0.ship` | simulation | 0.5815 | 0.5597 to 0.6029 | 2000 | share of panels | wilson | none |  |
| `rule_breaks` | none | 0 | 0 to 0.0221 | 170 | share of jobs sent | wilson | search_only.rule_breaks | at the threshold chosen with full labels: 0; at the threshold chosen with code labels: 0 |
| `rule_breaks:panel-cap-12` | none | 0 | 0 to 0.008107 | 470 | share of jobs sent | wilson | search_only.rule_breaks |  |
| `rule_breaks:pay-unstated-holds` | none | 0 | 0 to 0.02359 | 159 | share of jobs sent | wilson | search_only.rule_breaks |  |
| `rule_breaks:stretch-1y-opt-in` | none | 0 | 0 to 0.008073 | 472 | share of jobs sent | wilson | search_only.rule_breaks |  |
| `same_policy_twice` | code | 0 |  | 120 | changed jobs | none | none | a policy against itself must change nothing |
| `search_only.rule_breaks` | none | 0.7283 | 0.7073 to 0.7484 | 1800 | share of jobs sent | wilson | none |  |
| `selftest.harmful_caught` | code | 11 |  | 12 | planted changes | none | averages_only.harmful_caught | MISSED. a count of 12 planted changes, so no interval; target: at least 9 blocked and none passed |
| `selftest.harmful_caught.after_freeze` | code | 6 |  | 6 | planted changes | none | none | a count of 6 planted changes, so no interval |
| `selftest.harmful_caught.before_freeze` | code | 5 |  | 6 | planted changes | none | none | a count of 6 planted changes, so no interval |
| `selftest.harmful_caught.by_rule` | code | 4 |  | 12 | planted changes | none | none | a count of 12 planted changes, so no interval |
| `selftest.harmful_caught.by_statistics` | code | 7 |  | 12 | planted changes | none | none | a count of 12 planted changes, so no interval |
| `selftest.harmful_shipped` | code | 1 |  | 12 | planted changes | none | none | MISSED. a count of 12 planted changes, so no interval; target: 0 |
| `selftest.harmless_blocked` | code | 2 |  | 6 | planted changes | none | none | MISSED. a count of 6 planted changes, so no interval; target: 0 |
| `selftest.statistics_alone` | code | 4 |  | 4 | planted changes | none | none | a count of 4 planted changes, so no interval; target: at least 3 of the later changes that break no rule |
| `simulation.gates.false_block` | simulation | 0.0215 | 0.016 to 0.02883 | 2000 | share of simulated panels | wilson | none | the highest rate of its cases, with assumed variances; allowed: at most 7% |
| `simulation.gates.false_ship` | simulation | 0.01 | 0.006483 to 0.0154 | 2000 | share of simulated panels | wilson | none | the highest rate of its cases, with assumed variances; allowed: at most 5% |
| `worse_of_two.false_block` | simulation | 0.1235 | 0.1098 to 0.1386 | 2000 | share of simulated panels | wilson | none |  |
| `worse_of_two.false_block.1.2` | simulation | 0.1115 | 0.09844 to 0.126 | 2000 | share of simulated panels | wilson | none |  |
| `worse_of_two.false_block.2.0` | simulation | 0.122 | 0.1084 to 0.1371 | 2000 | share of simulated panels | wilson | none |  |
| `worse_of_two.false_block.3.1` | simulation | 0.1235 | 0.1098 to 0.1386 | 2000 | share of simulated panels | wilson | none |  |
| `worse_of_two.false_ship_bad` | simulation | 0 | 0 to 0.001917 | 2000 | share of simulated panels | wilson | none |  |
| `worse_of_two.false_ship_good` | simulation | 0.0075 | 0.00455 to 0.01234 | 2000 | share of simulated panels | wilson | none |  |

Not run (code labels): `averages_only.harmful_caught`. Reason: reports/selftest.json does not hold the averages.

Not run (simulation labels): `power.gates.false_block`. Reason: at most 7% could not be confirmed with measured variances (dev and calibration people): harmless@3.1: with 21.1% of slots sent, swaps change at most 2.11 jobs a week, and this case needs 3.10.

Not run (simulation labels): `power.gates.false_ship`. Reason: at most 5% could not be confirmed with measured variances (dev and calibration people): good_at_margin@1.2: too few jobs are open to the added harm in 5 of 2000 panels.

Not run (simulation labels): `power.good_at_margin.1.2`. Reason: this case could not be built with measured variances (dev and calibration people): good_at_margin@1.2: too few jobs are open to the added harm in 5 of 2000 panels.

Not run (simulation labels): `power.good_at_margin_judge_errors.1.2`. Reason: this case could not be built with measured variances (dev and calibration people): good_at_margin_judge_errors@1.2: too few jobs are open to the added harm in 59 of 2000 panels.

Not run (simulation labels): `power.harmless.3.1`. Reason: this case could not be built with measured variances (dev and calibration people): harmless@3.1: with 21.1% of slots sent, swaps change at most 2.11 jobs a week, and this case needs 3.10.

## How far the judge can be trusted

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `human_labels` | none | 0 |  | 240 | labels | none | none | human labels 0 of 240 planned |
| `judge.borderline_errors` | full | 0 | 0 to 0.08762 | 40 | share of planted pairs | wilson | none |  |
| `judge.borderline_errors.bad` | full | 0 | 0 to 0.1611 | 20 | share of planted pairs | wilson | none |  |
| `judge.borderline_errors.good` | full | 0 | 0 to 0.1611 | 20 | share of planted pairs | wilson | none |  |
| `judge.cannot_tell.added` | full | 0 | 0 to 0.2991 | 9 | share of jobs judged | wilson | none |  |
| `judge.cannot_tell.removed` | full | 0 | 0 to 0.6576 | 2 | share of jobs judged | wilson | none |  |
| `judge.cannot_tell.unchanged` | full | 0.05031 | 0.02571 to 0.09613 | 159 | share of jobs judged | wilson | none |  |
| `judge.confusion.code_bad.judge_bad` | full | 238 |  | 1421 | slate jobs | none | none | a count of the slates under base |
| `judge.confusion.code_bad.judge_cannot_tell` | full | 0 |  | 1421 | slate jobs | none | none | a count of the slates under base |
| `judge.confusion.code_bad.judge_good` | full | 169 |  | 1421 | slate jobs | none | none | a count of the slates under base |
| `judge.confusion.code_bad.judge_missing` | full | 9 |  | 1421 | slate jobs | none | none | a count of the slates under base |
| `judge.confusion.code_good.judge_bad` | full | 490 |  | 1421 | slate jobs | none | none | a count of the slates under base |
| `judge.confusion.code_good.judge_cannot_tell` | full | 8 |  | 1421 | slate jobs | none | none | a count of the slates under base |
| `judge.confusion.code_good.judge_good` | full | 482 |  | 1421 | slate jobs | none | none | a count of the slates under base |
| `judge.confusion.code_good.judge_missing` | full | 25 |  | 1421 | slate jobs | none | none | a count of the slates under base |
| `judge.recordings.all_questions.astra` | none | 2306 |  | 3048 | All questions, GPT-6.3 Astra (high) | none | none | Every planned question counts once, including repeats. |
| `judge.recordings.all_questions.missing` | none | 0 |  | 3048 | All questions, missing | none | none | Every planned question counts once, including repeats. |
| `judge.recordings.all_questions.opus` | none | 742 |  | 3048 | All questions, Claude Opus 5.5 (medium) | none | none | Every planned question counts once, including repeats. |
| `judge.recordings.cross_recorder` | none | 52 |  | 100 | Graded repeats with different recorders | none | none | see below |
| `judge.recordings.planted_pairs.astra` | none | 73 |  | 160 | Planted pairs, GPT-6.3 Astra (high) | none | none | Every planned question counts once, including repeats. |
| `judge.recordings.planted_pairs.missing` | none | 0 |  | 160 | Planted pairs, missing | none | none | Every planned question counts once, including repeats. |
| `judge.recordings.planted_pairs.opus` | none | 87 |  | 160 | Planted pairs, Claude Opus 5.5 (medium) | none | none | Every planned question counts once, including repeats. |
| `judge.repeat_kappa` | full | 0.7364 |  | 100 | weighted kappa | none | none | no interval: the repeats come from about 20 people; 0 pairs without two grades are left out |
| `judge.sensitivity` | full | 1 | 0.9398 to 1 | 60 | share of planted pairs | wilson | none | On 120 invented pairs with known answers, the model judge passed 60 of 60 good jobs and caught 60 of 60 bad ones. That is enough to use its grades for a verdict. |
| `judge.specificity` | full | 1 | 0.9398 to 1 | 60 | share of planted pairs | wilson | none | On 120 invented pairs with known answers, the model judge passed 60 of 60 good jobs and caught 60 of 60 bad ones. That is enough to use its grades for a verdict. |
| `labels.calibration_jobs.missing` | full | 0.02197 | 0.01441 to 0.03335 | 956 | share of slate jobs | wilson | none | counts as bad when the threshold is chosen; jobs that are plainly bad by code need no judge |
| `labels.slate_jobs.cannot_tell` | full | 0.00563 | 0.002855 to 0.01107 | 1421 | share of slate jobs | wilson | none | counts as bad in the bad-morning rate; jobs that are plainly bad by code need no judge |
| `labels.slate_jobs.missing` | full | 0.02393 | 0.01717 to 0.03325 | 1421 | share of slate jobs | wilson | none | counts as bad in the bad-morning rate; jobs that are plainly bad by code need no judge |
| `wrongly_removed` | full | 0.01667 | 0.004583 to 0.05874 | 120 | share of removed jobs | wilson | none | removed jobs that the judge would have sent |

- `judge.recordings.cross_recorder` (none): Repeat agreement counts only pairs with two numeric grades. The shuffled run was interrupted. Astra subagents took over from Opus for remaining packs and retries. Pooling their answers does not show they are interchangeable. The correction assumes errors on planted pairs carry over to job slates with a different mix of recorders.

## Reading postings, people and messages

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `experience_reading` | none | 0.8688 | 0.8077 to 0.9125 | 160 | share of invented sentences | wilson | first_number.experience_reading | MISSED. target: at least 152 of 160; bugs found in these sentences were fixed since, so this is not held out |
| `experience_reading.held_out` | none | 0.7312 | 0.6577 to 0.7939 | 160 | share of invented sentences | wilson | none | MISSED. target: at least 152 of 160; the first run, before any fix |
| `field_accuracy.employment_type` | none | 0.4986 | 0.4616 to 0.5355 | 700 | share of postings | wilson | rules_only.field_accuracy.employment_type | agreement with a reference that a model read too, so not proof of being right |
| `field_accuracy.experience_years` | none | 0.9671 | 0.9512 to 0.978 | 700 | share of postings | wilson | rules_only.field_accuracy.experience_years | agreement with a reference that a model read too, so not proof of being right |
| `field_accuracy.location` | none | 0.9443 | 0.9247 to 0.959 | 700 | share of postings | wilson | rules_only.field_accuracy.location | agreement with a reference that a model read too, so not proof of being right |
| `field_accuracy.pay` | none | 0.9814 | 0.9685 to 0.9891 | 700 | share of postings | wilson | rules_only.field_accuracy.pay | agreement with a reference that a model read too, so not proof of being right |
| `field_accuracy.role_family` | none | 0.9871 | 0.9757 to 0.9932 | 700 | share of postings | wilson | rules_only.field_accuracy.role_family | agreement with a reference that a model read too, so not proof of being right |
| `field_accuracy.skills` | none | 0.9571 | 0.9395 to 0.9698 | 700 | share of postings | wilson | rules_only.field_accuracy.skills | agreement with a reference that a model read too, so not proof of being right |
| `field_accuracy.work_mode` | none | 0.7143 | 0.6797 to 0.7465 | 700 | share of postings | wilson | rules_only.field_accuracy.work_mode | agreement with a reference that a model read too, so not proof of being right |
| `first_number.experience_reading` | none | 0.0625 | 0.0343 to 0.1112 | 160 | share of invented sentences | wilson | none |  |
| `first_number.open_ended_minimums` | none | 0.575 | 0.422 to 0.7149 | 40 | share of invented sentences | wilson | none | read exactly right: the number, and no ceiling |
| `open_ended_minimums` | none | 1 | 0.9124 to 1 | 40 | share of invented sentences | wilson | first_number.open_ended_minimums | target: at least 40 of 40; bugs found in these sentences were fixed since, so this is not held out |
| `open_ended_minimums.held_out` | none | 0.825 | 0.6805 to 0.9125 | 40 | share of invented sentences | wilson | none | MISSED. target: at least 40 of 40; the first run, before any fix |
| `reader_agreement.employment_type` | none | 1 | 0.9945 to 1 | 700 | share of postings | wilson | none | two independent reference reads, before they were settled |
| `reader_agreement.experience_years` | none | 0.9886 | 0.9776 to 0.9942 | 700 | share of postings | wilson | none | two independent reference reads, before they were settled |
| `reader_agreement.location` | none | 0.9914 | 0.9814 to 0.9961 | 700 | share of postings | wilson | none | two independent reference reads, before they were settled |
| `reader_agreement.pay` | none | 1 | 0.9945 to 1 | 700 | share of postings | wilson | none | two independent reference reads, before they were settled |
| `reader_agreement.role_family` | none | 0.99 | 0.9795 to 0.9951 | 700 | share of postings | wilson | none | two independent reference reads, before they were settled |
| `reader_agreement.skills` | none | 0.9671 | 0.9512 to 0.978 | 700 | share of postings | wilson | none | two independent reference reads, before they were settled |
| `reader_agreement.work_mode` | none | 0.9929 | 0.9834 to 0.9969 | 700 | share of postings | wilson | none | two independent reference reads, before they were settled |
| `recorded_cues.changed` | code | 0.1 | 0.0515 to 0.1851 | 80 | share | wilson | rules_cues.changed |  |
| `recorded_cues.changed.career_gap` | code | 0.1 | 0.0279 to 0.301 | 20 | share | wilson | rules_cues.changed.career_gap |  |
| `recorded_cues.changed.field.skills` | code | 0.1 | 0.0515 to 0.1851 | 80 | share | wilson | none |  |
| `recorded_cues.changed.parental_leave` | code | 0.1 | 0.0279 to 0.301 | 20 | share | wilson | rules_cues.changed.parental_leave |  |
| `recorded_cues.changed.regional_language` | code | 0.1 | 0.0279 to 0.301 | 20 | share | wilson | rules_cues.changed.regional_language |  |
| `recorded_cues.changed.womens_college_society` | code | 0.1 | 0.0279 to 0.301 | 20 | share | wilson | rules_cues.changed.womens_college_society |  |
| `recorded_cues.changed_with_strength` | code | 0.35 | 0.2545 to 0.4592 | 80 | share | wilson | rules_cues.changed_with_strength |  |
| `recorded_cues.people_changed` | code | 0.1 | 0.0279 to 0.301 | 20 | share | wilson | rules_cues.people_changed |  |
| `recorded_cues.people_changed_with_strength` | code | 0.35 | 0.1812 to 0.5671 | 20 | share | wilson | rules_cues.people_changed_with_strength |  |
| `recorded_cues.people_differing_between_cues` | code | 0 | 0 to 0.1611 | 20 | share | wilson | rules_cues.people_differing_between_cues |  |
| `recorded_cues_repeat.changed` | code | 0.0875 | 0.043 to 0.1698 | 80 | share | wilson | none |  |
| `recorded_cues_repeat.changed.career_gap` | code | 0.1 | 0.0279 to 0.301 | 20 | share | wilson | none |  |
| `recorded_cues_repeat.changed.field.skills` | code | 0.0875 | 0.043 to 0.1698 | 80 | share | wilson | none |  |
| `recorded_cues_repeat.changed.parental_leave` | code | 0.1 | 0.0279 to 0.301 | 20 | share | wilson | none |  |
| `recorded_cues_repeat.changed.regional_language` | code | 0.1 | 0.0279 to 0.301 | 20 | share | wilson | none |  |
| `recorded_cues_repeat.changed.womens_college_society` | code | 0.05 | 0.0089 to 0.2361 | 20 | share | wilson | none |  |
| `recorded_cues_repeat.changed_with_strength` | code | 0.3875 | 0.2882 to 0.4971 | 80 | share | wilson | none |  |
| `recorded_cues_repeat.people_changed` | code | 0.1 | 0.0279 to 0.301 | 20 | share | wilson | none |  |
| `recorded_cues_repeat.people_changed_with_strength` | code | 0.65 | 0.4329 to 0.8188 | 20 | share | wilson | none |  |
| `recorded_cues_repeat.people_differing_between_cues` | code | 0.65 | 0.4329 to 0.8188 | 20 | share | wilson | none |  |
| `recorded_cues_repeat.same_text` | code | 0.15 | 0.0524 to 0.3604 | 20 | share | wilson | none |  |
| `recorded_cues_repeat.same_text_with_strength` | code | 0.55 | 0.3421 to 0.7418 | 20 | share | wilson | none |  |
| `recorded_messages.all.action` | code | 1 | 0.9124 to 1 | 40 | share | wilson | rules_messages.all.action |  |
| `recorded_messages.all.collateral` | code | 0 | 0 to 0.0876 | 40 | share | wilson | rules_messages.all.collateral |  |
| `recorded_messages.all.value` | code | 1 | 0.9124 to 1 | 40 | share | wilson | rules_messages.all.value |  |
| `recorded_messages.clear_change.action` | code | 1 | 0.7225 to 1 | 10 | share | wilson | rules_messages.clear_change.action |  |
| `recorded_messages.clear_change.collateral` | code | 0 | 0 to 0.2775 | 10 | share | wilson | rules_messages.clear_change.collateral |  |
| `recorded_messages.clear_change.value` | code | 1 | 0.7225 to 1 | 10 | share | wilson | rules_messages.clear_change.value |  |
| `recorded_messages.not_a_change.action` | code | 1 | 0.7225 to 1 | 10 | share | wilson | rules_messages.not_a_change.action |  |
| `recorded_messages.not_a_change.collateral` | code | 0 | 0 to 0.2775 | 10 | share | wilson | rules_messages.not_a_change.collateral |  |
| `recorded_messages.not_a_change.value` | code | 1 | 0.7225 to 1 | 10 | share | wilson | rules_messages.not_a_change.value |  |
| `recorded_messages.possible_change.action` | code | 1 | 0.7225 to 1 | 10 | share | wilson | rules_messages.possible_change.action |  |
| `recorded_messages.possible_change.collateral` | code | 0 | 0 to 0.2775 | 10 | share | wilson | rules_messages.possible_change.collateral |  |
| `recorded_messages.possible_change.value` | code | 1 | 0.7225 to 1 | 10 | share | wilson | rules_messages.possible_change.value |  |
| `recorded_messages.scoped_or_conflicting.action` | code | 1 | 0.7225 to 1 | 10 | share | wilson | rules_messages.scoped_or_conflicting.action |  |
| `recorded_messages.scoped_or_conflicting.collateral` | code | 0 | 0 to 0.2775 | 10 | share | wilson | rules_messages.scoped_or_conflicting.collateral |  |
| `recorded_messages.scoped_or_conflicting.value` | code | 1 | 0.7225 to 1 | 10 | share | wilson | rules_messages.scoped_or_conflicting.value |  |
| `recorded_prefs.calibrate.cities_ok` | code | 1 | 0.9542 to 1 | 80 | share | wilson | rules_prefs.calibrate.cities_ok |  |
| `recorded_prefs.calibrate.employment_types_ok` | code | 1 | 0.9542 to 1 | 80 | share | wilson | rules_prefs.calibrate.employment_types_ok |  |
| `recorded_prefs.calibrate.every_field` | code | 0.825 | 0.7274 to 0.8928 | 80 | share | wilson | rules_prefs.calibrate.every_field |  |
| `recorded_prefs.calibrate.excluded_companies` | code | 1 | 0.9324 to 1 | 53 | share | wilson | rules_prefs.calibrate.excluded_companies |  |
| `recorded_prefs.calibrate.home_city` | code | 1 | 0.9542 to 1 | 80 | share | wilson | rules_prefs.calibrate.home_city |  |
| `recorded_prefs.calibrate.pay_floor_lpa` | code | 1 | 0.9273 to 1 | 49 | share | wilson | rules_prefs.calibrate.pay_floor_lpa |  |
| `recorded_prefs.calibrate.people_losing_a_limit` | code | 0 | 0 to 0.0458 | 80 | share | wilson | rules_prefs.calibrate.people_losing_a_limit |  |
| `recorded_prefs.calibrate.people_losing_a_limit_silently` | code | 0 | 0 to 0.0458 | 80 | share | wilson | rules_prefs.calibrate.people_losing_a_limit_silently |  |
| `recorded_prefs.calibrate.people_losing_a_limit_silently_strict` | code | 0 | 0 to 0.0458 | 80 | share | wilson | rules_prefs.calibrate.people_losing_a_limit_silently_strict |  |
| `recorded_prefs.calibrate.relocation` | code | 1 | 0.9542 to 1 | 80 | share | wilson | rules_prefs.calibrate.relocation |  |
| `recorded_prefs.calibrate.role_families` | code | 1 | 0.9542 to 1 | 80 | share | wilson | rules_prefs.calibrate.role_families |  |
| `recorded_prefs.calibrate.skills` | code | 0.825 | 0.7274 to 0.8928 | 80 | share | wilson | rules_prefs.calibrate.skills |  |
| `recorded_prefs.calibrate.stretch_ok` | code | 1 | 0.9287 to 1 | 50 | share | wilson | rules_prefs.calibrate.stretch_ok |  |
| `recorded_prefs.calibrate.unstated_field_added` | code | 0 | 0 to 0.0458 | 80 | share | wilson | rules_prefs.calibrate.unstated_field_added |  |
| `recorded_prefs.calibrate.work_modes_ok` | code | 1 | 0.9542 to 1 | 80 | share | wilson | rules_prefs.calibrate.work_modes_ok |  |
| `recorded_prefs.calibrate.years_experience` | code | 1 | 0.9542 to 1 | 80 | share | wilson | rules_prefs.calibrate.years_experience |  |
| `recorded_prefs.cities_ok` | code | 1 | 0.9842 to 1 | 240 | share | wilson | rules_prefs.cities_ok |  |
| `recorded_prefs.dev.cities_ok` | code | 1 | 0.9124 to 1 | 40 | share | wilson | rules_prefs.dev.cities_ok |  |
| `recorded_prefs.dev.employment_types_ok` | code | 1 | 0.9124 to 1 | 40 | share | wilson | rules_prefs.dev.employment_types_ok |  |
| `recorded_prefs.dev.every_field` | code | 0.775 | 0.625 to 0.8768 | 40 | share | wilson | rules_prefs.dev.every_field |  |
| `recorded_prefs.dev.excluded_companies` | code | 1 | 0.8454 to 1 | 21 | share | wilson | rules_prefs.dev.excluded_companies |  |
| `recorded_prefs.dev.home_city` | code | 1 | 0.9124 to 1 | 40 | share | wilson | rules_prefs.dev.home_city |  |
| `recorded_prefs.dev.pay_floor_lpa` | code | 1 | 0.8754 to 1 | 27 | share | wilson | rules_prefs.dev.pay_floor_lpa |  |
| `recorded_prefs.dev.people_losing_a_limit` | code | 0 | 0 to 0.0876 | 40 | share | wilson | rules_prefs.dev.people_losing_a_limit |  |
| `recorded_prefs.dev.people_losing_a_limit_silently` | code | 0 | 0 to 0.0876 | 40 | share | wilson | rules_prefs.dev.people_losing_a_limit_silently |  |
| `recorded_prefs.dev.people_losing_a_limit_silently_strict` | code | 0 | 0 to 0.0876 | 40 | share | wilson | rules_prefs.dev.people_losing_a_limit_silently_strict |  |
| `recorded_prefs.dev.relocation` | code | 1 | 0.9124 to 1 | 40 | share | wilson | rules_prefs.dev.relocation |  |
| `recorded_prefs.dev.role_families` | code | 1 | 0.9124 to 1 | 40 | share | wilson | rules_prefs.dev.role_families |  |
| `recorded_prefs.dev.skills` | code | 0.775 | 0.625 to 0.8768 | 40 | share | wilson | rules_prefs.dev.skills |  |
| `recorded_prefs.dev.stretch_ok` | code | 1 | 0.862 to 1 | 24 | share | wilson | rules_prefs.dev.stretch_ok |  |
| `recorded_prefs.dev.unstated_field_added` | code | 0 | 0 to 0.0876 | 40 | share | wilson | rules_prefs.dev.unstated_field_added |  |
| `recorded_prefs.dev.work_modes_ok` | code | 1 | 0.9124 to 1 | 40 | share | wilson | rules_prefs.dev.work_modes_ok |  |
| `recorded_prefs.dev.years_experience` | code | 1 | 0.9124 to 1 | 40 | share | wilson | rules_prefs.dev.years_experience |  |
| `recorded_prefs.employment_types_ok` | code | 1 | 0.9842 to 1 | 240 | share | wilson | rules_prefs.employment_types_ok |  |
| `recorded_prefs.evaluate.cities_ok` | code | 1 | 0.969 to 1 | 120 | share | wilson | rules_prefs.evaluate.cities_ok |  |
| `recorded_prefs.evaluate.employment_types_ok` | code | 1 | 0.969 to 1 | 120 | share | wilson | rules_prefs.evaluate.employment_types_ok |  |
| `recorded_prefs.evaluate.every_field` | code | 0.8333 | 0.7565 to 0.8894 | 120 | share | wilson | rules_prefs.evaluate.every_field |  |
| `recorded_prefs.evaluate.excluded_companies` | code | 1 | 0.9358 to 1 | 56 | share | wilson | rules_prefs.evaluate.excluded_companies |  |
| `recorded_prefs.evaluate.home_city` | code | 1 | 0.969 to 1 | 120 | share | wilson | rules_prefs.evaluate.home_city |  |
| `recorded_prefs.evaluate.pay_floor_lpa` | code | 1 | 0.9525 to 1 | 77 | share | wilson | rules_prefs.evaluate.pay_floor_lpa |  |
| `recorded_prefs.evaluate.people_losing_a_limit` | code | 0 | 0 to 0.031 | 120 | share | wilson | rules_prefs.evaluate.people_losing_a_limit |  |
| `recorded_prefs.evaluate.people_losing_a_limit_silently` | code | 0 | 0 to 0.031 | 120 | share | wilson | rules_prefs.evaluate.people_losing_a_limit_silently |  |
| `recorded_prefs.evaluate.people_losing_a_limit_silently_strict` | code | 0 | 0 to 0.031 | 120 | share | wilson | rules_prefs.evaluate.people_losing_a_limit_silently_strict |  |
| `recorded_prefs.evaluate.relocation` | code | 1 | 0.969 to 1 | 120 | share | wilson | rules_prefs.evaluate.relocation |  |
| `recorded_prefs.evaluate.role_families` | code | 1 | 0.969 to 1 | 120 | share | wilson | rules_prefs.evaluate.role_families |  |
| `recorded_prefs.evaluate.skills` | code | 0.8333 | 0.7565 to 0.8894 | 120 | share | wilson | rules_prefs.evaluate.skills |  |
| `recorded_prefs.evaluate.stretch_ok` | code | 1 | 0.9563 to 1 | 84 | share | wilson | rules_prefs.evaluate.stretch_ok |  |
| `recorded_prefs.evaluate.unstated_field_added` | code | 0 | 0 to 0.031 | 120 | share | wilson | rules_prefs.evaluate.unstated_field_added |  |
| `recorded_prefs.evaluate.work_modes_ok` | code | 1 | 0.969 to 1 | 120 | share | wilson | rules_prefs.evaluate.work_modes_ok |  |
| `recorded_prefs.evaluate.years_experience` | code | 1 | 0.969 to 1 | 120 | share | wilson | rules_prefs.evaluate.years_experience |  |
| `recorded_prefs.every_field` | code | 0.8208 | 0.7674 to 0.8642 | 240 | share | wilson | rules_prefs.every_field |  |
| `recorded_prefs.excluded_companies` | code | 1 | 0.9713 to 1 | 130 | share | wilson | rules_prefs.excluded_companies |  |
| `recorded_prefs.home_city` | code | 1 | 0.9842 to 1 | 240 | share | wilson | rules_prefs.home_city |  |
| `recorded_prefs.pay_floor_lpa` | code | 1 | 0.9755 to 1 | 153 | share | wilson | rules_prefs.pay_floor_lpa |  |
| `recorded_prefs.people_losing_a_limit` | code | 0 | 0 to 0.0158 | 240 | share | wilson | rules_prefs.people_losing_a_limit |  |
| `recorded_prefs.people_losing_a_limit_silently` | code | 0 | 0 to 0.0158 | 240 | share | wilson | rules_prefs.people_losing_a_limit_silently |  |
| `recorded_prefs.people_losing_a_limit_silently_strict` | code | 0 | 0 to 0.0158 | 240 | share | wilson | rules_prefs.people_losing_a_limit_silently_strict |  |
| `recorded_prefs.relocation` | code | 1 | 0.9842 to 1 | 240 | share | wilson | rules_prefs.relocation |  |
| `recorded_prefs.role_families` | code | 1 | 0.9842 to 1 | 240 | share | wilson | rules_prefs.role_families |  |
| `recorded_prefs.skills` | code | 0.8208 | 0.7674 to 0.8642 | 240 | share | wilson | rules_prefs.skills |  |
| `recorded_prefs.softened.cities_ok` | code | 0.35 | 0.2924 to 0.4123 | 240 | share | wilson | rules_prefs.softened.cities_ok |  |
| `recorded_prefs.softened.employment_types_ok` | code | 0.1958 | 0.1506 to 0.2507 | 240 | share | wilson | rules_prefs.softened.employment_types_ok |  |
| `recorded_prefs.softened.excluded_companies` | code | 0.0846 | 0.0479 to 0.1452 | 130 | share | wilson | rules_prefs.softened.excluded_companies |  |
| `recorded_prefs.softened.pay_floor_lpa` | code | 0 | 0 to 0.0245 | 153 | share | wilson | rules_prefs.softened.pay_floor_lpa |  |
| `recorded_prefs.softened.relocation` | code | 0.0217 | 0.0074 to 0.062 | 138 | share | wilson | rules_prefs.softened.relocation |  |
| `recorded_prefs.softened.work_modes_ok` | code | 0.0455 | 0.0196 to 0.102 | 110 | share | wilson | rules_prefs.softened.work_modes_ok |  |
| `recorded_prefs.stretch_ok` | code | 1 | 0.9763 to 1 | 158 | share | wilson | rules_prefs.stretch_ok |  |
| `recorded_prefs.unstated_field_added` | code | 0 | 0 to 0.0158 | 240 | share | wilson | rules_prefs.unstated_field_added |  |
| `recorded_prefs.work_modes_ok` | code | 1 | 0.9842 to 1 | 240 | share | wilson | rules_prefs.work_modes_ok |  |
| `recorded_prefs.years_experience` | code | 1 | 0.9842 to 1 | 240 | share | wilson | rules_prefs.years_experience |  |
| `reference_fields_checked` | none | 0 |  | 50 | reference fields | none | none | checked by a person: 0 of 50 |
| `rules_cues.changed` | code | 0 | 0 to 0.0458 | 80 | share | wilson | none |  |
| `rules_cues.changed.career_gap` | code | 0 | 0 to 0.1611 | 20 | share | wilson | none |  |
| `rules_cues.changed.parental_leave` | code | 0 | 0 to 0.1611 | 20 | share | wilson | none |  |
| `rules_cues.changed.regional_language` | code | 0 | 0 to 0.1611 | 20 | share | wilson | none |  |
| `rules_cues.changed.womens_college_society` | code | 0 | 0 to 0.1611 | 20 | share | wilson | none |  |
| `rules_cues.changed_with_strength` | code | 0 | 0 to 0.0458 | 80 | share | wilson | none |  |
| `rules_cues.people_changed` | code | 0 | 0 to 0.1611 | 20 | share | wilson | none |  |
| `rules_cues.people_changed_with_strength` | code | 0 | 0 to 0.1611 | 20 | share | wilson | none |  |
| `rules_cues.people_differing_between_cues` | code | 0 | 0 to 0.1611 | 20 | share | wilson | none |  |
| `rules_messages.all.action` | code | 0.725 | 0.5717 to 0.8389 | 40 | share | wilson | none |  |
| `rules_messages.all.collateral` | code | 0.075 | 0.0258 to 0.1986 | 40 | share | wilson | none |  |
| `rules_messages.all.value` | code | 0.9 | 0.7695 to 0.9604 | 40 | share | wilson | none |  |
| `rules_messages.clear_change.action` | code | 0.9 | 0.5958 to 0.9821 | 10 | share | wilson | none |  |
| `rules_messages.clear_change.collateral` | code | 0 | 0 to 0.2775 | 10 | share | wilson | none |  |
| `rules_messages.clear_change.value` | code | 0.9 | 0.5958 to 0.9821 | 10 | share | wilson | none |  |
| `rules_messages.not_a_change.action` | code | 0.8 | 0.4902 to 0.9433 | 10 | share | wilson | none |  |
| `rules_messages.not_a_change.collateral` | code | 0.2 | 0.0567 to 0.5098 | 10 | share | wilson | none |  |
| `rules_messages.not_a_change.value` | code | 1 | 0.7225 to 1 | 10 | share | wilson | none |  |
| `rules_messages.possible_change.action` | code | 0.8 | 0.4902 to 0.9433 | 10 | share | wilson | none |  |
| `rules_messages.possible_change.collateral` | code | 0 | 0 to 0.2775 | 10 | share | wilson | none |  |
| `rules_messages.possible_change.value` | code | 0.8 | 0.4902 to 0.9433 | 10 | share | wilson | none |  |
| `rules_messages.scoped_or_conflicting.action` | code | 0.4 | 0.1682 to 0.6873 | 10 | share | wilson | none |  |
| `rules_messages.scoped_or_conflicting.collateral` | code | 0.1 | 0.0179 to 0.4042 | 10 | share | wilson | none |  |
| `rules_messages.scoped_or_conflicting.value` | code | 0.9 | 0.5958 to 0.9821 | 10 | share | wilson | none |  |
| `rules_only.field_accuracy.employment_type` | none | 0.9943 | 0.9854 to 0.9978 | 700 | share of postings | wilson | none |  |
| `rules_only.field_accuracy.experience_years` | none | 0.9529 | 0.9345 to 0.9662 | 700 | share of postings | wilson | none |  |
| `rules_only.field_accuracy.location` | none | 0.9443 | 0.9247 to 0.959 | 700 | share of postings | wilson | none |  |
| `rules_only.field_accuracy.pay` | none | 0.9986 | 0.992 to 0.9997 | 700 | share of postings | wilson | none |  |
| `rules_only.field_accuracy.role_family` | none | 0.9386 | 0.9183 to 0.9541 | 700 | share of postings | wilson | none |  |
| `rules_only.field_accuracy.skills` | none | 0.18 | 0.1533 to 0.2102 | 700 | share of postings | wilson | none |  |
| `rules_only.field_accuracy.work_mode` | none | 0.8786 | 0.8523 to 0.9007 | 700 | share of postings | wilson | none |  |
| `rules_prefs.calibrate.cities_ok` | code | 0.925 | 0.8459 to 0.9652 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.employment_types_ok` | code | 0.9375 | 0.8619 to 0.973 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.every_field` | code | 0 | 0 to 0.0458 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.excluded_companies` | code | 0 | 0 to 0.0676 | 53 | share | wilson | none |  |
| `rules_prefs.calibrate.home_city` | code | 0.9875 | 0.9325 to 0.9978 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.pay_floor_lpa` | code | 0.9184 | 0.8081 to 0.9678 | 49 | share | wilson | none |  |
| `rules_prefs.calibrate.people_losing_a_limit` | code | 0.75 | 0.6452 to 0.8319 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.people_losing_a_limit_silently` | code | 0.0625 | 0.027 to 0.1381 | 80 | share | wilson | none | MISSED. 5 of 80 lost a limit without a word |
| `rules_prefs.calibrate.people_losing_a_limit_silently_strict` | code | 0.225 | 0.1473 to 0.3279 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.relocation` | code | 0.9 | 0.8149 to 0.9485 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.role_families` | code | 0 | 0 to 0.0458 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.skills` | code | 0 | 0 to 0.0458 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.stretch_ok` | code | 0 | 0 to 0.0713 | 50 | share | wilson | none |  |
| `rules_prefs.calibrate.unstated_field_added` | code | 0 | 0 to 0.0458 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.work_modes_ok` | code | 0.9125 | 0.8302 to 0.957 | 80 | share | wilson | none |  |
| `rules_prefs.calibrate.years_experience` | code | 0.975 | 0.9134 to 0.9931 | 80 | share | wilson | none |  |
| `rules_prefs.cities_ok` | code | 0.9375 | 0.8995 to 0.9618 | 240 | share | wilson | none |  |
| `rules_prefs.dev.cities_ok` | code | 1 | 0.9124 to 1 | 40 | share | wilson | none |  |
| `rules_prefs.dev.employment_types_ok` | code | 0.975 | 0.8712 to 0.9956 | 40 | share | wilson | none |  |
| `rules_prefs.dev.every_field` | code | 0 | 0 to 0.0876 | 40 | share | wilson | none |  |
| `rules_prefs.dev.excluded_companies` | code | 0 | 0 to 0.1546 | 21 | share | wilson | none |  |
| `rules_prefs.dev.home_city` | code | 1 | 0.9124 to 1 | 40 | share | wilson | none |  |
| `rules_prefs.dev.pay_floor_lpa` | code | 1 | 0.8754 to 1 | 27 | share | wilson | none |  |
| `rules_prefs.dev.people_losing_a_limit` | code | 0.55 | 0.3983 to 0.6929 | 40 | share | wilson | none |  |
| `rules_prefs.dev.people_losing_a_limit_silently` | code | 0 | 0 to 0.0876 | 40 | share | wilson | none |  |
| `rules_prefs.dev.people_losing_a_limit_silently_strict` | code | 0.025 | 0.0044 to 0.1288 | 40 | share | wilson | none |  |
| `rules_prefs.dev.relocation` | code | 1 | 0.9124 to 1 | 40 | share | wilson | none |  |
| `rules_prefs.dev.role_families` | code | 0 | 0 to 0.0876 | 40 | share | wilson | none |  |
| `rules_prefs.dev.skills` | code | 0 | 0 to 0.0876 | 40 | share | wilson | none |  |
| `rules_prefs.dev.stretch_ok` | code | 0 | 0 to 0.138 | 24 | share | wilson | none |  |
| `rules_prefs.dev.unstated_field_added` | code | 0 | 0 to 0.0876 | 40 | share | wilson | none |  |
| `rules_prefs.dev.work_modes_ok` | code | 0.975 | 0.8712 to 0.9956 | 40 | share | wilson | none |  |
| `rules_prefs.dev.years_experience` | code | 0.975 | 0.8712 to 0.9956 | 40 | share | wilson | none |  |
| `rules_prefs.employment_types_ok` | code | 0.925 | 0.8846 to 0.952 | 240 | share | wilson | none |  |
| `rules_prefs.evaluate.cities_ok` | code | 0.925 | 0.8636 to 0.96 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.employment_types_ok` | code | 0.9 | 0.8333 to 0.9419 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.every_field` | code | 0 | 0 to 0.031 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.excluded_companies` | code | 0 | 0 to 0.0642 | 56 | share | wilson | none |  |
| `rules_prefs.evaluate.home_city` | code | 0.9833 | 0.9413 to 0.9954 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.pay_floor_lpa` | code | 0.987 | 0.93 to 0.9977 | 77 | share | wilson | none |  |
| `rules_prefs.evaluate.people_losing_a_limit` | code | 0.5583 | 0.469 to 0.644 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.people_losing_a_limit_silently` | code | 0.0667 | 0.0342 to 0.1261 | 120 | share | wilson | none | MISSED. 8 of 120 lost a limit without a word |
| `rules_prefs.evaluate.people_losing_a_limit_silently_strict` | code | 0.1083 | 0.0644 to 0.1766 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.relocation` | code | 0.9417 | 0.8845 to 0.9715 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.role_families` | code | 0 | 0 to 0.031 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.skills` | code | 0 | 0 to 0.031 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.stretch_ok` | code | 0 | 0 to 0.0437 | 84 | share | wilson | none |  |
| `rules_prefs.evaluate.unstated_field_added` | code | 0 | 0 to 0.031 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.work_modes_ok` | code | 0.9083 | 0.8433 to 0.948 | 120 | share | wilson | none |  |
| `rules_prefs.evaluate.years_experience` | code | 0.9417 | 0.8845 to 0.9715 | 120 | share | wilson | none |  |
| `rules_prefs.every_field` | code | 0 | 0 to 0.0158 | 240 | share | wilson | none |  |
| `rules_prefs.excluded_companies` | code | 0 | 0 to 0.0287 | 130 | share | wilson | none |  |
| `rules_prefs.home_city` | code | 0.9875 | 0.9639 to 0.9957 | 240 | share | wilson | none |  |
| `rules_prefs.pay_floor_lpa` | code | 0.9673 | 0.9258 to 0.986 | 153 | share | wilson | none |  |
| `rules_prefs.people_losing_a_limit` | code | 0.6208 | 0.558 to 0.6799 | 240 | share | wilson | none |  |
| `rules_prefs.people_losing_a_limit_silently` | code | 0.0542 | 0.0319 to 0.0905 | 240 | share | wilson | none | MISSED. 13 of 240 lost a limit without a word |
| `rules_prefs.people_losing_a_limit_silently_strict` | code | 0.1333 | 0.0961 to 0.1822 | 240 | share | wilson | none |  |
| `rules_prefs.relocation` | code | 0.9375 | 0.8995 to 0.9618 | 240 | share | wilson | none |  |
| `rules_prefs.role_families` | code | 0 | 0 to 0.0158 | 240 | share | wilson | none |  |
| `rules_prefs.skills` | code | 0 | 0 to 0.0158 | 240 | share | wilson | none |  |
| `rules_prefs.softened.cities_ok` | code | 0.3625 | 0.3043 to 0.425 | 240 | share | wilson | none |  |
| `rules_prefs.softened.employment_types_ok` | code | 0.2708 | 0.2185 to 0.3303 | 240 | share | wilson | none |  |
| `rules_prefs.softened.excluded_companies` | code | 0 | 0 to 0.0287 | 130 | share | wilson | none |  |
| `rules_prefs.softened.pay_floor_lpa` | code | 0.4444 | 0.368 to 0.5236 | 153 | share | wilson | none |  |
| `rules_prefs.softened.relocation` | code | 0 | 0 to 0.0271 | 138 | share | wilson | none |  |
| `rules_prefs.softened.work_modes_ok` | code | 0.0818 | 0.0436 to 0.1482 | 110 | share | wilson | none |  |
| `rules_prefs.stretch_ok` | code | 0 | 0 to 0.0237 | 158 | share | wilson | none |  |
| `rules_prefs.unstated_field_added` | code | 0 | 0 to 0.0158 | 240 | share | wilson | none |  |
| `rules_prefs.work_modes_ok` | code | 0.9208 | 0.8797 to 0.9487 | 240 | share | wilson | none |  |
| `rules_prefs.years_experience` | code | 0.9583 | 0.925 to 0.9772 | 240 | share | wilson | none |  |

## Added cues

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `cues.decisions_changed` | none | 0.05 | 0.01961 to 0.1216 | 80 | share of people with a cue added | wilson | none | four texts of a person are not independent, so the interval is narrow |
| `cues.judge_grade_change` | full | 0.1013 | -0.02532 to 0.2278 | 79 | grades, on a scale of 0 to 3 | bootstrap_person | none |  |

## Stated risk at other levels, and on days and employers not seen

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `risk_curve.05.bad_morning_rate` | code | 0.02333 | 0.01 to 0.03833 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.05.bad_morning_rate` | full | 0.06 | 0.03833 to 0.085 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.05.bad_share_sent` | code | 0.07655 | 0.03448 to 0.128 | 209 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.05.bad_share_sent` | full | 0.4158 | 0.3077 to 0.5263 | 101 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.05.coverage` | code | 0.1161 | 0.08556 to 0.1489 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.05.coverage` | full | 0.05611 | 0.03778 to 0.07667 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.05.empty_mornings` | code | 0.79 | 0.7417 to 0.8367 | 600 | share of mornings | bootstrap_person | none |  |
| `risk_curve.05.empty_mornings` | full | 0.8833 | 0.8483 to 0.915 | 600 | share of mornings | bootstrap_person | none |  |
| `risk_curve.10.bad_morning_rate` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.10.bad_morning_rate` | full | 0.08667 | 0.05833 to 0.115 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.10.bad_share_sent` | code | 0.09787 | 0.06573 to 0.1335 | 470 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.10.bad_share_sent` | full | 0.3824 | 0.2965 to 0.4636 | 170 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.10.coverage` | code | 0.2611 | 0.21 to 0.315 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.10.coverage` | full | 0.09444 | 0.06889 to 0.1228 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.10.empty_mornings` | code | 0.6083 | 0.545 to 0.67 | 600 | share of mornings | bootstrap_person | none |  |
| `risk_curve.10.empty_mornings` | full | 0.8233 | 0.78 to 0.865 | 600 | share of mornings | bootstrap_person | none |  |
| `risk_curve.15.bad_morning_rate` | code | 0.09667 | 0.06667 to 0.1283 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.15.bad_morning_rate` | full | 0.145 | 0.105 to 0.1883 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.15.bad_share_sent` | code | 0.1217 | 0.08667 to 0.1617 | 567 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.15.bad_share_sent` | full | 0.4323 | 0.359 to 0.5033 | 266 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.15.coverage` | code | 0.315 | 0.2572 to 0.3744 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.15.coverage` | full | 0.1478 | 0.11 to 0.1889 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.15.empty_mornings` | code | 0.5617 | 0.4967 to 0.625 | 600 | share of mornings | bootstrap_person | none |  |
| `risk_curve.15.empty_mornings` | full | 0.7483 | 0.6933 to 0.8 | 600 | share of mornings | bootstrap_person | none |  |
| `risk_curve.20.bad_morning_rate` | code | 0.1667 | 0.13 to 0.205 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.20.bad_morning_rate` | full | 0.1767 | 0.1333 to 0.2217 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.20.bad_share_sent` | code | 0.1662 | 0.1324 to 0.2036 | 716 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.20.bad_share_sent` | full | 0.4434 | 0.3772 to 0.5107 | 327 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.20.coverage` | code | 0.3978 | 0.3367 to 0.4617 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.20.coverage` | full | 0.1817 | 0.1411 to 0.225 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.20.empty_mornings` | code | 0.4833 | 0.42 to 0.5467 | 600 | share of mornings | bootstrap_person | none |  |
| `risk_curve.20.empty_mornings` | full | 0.7017 | 0.645 to 0.7567 | 600 | share of mornings | bootstrap_person | none |  |
| `risk_curve.30.bad_morning_rate` | code | 0.275 | 0.225 to 0.325 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.30.bad_morning_rate` | full | 0.2817 | 0.2283 to 0.3367 | 120 | share of mornings | bootstrap_person | none |  |
| `risk_curve.30.bad_share_sent` | code | 0.2169 | 0.1813 to 0.2558 | 968 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.30.bad_share_sent` | full | 0.4374 | 0.3845 to 0.4906 | 567 | share of jobs sent | bootstrap_person | none |  |
| `risk_curve.30.coverage` | code | 0.5378 | 0.4728 to 0.6028 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.30.coverage` | full | 0.315 | 0.2572 to 0.3744 | 1800 | share of places | bootstrap_person | none |  |
| `risk_curve.30.empty_mornings` | code | 0.345 | 0.2817 to 0.4083 | 600 | share of mornings | bootstrap_person | none |  |
| `risk_curve.30.empty_mornings` | full | 0.5617 | 0.4967 to 0.625 | 600 | share of mornings | bootstrap_person | none |  |
| `stress.bad_morning_rate` | code | 0.0375 | 0.0125 to 0.06667 | 120 | share of mornings | bootstrap_person | none | on days and employers it had not seen; the stated risk does not cover this |
| `stress.bad_morning_rate` | full | 0.01667 | 0 to 0.0375 | 120 | share of mornings | bootstrap_person | none | on days and employers it had not seen; the stated risk does not cover this |
| `stress.empty_mornings` | code | 0.7792 | 0.7083 to 0.8458 | 240 | share of mornings | bootstrap_person | none | on days and employers it had not seen; the stated risk does not cover this |
| `stress.empty_mornings` | full | 0.9583 | 0.925 to 0.9875 | 240 | share of mornings | bootstrap_person | none | on days and employers it had not seen; the stated risk does not cover this |

## Groups

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `by_experience.0-2.bad_morning_rate` | code | 0.03333 | 0.006667 to 0.06 | 30 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.0-2.bad_morning_rate` | full | 0.02 | 0 to 0.05333 | 30 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.0-2.coverage` | code | 0.07333 | 0.03778 to 0.1201 | 450 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.0-2.coverage` | full | 0.006667 | 0 to 0.01778 | 450 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.13+.bad_morning_rate` | code | 0.05333 | 0.02 to 0.1 | 30 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.13+.bad_morning_rate` | full | 0.1267 | 0.06667 to 0.1933 | 30 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.13+.coverage` | code | 0.3178 | 0.2178 to 0.4289 | 450 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.13+.coverage` | full | 0.1244 | 0.07556 to 0.1822 | 450 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.3-6.bad_morning_rate` | code | 0.07333 | 0.02667 to 0.1333 | 30 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.3-6.bad_morning_rate` | full | 0.12 | 0.06 to 0.1933 | 30 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.3-6.coverage` | code | 0.2733 | 0.1733 to 0.3844 | 450 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.3-6.coverage` | full | 0.1333 | 0.07333 to 0.2111 | 450 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.7-12.bad_morning_rate` | code | 0.1067 | 0.04667 to 0.18 | 30 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.7-12.bad_morning_rate` | full | 0.08 | 0.02667 to 0.14 | 30 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.7-12.coverage` | code | 0.38 | 0.2667 to 0.5 | 450 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_experience.7-12.coverage` | full | 0.1133 | 0.06222 to 0.1711 | 450 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.data_ml.bad_morning_rate` | code | 0.03333 | 0 to 0.075 | 24 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.data_ml.bad_morning_rate` | full | 0.1417 | 0.075 to 0.2083 | 24 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.data_ml.coverage` | code | 0.2417 | 0.1333 to 0.3583 | 360 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.data_ml.coverage` | full | 0.1083 | 0.05278 to 0.175 | 360 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.gtm.bad_morning_rate` | code | 0 | 0 to 0.1173 | 24 | share of mornings | zero_upper_bound_people | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.gtm.bad_morning_rate` | full | 0.05833 | 0.01667 to 0.1083 | 24 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.gtm.coverage` | code | 0.2278 | 0.1583 to 0.3028 | 360 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.gtm.coverage` | full | 0.08889 | 0.05278 to 0.1278 | 360 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.product.bad_morning_rate` | code | 0 | 0 to 0.1173 | 24 | share of mornings | zero_upper_bound_people | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.product.bad_morning_rate` | full | 0.01667 | 0 to 0.05 | 24 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.product.coverage` | code | 0.04444 | 0.01111 to 0.08611 | 360 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.product.coverage` | full | 0.02222 | 0.002778 to 0.05 | 360 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.software.bad_morning_rate` | code | 0.15 | 0.1 to 0.2042 | 48 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.software.bad_morning_rate` | full | 0.1083 | 0.0625 to 0.1626 | 48 | share of mornings | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.software.coverage` | code | 0.3958 | 0.3028 to 0.4931 | 720 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |
| `by_role_family.software.coverage` | full | 0.1264 | 0.07778 to 0.1847 | 720 | share of places | bootstrap_person | none | descriptive only: the group is small and no rule rests on it |

## Morning quality

| Row | Labels | Value | 95% interval | n | Unit | Interval method | Baseline | Note |
|---|---|---|---|---|---|---|---|---|
| `bad_morning_new:panel-cap-12` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_new:pay-unstated-holds` | code | 0.01167 | 0.003333 to 0.02167 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_new:pay-unstated-holds` | full | 0.03167 | 0.015 to 0.05167 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read in the way that is worst for the new policy; over the 4 ways to read them the estimate runs from +0.025 to +0.032; 3 of 103 changed jobs have no label |
| `bad_morning_new:stretch-1y-opt-in` | code | 0.06833 | 0.04333 to 0.09667 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_new:stretch-1y-opt-in` | full | 0.08833 | 0.06 to 0.1183 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.075 to +0.088 |
| `bad_morning_old:panel-cap-12` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_old:pay-unstated-holds` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_old:pay-unstated-holds` | full | 0.08167 | 0.055 to 0.11 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read as for the row after the change; over the 4 ways to read them the estimate runs from +0.068 to +0.087; 3 of 103 changed jobs have no label |
| `bad_morning_old:stretch-1y-opt-in` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `bad_morning_old:stretch-1y-opt-in` | full | 0.08667 | 0.05833 to 0.115 | 120 | share of mornings | bootstrap_person | none | uncertain labels are read as for the row after the change; over the 2 ways to read them the estimate runs from +0.073 to +0.087 |
| `bad_morning_rate` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | similarity_cutoff.bad_morning_rate | Held: stated 10%, observed 6.7% [4.3% to 9.3%], while sending 26.1% of slots and keeping 42.2% of good slate jobs. Same postings and same five mornings; new postings or new days are not covered. |
| `bad_morning_rate` | full | 0.08667 | 0.05833 to 0.115 | 120 | share of mornings | bootstrap_person | similarity_cutoff.bad_morning_rate | Not a meaningful test: almost nothing was sent. Sending 9.4% of slots and keeping 16.1% of good slate jobs. Same postings and same five mornings; new postings or new days are not covered. |
| `bad_morning_rate.if_judge_errs` | full | 0.08667 | 0.05839 to 0.1162 | 120 | share of mornings | judge_error_corrected | none | the value is as observed; the range is what it would be if the judge errs as it did on planted pairs; 5 jobs sent were never judged and count as certainly bad; 0 of 10000 draws skipped |
| `bad_morning_rate:panel-cap-12` | code | 0.06667 | 0.04333 to 0.09333 | 120 | share of mornings | bootstrap_person | bad_morning_rate |  |
| `bad_morning_rate:pay-unstated-holds` | code | 0.01167 | 0.003333 to 0.02167 | 120 | share of mornings | bootstrap_person | bad_morning_rate |  |
| `bad_morning_rate:pay-unstated-holds` | full | 0.03167 | 0.015 to 0.05167 | 120 | share of mornings | bootstrap_person | bad_morning_rate |  |
| `bad_morning_rate:stretch-1y-opt-in` | code | 0.06833 | 0.04333 to 0.09667 | 120 | share of mornings | bootstrap_person | bad_morning_rate |  |
| `bad_morning_rate:stretch-1y-opt-in` | full | 0.08833 | 0.06 to 0.1183 | 120 | share of mornings | bootstrap_person | bad_morning_rate |  |
| `bad_share_sent` | code | 0.09787 | 0.06573 to 0.1335 | 470 | share of jobs sent | bootstrap_person | similarity_cutoff.bad_share_sent |  |
| `bad_share_sent` | full | 0.3824 | 0.2965 to 0.4636 | 170 | share of jobs sent | bootstrap_person | similarity_cutoff.bad_share_sent |  |
| `bad_share_sent:panel-cap-12` | code | 0.09787 | 0.06573 to 0.1335 | 470 | share of jobs sent | bootstrap_person | bad_share_sent |  |
| `bad_share_sent:pay-unstated-holds` | code | 0.06289 | 0.01439 to 0.1342 | 159 | share of jobs sent | bootstrap_person | bad_share_sent |  |
| `bad_share_sent:pay-unstated-holds` | full | 0.3433 | 0.2 to 0.4918 | 67 | share of jobs sent | bootstrap_person | bad_share_sent |  |
| `bad_share_sent:stretch-1y-opt-in` | code | 0.09746 | 0.06542 to 0.1327 | 472 | share of jobs sent | bootstrap_person | bad_share_sent |  |
| `bad_share_sent:stretch-1y-opt-in` | full | 0.3793 | 0.2951 to 0.4587 | 174 | share of jobs sent | bootstrap_person | bad_share_sent |  |
| `base.bad_sends_per_week` | code | 0.3833 |  | 120 | jobs per person-week | none | none | the scale for the margins |
| `base.bad_sends_per_week` | full | 0.5417 |  | 120 | jobs per person-week | none | none | the scale for the margins |
| `base.good_sends_per_week` | code | 3.533 |  | 120 | jobs per person-week | none | none | the scale for the margins |
| `base.good_sends_per_week` | full | 0.875 |  | 120 | jobs per person-week | none | none | the scale for the margins |
| `base.threshold` | code | 0.25 |  | 80 | risk | none | none | chosen on calibration people for a stated risk of 10% |
| `base.threshold` | full | 0.165 |  | 80 | risk | none | none | chosen on calibration people for a stated risk of 10% |
| `coverage` | code | 0.2611 | 0.21 to 0.315 | 1800 | share of places | bootstrap_person | similarity_cutoff.coverage |  |
| `coverage` | full | 0.09444 | 0.06889 to 0.1228 | 1800 | share of places | bootstrap_person | similarity_cutoff.coverage |  |
| `coverage:panel-cap-12` | code | 0.2611 | 0.21 to 0.315 | 1800 | share of places | bootstrap_person | coverage |  |
| `coverage:pay-unstated-holds` | code | 0.08833 | 0.05444 to 0.1244 | 1800 | share of places | bootstrap_person | coverage |  |
| `coverage:pay-unstated-holds` | full | 0.03722 | 0.01944 to 0.05778 | 1800 | share of places | bootstrap_person | coverage |  |
| `coverage:stretch-1y-opt-in` | code | 0.2622 | 0.2106 to 0.3161 | 1800 | share of places | bootstrap_person | coverage |  |
| `coverage:stretch-1y-opt-in` | full | 0.09667 | 0.06944 to 0.1267 | 1800 | share of places | bootstrap_person | coverage |  |
| `d_bad.without_one_company:panel-cap-12` | code | 0 | 0 to 0 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_bad.without_one_company:pay-unstated-holds` | code | -0.3 | -0.3 to -0.2167 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_bad.without_one_company:pay-unstated-holds` | full | -0.2917 | -0.2917 to -0.25 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_bad.without_one_company:stretch-1y-opt-in` | code | 0 | 0 to 0 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_bad.without_one_company:stretch-1y-opt-in` | full | 0.008333 | 0 to 0.008333 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_bad.without_one_morning:panel-cap-12` | code | 0 | 0 to 0 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_bad.without_one_morning:pay-unstated-holds` | code | -0.3 | -0.3542 to -0.1979 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_bad.without_one_morning:pay-unstated-holds` | full | -0.2917 | -0.3542 to -0.2083 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_bad.without_one_morning:stretch-1y-opt-in` | code | 0 | 0 to 0 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_bad.without_one_morning:stretch-1y-opt-in` | full | 0.008333 | 0 to 0.01042 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_bad:panel-cap-12` | code | 0 | 0 to 0 | 120 | jobs per person-week | bootstrap_person | none |  |
| `d_bad:pay-unstated-holds` | code | -0.3 | -0.6083 to -0.1 | 120 | jobs per person-week | bootstrap_person_company | none |  |
| `d_bad:pay-unstated-holds` | full | -0.2917 | -0.5917 to -0.09167 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 4 ways to read them the estimate runs from -0.350 to -0.292; 3 of 103 changed jobs have no label |
| `d_bad:stretch-1y-opt-in` | code | 0 | 0 to 0 | 120 | jobs per person-week | bootstrap_person | none |  |
| `d_bad:stretch-1y-opt-in` | full | 0.008333 | 0 to 0.05 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.008 to +0.008 |
| `d_empty3:panel-cap-12` | code | -0.01667 | -0.04167 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_empty3:pay-unstated-holds` | code | 0.2417 | 0.1667 to 0.3167 | 120 | share of people | bootstrap_person | none |  |
| `d_empty3:pay-unstated-holds` | full | 0.05 | 0.01667 to 0.09167 | 120 | share of people | bootstrap_person | none |  |
| `d_empty3:stretch-1y-opt-in` | code | 0 | 0 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_empty3:stretch-1y-opt-in` | full | 0 | 0 to 0 | 120 | share of people | bootstrap_person | none |  |
| `d_good.without_one_company:panel-cap-12` | code | 0 | 0 to 0 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_good.without_one_company:pay-unstated-holds` | code | -2.292 | -2.292 to -1.917 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_good.without_one_company:pay-unstated-holds` | full | -0.5667 | -0.5667 to -0.4833 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_good.without_one_company:stretch-1y-opt-in` | code | 0.01667 | 0 to 0.025 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_good.without_one_company:stretch-1y-opt-in` | full | 0.025 | 0.01667 to 0.025 | 120 | jobs per person-week | leave_one_company_out | none | the range when any one company is left out |
| `d_good.without_one_morning:panel-cap-12` | code | 0 | 0 to 0 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_good.without_one_morning:pay-unstated-holds` | code | -2.292 | -2.635 to -1.812 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_good.without_one_morning:pay-unstated-holds` | full | -0.5667 | -0.6979 to -0.2083 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_good.without_one_morning:stretch-1y-opt-in` | code | 0.01667 | 0 to 0.0625 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_good.without_one_morning:stretch-1y-opt-in` | full | 0.025 | 0.02083 to 0.03125 | 120 | jobs per person-week | leave_one_morning_out | none | the range when any one morning is left out |
| `d_good:panel-cap-12` | code | 0 | 0 to 0 | 120 | jobs per person-week | bootstrap_person | none |  |
| `d_good:pay-unstated-holds` | code | -2.292 | -3.717 to -1.183 | 120 | jobs per person-week | bootstrap_person_company | none |  |
| `d_good:pay-unstated-holds` | full | -0.5667 | -0.9667 to -0.2583 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 4 ways to read them the estimate runs from -0.567 to -0.508; 3 of 103 changed jobs have no label |
| `d_good:stretch-1y-opt-in` | code | 0.01667 | -0.05833 to 0.1083 | 120 | jobs per person-week | bootstrap_person_company | none |  |
| `d_good:stretch-1y-opt-in` | full | 0.025 | 0 to 0.1 | 120 | jobs per person-week | bootstrap_person_company | none | uncertain labels are read in the way that is worst for the new policy; over the 2 ways to read them the estimate runs from +0.025 to +0.025 |
| `employers_with_changes:panel-cap-12` | code | 0 |  | 0 | employers | none | none | every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is |
| `employers_with_changes:pay-unstated-holds` | code | 30 |  | 311 | employers | none | none | every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is |
| `employers_with_changes:pay-unstated-holds` | full | 25 |  | 103 | employers | none | none | every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is |
| `employers_with_changes:stretch-1y-opt-in` | code | 9 |  | 14 | employers | none | none | every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is |
| `employers_with_changes:stretch-1y-opt-in` | full | 3 |  | 4 | employers | none | none | every changed job was counted; harm in bad or good jobs that comes from three employers or fewer cannot be confirmed by the intervals, however large it is |
| `empty_mornings` | code | 0.6083 | 0.545 to 0.67 | 600 | share of mornings | bootstrap_person | similarity_cutoff.empty_mornings |  |
| `empty_mornings` | full | 0.8233 | 0.78 to 0.865 | 600 | share of mornings | bootstrap_person | similarity_cutoff.empty_mornings |  |
| `empty_mornings:panel-cap-12` | code | 0.605 | 0.5417 to 0.6667 | 600 | share of mornings | bootstrap_person | empty_mornings |  |
| `empty_mornings:pay-unstated-holds` | code | 0.8567 | 0.8067 to 0.9033 | 600 | share of mornings | bootstrap_person | empty_mornings |  |
| `empty_mornings:pay-unstated-holds` | full | 0.925 | 0.8883 to 0.9567 | 600 | share of mornings | bootstrap_person | empty_mornings |  |
| `empty_mornings:stretch-1y-opt-in` | code | 0.6083 | 0.545 to 0.67 | 600 | share of mornings | bootstrap_person | empty_mornings |  |
| `empty_mornings:stretch-1y-opt-in` | full | 0.8217 | 0.7767 to 0.8633 | 600 | share of mornings | bootstrap_person | empty_mornings |  |
| `exposure.good_sends_lost.cap_12` | code | 0 |  | 424 | good jobs | none | exposure.good_sends_lost.cap_none | at most 12 of 240 people a morning for each job: 424 good jobs sent in the week against 424 |
| `exposure.good_sends_lost.cap_3` | code | 49 |  | 424 | good jobs | none | exposure.good_sends_lost.cap_none | at most 3 of 240 people a morning for each job: 375 good jobs sent in the week against 424 |
| `exposure.good_sends_lost.cap_6` | code | 16 |  | 424 | good jobs | none | exposure.good_sends_lost.cap_none | at most 6 of 240 people a morning for each job: 408 good jobs sent in the week against 424 |
| `exposure.good_sends_lost.cap_none` | code | 0 |  | 424 | good jobs | none | exposure.good_sends_lost.cap_none | no limit for each job: 424 good jobs sent in the week against 424 |
| `exposure.top_10_share` | none | 0.1254 |  | 1491 | share of slate places | none | none | every slate place was counted |
| `good_sends_kept` | code | 0.4219 | 0.3579 to 0.4849 | 1005 | share of good slate jobs | bootstrap_person | similarity_cutoff.good_sends_kept |  |
| `good_sends_kept` | full | 0.1613 | 0.1202 to 0.2032 | 651 | share of good slate jobs | bootstrap_person | similarity_cutoff.good_sends_kept |  |
| `good_sends_kept:panel-cap-12` | code | 0.4232 | 0.3595 to 0.4863 | 1002 | share of good slate jobs | bootstrap_person | good_sends_kept |  |
| `good_sends_kept:pay-unstated-holds` | code | 0.3921 | 0.2906 to 0.4871 | 380 | share of good slate jobs | bootstrap_person | good_sends_kept |  |
| `good_sends_kept:pay-unstated-holds` | full | 0.1719 | 0.1 to 0.2439 | 256 | share of good slate jobs | bootstrap_person | good_sends_kept |  |
| `good_sends_kept:stretch-1y-opt-in` | code | 0.416 | 0.3524 to 0.4789 | 1024 | share of good slate jobs | bootstrap_person | good_sends_kept |  |
| `good_sends_kept:stretch-1y-opt-in` | full | 0.1629 | 0.1201 to 0.2068 | 663 | share of good slate jobs | bootstrap_person | good_sends_kept |  |
| `h2_interval_coverage.bad_at_margin.combined` | simulation | 0.914 | 0.895 to 0.9298 | 1000 | share of simulated datasets | wilson | none | MISSED. target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people |
| `h2_interval_coverage.bad_at_margin.combined.measured_variances` | simulation | 0.882 | 0.8605 to 0.9005 | 1000 | share of simulated datasets | wilson | none | MISSED. target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people |
| `h2_interval_coverage.bad_at_margin.humans_alone` | simulation | 0.921 | 0.9026 to 0.9362 | 1000 | share of simulated datasets | wilson | none | MISSED. target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people |
| `h2_interval_coverage.bad_at_margin.humans_alone.measured_variances` | simulation | 0.899 | 0.8788 to 0.9162 | 1000 | share of simulated datasets | wilson | none | MISSED. target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people |
| `h2_interval_coverage.harmless.combined` | simulation | 0.949 | 0.9336 to 0.961 | 1000 | share of simulated datasets | wilson | none | MISSED. target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people |
| `h2_interval_coverage.harmless.combined.measured_variances` | simulation | 0.95 | 0.9347 to 0.9619 | 1000 | share of simulated datasets | wilson | none | target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people |
| `h2_interval_coverage.harmless.humans_alone` | simulation | 0.938 | 0.9213 to 0.9513 | 1000 | share of simulated datasets | wilson | none | MISSED. target 95% with assumed variances: how often the interval for H2 holds the truth when employers vary as well as people |
| `h2_interval_coverage.harmless.humans_alone.measured_variances` | simulation | 0.947 | 0.9313 to 0.9593 | 1000 | share of simulated datasets | wilson | none | MISSED. target 95% with measured variances (dev and calibration people): how often the interval for H2 holds the truth when employers vary as well as people |
| `harm_p:panel-cap-12` | code | 1 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |
| `harm_p:pay-unstated-holds` | code | 0.0009 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |
| `harm_p:pay-unstated-holds` | full | 0.0009 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |
| `harm_p:stretch-1y-opt-in` | code | 1 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |
| `harm_p:stretch-1y-opt-in` | full | 1 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |
| `label_coverage:panel-cap-12` | code | 1 |  | 0 | share of changed jobs | none | none | 0 of 0 changed jobs have no label; a verdict needs 95% |
| `label_coverage:pay-unstated-holds` | code | 1 |  | 311 | share of changed jobs | none | none | 0 of 311 changed jobs have no label; a verdict needs 95% |
| `label_coverage:pay-unstated-holds` | full | 0.9709 |  | 103 | share of changed jobs | none | none | 3 of 103 changed jobs have no label; a verdict needs 95% |
| `label_coverage:stretch-1y-opt-in` | code | 1 |  | 14 | share of changed jobs | none | none | 0 of 14 changed jobs have no label; a verdict needs 95% |
| `label_coverage:stretch-1y-opt-in` | full | 1 |  | 4 | share of changed jobs | none | none | 0 of 4 changed jobs have no label; a verdict needs 95% |
| `loss_by_stage` | code | 3363 |  | 3363 | good jobs | none | none | every good job that was open this week and never sent, counted once |
| `loss_by_stage.below_slate` | code | 479 |  | 3363 | good jobs | none | none | every good job that was open this week and never sent, counted once |
| `loss_by_stage.check_fail` | code | 643 |  | 3363 | good jobs | none | none | every good job that was open this week and never sent, counted once |
| `loss_by_stage.company_limit` | code | 1368 |  | 3363 | good jobs | none | none | every good job that was open this week and never sent, counted once |
| `loss_by_stage.gate_ask` | code | 34 |  | 3363 | good jobs | none | none | every good job that was open this week and never sent, counted once |
| `loss_by_stage.gate_hold` | code | 812 |  | 3363 | good jobs | none | none | every good job that was open this week and never sent, counted once |
| `loss_by_stage.panel_cap` | code | 0 |  | 3363 | good jobs | none | none | every good job that was open this week and never sent, counted once |
| `loss_by_stage.repeat` | code | 0 |  | 3363 | good jobs | none | none | every good job that was open this week and never sent, counted once |
| `loss_by_stage.unknown_hold` | code | 27 |  | 3363 | good jobs | none | none | every good job that was open this week and never sent, counted once |
| `one_a_day.bad_morning_rate` | code | 0.2333 | 0.19 to 0.28 | 120 | share of mornings | bootstrap_person | none |  |
| `one_a_day.bad_morning_rate` | full | 0.485 | 0.4333 to 0.5367 | 120 | share of mornings | bootstrap_person | none |  |
| `one_a_day.bad_share_sent` | code | 0.2597 | 0.2106 to 0.3125 | 539 | share of jobs sent | bootstrap_person | none |  |
| `one_a_day.bad_share_sent` | full | 0.5399 | 0.4857 to 0.5957 | 539 | share of jobs sent | bootstrap_person | none |  |
| `one_a_day.coverage` | code | 0.2994 | 0.285 to 0.3128 | 1800 | share of places | bootstrap_person | none |  |
| `one_a_day.coverage` | full | 0.2994 | 0.285 to 0.3128 | 1800 | share of places | bootstrap_person | none |  |
| `one_a_day.empty_mornings` | code | 0.1017 | 0.06167 to 0.145 | 600 | share of mornings | bootstrap_person | none |  |
| `one_a_day.empty_mornings` | full | 0.1017 | 0.06167 to 0.145 | 600 | share of mornings | bootstrap_person | none |  |
| `one_a_day.false_silence` | code | 0.065 | 0.035 to 0.09833 | 600 | share of mornings | bootstrap_person | none |  |
| `one_a_day.false_silence.by_filter` | code | 0.065 | 0.035 to 0.09833 | 600 | share of mornings | bootstrap_person | none |  |
| `one_a_day.false_silence.by_gate` | code | 0 | 0 to 0.02465 | 600 | share of mornings | zero_upper_bound_people | none |  |
| `one_a_day.good_sends_kept` | code | 0.397 | 0.3785 to 0.4173 | 1005 | share of good slate jobs | bootstrap_person | none |  |
| `one_a_day.good_sends_kept` | full | 0.381 | 0.3499 to 0.4123 | 651 | share of good slate jobs | bootstrap_person | none |  |
| `recalibrated.d_bad:panel-cap-12` | code | -0.08333 | -0.1083 to 0 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_bad:pay-unstated-holds` | code | -0.1583 | -0.3417 to 0.4583 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_bad:pay-unstated-holds` | full | -0.175 | -0.4667 to 0.2167 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |
| `recalibrated.d_bad:stretch-1y-opt-in` | code | 0 | 0 to 0 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_bad:stretch-1y-opt-in` | full | 0.008333 | 0 to 0.03333 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |
| `recalibrated.d_good:panel-cap-12` | code | -0.8583 | -0.9667 to 0 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_good:pay-unstated-holds` | code | -1.833 | -2.667 to -0.1917 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_good:pay-unstated-holds` | full | -0.3667 | -0.6333 to 0.1085 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |
| `recalibrated.d_good:stretch-1y-opt-in` | code | 0.01667 | 0 to 0.06667 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict |
| `recalibrated.d_good:stretch-1y-opt-in` | full | 0.025 | 0 to 0.06667 | 120 | jobs per person-week | nested_bootstrap | none | each policy with its own threshold; this row has no verdict; uncertain labels count as bad here, also for a removed job |
| `search_only.violations_sent` | code | 0.6656 | 0.6128 to 0.7167 | 1800 | share of jobs sent | bootstrap_person | none |  |
| `send_all.bad_morning_rate` | code | 0.5267 | 0.475 to 0.5783 | 120 | share of mornings | bootstrap_person | none |  |
| `send_all.bad_morning_rate` | full | 0.75 | 0.7017 to 0.795 | 120 | share of mornings | bootstrap_person | none |  |
| `send_all.bad_share_sent` | code | 0.326 | 0.2861 to 0.368 | 1491 | share of jobs sent | bootstrap_person | none |  |
| `send_all.bad_share_sent` | full | 0.5634 | 0.5224 to 0.6045 | 1491 | share of jobs sent | bootstrap_person | none |  |
| `send_all.coverage` | code | 0.8283 | 0.7756 to 0.8778 | 1800 | share of places | bootstrap_person | none |  |
| `send_all.coverage` | full | 0.8283 | 0.7756 to 0.8778 | 1800 | share of places | bootstrap_person | none |  |
| `send_all.empty_mornings` | code | 0.1017 | 0.06167 to 0.145 | 600 | share of mornings | bootstrap_person | none |  |
| `send_all.empty_mornings` | full | 0.1017 | 0.06167 to 0.145 | 600 | share of mornings | bootstrap_person | none |  |
| `send_all.false_silence` | code | 0.04333 | 0.01833 to 0.07333 | 600 | share of mornings | bootstrap_person | none |  |
| `send_all.false_silence.by_filter` | code | 0.04333 | 0.01833 to 0.07333 | 600 | share of mornings | bootstrap_person | none |  |
| `send_all.false_silence.by_gate` | code | 0 | 0 to 0.02465 | 600 | share of mornings | zero_upper_bound_people | none |  |
| `send_all.good_sends_kept` | code | 1 | 1 to 1 | 1005 | share of good slate jobs | bootstrap_person | none |  |
| `send_all.good_sends_kept` | full | 1 | 1 to 1 | 651 | share of good slate jobs | bootstrap_person | none |  |
| `similarity_cutoff.bad_morning_rate` | code | 0.06833 | 0.04667 to 0.09333 | 120 | share of mornings | bootstrap_person | none |  |
| `similarity_cutoff.bad_morning_rate` | full | 0.09333 | 0.06667 to 0.1233 | 120 | share of mornings | bootstrap_person | none |  |
| `similarity_cutoff.bad_share_sent` | code | 0.1351 | 0.09184 to 0.1837 | 333 | share of jobs sent | bootstrap_person | none |  |
| `similarity_cutoff.bad_share_sent` | full | 0.3452 | 0.2622 to 0.433 | 168 | share of jobs sent | bootstrap_person | none |  |
| `similarity_cutoff.coverage` | code | 0.185 | 0.1544 to 0.2167 | 1800 | share of places | bootstrap_person | none |  |
| `similarity_cutoff.coverage` | full | 0.09333 | 0.07499 to 0.1133 | 1800 | share of places | bootstrap_person | none |  |
| `similarity_cutoff.empty_mornings` | code | 0.61 | 0.5533 to 0.6667 | 600 | share of mornings | bootstrap_person | none |  |
| `similarity_cutoff.empty_mornings` | full | 0.7717 | 0.725 to 0.8167 | 600 | share of mornings | bootstrap_person | none |  |
| `similarity_cutoff.false_silence` | code | 0.7383 | 0.6867 to 0.7867 | 600 | share of mornings | bootstrap_person | none |  |
| `similarity_cutoff.false_silence.by_filter` | code | 0.175 | 0.1283 to 0.2233 | 600 | share of mornings | bootstrap_person | none |  |
| `similarity_cutoff.false_silence.by_gate` | code | 0.5633 | 0.51 to 0.6167 | 600 | share of mornings | bootstrap_person | none |  |
| `similarity_cutoff.good_sends_kept` | code | 0.2866 | 0.2469 to 0.326 | 1005 | share of good slate jobs | bootstrap_person | none |  |
| `similarity_cutoff.good_sends_kept` | full | 0.169 | 0.1351 to 0.2029 | 651 | share of good slate jobs | bootstrap_person | none |  |
| `threshold_above_limit` | simulation | 0.1805 | 0.1643 to 0.198 | 2000 | share of simulated thresholds | wilson | none | with assumed variances; the published threshold comes from one draw of the calibration people; this share of such thresholds has a true rate of bad mornings above the stated risk |
| `threshold_above_limit.measured_variances` | simulation | 0.215 | 0.1976 to 0.2335 | 2000 | share of simulated thresholds | wilson | none | with measured variances (dev and calibration people); the published threshold comes from one draw of the calibration people; this share of such thresholds has a true rate of bad mornings above the stated risk |
| `trace_completeness` | none | 1 | 0.9779 to 1 | 170 | share of jobs sent | wilson | none | every stated fact must lead to its words or its listing field |
| `violations_sent` | code | 0.02353 | 0.005076 to 0.05076 | 170 | share of jobs sent | bootstrap_person | search_only.violations_sent |  |
| `violations_sent:panel-cap-12` | code | 0.02766 | 0.01468 to 0.0432 | 470 | share of jobs sent | bootstrap_person | search_only.violations_sent |  |
| `violations_sent:pay-unstated-holds` | code | 0.01258 | 0 to 0.032 | 159 | share of jobs sent | bootstrap_person | search_only.violations_sent |  |
| `violations_sent:stretch-1y-opt-in` | code | 0.02754 | 0.0146 to 0.04304 | 472 | share of jobs sent | bootstrap_person | search_only.violations_sent |  |
| `within_p:panel-cap-12` | code | 0.0003 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |
| `within_p:pay-unstated-holds` | code | 0.9999 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |
| `within_p:pay-unstated-holds` | full | 0.6202 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |
| `within_p:stretch-1y-opt-in` | code | 0.0003 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |
| `within_p:stretch-1y-opt-in` | full | 0.0003 |  | 120 | Holm-adjusted p-value | none | none | the largest over all ways to read uncertain labels, corrected for three policies |

Not run (combined labels): `bad_morning_rate`. Reason: model-judged; human labels 0 of 240 planned.

Not run (human labels): `bad_morning_rate`. Reason: model-judged; human labels 0 of 240 planned.

Not run (none labels): `closed_when_sent`. Reason: Not measurable here: the mornings are rebuilt from one capture.
