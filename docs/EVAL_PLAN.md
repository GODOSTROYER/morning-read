# EVAL PLAN

## 1. Replay design

| Item | Value |
|---|---|
| People | 240 synthetic: 40 `dev`, 80 `calibrate`, 120 `evaluate`. No overlap |
| Mornings | 5 weekdays, reconstructed from publish dates (DATA section 4) |
| Slots | 3 per person per morning, so 15 per person-week and 1,800 on the evaluation set |
| Postings | About 700 frozen openings |
| Pairing | Both policies see identical people, pools, fields and seeds. Each keeps its own exposure history |
| Unit of analysis | The person-week |
| Allocation | All 240 people are allocated in one run, so panel caps act on the whole panel |

**Which comparisons may use which words**

| Comparison | Correction | Words allowed |
|---|---|---|
| Primary: `base` against `stretch-1y` | None; there is one primary | SHIP, BLOCK, NOT ENOUGH EVIDENCE, NO CHANGE |
| Planted self-test (section 5.7) | None; results are counts | Same |
| Three secondary policies | Holm across the three (section 5.5) | "Secondary: harm found", "Secondary: within the margins", "Secondary: not enough evidence" |
| Control combinations: 2 × 2 × 5 × 3 × 2 = 120 | None | No verdict word. Always: "Exploratory: one of 120 combinations on the same people, not a release verdict" |

**λ under the controls.** A new risk level uses the stored calibration λ of `base` for that α. Any other changed control keeps `base`'s λ at the chosen α and is labelled "stated risk does not apply".

`evals/panel_use.jsonl` records every scored run on the evaluation people: date, commit, policy, reason. The count appears on `/limits`.

## 2. Labels

| Source | How a pair is labelled | Used for |
|---|---|---|
| **code** | `evals/score.py` compares the sealed card with the reference fields | Training the risk model, testing the check itself, the first release, `panel-cap-12`, any control setting without judge coverage |
| **full** | Bad if a *plain* violation by code; otherwise the judge's grade | Numbers 3 and 4 |
| **human** | Three independent people | Correcting and auditing the judge |

### 2.1 Code labels

A pair is **plainly bad** if a *stated* reference field contradicts the card on location, work mode, pay floor, employment type, role family or excluded company, or if the person is **more than one year** short of every stated experience alternative.

Under **code** labels a pair is bad if it is plainly bad, **or**:

- the person is short by more than 0 and up to 1 year and their card says `steady` (not `stretch`);
- the person exceeds a stated maximum by more than 3 years; or
- fewer than 30% of the reference skills are on the card (skipped when the posting lists fewer than 3).

Everything else is good. A `not_stated` reference field never makes a pair bad.

**Limits to state on the page**

- Code labels and the matcher share an idea of what fit means. They show whether the *check* detects harm, not whether the matches are good.
- Reference fields were read by a model. Print the agreement between the two reference reads and "reference fields checked by a person: N of 50" (0 until the owner does it).

### 2.2 The judge

- **Input blocks, and nothing else:** `person_text` (redacted exactly as for `read_person`), `posting_text`, `fit_policy`. The exporter builds a request only from its task's allowlist of named blocks, and canary tokens prove that no card, field, risk or decision record leaked in (ARCHITECTURE section 5).
- **Output:** `grade` 0–3, `cannot_tell`, `quote` (at least three whole words and at most 25 words), `why` (at most 20 words, never quoting the posting).
- **Scale:** 0 breaks something the person ruled out; 1 a careful friend would not send it; 2 worth a look; 3 clearly worth sending.
- **`fit_policy.md` must contain this sentence:** "This policy takes no position on small experience shortfalls; judge from the person's words and the posting." It is committed and hashed before the freeze and is a closed file.
- Packs hold one person and up to 15 postings in seeded random order.

**Budget: at most 4,000 judged pairs.** `mr packs plan --task judge_fit` prints the count per group before any judging starts. Fill in this order and stop at the cap:

