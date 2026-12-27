# HANDOVER

This page is for the owner. It lists what only you can do, in enough detail to do it without having watched the build. Results are not repeated here: read them in [RESULTS.md](RESULTS.md) or on `/limits`.

These seven actions can wait until after the build ([MILESTONES](MILESTONES.md) section 3). **This page is the list of your actions; `/limits` is not.** `/limits` has cards on what four of them would bring: fields checked by a person (action 2), grades from people (action 3), captured days (action 4) and real hiring outcomes (action 5). The first two count what has come in. When this was written, the other two were fixed text that does not change when you act, and the other actions had no card.

| Action | Needed for | Can it wait? |
|---|---|---|
| 1. Wrong pick | The first 20 seconds of the video | Yes |
| 2. Reference fields | "Checked by a person: N of 50" | Yes, with the copy you were given. A new export loses fields as jobs close |
| 3. Labellers | Grades from people for numbers 3 and 4 | It cannot start before the scored run (see [Status](#status)). After that, do it soon if you do not have the zip of posting texts |
| 4. Daily capture | A future rate of closed jobs | Yes |
| 5. JTH | The hiring-outcome test | Yes |
| 6. Hosting | A link you can send | Before the message |
| 7. Video and message | Sending the work | Last |

## Status

The one place that says how far the build is. Other passages here and in the [README](../README.md) point to it.

| Step | State | What shows it is done |
|---|---|---|
| Freeze of the check | Done | `evals/GATE_FROZEN.json` |
| Self-test on planted changes | Done | `reports/selftest.json` |
| Judging of fit by a model | Done | The full plan is accounted for in `fixtures/judge_fit/` and the pack records |
| Scored run on the 120 evaluation people | Done | `docs/RESULTS.md` |
| Full demo (M8) | Done | `m8` stands under `IN_CHECK` in the `Makefile` |
| `make verify` passes | Not yet | It ends with "all steps passed". It runs already, and it fails while a step above is not done |

The first 110 judge packs used Claude Opus 5.5 medium. After an interruption, the owner chose GPT-6.3 Astra High for unanswered packs and retries.
The ungraded sample is committed. The draw, accepted recordings and any retries are documented in [the M7 log](BUILD_LOG.md#m7). The [results](RESULTS.md) describe the combined judge. Its quality check does not establish how well either recorder works alone.

**Before merging, review the licence findings.** The three older versions of project text are described in [finding 102](handoff/AUDIT_STATUS.md#102-the-licence-scan). Only the owner can clear the exact historical versions. Leave future versions subject to the same limit. Keep the earlier commits, including the unsigned ones. This is why the licence scan, M1 and full verification are red.

## Before you start

**Set up.** The commands are written for a POSIX shell, as on Linux and macOS. On Windows use Git Bash or WSL; PowerShell does not accept all of them. The full build uses Linux. The Windows checks cover selected commands and the browser launcher. You also need `make`, git, [uv](https://docs.astral.sh/uv/) and a full clone, not a shallow one, because tests read the history. Run `make setup` once, with network. Commands are run from the top folder.

**Get the posting texts soon.** Posting text is never in git, so your clone has none. Action 3 needs it, and so does a new export in action 2. There are two ways to get it:

- **From the zip the build session gave you,** outside git. It holds two files for each of the 700 frozen postings: the text, in `data/raw/text/`, and the listing record, in `data/raw/structured/`. Unzip it at the top of your clone. This is the only way to get every text. Never commit the zip.
- **From the job boards:**

  ```
  uv run mr refetch
  ```

  This restores only postings that are still online and unchanged. It lists the others, and that list grows. It also writes `data/refetch_status.jsonl`, with opening ids, dates and a status only. Commit that file.

Then check what you have:

```
uv run mr corpus-verify --texts
```

It compares the two files of each posting with the frozen hash, says how many match, and lists the ids that are missing or altered. An altered one fails the check. A missing one fails it only with `--require-all`, which is the option to use after unzipping.

With these files, `uv run mr refcheck export` and `uv run mr fields build` need no network. `uv run mr labels export` needs none either, but it also needs the committed sample (action 3). `uv run mr packs export` reads its questions from `work/items/`, so the matching builder must run first: for the judge that is `uv run python -m evals.judge_plan items`, for readings of postings `uv run python -m evals.posting_items` with the name of the task. You need neither `fields build` nor `packs export` for the seven actions.

**How a new input reaches the page.** Actions 2 and 3 add files under `evals/human/`. The report treats a change there as a new look at the 120 evaluation people, and records it. So the order is always:

1. Commit the new input files. The next step refuses to run on uncommitted ones.
2. Make a new scored run, with your own reason:

   ```
   uv run python -m evals.run --reason "Grades from people added"
   ```

   It adds to `evals/panel_use.jsonl`, and the count on `/limits` goes up. That is intended. `make report` is not this step: it only rebuilds the last scored run, and stops if an input has changed since. Only if the build has made no scored run yet, use `make report` here; the first scored run belongs to the build.
3. Commit `reports/report.json`, `reports/report.md`, `docs/RESULTS.md` and `evals/panel_use.jsonl`. The run writes all four. `docs/RESULTS.md` first appears with the first scored report.
4. Run `make check`, push, and rebuild the hosted image. The report is copied into the image when it is built.

If the hand check and the grades are ready at about the same time, commit both and make one run.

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

1. Get the sheet, in one of two ways:
   - **Use the copy you were given.** The build session exported the sheet once, while every text existed, and handed it to you as a zip outside git. Unpack it so that `work/refcheck/sheet.csv` exists.
   - **Export it again,** after `uv run mr refetch`:

     ```
     uv run mr refcheck export
     ```

     For the same frozen fields this draws the same 50 and needs only their texts. If a posting is removed, set aside the old sheet, export a new one and check the selection again. The removal changes the draw. A field whose text is gone stays in the sheet as "text no longer available" and is not replaced by another. The export refuses to overwrite a sheet that is already there.
2. Open the folder `work/refcheck/`. It holds `sheet.csv`, `field_guide.md`, `README.txt` and the full texts under `texts/`.
3. For each row, open the file named in `text_file`. Decide by the rules in `field_guide.md` whether the posting says what `value` and `state` say.
4. Fill in three columns: `agrees` is `yes` or `no`; `note` is optional and in your own words, never pasted from the posting; `checked_by` is `owner`.
5. Save it as CSV under the same name, and leave the other columns alone. If a spreadsheet program reformats `value`, the import refuses the row.
6. Store the result:

   ```
   uv run mr refcheck import
   uv run python -m evals.fields_report
   ```

Leave a row empty if its text is no longer available; the import refuses an answer there and counts the row as unavailable.

You can stop halfway. Empty rows are skipped, and the count is the number of rows you filled in. Go on in the same sheet and import again: each import replaces the one before.

**What it produces.** `evals/human/refcheck.jsonl`, `evals/human/refcheck_unavailable.jsonl` if a text was gone, and a new `reports/fields.json`.

**Commit.** Those files, then follow "How a new input reaches the page". **Never commit** the zip or `work/refcheck/`, which holds full posting texts.

**What changes on the page.** The card "Fields checked by a person" on `/limits` shows your count. If you disagree with a reference value, do not correct it: write `no` and let the report show it. The 50 were drawn field by field, mostly stated values, so the share that agrees is not a rate over all fields.

## 3. Recruit three labellers

**Why only you.** Fit is to be graded by a model, which can be wrong in ways that no code here can see. Independent people are the only cure, and only you can ask them, agree on payment and hold their consent. No agent may create, fill in, simulate or import a grade ([EVAL_PLAN](EVAL_PLAN.md) section 2.4). You cannot be one of the three.

The plan has room for 240 slots. The [sample](../evals/label_sample.json) can be smaller. For number 3 it draws at most one nonempty morning per eligible person. For number 4 it takes at most the number of pairs the rule actually changed. A pair in both samples needs just one answer from a given reviewer. Some questions go to all three reviewers to measure agreement.

Use the counts and time estimates printed by the export for each reviewer. Check for missing texts before sending any page. A missing grade makes its entire morning incomplete for number 3. Never add a replacement job to reach the planned size. The sample covers the original release. It cannot validate a new ranking on different profiles.

Do not ask anyone before `evals/label_sample.json` exists: until then there is nothing to give them.

Find three people who did not work on the project and will grade alone, without an AI tool. Keep the list of who has which code outside the repository.

### Steps, in order

1. **Commit the sample.** `evals/label_sample.json` holds the drawn slots: ids, chances and rater codes, no text. The first scored run that uses the model's grades writes it. If the build has not committed it yet, commit it. If it does not exist, that run is still to come, and the export stops and says so. Never edit it or write it by hand.
2. **Get the texts,** from the zip or with `uv run mr refetch` (see "Before you start").
3. **Write the pages.** The sentence about payment is yours, and goes on the consent sheet word for word:

   ```
   uv run mr labels export --payment "This is not paid."
   ```

   It prints the number of pairs and the expected hours for each person. If a text is missing it stops. `--allow-missing` leaves those slots off every page and counts them as lost. That loss is not random, because closed and changed jobs are the ones that go, so use it only when there is no other way to get the text. Once the pages exist, a new export is refused.
4. **Send each person their one page:** `r1.html`, `r2.html` or `r3.html` from `work/labels/for_raters/`. **Never send** `work/labels/owner_only/`. Its key says why each pair was chosen. Keep that folder safe: without the key no file can be imported.
5. **Import what comes back,** one file or several at a time. A second file from the same person replaces the first:

   ```
   uv run mr labels import labels-r1.jsonl labels-r2.jsonl labels-r3.jsonl
   ```
6. **See what is missing.** This lists the open slots by rater code, and how many were drawn, returned and lost:

   ```
   uv run mr labels status
   ```
7. **Tell all three before you publish,** when no more grades are expected. The consent sheet promises this, and people can withdraw until then. Give them time to say no. A push counts as publishing, and git keeps what was once pushed.
8. **Commit `evals/human/grades.jsonl`** and nothing else from this action.
9. **Make the scored run** and commit what it writes: steps 2 to 4 of "How a new input reaches the page".

**What the page does.** It works offline and sends nothing. It opens with the consent sheet: the purpose (a job application), the time, the payment, what is published, and how to withdraw. A pair can be graded only after the end of the posting was on screen. The page does not show the model's grade, the policy or the decision. It asks people not to look up the project before they have sent their file, because the committed sample shows why each pair was drawn. "Save my file" saves a file such as `labels-r1.jsonl`. Each row names its pair only by an opaque id; the import adds the rest from your key.

**What the import refuses.** A file that holds:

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

This deletes that person's stored grades and page, and closes the code for good. If their grades were already committed, commit the change and make a new scored run. Delete the file they sent you too. Their slots stay drawn and count as lost. A lost grade is never filled in and never counted as good. The estimates use the grades that came back, with their weights rescaled to stand for all the drawn ones. That treats a lost grade as missing at random, which nobody can check, and `/limits` says so. Drawn, returned and lost are printed beside every result that uses grades from people.

If you find another person, `uv run mr labels replace r2` makes a page with the same pairs under a new code. This is optional. It needs the posting texts again.

### Afterwards

**Never commit** `work/labels/`, the files people sent, their names, or anything that links a name to a code.

**What changes on the page.** The count of human labels goes up on every page and on `/limits`. Numbers 3 and 4 get rows for people alone and for the model corrected with people's grades. If that corrected range for mornings with a bad job lies wholly above the stated 1 in 10, the report says "stated risk not supported by human labels". Publish that too.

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

**What changes on the page.** Nothing yet. "Captured days" on `/limits` is fixed text that names one day, and nothing turns captured days into a closed-job rate. That is a small build job for later.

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
2. Commit your changes and test that commit. For the first release, `make r1` is enough. For the full demo, [DEMO](DEMO.md) section 5 asks for `make verify` and `make m8`. [Status](#status) says whether these two are finished. `make verify` names each step that failed; only an exit code of 0 is a pass.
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
- **Answer removal requests.** An employer can ask through the issue tracker named in `NOTICE`. Find the posting's id in `data/frozen/openings.jsonl` by its link, then:

  ```
  uv run mr remove --opening ID
  ```

## After a removal

**What the command did.** It added the id to `data/removals.jsonl`, so that no capture or refetch stores the posting again. It took the posting out of the frozen files, the recorded answers, the grades from people, and your local `data/raw/` and `work/`, and it refreshed `data/frozen/LOCK.json`. This is the only permitted edit to a frozen file ([DATA](DATA.md) section 1). It printed each file it edited, and each file that still names the posting with what to do about it. It does not touch the database, the reports or git history. Last, it printed the steps of one of the two cases below, in the same order as here.

**Which case it is.** The command reads `evals/panel_use.jsonl`: a line whose policy differs from `none` records a scored run. Before one, the risk model is fitted and the threshold chosen again, also after the freeze. After one, nothing is fitted again and no threshold moves, because a new fit would move a threshold after the results were seen (owner decision 2 on the second audit, finding 116). `make after-removal` reads the same record, so it cannot refit too late. It never scores the 120 evaluation people.

**If no scored run exists yet.**

1. Correct by hand each file printed as "edit it by hand". Then commit every file printed as "edited", one by one. Leave out anything under `data/raw/` or `work/`.
2. Build again what depended on the posting:

   ```
   make after-removal
   ```

   It writes the database again as a new file, because deleted rows can stay readable in an old one. It writes `reports/fields.json`, `reports/label_rates_dev.json`, <code>policies/risk&#64;1.json</code> and `evals/measured_variances.json` again, and `reports/wide.json` if that file exists. If a step fails, it says so and the steps after it do not run.
3. Write `reports/power.json` again from the new variances. This takes long, so run it in the background:

   ```
   make sim
   ```

   If `reports/power_by_change.json` exists, also run `uv run python -m evals.selftest power` in the background.
4. If `reports/report.json` exists, run `make report`.
5. Commit the files that steps 2 to 4 changed. Then run `make check`, push, and deploy a new image. The old image still holds the posting.

**If a scored run exists.**

1. Correct by hand each file printed as "edit it by hand". Then commit every file printed as "edited", one by one. Leave out anything under `data/raw/` or `work/`.
2. Build again what depended on the posting:

   ```
   make after-removal
   ```

   It writes the database again as a new file, and `reports/fields.json` and `reports/label_rates_dev.json` again. Commit the two reports.
3. Make a new scored run (see "How a new input reaches the page"):

   ```
   uv run python -m evals.run --reason "A posting was removed at its employer's request"
   ```

   It takes the thresholds as scored and says that a posting was removed. Commit the four files it writes.
4. Run `make check`, push, and deploy a new image. The old image still holds the posting.

Keep as scored after a removal the following files and values, including <code>policies/risk&#64;1.json</code>, `evals/measured_variances.json`, `reports/power.json`, `reports/power_by_change.json`, `reports/wide.json`, `reports/selftest.json` and every threshold.

**If pages for raters hold the posting,** they are printed too. Tell the raters to skip it. The import leaves out any grade on it, and the slot counts as lost.

**Never edit** `evals/label_sample.json` or `evals/judge_plan.json` to take the id out, even if they are printed. They record what was drawn.

**If the scored run prints that the sample "was drawn from earlier runs and stays as it is",** nothing is wrong. A removal can change which jobs are sent. The stored sample is kept as drawn, and a slot that no longer fits the jobs sent counts as lost, never as good. The numbers drawn, returned and lost are printed beside every result that uses grades from people.

**If the scored run stops with "drawn from other runs",** the grades in `evals/human/` and the sample in `evals/label_sample.json` do not belong together: one of them was edited or replaced. Put both back to their last committed state. Do not delete grades or the sample to get past it.

## Decisions the owner can overrule

The [build log](BUILD_LOG.md) records every choice. These are the ones it leaves to you.

**1. Which skill names count (rulebook amendment 11, under `## M6`).** The evaluation plan calls a pair bad when too few of the posting's skills are on the person's card. Cards draw their skills from a fixed table, and most skill names in real postings are not in it. Read word for word, the rule called nearly every pair bad. The build counts only names that a card could hold. The threshold and the minimum number of skills did not change. This is the one place where the build reads that part of the plan more narrowly than its words. It was decided on the 40 dev people, before any label, risk model, threshold or result existed for the others. The log gives both counts, and two other readings that were measured and rejected.

**2. The removal contact in `NOTICE`.** It is the issue tracker. You may add an email address by hand. This costs nothing.

**3. The wording on payment, and replacing a rater who withdraws.** Both are yours (action 3). They cost nothing, but the payment line cannot change once the pages are out.

**4. The policy `stretch-1y-opt-in` (build log, under `## M7`).** The specification says that each policy differs from `base` in one setting, and also defines this one by two values: how many years, and for whom. The build counts the two as one rule. You can overrule that by dropping the policy and group 9 of the judge's questions. It is a secondary policy, so the main result does not rest on it. The policy files are inputs of the report, so dropping it after a scored run needs a new one. Do not drop it because of its result.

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

From the build log and the status table. Each is a gap in what was done or tested, not a known fault.

- **Every step marked "Not yet" under [Status](#status).** That can include the freeze, the self-test, the judging, the scored run, the full demo and `make verify`. What rests on such a step has not been shown.
- **Live model mode.** It was never run against the real service. Its request was checked by hand with a stand-in and no network. The model IDs and standard and batch prices matched the official pages on 2026-12-27. Recheck `prices.yaml` before any live run, and keep the key in `.env` only.
- **The container.** It was not run in the build session (action 6).
- **The JTH command on real data.** Its column names are assumed (action 5).
- **Any grade or check by a person.** Tests use invented files, which the real import refuses (actions 2 and 3).
- **More than one captured day.** Whether a job had closed when it was sent is not measurable yet (action 4).
