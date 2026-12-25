# morning-read

A release check for the part of a career agent that decides what is worth sending.

Given a change to the matching rules, it replays the old and new rules over the same
synthetic people and the same mornings of real public job postings, estimates who gets a
better or worse morning, and blocks the change if the harm is measurable.

Status: specification complete, build in progress.

- What is built and the claim it tests: [docs/SPEC.md](docs/SPEC.md)
- How it is measured: [docs/EVAL_PLAN.md](docs/EVAL_PLAN.md)
- Components and schemas: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/SCHEMAS.md](docs/SCHEMAS.md)
- Data sources and licences: [docs/DATA.md](docs/DATA.md)
- Build order and acceptance tests: [docs/MILESTONES.md](docs/MILESTONES.md)
- The demo: [docs/DEMO.md](docs/DEMO.md)
- Work this builds on: [docs/PRIOR_ART.md](docs/PRIOR_ART.md)

All people in this project are synthetic. Job postings belong to their employers.