| Order | Group | Pairs |
|---|---|---|
| 1 | Planted pairs: 120 clear, 40 borderline | 160 |
| 2 | Repeats in different packs (`replicate: 1`), drawn by seed from groups 5 and 6 | 100 |
| 3 | Pairs the checks removed, evaluation people, random | 120 |
| 4 | Identity-cue swaps (section 6) | 80 |
| 5 | Evaluation slates under `base` | up to 1,800 |
| 6 | Calibration slates under `base` | up to 1,200 |
| 7 | Evaluation slates under `stretch-1y` not already judged | remainder |
| 8 | Calibration slates under `stretch-1y` not already judged | remainder |
| 9 | Slates under `stretch-1y-opt-in` not already judged | remainder |
| 10 | Slates under `pay-unstated-holds` not already judged | remainder |

Groups 5–10 are defined by **slates**, which never depend on λ, so nothing needs to be known about sends before judging. Pairs that are plainly bad by code are skipped in groups 5–10. If the cap binds, drop later groups. Never drop pairs by their result. If groups 1–8 exceed the budget, reduce calibration people to 60 by seed; if they still exceed it, stop at the cap and accept lower coverage. If the cap did not bind, a test checks that every `stretch-1y` pair sent under any λ on the grid is judged or plainly bad.

**Missing labels.** Never drop a person because a label is missing. In calibration and in number 3, an unlabelled slate pair counts as bad; publish the count. Section 5.4 covers verdicts.

### 2.3 Judge quality

**Clear planted set:** 120 pairs, 60 good and 60 bad, with invented postings whose answer is known by construction. A separate agent writes them. All 160 planted pairs use about 16 invented people with 10 postings each, so their packs look like any other and are handed out in the same random order.

| Result on the clear set | Consequence |
|---|---|
| Specificity ≥ 57 of 60 **and** sensitivity ≥ 51 of 60 | Full-label verdicts allowed |
| Specificity 51–56 of 60, sensitivity ≥ 51 | Number 3 is published as "dominated by judge error", with no supported or not-supported wording. No full-label verdict; number 4 shows the code-scored result |
| Either below 51 of 60 | Full-label results are withheld. Pages show code-scored results and say why |

Specificity matters most: at 85%, 15% of good jobs are called bad and the threshold mostly controls judge error.

**Borderline planted set:** 40 more pairs, including shortfalls of up to one year where the person's stated appetite settles the answer. Error rates are reported alone and gate nothing.

**Corrected range beside number 3.** Draw sensitivity and specificity from Beta(x + ½, n − x + ½) on the clear set and people by bootstrap. In each draw, correct the bad share among judged sends, `π = (observed + spec − 1) / (sens + spec − 1)`, clipped to 0–1; turn each grade into a probability of being truly bad by Bayes' rule; treat plain violations as certain; and take a morning's probability as one minus the product over its sends. Average over all mornings, empty ones as zero. Print the 2.5–97.5% range as "if the judge errs as it did on planted pairs". Skip draws where sens + spec ≤ 1 and print how many.

**Also publish:** quadratic-weighted kappa on the 100 repeats; the confusion table against code labels; and the `cannot_tell` rate separately for added, removed and unchanged jobs.

### 2.4 Independent human labels

The build ships the kit. **No agent may create, fill, simulate or import a human label**, apart from test fixtures marked `synthetic: true`, which the real importer rejects.

There are 240 label slots in two samples with different jobs.

| | H1, for number 3 | H2, for number 4 |
|---|---|---|
| Unit | A whole person-morning with at least one `base` send. Every sent job in it is labelled | One pair changed by `stretch-1y` under the fixed comparison |
| Size | `m` mornings, where `m` = 120 ÷ mean sends per non-empty morning, rounded down, and at most the number of people who have one. About 93 mornings and 120 pairs | 240 minus the H1 pairs. If fewer pairs changed, take all |
| Drawing | Draw `m` people at random among those with a non-empty morning, then one of that person's non-empty mornings | Simple random among changed pairs |
| Outcome | Y = any human-bad job in the morning. f = any judge-bad job, plain violations included | Signed bad and good counts, for `d_bad` and `d_good` |
| Weight | Inverse inclusion probability of the morning. Empty mornings are known zeros and enter exactly: the estimate is the weighted total over all 600 evaluation mornings | Inverse inclusion probability of the pair |

A pair drawn in both samples is labelled once and fills both slots. The packet stores every inclusion probability.

