# 0005. The fixed comparison sets the verdict

## The usual approach

Let each version tune its own threshold, then compare the two tuned systems. That is what would run in
practice, so it looks like the fair test. A stricter variant computes both comparisons and keeps the
worse result.

## What was chosen

The new policy runs with the old policy's λ. Only this fixed comparison can give SHIP, BLOCK, NOT ENOUGH
EVIDENCE or NO CHANGE. Both runs see the same people, postings, fields and seeds, and each keeps its own
history of slates.

The recalibrated comparison, in which each policy gets its own λ, is computed as well. It has effects
and intervals but never a verdict word. `replay.compare` and `replay.recalibrated` are separate
functions, and only the first one can return a verdict.

## Why

λ comes from 80 people, so it is noisy. If both sides choose again, part of the difference between
them is noise in two thresholds and not an effect of the rule. With λ held still, it is a known
constant and a bootstrap over the evaluation people is the right interval.

An earlier draft took the worse of the two. A design-phase simulation showed that this blocks harmless
changes too often. The current simulation keeps it as a baseline: in `reports/sim.json`, compare
`block` for the harmless cases with `worse_of_two_block` under `assumptions.case_details`.

The recalibrated view still matters. A worse policy can earn a stricter threshold and turn bad jobs
sent into good jobs lost. Showing both effects makes that visible.

## Where it still fails

- **The verdict is about a setup that might not be the one released.** A team that recalibrates after
  SHIP runs something the verdict did not test.
- **The stated risk does not carry over.** λ was chosen for the old policy. At that λ, the 10% promise
  does not cover the new one. The SHIP rule only looks at its point estimate.
- **A policy that is better only with its own λ can be blocked.**
- **The recalibrated interval redraws people, not employers.** It leaves out the clustering of jobs by
  company that the fixed comparison allows for, so it can be too narrow.
- **Both views share five mornings and one set of postings.** Leaving out one morning or one company shows
  how fragile an effect is, but it cannot stand in for new days.
- **BLOCK can be a matter of taste.** A change that adds good jobs and bad ones is blocked on the bad
  ones. The two effects are reported apart so that a reader can disagree.
