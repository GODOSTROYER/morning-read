# 0001. Slate before gate

## The usual approach

Score every job, drop those above a risk threshold, and fill the day's list with the best of what is
left. When one job is refused, the next one takes its place. The list stays full.

## What was chosen

The three places of a morning are filled first, without looking at the threshold λ. Only then does the
gate decide SEND, ASK or HOLD for each place. A held place stays empty. It also counts as used: the
same job is not offered to that person again for 14 days, unless the posting or the person's
preferences change.

The code keeps the two stages apart. `engine.run_slates` does the pool, repeats, checks, risk and
limits, and takes no threshold. `engine.decide` applies one. A slate can therefore be built once and
tried at every point of the 201-point grid.

## Why

λ is chosen by conformal risk control. That method needs a loss that can only rise as the threshold
loosens, so a stricter threshold must never add a send.

Within one morning, refilling would change little: the places go to the lowest risks, so the next job
is riskier and faces the same threshold. The trouble is the days after. If history counted sends and
not places, today's threshold would decide which jobs are repeats tomorrow, and a stricter one could
bring in a bad job later in the week. A cap on one job across people would link them in the same way.
Fixing places first removes both links. `test_a_stricter_threshold_never_adds_a_send` in `tests/morning_read/m6a/test_engine_week.py`
checks the result over whole generated weeks.

There is a second gain. Slates do not depend on λ, so the pairs to be judged can be listed before
anyone knows what would be sent.

## Where it still fails

- **A held good job is lost for the week.** The 14 days are longer than the five mornings. Unless
  something changes, the job is not offered again. `replay.losses_by_stage` counts such jobs under
  `gate_hold`.
- **Mornings can be empty.** The design accepts this as a cost. Read coverage and empty mornings beside
  the bad-morning rate in `reports/report.json` once it exists. For simulated panels, see
  `mean_empty_mornings` and `mean_good_jobs_kept` under `assumptions.case_details` in
  `reports/sim.json`.
- **Three places are a hard ceiling.** A person with six good jobs on one morning gets at most three.
- **The repeat rule knows ids, not jobs.** An employer that lists almost the same job twice can take two
  places on two mornings. `data/near_duplicates.jsonl` lists the cases found in the frozen corpus.
- **The order of steps proves only one thing:** sends are nested. It says nothing about whether the
  risk score is any good.
