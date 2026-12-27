# morning-read. Every target runs with no network and no API key unless it says otherwise.
UV ?= uv
RUN := $(UV) run
PYTEST := $(RUN) pytest -q
T := tests/morning_read

# Every folder under $(T) stands in one of these two lists. `make check` runs IN_CHECK, which does
# not mean accepted: a milestone is accepted by its own command (`make m6b`, `make m7a`, ...).
# BEING_BUILT holds milestones whose tests are written before their code.
IN_CHECK := m1 m2 m3 m4 m5 m6a m6b r1 m7a m7b m8 m9 discovery
BEING_BUILT :=

.PHONY: setup lint types check-license check-claims check \
        m1 m2 m3 m4 m5 m6a m6b m6 r1 m7a m7b m7 m8 m9 \
        discovery m10 sim report after-removal demo verify

setup:
	$(UV) sync

lint:
	$(RUN) ruff format --check .
	$(RUN) ruff check .

types:
	$(RUN) mypy --strict src/morning_read

# Nothing in git, now or in history, that docs/DATA.md section 5 keeps out.
check-license:
	$(RUN) python scripts/check_license.py

# No published text makes a claim the rules forbid.
check-claims:
	$(RUN) python scripts/check_claims.py

# Quick pass over the folders in IN_CHECK: under 5 minutes, reduced simulation counts.
check: lint types check-license check-claims
	MR_FAST=1 $(PYTEST) $(addprefix $(T)/,$(IN_CHECK))

m1:
	$(PYTEST) $(T)/m1

m2:
	$(PYTEST) $(T)/m2

m3:
	$(PYTEST) $(T)/m3

m4:
	$(PYTEST) $(T)/m4

m5:
	$(PYTEST) $(T)/m5

m6a:
	$(PYTEST) $(T)/m6a

m6b:
	$(PYTEST) $(T)/m6b

m6: m6a m6b

# The first release in a real browser, where the system allows it with no network but loopback.
r1:
	$(RUN) python $(T)/r1/offline.py python -m pytest -q $(T)/r1

m7a:
	$(PYTEST) $(T)/m7a

m7b:
	$(PYTEST) $(T)/m7b

m7: m7a m7b

m8:
	$(RUN) python $(T)/r1/offline.py python -m pytest -q $(T)/m8

m9:
	$(PYTEST) $(T)/m9

# Offline discovery checks use invented rows, even without the optional packages.
discovery:
	$(PYTEST) $(T)/discovery

m10: discovery

# Full false-verdict simulation. Takes several minutes: run it in the background.
sim:
	$(RUN) python -m evals.simulate
	@test ! -f evals/measured_variances.json || $(RUN) python -m evals.simulate \
		--settings evals/measured_variances.json --out reports/power.json

# Rebuilds reports/report.* from committed files. A new look at the evaluation people is
# `python -m evals.run --reason ...`.
report:
	$(RUN) python -m evals.report

# After `mr remove`: makes the files again that depended on the posting, in order. After a scored
# run it leaves the risk model and the variances as they were scored.
after-removal:
	$(RUN) python -m evals.after_removal

# Each milestone below replaces its stand-in. Until then the target fails, so that nothing
# takes "nothing to be done" for a pass.
PORT ?= 8000
demo:
	$(RUN) mr build-db
	$(RUN) python -m evals.build_labels
	$(RUN) python -m evals.build_judge_labels
	$(RUN) python -m morning_read.web --port $(PORT)

# Everything, for a fresh clone after `make setup`: no key, no network, one line a step at the end.
# Takes far longer than `make check`: run it in the background.
verify:
	$(RUN) python $(T)/r1/offline.py python scripts/verify.py
