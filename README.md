# morning-read

A release check for the part of a career agent that decides what is worth sending.
Given a change to the matching rules, it replays the old and new rules over the same synthetic people and the same mornings of real public job postings.
It estimates who gets a better or worse morning, and blocks the change if the harm is measurable.

**Status.** The [scored release](docs/RESULTS.md) includes the missed targets. The [status table](docs/HANDOVER.md#status) tracks remaining work. Full verification still fails on the [owner's licence review](docs/handoff/AUDIT_STATUS.md#102-the-licence-scan).

## Try a decision in a minute

Run `make setup`, then `make demo`. Open [Find similar work](http://127.0.0.1:8000/discover) or follow the link on **Paste a posting**.

1. The invented Bengaluru role requires office visits. Keep the streaming duty and look at the hours that rule out a different remote job.
2. Change the end of the day to 17:30 and check again. Compare the two ranks. Read the video job to see where shared words mislead the search.
3. Clear the leadership fact. The payment role now needs confirmation. A change from OR to AND also changes who qualifies.

Try [a feed with swapped tags](http://127.0.0.1:8000/discover/drift), [a bilingual refusal](http://127.0.0.1:8000/discover/hinglish) or [a city exception](http://127.0.0.1:8000/discover/scope). All examples work offline with invented inputs. They leave the scored release unchanged.

The [separate experiment](experiments/discovery/README.md) measures title recovery across synthetic Kaggle sources, occupation recovery from O*NET® tasks, remote slots and experience bounds. See the [generated results](experiments/discovery/RESULTS.md), including where matching labels were absent. Human usefulness remains unmeasured.

## What it is not

- Not a job search, a matching product or a chat agent. It sends nothing to anyone.
- Not a test on real users. The people are invented, and the mornings are rebuilt from one capture of public postings.
- Not proof that a match is good. Fit is scored by code or by a model, and each page says which, until independent people have graded a sample.
- Not connected to Elip. It uses no Elip data and makes no statement about how that product works.

## Run it

You need a POSIX shell (on Windows, Git Bash or WSL), git, `make` and [uv](https://docs.astral.sh/uv/). uv brings Python 3.12. No command here needs an API key.

| Command | What it does | What it needs |
|---|---|---|
| `make setup` | Installs the pinned packages | Network, once |
| `make demo` | Builds the database from committed files and serves `http://localhost:8000` | No network after setup |
| `make m10` | Checks discovery examples, holdouts and generated evidence | No network or extra data |
| `make check` | Lint, types, licence and claims scans, and a quick run of the tests | No network after setup, and a full clone |
| `make verify` | Runs everything from a clean state and ends with one line a step. It fails while any part of the build is not done: see the status table. It takes long, so run it in the background | No network after setup, and a full clone |

- Use another port with `make demo PORT=9000`.
- Clone with the whole history, not a shallow copy. Tests read it to show that the rules were fixed before the results.
- The browser tests use the Chromium named in `MR_CHROMIUM`, or the one that Playwright installs: `uv run playwright install chromium`. That download needs network once.
- `uv run mr --help` lists the other commands. `mr preflight`, `mr capture` and `mr refetch` use the network. The optional discovery download requires an explicit `--fetch`.

With Docker, the same demo runs from one image. Building it needs network; running it does not.

```
docker build --build-arg MR_COMMIT=$(git rev-parse HEAD) -t morning-read .
docker run --rm -p 8000:8000 morning-read
```

## Results and limits

- **Results:** [docs/RESULTS.md](docs/RESULTS.md), generated from `reports/report.json` once there is a scored report. No result is typed by hand, here or there.
- **Limits:** the page `/limits` in the demo lists missed targets first, then what is unproven.
- **What went wrong, and every choice made on the way:** [docs/BUILD_LOG.md](docs/BUILD_LOG.md).

A missed target is published as missed. "Not enough evidence" is a normal verdict.

## How it works

1. For each person and each open job, the rules decide SEND, ASK or HOLD. A person gets at most three jobs a morning, and often none. Each decision traces back to the posting and to the person's own words.
2. The change check runs an old and a new version of the rules on 240 invented people and five mornings, and judges the result on the 120 who were not used to build it or to set the threshold. It counts good and bad jobs sent to those 120, puts an interval around each difference, and gives a verdict: SHIP, BLOCK, NOT ENOUGH EVIDENCE or NO CHANGE.
3. The check is itself tested on changes planted on purpose. Some are harmful and some harmless, and half are written after the check is frozen.

No model is called while you use the pages. Answers that a model gave earlier are stored and labelled as recorded.

## Documents

| Read | For |
|---|---|
| [docs/SPEC.md](docs/SPEC.md) | What is built and the claim it tests |
| [docs/EVAL_PLAN.md](docs/EVAL_PLAN.md) | How it is measured, and the rule behind each verdict |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | The components |
| [docs/SCHEMAS.md](docs/SCHEMAS.md) | The record formats |
| [docs/DATA.md](docs/DATA.md) | Data sources, licences, and what is and is not in git |
| [docs/MILESTONES.md](docs/MILESTONES.md) | Build order and acceptance tests |
| [docs/DEMO.md](docs/DEMO.md) | The demo |
| [docs/decisions/](docs/decisions/README.md) | Eight decision records, one page each |
| [docs/PRIOR_ART.md](docs/PRIOR_ART.md) | Work this builds on |
| [docs/BUILD_LOG.md](docs/BUILD_LOG.md) | Choices, failures and what was not run |
| [docs/HANDOVER.md](docs/HANDOVER.md) | What only the owner can do next |

## Data and licence

All people in this project are synthetic. Job postings belong to their employers.
The repository keeps titles, links, dates, typed facts and short quotes, never full postings.
[NOTICE](NOTICE) says how to have a posting removed. The repository has no open-source licence file.