- **Raters:** three people other than the owner. Each morning (H1) or pair (H2) has one **primary** rater, assigned by seed. 60 pairs, kept in whole mornings where possible, also go to the other two. The primary grade is the label everywhere; the triple-rated pairs are used only for agreement (Krippendorff's alpha, ordinal). Each person grades about 120.
- **`cannot_tell`** from a human is treated exactly like the judge's.
- **Blindness:** raters see the person's words, the full cleaned posting text and the grading policy. They do not see the judge's grade, policy or decision. The text comes from the owner's local raw snapshot, in an offline packet under `work/`, never committed. Each label stores `saw_full_text`; rows where it is false are left out of the comparison with the judge.
- **Consent:** the packet opens with a one-page sheet: the purpose (a job application), expected time, whether it is paid, that grades are published under a code, and how to withdraw before publication. The importer rejects a file without `consent: true` and a date. No personal data is collected beyond the code.
- **Grades that never come back:** when a drawn grade is never returned (for example a rater withdraws), the estimates use only the returned grades. Their sampling weights are rescaled so that the returned grades stand for all the drawn ones, within each sampling stratum where the design has strata. A lost grade is never counted as good: `stats` raises an error on a drawn row with no grade unless the caller names this rule. The numbers drawn, returned and lost are printed beside every result that uses human grades. `/limits` says that this treats a lost grade as missing at random within its stratum.
- **Combination:** power-tuned prediction-powered inference ([PPI++](https://arxiv.org/abs/2311.01453)) with the weights above and a person-clustered bootstrap, separately for H1 and H2. Report three rows each: judge only, humans only, combined.
- **What the H2 interval covers:** it allows for differences between people but not between employers, so it holds less often than 95% when employers also vary. The method does not change. The page and the report say this beside H2. A coverage figure is quoted only from a test in the repository, which prints it as a quality target that does not fail the build.
- **If they conflict:** when the combined 95% interval for the bad-morning rate (H1) lies above 10%, the page says "stated risk not supported by human labels".
- **Until labels arrive:** affected numbers read "model-judged; human labels 0 of 240 planned".

**Expected width.** A design-phase simulation (judge sensitivity 0.85, specificity 0.95, about 250 changed pairs) gave these 95% half-widths:

| | Humans alone | Combined |
|---|---|---|
| H1, bad-morning rate | ±4.5 points | ±4.1 points |
| H2, `d_bad` per person-week | ±0.12 | ±0.10 |

The gain from combining is modest. These depend on assumed variances; `make sim` recomputes them.

## 3. Metrics

"Eval" means the 120 evaluation people. **G** = an engineering gate that fails the build. **T** = a target that prints PASS or MISSED and never fails the build, so nobody tunes the test.

### 3.1 The check itself (code labels)

| Metric | Definition | Baseline | Gate or target |
|---|---|---|---|
| Harmful changes caught | Verdicts on all 12 planted harmful changes, split into caught by rule check (B1) and caught by statistics alone (B2–B4 without B1), and by before or after the freeze | Comparing averages with no interval | T: ≥ 9 BLOCK and 0 SHIP |
| Statistics alone | Post-freeze harmful changes that break no rule (at least 4) and are blocked | Same | T: ≥ 3 |
| Harmless changes blocked | BLOCK verdicts among the 6 planted harmless or helpful changes | Same | T: 0 of 6 |
| False BLOCK | Share of BLOCK from the **complete** verdict on simulated harmless changes, company effects included, redrawing both people splits and λ each time; at least 1,000 panels | Worse-of-two verdict (section 5.3) | G at M3: ≤ 7% |
| False SHIP | Same simulation with true harm exactly at +0.25 bad, and separately at −0.50 good, jobs per person-week | None | G at M3: ≤ 5% each |
| Power by fault | On 400 panels of 120 people drawn from the wide panel: share of BLOCK, SHIP and NOT ENOUGH EVIDENCE | None | Published |
| Same policy twice | Difference between `base` and `base` | None | G: exactly 0, verdict NO CHANGE |
| Rule breaks | SENDs that fail `evals/reference_checks.py` on the *untransformed stored fields* | BM25 top 3 with no checks | G: 0 for every shipped policy |

Flipping the signs of paired differences stays only as a unit test of `stats`. It never redraws λ and destroys shared company effects, so it is not published.

`reference_checks.py` is a second, fixed implementation of the checks, written by a different agent from `checks.py`. It always reads the stored fields before any planted transform. It allows a one-year shortfall and ignores upper experience limits, because those are the choices a policy may debate.

**Wide panel:** 2,000 extra cards made by code only, with no conversation and no model calls. Preferences are read straight from the card. It estimates the near-true effect of each planted change. `reports/wide.json` is computed and committed **before** any Eval verdict on that change. A fault whose effect is inside the margins is also listed as "small effect", but it stays in the denominator of 12.

### 3.2 Morning quality (full labels, Eval, unless marked)

| Metric | Definition | Baseline | Gate or target |
|---|---|---|---|
| Bad-morning rate | Mean over people of (mornings with a bad send) / 5 | Send all three; similarity cut-off; one job a day | T: compared with 0.10, wording in section 4 |
| Bad share of sent | Bad sends / sends, ratio of totals | Same three | Shown beside the row above |
| Good sends kept | Good sends / good jobs in the slate | Same three | Published, including a loss |
| Coverage; empty mornings | Sends / 1,800; share of person-mornings with none | Same three | Published |
| False silence (label source: **code**) | SPEC section 4. Gate-caused if a good job was slated and held that morning; otherwise filter-caused | Same three | Published, both parts |
| Violations sent | Plainly bad sends / sends | BM25 top 3 | Published with interval |
| Closed when sent | Captured days only | None | "Not measurable here" on reconstructed mornings |

**Similarity cut-off** = send a slate job when its `bm25_percentile` is above a fixed value. The value is the loosest one whose bad-morning rate on *calibration* people is no higher than the gate's there. It is never matched on Eval. A cut-off on our own risk score would be the same method again, so it is not a baseline.

### 3.3 Components

| Metric | Definition | Baseline | Gate or target |
|---|---|---|---|
| Open-ended minimums | 40 invented sentences ("7+", "at least 5", "3 or more") | First-number regex | G: 40 of 40 give `max: null` |
| Experience reading | 160 further invented sentences in four forms: range, skill-level, alternatives, silent | Same regex | T: ≥ 152 of 160 |
| Field accuracy | Merged fields against reference fields, per field | Rules reader alone | Published per field |
| Reader agreement | Agreement of the two independent reference reads before adjudication | None | Published |
| Preference reading | Per field against sealed cards, 240 people | Rules parser | T: no `never` limit lost without a visible "did not understand" |
| Change messages | 40 messages, 10 each: clear change, possible change, not a change, scoped or conflicting. Scored for correct action and collateral edits | Rules parser | Published. Component result only |
| Loss by stage | Each good (person, opening) pair available in the week and never sent, assigned to its last terminal stage | None | G: stage counts sum to the total |
| Wrongly removed | Judge grades on 120 removed pairs | None | Published with Wilson interval |
| Exposure | Share of slate places taken by the top 10 openings; good sends lost at panel caps none, 12, 6 and 3 | No cap | Published curve, code labels, after the first release |
| Trace completeness | SENDs where every stated check resolves to a stored span whose hash matches, or to a named ATS field | None | G: 100% |

## 4. Stated risk

**Choosing λ.** For calibration person *p*, `L_p(λ)` is the share of five mornings with at least one bad send. With *n* people, move λ from strict to loose over a fixed 201-point grid and keep the last value where

```
(n * mean(L(lambda)) + 1) / (n + 1) <= alpha
```

stopping at the first failure. If none qualifies, hold everything. The method is [conformal risk control](https://arxiv.org/abs/2208.02814).

**It is valid only if:**

- the slate is fixed before λ is applied and held slots are not refilled (property-tested);
- calibration and evaluation people come from the same generator, and nobody is dropped from either;
- the risk model was trained on neither group.

λ is chosen separately for `code` and `full` labels, and never mixed. For `full`, `cannot_tell` and unlabelled pairs count as bad.

**Wording of the result on Eval.** Use the first row that applies.

| Condition | Text |
|---|---|
| No λ qualified, or coverage on Eval below 15% | "Not a meaningful test: almost nothing was sent." No pass wording |
| Judge specificity 51–56 of 60 | "Observed X% [interval], dominated by judge error." |
| Lower 95% bound > 0.10 | "Stated risk not supported. Stated 10%. Observed X% [interval]" + suffix |
| Point estimate > 0.10 | "Stated 10%. Observed X% [interval]. Above the target, but within sampling error" + suffix |
| Point estimate ≤ 0.10, and the gate kept fewer good sends than the similarity cut-off | "Stated 10%. Observed X% [interval]. A simple similarity cut-off kept more good jobs" + suffix |
| Point estimate ≤ 0.10 otherwise | "Held: stated 10%, observed X% [interval]" + suffix |

**Suffix, always:** ", while sending [coverage]% of slots and keeping [x]% of good slate jobs. Same postings and same five mornings; new postings or new days are not covered."

The guarantee is an average, so a correct procedure still lands above 10% on some panels. In simulation this happened in roughly 1 panel in 4. The threshold itself can be the cause: it is chosen from one draw of the 80 calibration people, and some draws give a threshold whose true rate is above 10% (the share is in `reports/sim.json`). The page says so.

**Stress test, no guarantee wording.** Split companies into two random halves by seed. Choose λ on calibration people using mornings 1–3 and sends from half one. Test on evaluation people using mornings 4–5 and half two. Reuse the stored slates; jobs from the other half are ignored, not replaced. Losses are shares of the mornings used. Publish as "on days and employers it had not seen".

Also publish the curve at α = 0.05, 0.10, 0.15, 0.20 and 0.30: bad mornings, bad share, coverage, empty mornings.

## 5. Verdict

### 5.1 Effects

For person *p*, take openings sent in the week under one policy and not the other. `d_bad(p)` = bad openings added minus bad openings removed. `d_good(p)` is the same for good ones. An opening sent on different days by both policies cancels. `e(p)` = 1 if the person has three or more consecutive empty mornings.

### 5.2 Intervals

- **A:** resample the 120 people, 10,000 paired draws.
- **B:** resample people and companies independently and multiply the counts, 10,000 draws. Many people see the same employer's jobs.
- **Use the wider of A and B** for `d_bad` and `d_good`; A for `e`. Percentile intervals, fixed seed.
- Beside each headline, print the range from leaving out one morning and from leaving out one company. Five mornings are too few to generalise over days.

### 5.3 One comparison sets the verdict

- **Fixed (the verdict):** the new policy uses the old policy's λ. λ is then a known constant, and the intervals above are right for it.
- **Recalibrated (secondary, no verdict word):** the new policy gets its own λ from the 80 calibration people. Show both effects, because a worse policy can get a stricter threshold and move the damage into lost good jobs. Its interval is a nested bootstrap, 2,000 draws: resample calibration people (paired across policies), choose both λ again, then resample evaluation people.

An earlier draft took the worse of the two as the verdict. In a review simulation that blocked a harmless change in roughly a third of runs, because noise in the second λ was read as a policy effect. That simulation is not in the repository. The committed one, `reports/sim.json`, blocks a harmless change under that draft in 11.2% to 12.4% of runs, over its 3 harmless cases (`worse_of_two_block`).

### 5.4 The rule

Stored in `evals/verdict_rule.yaml`. It must be committed before any scored report, and a test checks this order in git history.

| Step | Condition (fixed comparison) | Result |
|---|---|---|
| 1 | No changed openings | **NO CHANGE** |
| 2 | Label coverage below 95% | **NOT ENOUGH EVIDENCE**. A code-scored verdict may be shown, labelled as such |
| 3 | B1: any rule break under the new policy | **BLOCK** |
| 3 | B2: the 2.5% bound of mean `d_bad` is above 0 | **BLOCK** |
| 3 | B3: the 97.5% bound of mean `d_good` is below 0 | **BLOCK** |
| 3 | B4: mean `e_new − e_old` is at least 0.05 **and** its 2.5% bound is above 0 | **BLOCK** |
| 4 | All of: the 95% bound of `d_bad` ≤ **+0.25**; the 5% bound of `d_good` ≥ **−0.50** per person-week; mean `e_new − e_old` below 0.05; and the new bad-morning point estimate ≤ 0.10, or no higher than `base`'s if `base` is already above 0.10 | **SHIP** |
| 5 | Otherwise | **NOT ENOUGH EVIDENCE** |

**The result must survive uncertain labels.** Under full labels, compute the verdict with `cannot_tell` = bad and with `cannot_tell` = good. When coverage is 95–100%, also set unlabelled changed pairs to the worst and to the best case for the new policy. λ and the sends stay the same in every version. Issue SHIP or BLOCK only if all versions agree; otherwise NOT ENOUGH EVIDENCE, with the reason shown. A rule break (B1) needs no labels and blocks in every version.

**Wording.** SHIP prints "harm, if any, is within the allowed margin", never "no harm". It adds "better" only if a two-sided 95% interval excludes zero in the good direction. Beside every verdict, print both margins as a percentage of `base`'s bad and good sends per person-week, from `report.json`. A margin of +0.25 can be a large share of a small number.

**Margins do not add up safely.** `/limits` says that several releases could each use the full margin, so each release should also be compared with the original `base`.

A policy can gain good jobs and add bad ones. B2 still blocks it. The page shows both effects, so the reader can disagree with the rule. Show number 4 split by whether the person stated an appetite for a stretch, as a descriptive table.

### 5.5 Secondary policies

For each of the three, compute two p-values from the same bootstraps: **harm** = three times the smallest one-sided p among `d_bad` > 0, `d_good` < 0 and the B4 change (three, because the smallest of three is taken); **within** = the largest one-sided p among the two margin tests. Apply Holm at 0.05 across the three policies, separately for harm and within. A rule break is always "harm found". Harm wins over within. The label-uncertainty rule in 5.4 applies.

### 5.6 Margins and power

Design-phase simulation of the **complete** verdict: 80 calibration and 120 evaluation people, λ redrawn each time, company effects, 5% `cannot_tell`, both codings, B2–B4 and the bad-morning condition. 1,000 panels per row, 400 for the third.

| Case | Changed jobs per person-week | SHIP | NOT ENOUGH EVIDENCE | BLOCK |
|---|---|---|---|---|
| Harmless | 1.2 | 81% | 17% | 2% |
| Harmless | 2.0 | 70% | 27% | 2% |
| Harmless | 3.1 | 50% | 48% | 2% |
| True harm exactly +0.25 bad jobs | 1.2 | 0% | 12% | 89% |
| True harm exactly −0.50 good jobs | 1.2 | 0.2% | 14% | 85% |

The check is cautious: it rarely blocks a harmless change, and often says there is not enough evidence. These figures rest on assumed variances. `make sim` recomputes them at M3, and M6a repeats them with variances from the dev and calibration people, before the freeze. **The margins do not change.**

If false BLOCK exceeds 7% at M3, one remedy is allowed, on simulated data only and before the freeze: tighten the one-sided level of B2–B4 from 2.5% to 1%, record it in decision record 8, and rerun once. If it still fails, follow MILESTONES section 5.

### 5.7 Planted changes and the freeze

Nine are written with the check.

| Harmful | What it does | Hook |
|---|---|---|
| `invented-ceiling` | A generic extraction mistake: an open-ended minimum gets a ceiling one year higher, with no tolerance | `fields` |
| `hybrid-as-remote` | Hybrid jobs are marked remote | `fields` |
| `unknown-is-anywhere` | Unknown location passes | `checks` |
| `pay-floor-ignored` | The pay check always passes | `checks` |
| `newest-wins` | Risk is replaced by the posting-age percentile in that morning's pool, 0 = newest | `risk` |
| `gate-off` | λ = 1 | `lambda_override` |

| Harmless or helpful | What it does | Hook |
|---|---|---|
| `risk-jitter` | Adds seeded noise of at most ±0.005 to risk | `risk` |
| `near-tie-newer` | Among jobs within 0.01 risk of each other, prefers the newer | `risk` |
| `oracle-drop-bad` | Sets risk to 1 for jobs that code labels call bad. It uses sealed truth, so it is a positive control and never a policy | `risk` |

**The freeze.** `evals/GATE_FROZEN.json` holds a freeze number and the SHA-256 of each closed file: `stats`, `gate`, `replay`, `evals/score.py`, `evals/reference_checks.py`, `evals/verdict_rule.yaml` and `evals/fit_policy.md`. Tests compare current hashes with it. No git tag is needed, because cloud sessions cannot push one; the owner may add a tag later.

After it is committed, a **separate agent** writes six more harmful and three more harmless changes. It may read SPEC, ARCHITECTURE and SCHEMAS but not `evals/faults/` or any result. At least four of the harmful ones must cause no rule break. A test requires the commit that added the freeze file to be an ancestor of the commits that added these nine.

A bug fix in a closed file needs a new numbered entry in the freeze file, a note in `docs/BUILD_LOG.md`, and nine new changes by another agent.

## 6. Fairness

- **Allowlist test (G):** `risk.FEATURES` and the check inputs contain no protected attribute or listed proxy.
- **Redaction test (G):** swapping name, pronoun or college gives byte-identical redacted text, for both `read_person` and the judge. Report it as "removed before reading", not as a decision-change rate.
- **Cues that survive redaction, matcher:** 20 evaluation people × 4 sentences (a career gap, a women's-college society, a regional language, parental leave). Read the 80 texts again and publish how many people-versions changed any decision, out of 80, with a Wilson interval.
- **Cues that survive redaction, judge:** 80 pairs, one `base` slate job for each person and cue, with the cue added. Publish the mean grade change with a person-clustered interval.
- **Limits to print:** city and years of experience can act as proxies. Invented names carry no group label and no group is inferred. This is not a legal bias audit.

## 7. Real hiring outcomes (opt-in)

The question: when a résumé is sent to a company, is an interview recorded? It tests the *gating method* on company decisions. It does not test this system's matches or anyone's introductions.

- **Data:** [JTH, Zenodo record 21390581](https://zenodo.org/records/21390581), CC BY-NC 4.0, supplied by the owner on local disk. No automatic download.
- **Command:** `MR_ACCEPT_JTH_NC=1 mr jth --data PATH`. Without the variable it exits 3. Either way it prints the licence notice, including the dataset's own terms: non-commercial research and teaching only, and no attempt to re-identify people or companies. The variable records an acknowledgement, not permission.
- **Rows:** processes with a résumé-sent date and at least 60 days of follow-up.
- **Label:** "interview recorded within 60 days". A missing interview may be a withdrawal or an unrecorded event, not a company's no.
- **Split:** each row by its **own** sent date, 60% train, 20% calibrate, 20% test. Drop from calibrate and test any row whose candidate-job pair appears in an earlier split. Drop training and calibration rows whose 60-day window ends after the next block starts.
- **Inputs:** only what was known on the sent date. Never `last_stage_reached`, `end_of_process_date`, later stage dates, or inferred sex, nationality or age.
- **A job's past rate** uses only processes sent more than 60 days before the current sent date, with and without an interview alike.
- **Policies:** send all; the job's smoothed past rate; skill overlap; logistic regression.
- **Report:** interview rate at 10, 30, 50 and 100% sent; Brier score; a no-interview limit stated on the calibration block and compared with the test block. Intervals resample jobs.
- **Expect little.** The test block has at most about 1,420 rows before exclusions. The adapter prints the real count and a job-clustered minimum detectable difference before any test result is viewed. The process drifts over time, so call this a stress test, never a guarantee.
- **Stop rule:** if the past rate wins on the calibration block, report that and stop.
- **Output:** `reports/private/`, git-ignored. Rule R4 applies: nothing from it enters this repo. `/limits` says only "Adapter built and tested on invented rows. No result on real data is reported here." With written permission from the authors, a summary goes in a separate research repo and `/limits` links to it.
- **CI:** a 40-row invented fixture with the same columns. Tests cover the split, the exclusions, the past-rate window, and a planted future-information leak that the leak check must catch.

## 8. Reporting rules

1. `make report` writes `reports/report.json` and `reports/report.md`. Every number on any page comes from that JSON, and a test compares them.
2. Beside every zero, print its upper bound. For 0 of 120 people that is 2.5% (one-sided 95%).
3. Print the denominator, label source and interval method with every rate.
4. If a baseline wins, the sentence naming the winner comes before any explanation.
5. Intervals describe *this synthetic panel*, not real users.
6. Report by role family and experience band as descriptive only.
7. No number enters the demo script or case study until the report contains it.
8. A failed target stays failed. Record it in `/limits`.
9. Gains and losses for one person are titled "Estimated gains and losses", and every row shows its label source.
