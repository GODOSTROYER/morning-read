# morning-read. Every target runs with no network and no API key unless it says otherwise.
UV ?= uv
RUN := $(UV) run
PYTEST := $(RUN) pytest -q
T := tests/morning_read

.PHONY: setup lint types check-license check-claims check \
        m1 m2 m3 m4 m5 m6a m6b m6 r1 m7a m7b m7 m8 m9 \
        sim report demo verify

setup:
	$(UV) sync

lint:
	$(RUN) ruff format --check .
	$(RUN) ruff check .

types:
	$(RUN) mypy --strict src/morning_read

# Quick pass over everything finished so far: under 5 minutes, reduced simulation counts.
check: lint types
	MR_FAST=1 $(PYTEST) $(T)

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

r1:
	$(PYTEST) $(T)/r1

m7a:
	$(PYTEST) $(T)/m7a

m7b:
	$(PYTEST) $(T)/m7b

m7: m7a m7b

m8:
	$(PYTEST) $(T)/m8

m9:
	$(PYTEST) $(T)/m9
