# HANDOVER

This page is for the owner. It lists what only you can do, in enough detail to do it without having watched the build. Results are not repeated here: read them in [RESULTS.md](RESULTS.md) or on `/limits`.

The build is done without any of these seven actions ([MILESTONES](MILESTONES.md) section 3). Until you do one, `/limits` shows its status as open.

| Action | Needed for | Can it wait? |
|---|---|---|
| 1. Wrong pick | The first 20 seconds of the video | Yes |
| 2. Reference fields | "Checked by a person: N of 50" | **No.** It needs posting texts that disappear as jobs close |
| 3. Labellers | Grades from people for numbers 3 and 4 | **No.** Same reason |
| 4. Daily capture | A future rate of closed jobs | Yes |
| 5. JTH | The hiring-outcome test | Yes |
| 6. Hosting | A link you can send | Before the message |
| 7. Video and message | Sending the work | Last |

## Before you start

**Set up.** You need git, [uv](https://docs.astral.sh/uv/) and a full clone, not a shallow one, because tests read the history. Run `make setup` once, with network. Commands below start with `uv run` and are run from the top folder.

**Get the posting texts back soon.** Full posting texts are never in git, so your clone has none. Actions 2 and 3 need them.

```
uv run mr refetch
```

This asks the job boards again and restores the text of every frozen posting that is still online and unchanged. It lists those that changed or closed. Their text cannot be restored this way, and each day more will be on that list. The full set from the day of the capture is only on the disk of the build session, under `data/raw/`.

**How a new input reaches the page.** Actions 2 and 3 add files under `evals/human/`. The report treats a change there as a new look at the 120 evaluation people, and records it. So the order is always:

1. Commit the new input files.
2. Run `make report`. Before the first scored run this is enough.
3. After the first scored run it stops with "changed since the scored run". Then run the next command, with your own reason. It adds a line to `evals/panel_use.jsonl`, and the count on `/limits` goes up. That is intended.

   ```
   uv run python -m evals.run --reason "Grades from people added"
   ```
4. Commit `reports/report.json`, `reports/report.md` and `evals/panel_use.jsonl`. `docs/RESULTS.md` is generated from the same report, so it must be regenerated too.
5. Run `make check`, push, and rebuild the hosted image. The report is copied into the image when it is built.

**For every commit.** Name the files one by one; never add a whole folder. Never edit a number by hand. Never squash, rebase or force-push, and merge the pull request with a merge commit: tests read the history to show that rules came before results. Never commit `.env`, or anything under `work/`, `data/raw/`, `data/licensed/` or `reports/private/`.

## 1. Find a wrong pick by hand

**Why only you.** The example must come from your own Elip account, and you are the one person allowed to use it for this project. The build did not touch Elip with code, a browser tool or a scraper (rule R1 in [SPEC](SPEC.md) section 7). The repository says nothing about its internals or faults. Keep both of these true.

**Steps**

1. Reread the EULA and the Company Terms linked from rule R1.
2. Sign in yourself and look through your own picks. Use no script, extension, agent or scraper.
3. Choose one job that was wrong *for you*, for a reason you can say in one sentence.
4. Prefer a reason the demo can also show, such as the years of experience asked for. [DEMO](DEMO.md) section 2 follows your clip with the same *kind* of job from a public posting.
5. Record a clip of at most 20 seconds. Check every frame for other people's names, messages and personal details.

**What it produces.** One clip, used only in the first 20 seconds of the video (action 7). DEMO says to send it as an unlisted link to the company only.

**Commit.** Nothing. The clip, screenshots, the job, and your notes about it stay with you. Do not post them anywhere.

**What changes on the page.** Nothing. If you have no clip, the video starts at 0:20 and does not mention or show an Elip page.

## 2. Hand-check 50 reference fields

**Why only you.** The reference fields were read by a model, twice, and settled by a model. Agreement between such readers does not show that they are right. Only a person can check that, and no agent may fill in the sheet. The import refuses rows that name an agent, but it cannot prove that a person did the work. That rests on you.

**Steps**

1. Run `uv run mr refetch`, then:

   ```
   uv run mr refcheck export
   ```

   The export needs the text of **every** frozen posting, not only the 50 drawn. If one is missing, it stops and says how many are gone. Then it can only be run where the full texts still are (see "Before you start"). Do not work around this by editing a frozen file.
2. Open the folder `work/refcheck/`. It holds `sheet.csv`, `field_guide.md`, `README.txt` and the full texts under `texts/`.
3. For each row, open the file named in `text_file`. Decide by the rules in `field_guide.md` whether the posting says what `value` and `state` say.
4. Fill in three columns: `agrees` is `yes` or `no`; `note` is optional and in your own words, never pasted from the posting; `checked_by` is `owner`.
5. Save it as CSV under the same name, and leave the other columns alone. If a spreadsheet program reformats `value`, the import refuses the row.
6. Store the result:

   ```
   uv run mr refcheck import
   uv run python -m evals.fields_report
   ```

You can stop halfway. Empty rows are skipped, and the count is the number of rows you filled in. Go on in the same sheet and import again: each import replaces the one before.

**What it produces.** `evals/human/refcheck.jsonl` and a new `reports/fields.json`.

**Commit.** Those two files, then follow "How a new input reaches the page". **Never commit** `work/refcheck/`, which holds full posting texts.

**What changes on the page.** The card "Fields checked by a person" on `/limits` shows your count. The sentence beside the count is fixed text in `src/morning_read/web/limits.py`; if it still says the check is to come, it must change. If you disagree with a reference value, do not correct it: write `no` and let the report show it. The 50 were drawn field by field, mostly stated values, so the share that agrees is not a rate over all fields.

## 3. Recruit three labellers

**Why only you.** Fit was graded by a model. Independent people are the only cure, and only you can ask them, agree on payment and hold their consent. No agent may create, fill in, simulate or import a grade ([EVAL_PLAN](EVAL_PLAN.md) section 2.4). You cannot be one of the three.

There are 240 slots: whole mornings for number 3, and pairs that the rule change altered for number 4. Each person grades about 120 pairs. All three grade 60 of them, to measure how far people agree.

### Before the export

The slots are drawn from the first scored run of the 120 evaluation people and kept in `work/labels/sample.json`. **When this was written, no command wrote that file.** The draw exists in `evals/labels_sample.py`, and the export stops with a clear message if the file is missing. Ask for that command in a build session; do not write the file by hand.

Then find three people who did not work on the project and will grade alone, without an AI tool. Keep the list of who has which code outside the repository.

### Export and send

1. Run `uv run mr refetch`, so that the postings drawn have their full text.
2. Write the pages. The sentence about payment is yours, and goes on the consent sheet word for word:

   ```
   uv run mr labels export --payment "This is not paid."
   ```

   It prints the number of pairs and the expected hours for each person. If a text is missing it stops. `--allow-missing` leaves those slots off every page and counts them as lost. That loss is not random, because closed and changed jobs are the ones that go, so use it only when a refetch does not help.
3. Send each person their one page: `r1.html`, `r2.html` or `r3.html` from `work/labels/for_raters/`. **Never send** `work/labels/owner_only/`. Its key says why each pair was chosen.

The page works offline and sends nothing. It opens with the consent sheet: the purpose (a job application), the time, the payment, what is published, and how to withdraw. A pair can be graded only after the end of the posting was on screen. The page does not show the model's grade, the policy or the decision. "Save my file" saves a file such as `labels-r1.jsonl`, which the person sends back to you.

Once the pages exist, a new export is refused, because pages may already be with people.

### Import

```
uv run mr labels import labels-r1.jsonl labels-r2.jsonl labels-r3.jsonl
uv run mr labels status
```

You can import one file at a time. A second file from the same person replaces the first. `status` shows which slots are still open. The import refuses a file if it holds:

- a row without consent and its date, or with a consent date in the future;
- a row marked synthetic, or a rater code that names an agent;
- a code that is unknown or has withdrawn, or two codes in one file;
- a pair that was not given to that person, or the same pair twice;
- neither a grade from 0 to 3 nor "cannot tell", or both.

If the employer of a posting asked for its removal, grades on it are left out and counted. Do not repair a file yourself. Ask the person to save it again.

### If someone withdraws

```
uv run mr labels withdraw r2
```

This deletes that person's stored grades and page, and closes the code for good. Delete the file they sent you too. Their slots stay drawn and count as lost. A lost grade is never filled in and never counted as good. The estimates use the grades that came back, with their weights rescaled to stand for all the drawn ones. That treats a lost grade as missing at random, which nobody can check, and `/limits` says so. Drawn, returned and lost are printed beside every result that uses grades from people.

If you find another person, `uv run mr labels replace r2` makes a page with the same pairs under a new code. This is optional.

### Publish

The consent sheet promises that people are told **before** their grades are published, and that they can withdraw until then. A push counts as publishing, and git keeps what was once pushed. So:

1. Wait until no more grades are expected. The stored files show why each pair was drawn, so an early push could influence people who are still grading.
2. Tell all three that you are about to publish, and give them time to say no.
3. Commit `evals/human/grades.jsonl` and `evals/human/slots.jsonl`, then follow "How a new input reaches the page".

**Never commit** `work/labels/`, the files people sent, their names, or anything that links a name to a code.

**What changes on the page.** The count of human labels goes up on every page and on `/limits`. Numbers 3 and 4 get rows for people alone and for the model corrected with people's grades. If that corrected range for mornings with a bad job lies wholly above the stated 1 in 10, the report says "stated risk not supported by human labels". Publish that too. Read `/limits` once more afterwards: some of its sentences are fixed text in `src/morning_read/web/limits.py`, and one that says no grade has come back must then change.

## 4. Decide on daily capture

**Why only you.** It is a promise to call the employers' job boards every day from your account, and to answer removal requests. The build ships it switched off.

**What it would give you.** Only captured days can show how many jobs had closed by the time they were sent. The published mornings are rebuilt from one capture, so they cannot.

**What it would not change.** A capture never changes the frozen postings, the people, the report or any verdict. `uv run mr freeze` works once and now refuses, because `data/frozen/LOCK.json` exists. A new set of postings would need every reading, grade and result made again, so treat it as a new project. Captured days are reported separately and never mixed with rebuilt ones ([DATA](DATA.md) section 4).

**To capture by hand,** on one computer, so that the days stay together:

```
uv run mr preflight
uv run mr capture
```

`preflight` asks each host for one reply and rewrites `reports/preflight.json`. `capture` reads every board in `data/boards.yaml`, takes about two minutes and writes `data/raw/` with the day's date. It also prints how many jobs have closed so far. A job counts as closed only after two complete readings without it.

**To capture on a schedule,** add a `schedule` entry to `.github/workflows/capture.yml`; GitHub runs schedules from the default branch only. Each run starts on an empty machine and keeps only a manifest of ids and hashes, for 90 days. So it does not add up closed jobs by itself, and it keeps no text. You would have to download the manifests.

**Rules that stay in force** (DATA sections 1, 3 and 5)

- Only the public Greenhouse, Lever and Ashby feeds. Never Elip, LinkedIn, Naukri, Indeed, or a page behind a login or bot check.
- One request per second per host, and at most three tries. The code does this; do not speed it up.
- Reading a public feed is not permission to republish it. Do not upload payloads, not even as a workflow artifact.

**Commit.** `reports/preflight.json` if you want the new check on record, and the workflow file if you add a schedule. **Never commit** `data/raw/`.

**What changes on the page.** Nothing yet. "Captured days" on `/limits` is fixed text, and nothing turns captured days into a closed-job rate. That is a small build job for later.

**Suggestion.** Leave the schedule off until someone needs a closed-job rate.

## 5. Ask the JTH authors before using that data

**Why only you.** The dataset is licensed for non-commercial use (CC BY-NC 4.0), and its own terms allow research and teaching only. A job application may fall outside that. Only the authors can say, and only you can ask. The build did not download the data. The command was written without seeing the files and tested on invented rows.

**Steps**

1. Find the authors' contact on the [dataset's page](https://zenodo.org/records/21390581).
2. Ask in writing whether you may run your test on it, and whether you may use the results **in a job application**. Say that this project accompanies one.
3. Wait for a written answer and keep it. No answer means no.
4. If they agree, download the files yourself into `data/licensed/`, which git ignores.
5. Compare the real header with `src/morning_read/adapters/jth/columns.py`. All names there but two are guesses, and so is the shape: one CSV, one row per process. Correct the names there. If a column is missing, the run stops and names it.
6. Run it:

   ```
   MR_ACCEPT_JTH_NC=1 uv run mr jth --data data/licensed/jth.csv
   ```

   Use your own file name. Without the variable the command prints the licence notice and exits with code 3. The variable records that you have read the terms. It is not permission. `--as-of` sets the last day the file covers, if that is not its latest date.

**What it produces.** Files in `reports/private/`, which git ignores. If the simple past rate wins on the calibration block, the run says so and stops. That is a result, not a fault.

**Commit.** Nothing. **Never commit** the data, any row, any result or total made from it, or a model trained on it. Do not put a figure from it in the demo, the video or the message. With the authors' written permission, a summary goes in a **separate** research repository, never in this one.

**What changes on the page.** Nothing by itself. `/limits` still reports no result on real data. With permission and a separate repository, it may link there.

## 6. Host the container

**Why only you.** It needs your account, your address and perhaps your money.

**What was tested.** The image was not run in the build session, which had no Docker daemon. There, the same app ran as a normal process with outbound network blocked. The image itself is built and tested, with no network, by the GitHub workflow `r1`. **Check that `r1` passed on the exact commit you host.**

**Steps**

1. Look at the pages without Docker: `make demo`, then open `http://localhost:8000`.
2. Commit everything and run `make verify` on that commit. For the first release `make r1` is enough; for the full demo also run `make m8` ([DEMO](DEMO.md) section 5).
3. Build the image. This step needs network:

   ```
   docker build --build-arg MR_COMMIT=$(git rev-parse HEAD) -t morning-read .
   docker run --rm -p 8000:8000 morning-read
   ```
4. In a second window, ask `/healthz`. It should say `ok` and show your commit:

   ```
   curl http://localhost:8000/healthz
   ```
5. Put the image on any host with 1 GB of memory. The app listens on port 8000 over plain HTTP, so let the host add HTTPS. Point its health check at `/healthz`.
6. Run **one** copy. Edits by a visitor live in that copy's memory only.
7. Switch off any logging of request bodies at the host. The app keeps no access log, and visitors are told that nothing is saved.
8. Block outbound network if the host allows it. The app needs none.

**No key.** The app calls no model and needs no secret. Set none. The image holds only what `Dockerfile` copies, and `.dockerignore` keeps out `.env`, raw texts, licensed data and private reports.

**Commit.** Nothing is needed. **Never commit** a host's token, password or key file.

**What changes on the page.** Nothing, except that `/healthz` names the commit. Build and deploy again after each new report.

## 7. Record the video and write the message

**Why only you.** The video is your own account, in your voice. The message is written by you, by hand (DEMO section 5). No agent should draft it.

**Before recording**

1. Finish action 6, and open the hosted link on a phone.
2. Open every posting linked from the walkthrough. If one has closed, run `uv run mr refetch`, commit `data/refetch_status.jsonl` (opening ids, dates and a status only), then run `make demo` again or build a new image: the opening example on `/` is chosen again and skips any job the refetch found gone or changed. The frozen files and their dates do not change.
3. Read the page aloud. Note any word you would have to explain.
4. Fill in the brackets of the script in [DEMO](DEMO.md) section 2 from `reports/report.json`, on your own copy. Do not write the figures into DEMO.

**The outline.** The full words are in DEMO section 2.

| Time | Show | Point |
|---|---|---|
| 0:00 to 0:20 | Your clip from action 1 | A job you were sent, and why it was wrong for you |
| 0:20 to 0:50 | `/` | The sentence, the typed field, the check, the reason |
| 0:50 to 1:20 | `/changes` | The result first, both effects, one person who gains and one who loses |
| 1:20 to 1:35 | `/changes`, self-test | What the planted changes showed |
| 1:35 to 2:00 | `/limits` | What you would cut, and what is not solved |

**While recording and writing**

- Say an unflattering result in the same words as a good one. "Not enough evidence" is a fine line.
- Say that the people are invented, and who or what did the grading.
- The answer to "what I would cut" is yours. The build has not written one.
- Use no figure that is not in the report, and nothing from the JTH data.
- Do not call this the earliest or only work of its kind. [PRIOR_ART](PRIOR_ART.md) credits what it builds on.

**What it produces.** A two-minute video and a message, both outside the repository.

**Commit.** Nothing. Keep the video, the clip, the message and all names out of git.

**What changes on the page.** Nothing.

## Also yours

- **Merge the pull request,** with a merge commit.
- **Answer removal requests.** An employer can ask through the issue tracker named in `NOTICE`. Run `uv run mr remove --opening ID` with the opening's id, then `uv run mr build-db` and the report steps above. The command names any file that still holds the posting. Then deploy again.

## Decisions the owner can overrule

The [build log](BUILD_LOG.md) records every choice. These are the ones it leaves to you.

**1. Which skill names count (rulebook amendment 11, under `## M6`).** The evaluation plan calls a pair bad when too few of the posting's skills are on the person's card. Cards draw their skills from a fixed table, and most skill names in real postings are not in it. Read word for word, the rule called nearly every pair bad. The build counts only names that a card could hold. The threshold and the minimum number of skills did not change. This is the one place where the build reads that part of the plan more narrowly than its words. It was decided on the 40 dev people, before any label, risk model, threshold or result existed for the others. The log gives both counts, and two other readings that were measured and rejected.

**2. The removal contact in `NOTICE`.** It is the issue tracker. You may add an email address by hand. This costs nothing.

**3. The wording on payment, and replacing a rater who withdraws.** Both are yours (action 3). They cost nothing, but the payment line cannot change once the pages are out.

You already decided six points of the specification yourself. They are in the log under "Changes to the specification made on the owner's instruction". One of them set a value in the verdict rule, which is a closed file.

**What overruling costs after the freeze.** The first item sits in `evals/score.py`. `evals/GATE_FROZEN.json` closes that file, together with `stats`, `gate`, `replay`, `evals/reference_checks.py`, `evals/verdict_rule.yaml` and `evals/fit_policy.md`. A change to any of them needs, in this order:

1. The change, committed, with a note in the build log that gives the reason and says which results you had already seen.
2. A new numbered freeze entry, committed. Put today's date in place of `YYYY-MM-DD`:

   ```
   uv run python -m evals.freeze --reason "Why it changed" --at YYYY-MM-DD
   ```
3. Nine **new** planted changes, six harmful and three harmless, by another agent that has seen neither the earlier ones nor any result. Its instructions are in `evals/planted_changes.md`.
4. For the skill rule, new code labels, and so a new risk model and threshold. Then the wide panel, committed, then the self-test, then a new scored run.

Keep the earlier result in view beside the new one. Never change a margin, a threshold, a prompt, a policy text or a person because of a result. If you only dislike an outcome, publish it as it is.

## What was not run here

From the build log. Each is a gap in what was tested, not a known fault.

- **Live model mode.** It was never run against the real service. Its request was checked by hand with a stand-in and no network. Model names and prices were not checked again online. Recheck `prices.yaml` before any live run, and keep the key in `.env` only.
- **The container.** It was not run in the build session (action 6).
- **The JTH command on real data.** Its column names are assumed (action 5).
- **Any grade or check by a person.** Tests use invented files, which the real import refuses (actions 2 and 3).
- **More than one captured day.** Whether a job had closed when it was sent is not measurable yet (action 4).
