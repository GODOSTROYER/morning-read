# BUILD LOG

Every choice the specification left open, every added dependency, and every failure, in the
order they happened. Each milestone writes under its own heading. Entries are dated in UTC.

## Session start

- **2026-12-25. Network check failed for all four hosts.** One `curl` request each to
  `boards-api.greenhouse.io`, `api.lever.co`, `api.ashbyhq.com` and `cdn.playwright.dev`
  returned `CONNECT tunnel failed, response 403` from the session's proxy ("this session's
  network settings don't allow this host"). The owner was told in the first status message,
  with the setting to change (MILESTONES section 1, step 4). Per that section the session
  builds M1, M3 and M5, pushes them, and stops before M2 until the hosts are reachable.
  The invented-postings fallback is not used unless the owner says the setting cannot change.
- **2026-12-25. No path from MILESTONES section 1, step 1 is tracked by git.** Checked with
  `git ls-files` before any code was written.
- **2026-12-25. A browser is already installed** (Chromium under `/opt/pw-browsers`), so the
  blocked `cdn.playwright.dev` does not stop browser tests in this session.

## Changes to the specification made on the owner's instruction

The specification files are never edited by the build on its own. On 25 December 2026 the owner
had commit e1f2dca audited independently (pull request comment 8058959055), marked six findings
as owner decisions, and then told the build session to apply its recommended answers. These are
the only edits, all made before the freeze and before any result on evaluation people:

| Finding | File | Change |
|---|---|---|
| 3 | `docs/SPEC.md` section 5 | The promise is "on average over repeated draws of the 80 calibration people and over new people"; one draw can give a threshold whose true rate is above 10%; `make sim` measures how often and the page prints it. |
| 16 | `docs/SPEC.md` section 1, number 2 | The 5% false-SHIP target names the two margins it covers. The third SHIP condition (empty mornings) has no controlled false-SHIP rate; the simulation prints it and `/limits` says so. |
| 20 | `docs/EVAL_PLAN.md` 5.5 and `evals/verdict_rule.yaml` | The secondary "harm" p-value is three times the smallest of three, not twice. |
| 2 | `docs/EVAL_PLAN.md` 2.4 | A slot drawn for a human grade that has none is never counted as good; human rows appear only when every drawn slot has a grade; a withdrawn rater's slots go to a replacement. |
| 11 | `docs/EVAL_PLAN.md` 2.4 | The H2 interval redraws people, not employers. The method stays; the page says so beside H2 and on `/limits`. |
| 41 | `docs/DATA.md` section 7 | A quote needs one whole word, a judge's quote two; for imports from now on. Earlier answers are counted, not rejected. |

The audit's figures quoted in those sentences ("about 1 threshold in 5", "about 88% to 92%")
are the auditors' own and are marked as such. Pages print only figures from `reports/`.

## Layout and conventions the spec left open

- **Top-level layout.** `src/morning_read/` (the package), `evals/` (a top-level importable
  package, run as `python -m evals.NAME`), `tests/morning_read/<milestone>/`, `scripts/`,
  `prompts/`, `policies/`, `fixtures/`, `data/frozen/`, `reports/`. `pytest` puts the repo
  root on the path so tests can import `evals`; the package itself never does.
- **Build backend.** `hatchling`, a build-time tool only. Not a runtime dependency.
- **Dev tools** (not runtime dependencies): `pytest`, `hypothesis`, `ruff`, `mypy`,
  `types-pyyaml`.
- **`make check` and long tests.** `make check` sets `MR_FAST=1`. A test that needs many
  simulated datasets reads that variable and lowers its counts; `make mN` runs it in full.
- **`data/boards.yaml` format.** Each board is `{board, company}`: the API slug and a display
  name written by hand. People's excluded-company lists use the display name. The file was
  created before M2 because M5 draws excluded companies from it.
- **`agent_run_id`.** The pack exporter assigns one run id per pack (`{role}-run-{pack
  number}`) and the pack tells the agent to echo it. A fresh agent is launched for each pack,
  so one run id means one agent context. The harness's own agent ids are not visible to the
  agent, so they are not used.
- **Removal contact in `NOTICE`.** The repository's issue tracker. The owner may add an
  email address by hand; none is written by the build.
- **Commits by parallel builders.** Builders working at the same time on different
  milestones commit only their own paths, and the orchestrating session pushes.
- **2026-12-25. How recording agents are launched in this session.** The session's list of
  agent types is fixed when it starts, so the definitions in `.claude/agents/`, written during
  M1, could not be selected by name (`Agent type 'writer' not found`). Each recording agent is
  therefore a fresh general agent whose whole prompt is the text of its role definition followed
  by two lines: the pack path and the answer path. Nothing about the project, the policies or
  what is tested is added. The limit to the Read and Write tools is stated in the definition
  but is not enforced by the harness here; `/limits` already says that blindness is procedural.
  A dry run on an invented pack outside the repository confirmed the mechanism; its answer was
  discarded. In a later session the definitions load as agent types and should be used by name.
- **2026-12-25. The role definitions became selectable later the same day.** The first seven
  packs (`writer-0001` to `0004`, `writer-0025` to `0027`) were recorded the way described
  above. From `system-reader-0001` onwards every recording agent is started as its committed
  agent type by name (`writer`, `system-reader`, `reference-reader`, `adjudicator`, `judge`,
  `planted-writer`), which gives it the Read and Write tools only, and its whole prompt is two
  lines: the pack path and the answer path. One fresh agent per pack; packs of one role run
  several at a time.

## M1

- **2026-12-25. Model ids and prices were not rechecked online.** The official docs host is not
  among the hosts this session allows. `prices.yaml` holds the ARCHITECTURE section 5 table,
  read on 2026-12-25, and its `rechecked` field says to recheck before any live run.
- **2026-12-25. Live mode was never run.** Its request was checked once by hand against SDK
  2.25.0 with a stand-in transport and no network: model, effort, schema and the refusal and
  cut-short replies behave as written. The `live` extra now asks for `anthropic>=2.25`, because
  older versions lack `messages.parse`. No fallback model is configured: another model's answer
  under this model's name would be wrong provenance, so a refusal is a recorded failure. So is
  the stop reason `schema_enforcement_failed`, which the specification does not list.
- **2026-12-25. Field and risk records carry a canary.** ARCHITECTURE section 5 asks for one on
  every system-field, risk and decision record; the examples of a merged field and a reader
  field do not show it. ARCHITECTURE outranks SCHEMAS, so `MergedField` and `ReaderField` have a
  `canary` key, and a small `RiskScore` record was added. The four tokens are fixed in `schemas`.
- **2026-12-25. Answer shapes.** Under an item id, an answer is the record of SCHEMAS section 3.
  A judge's is one entry of `items` without `item_id`, as the fixture example shows. The stored
  form changes `quote` to `quote_ref` and nothing else. `write_planted` returns `person_text`,
  `posting_text` and `why_known`. Fixtures of `write_*` tasks have `target_model: null`.
- **2026-12-25. `ats` also allows `invented`,** for the fallback corpus in MILESTONES section 5.
- **2026-12-25. `canonical_text` unescapes first only when the raw text has no tags,** and
  resolves other entities after stripping. Otherwise "&lt;3 years" in a normal HTML posting
  would be taken for a tag and lost. Zero-width characters and lone surrogates are dropped.
- **2026-12-25. Redaction.** Every form of a third-person pronoun, "they" included, becomes one
  token, since "her" stands for both "him" and "his". Verbs are left alone, so a swap that also
  changes grammar ("she has", "they have") is not identical.
- **2026-12-25. Work items travel through `work/items/{task}.jsonl`.** Some item builders need
  sealed cards, and the package may not import `evals`. A builder calls `packs.write_items`;
  `mr packs` reads that file.
- **2026-12-25. Pack numbers count per role, not per task,** so that run ids stay unique:
  `system-reader-0001` may be a person pack and `system-reader-0002` a posting pack. Items share
  a pack only if they share the common blocks, the repeat number and the group.
- **2026-12-25. A manifest row is written at import.** Export refuses a pack with a canary, and
  import checks the pack's hash and scans it again. The count of rejections is kept in
  `work/pack_state.json`; if the disk is lost, an item gets its three tries afresh.
- **2026-12-25. `packs` gets schemas and settings through `model_client`,** because the "May
  import" table gives it only `model_client` and `text`.
- **2026-12-25. Extra commands:** `mr prompts lock` and `mr prompts check`. `preflight` is its own
  module.
- **2026-12-25. Licence check in history.** Limits per posting are applied to each commit, not
  summed over revisions, since a corrected span would otherwise fail for ever. A `content_hash`
  of one repeated digit is a placeholder in an example and counts as invented, except in
  `data/frozen/`, `fixtures/` and `reports/`. A shallow clone is reported, because its older
  history cannot be read.
- **2026-12-25. Quotes need a source.** In those three folders a `span`, `quote`, `text` or
  `posting_text`, or a list of them, needs a `content_hash` on it or around it, or must be found
  in an invented person's texts. On a page under `reports/` and in `docs/RESULTS.md`, a quoted
  run of six or more words (quotation marks, `q` or a block quote) must be a span of
  `fields.jsonl` or invented. The check cannot see unmarked posting text on a page.
- **2026-12-25. The socket block had a hole, now closed.** Loopback stays open for local servers,
  and this session's proxy listens on loopback, so one test run of `mr preflight` sent its four
  requests through the proxy, which refused them. `conftest.py` now removes proxy settings.
- **2026-12-25. Commit messages carry the session link.** Many also end with a `Co-Authored-By`
  line that the session's own tooling adds and that names the assistant that wrote the commit
  (68 of the first 119 commits). An earlier version of this line said that no commit names a
  model; that was not true, and history is never rewritten here. The line says who typed the
  commit and nothing about the quality, speed or cost of any model. No model name is used in
  code, data, reports or pages except where SPEC asks for one (`prices.yaml`, the live mode).
- **2026-12-25. Every block needs its hash in the key.** For each block of a work item,
  `hash_text` of the exact text must be one of the values in `input_refs`; the names are free.
  Otherwise a changed field guide or fit policy would replay old answers.
- **2026-12-25. Judge packs mix priority groups.** EVAL_PLAN 2.2 wants planted packs to look like
  any other. Items of one person and one repeat number share packs in the order the builder
  gives, which must therefore be the seeded random order. The manifest's `group` is the lowest
  group in the pack. Other tasks still get one group per pack.
- **2026-12-25. An answer file that is not complete JSON leaves its pack open.** It is reported at
  every import and uses no try, because its agent may still be writing. A complete file of the
  wrong shape does use one.
- **2026-12-25. Pack numbers can repeat after a lost disk.** The next number follows the highest
  in the manifest, `work/packs` and `work/pack_state.json`. A pack that was exported and never
  imported is in none of them once `work/` is lost, so its number is given out again. No answer
  was stored under it. Exports and imports take a lock and wait for each other (not on Windows).
- **2026-12-25. `mr packs` does not ask for `MR_MODEL_MODE=record`.** ARCHITECTURE section 5 says
  that only `mr packs` uses that mode, and nothing else writes packs or fixtures, so running the
  command is the choice. `make_client` refuses `record`.
- **2026-12-25. `ComparisonVersion` codings may be null,** as `stats.required_versions` returns
  them: both for code labels, and `unlabelled` when every pair has a label. A result with
  status `ok` needs an interval, or an `interval_method` or `reason` that says why there is none.

- **2026-12-25. Two false findings of the licence scan, and how each was handled.**
  (1) Posting-read fixtures name their blocks by hash in `input_refs`, and the scan read the hash
  under the key `posting_text` as quoted text (16 findings on the first recorded reads). A value
  that is a SHA-256 reference is now skipped; real text under that key still fails (two tests).
  The first 360 reads were committed while the scan still reported this, because the command
  piped the scan through `tail`, which hid its exit code; nothing was pushed in that state.
  (2) The first fields report (commit df8e8cb) stored the status line "checked by a person: 0 of
  50" under the key `text`, which the scan reserves in `reports/` for words of people and
  postings. The scan passed before the commit because it reads tracked and staged files only.
  The key was renamed, but history is never rewritten here and the scan also reads history, so
  that one file version is cleared by its git blob id for that one finding
  (`READ_AND_CLEARED` in `scripts/check_license.py`). A test checks that the version exists,
  raises exactly that finding and holds only that line under a text key, and that the same
  finding on any other version still fails. From now on the scan is run after staging and its
  exit code is checked directly.

## M3

- **2026-12-25. The simulation's generative model was written down before any verdict was
  simulated.** It is `MODEL` and `Settings` in `evals/simulate.py`, printed under `assumptions`
  in `reports/sim.json`. In short: five mornings of three filled slots; 25% of slate jobs
  truly bad; 48 employers of unequal size, shared by everyone in a panel and redrawn for each
  panel, with a part of job quality the score sees and a part it does not; people vary in the
  same two ways; a harmless change swaps slate jobs for others from the same distribution,
  unevenly by employer; 5% `cannot_tell`.
- **2026-12-25. Score quality in the simulation.** The one free number, the strength of the
  score, was set to 1.75 from the gate alone, with no verdict computed, so that the gate keeps
  about 42% of good slate jobs and leaves about a third of mornings empty. Those are the
  design-phase figures in SPEC section 5.
- **2026-12-25. "Exactly at the margin" in the simulation.** The harm rate of each panel is
  worked out after its threshold is chosen, from the exact chance that a job is sent or held,
  so the mean effect over people and employers equals the margin at every threshold. Added
  harm changes only the outcome under test: bad jobs are added without losing good ones, and
  good jobs are lost without changing bad ones. Swapping both at once would lower false SHIP.
- **2026-12-25. Intervals for human labels (H1 and H2) needed two corrections.** The first
  version, plain percentiles with the judge's weight tuned once, covered the true H1 rate in
  91.6% of 1,000 simulated datasets for one of its rows; the band is 92% to 97%
  (`assert (0.92 - 0.0) <= 0.916`). Two causes were found on 4,500 further datasets: rates near
  7% from about 90 mornings are skewed, and tuning on the same few labels is itself a source
  of error. The bootstrap now tunes again in every draw and uses the standard BCa correction
  for skew. Coverage is then 94% to 96%. The test and its band did not change.
- **2026-12-25. "The wider of A and B"** picks the bootstrap with the wider two-sided 95%
  interval and takes every bound of that effect from its draws, so bounds at different levels
  never come from different methods. Bootstrap B needs every company in the panel, also those
  with no change.
- **2026-12-25. Bootstrap B is conservative.** With company effects it covers the truth in more
  than 99% of simulated datasets, against 87% to 89% for A. That follows from multiplying the
  two sets of counts. It makes the check cautious: fewer false verdicts, more NOT ENOUGH EVIDENCE.
- **2026-12-25. Low label coverage comes before a rule break.** EVAL_PLAN 5.4 lists coverage as
  step 2 and B1 under step 3, so below 95% coverage the result is NOT ENOUGH EVIDENCE even
  with a rule break. Rule breaks are still shown, and the code-scored verdict (coverage 100%)
  blocks. For secondary policies 5.5 says a rule break is *always* "harm found", so there it wins.
- **2026-12-25. Secondary policies.** The B4 part counts as harm only when the change is at least
  0.05, as in B4. Holm runs once per coding of uncertain labels; a policy without such
  uncertainty enters every run with its one version, and one below the coverage floor stays in
  the family with p = 1. A label is given only if every coding agrees.
- **2026-12-25. Leave-one-morning-out** ranges are scaled to a five-morning week, so they are in
  the same unit as the effect.
- **2026-12-25. Two copies of the threshold rule.** `stats` may import only numpy and `gate` may
  not import `stats`, so the nested bootstrap has its own vectorised copy. A property test
  checks that both choose the same grid point.
- **2026-12-25. The simulation's input hash** covers `stats`, `evals/simulate.py`, the verdict
  rule, all settings, and only the threshold functions and grid of `gate`, because M6 adds the
  SEND / ASK / HOLD decision to that file.
- **2026-12-25. Extra simulation facts** (counts, intervals, share of panels above 10%, the
  worse-of-two baseline, widths for human labels) sit under `assumptions.case_details` and
  `assumptions.human_label_half_widths`, because the record in SCHEMAS section 7 is closed.
- **2026-12-25. Reduced counts.** Under `MR_FAST=1` coverage tests use 200 datasets. Bands widen
  by three standard errors at 200 less three at 1,000, and by nothing in the full run.
- **2026-12-25. First full `make sim`: every engineering gate met.** One 60-panel trial ran
  before it, and no assumption changed between the two. The remedy
  of EVAL_PLAN 5.6 (tightening B2 to B4 to 1%) was not needed and not used. Results are in
  `reports/sim.json`. They rest on the assumed variances printed there; M6a repeats them with
  measured ones. Known weak spot: at 3.1 changed jobs a week the check says SHIP for a harmless
  change only about one time in three, and NOT ENOUGH EVIDENCE most of the rest.

## M5

- **2026-12-25. Invented names and colleges.** All names are coined words, checked by a test
  against common words, months, cities, companies, skills and colleges, because redaction removes
  a name wherever it stands as a word. The 16 colleges are invented too (`data/colleges.yaml`).
- **2026-12-25. Draws the plan left open.** Relocation is drawn at 40% among people who do not
  want remote only. Employment types are drawn by experience band. Person ids are shuffled over
  the splits, so an id says nothing about its split.
- **2026-12-25. `write_person` no longer shares its `style` block across a pack.** Style differs
  per person, so sharing it would have forced one person per pack.
- **2026-12-25. `text` gained** `person_text` (the redacted conversation), `Cities` and
  `load_colleges`. `model_client` passes on the preference schemas, because `prefs.read` may import
  nothing else; for the same reason the tidying of a recorded answer is handed to it as an object.
  `prefs/private.py` is a helper of `prefs.rules`.
- **2026-12-25. Pack groups.** 1 is dev people, 2 everyone else, 3 the texts with an added cue,
  so a cue text never sits in a pack with its original.
- **2026-12-25. One open question per field.** A second possible change to the same field merges
  with or replaces the first. A clear statement settles it. Naming a city elsewhere after "I
  can't move" is a conflict: the older rule holds until the person answers, and yes also sets
  relocation. A first conversation is taken as a whole and not weighed against itself.
- **2026-12-25. Both ways** is checked over every combination of open changes, not only all or
  none. A check that differs between readings gives `depends`, which never allows a send.
- **2026-12-25. Willing to relocate with no city named** means any city in the home country.
- **2026-12-25. The rules reader** reads at most 2,000 characters of a message and 300 of a
  clause; the rest is quoted as not understood unless it is private. Known gaps, all quoted and
  not guessed: "Work from office five days a week is not for me", "No pay floor", a bare company.
- **2026-12-25. Test messages.** `expected.value` is the whole field after the change is applied or
  confirmed. The first demo message is the scripted one and has no writer. Demo messages go to
  `data/demo_messages.jsonl`.
- **2026-12-25. Limits lost.** EVAL_PLAN 3.3 counts a hard limit as lost when the reading would let
  a job break it. Reading a limit too tightly is an error in the field, not a lost limit.
- **2026-12-25. No revision of `write_person@1` or `read_person@1` after the dev pilot.** On the 40
  dev people the recorded readings matched every field of the card except the exact list of
  skills (31 of 40), where names differ slightly ("product specs" for "writing product specs") or
  "machine learning" was noted only as the kind of work. No hard limit was lost.
  `python -m evals.score_prefs dev` prints the table.
- **2026-12-25. The rules reader was improved on the 40 dev conversations** (total years, corrected
  figures, refusals after the noun, offers to move), before any message score had been computed.
  Its dev numbers are therefore optimistic; only the other people and the messages test it. It
  still does not read skills, kind of work, appetite or excluded companies. Refused companies are
  quoted as not understood.
- **2026-12-25. Cities are scored as the state allows them**, home included, for both readers:
  "I live in Pune and won't move" fixes the cities without a list.
- **2026-12-25. Fixed before the full run of the preference scorer:** a lost limit counts as visible
  only if a phrase shown as not understood is about that limit. Before, any unread remark would
  have been enough. A cue text counts as changed if any field's value differs from the original.
- **2026-12-25. Every scored run adds a line to `evals/panel_use.jsonl`,** repeats included, because
  EVAL_PLAN section 1 says "every scored run" and SCHEMAS has no key to merge on. The scorer writes
  the line itself, with policy `none` since readings use no matching policy, and refuses to run
  when what it scores is not committed. Tests that rebuild a report add no line.
- **2026-12-25. Full run of `python -m evals.score_prefs`** at commit `b3da58f`, one line in
  `evals/panel_use.jsonl`. All numbers are in `reports/prefs.json`; shares as printed there.
  No prompt, parser rule or scoring rule changed after it.
  - Recorded reader, 240 people: every field 1.0 except skills 0.8208 (dev 0.775, calibrate 0.825,
    evaluate 0.8333). No limit lost, silently or not: target met.
  - Rules reader, 240 people: cities 0.9375, employment types 0.925, home city 0.9875, pay floor
    0.9673, relocation 0.9375, work modes 0.9208, years 0.9583. Dev, on which it was tuned, is at
    or above these. Excluded companies, skills, kind of work and appetite are not read at all: 0.0.
  - **MISSED, rules reader:** people losing a hard limit without a visible "did not understand"
    0.0542 of 240 (dev 0.0, calibrate 0.0625, evaluate 0.0667); the target is none.
  - Change messages, 40: recorded action 1.0, value 1.0, unrelated edits 0.0. Rules 0.725, 0.9 and
    0.075; weakest on scoped or conflicting messages, action 0.4.
  - Added cues, 80 texts: the recorded reading differs in 0.1, always in skills only. Rules 0.0.
- **2026-12-25. For `/limits`: what the cue result can and cannot say.** All changes come from two
  people, each with the same change under all four cues. The four texts of a person were read in one
  pack by one agent, the original by another, so this looks like two readers naming skills
  differently, not an effect of a cue. The design cannot separate the two, the four readings of a
  person are not independent, and the Wilson interval over 80 is therefore too narrow.
- **2026-12-25. For `/limits`: why the recorded scores are so high.** The conversations were written
  from the cards with an instruction to state every fact, by agents of the same kind that then read
  them. Real people are vaguer. The skills score needs the exact list of names; the usual miss is
  "product specs" for "writing product specs".
- **2026-12-25. Known gaps of the rules reader, left as they are:** excluded companies are never
  applied, only quoted; a job type, work mode or city it reads wrongly can pass without a remark
  (the 0.0542 above); conditions wait for an answer; skills, kind of work and appetite are ignored.

- **2026-12-25. Review of M5: what changed in the code.** Dated internships count even after "no work
  experience", and "no full-time job yet" is not a wish. A place spelt with letters that only look
  like a known name is quoted, not a crash. A stored quote is cut at "due to", "because of", "with
  my", "being" and the like, whatever follows. A message over 2,000 characters says that its end
  was not read. A possible change that replaces another says so (`PrefState.set_aside`, and in the
  question). "Contract is fine too" from someone who set no limit narrows nothing; only in a first
  conversation (`whole_story=True`) does it start the list. `cities_allowed` takes a function that
  resolves spellings. After these fixes `reports/prefs.json` was rebuilt byte for byte the same.
- **2026-12-25. Second scored run,** at commit `2d796b4`, to add rows. Every earlier row and count is
  unchanged. It ran in a clean copy of that commit, because another builder had an uncommitted edit
  in `data/cities.yaml` and the scorer refuses to run on files that no commit holds.
- **2026-12-25. Strength is not reliable, and no check may relax on `prefer`.** The recorded reader got
  the values right but noted some hard limits as a wish: excluded companies 0.0846 of 130, no
  relocation 0.0217 of 138, work modes 0.0455 of 110, employment types 0.1958 of 240, cities 0.35 of
  240 (mostly people who would move, whose list the card still treats as a limit). So "no limit
  lost" above is about values only.
- **2026-12-25. Strict count of silent losses, rules reader:** 0.1333 of 240 if a phrase of one word
  ("Kochi", "on-site") does not count as telling the person. The scored rule gives 0.0542 and stays
  the target's measure. The reviewer, judging by hand, counted 17 people.
- **2026-12-25. For `/limits`: cues, corrected.** The first recording supports no claim that a cue
  changes a reading, nor that it does not: one agent read a person's four cue texts side by side.
  No reading differed between cues (0.0 of 20 people). Against the original, 0.1 of 20 people differ
  in a value (interval 0.0279 to 0.301), 0.35 when strength counts. The interval over 80 texts is
  too narrow and should not be quoted. A second recording of the 80 texts and their 20 originals
  (`replicate: 1`, five packs, one text per person in each) was added after this result was seen
  and is published beside it, not instead of it.
- **2026-12-25. For `/limits`: the reading task was easy.** By the reviewer's figures, on average 22% of
  a person's 6-word runs and 44% of the 4-word runs recur in another conversation, and all 85
  mentions of wanting a steady role contain "already", echoing the writer's prompt.
- **2026-12-25. For `/limits`: separation of roles rests on procedure.** Run ids are built from the role
  and the pack number, so the test that no run id appears under two roles cannot fail on real packs.
- **2026-12-25. Rules reader and questions.** It never answers "ask" for a condition ("Pune, if the pay
  is good"); it leaves the change waiting and quotes the condition. The message score counts that as
  a wrong action. It is noted in the report and was not rescored.
- **2026-12-25. A person who only ruled cities out.** `cities_allowed` stays `None`, and the "what I
  know" panel should read the fact: "Not in Mumbai. Anywhere else is fine."
## M2
- **2026-12-25. Choices in the people tables,** which until now stood only in the sealed tables:
  - Everyone takes full-time work. Internships are added for 35% of people with 0 to 2 years.
    Contract work is added for 10%, 15%, 10% and 15% of the four bands, from 0-2 up to 13+ years.
  - Someone willing to relocate names one city (35%), two (40%) or three (25%), drawn from
    Bengaluru, Delhi NCR, Mumbai, Hyderabad, Pune and Chennai.
  - Relocation depends on work mode: none of the 337 remote-only people relocates (240 people and
    2,000 cards of the wide panel). The 40% who would relocate all come from the other 85%.
  - A conversation has 4, 6 or 8 turns (20%, 40%, 40%). In a third of them the person corrects
    themselves once, in 30% they name a college. The tone is one of six, such as "short and direct".
- **2026-12-25. For `/limits`: chance differences between splits.** All splits use the same tables,
  but calibration people exclude 1.00 companies on average, evaluation people 0.66 and dev people
  0.72. Nothing was redrawn. A test counts these figures from the cards.
- **2026-12-25. Redaction, after an outside audit.** A college is also hidden when only its first word
  is said, and a name after "[" or inside an email address is hidden too. None of the 320
  conversations, 45 messages or 160 planted pairs changed, so every recorded key still holds.
- **2026-12-25. A quote must be the person's own.** Import refuses a `read_person` answer whose quote does
  not stand in the turn it names, or whose turn the agent spoke. All 3,153 quotes recorded before
  this rule pass it. A message is only the person's words, so there is no speaker to check.

- **2026-12-25. The owner opened the network.** `mr preflight` now reads all four hosts as
  reachable (`reports/preflight.json`). The invented fallback corpus was not needed; its path is
  tested only.
- **2026-12-25. Capture.** 48 of 48 boards read completely, none failed or moved, 10,056 openings,
  110 seconds. 1,303 name an Indian place. By title: software 431, gtm 224, product 82, data_ml
  77, other 489. After the cap of 56 per company: software 414, gtm 210, product 73, data_ml 73
  (770). Chosen: software 344, gtm 174, product 61, data_ml 61 (640), and 60 outside India.
- **2026-12-25. Corpus frozen: 700 openings, target met.** 47 companies, the largest MongoDB with
  50. Greenhouse 425, Lever 201, Ashby 74. Pools of mornings 1 to 5: 684, 688, 692, 700, 700.
  The code was written alongside its tests, and the raw payloads were read once before the title
  rules were final: the rules were written by looking at the titles of the captured India
  openings, before any posting was read for fields and before any result existed.
- **2026-12-25. Modules.** `capture` polls and stores; `corpus` chooses, freezes, verifies, locks
  and removes. `mornings` holds the five mornings and their pools on its own, because `web` may
  never reach `capture`. `cli_capture` holds the commands and `cli_base` what command modules
  share. `sources/__init__` holds helpers of the three readers.
- **2026-12-25. New records in `schemas`:** `RawPosting`, `BoardPoll` and `Snapshot` (the manifest
  of a day). No existing record changed.
- **2026-12-25. Extra command `mr corpus-lock`.** It adds files frozen later (`people.jsonl`,
  `fields.jsonl`, `reader_fields.jsonl`) to `LOCK.json`, and refuses if a listed file changed.
  `mr corpus-verify` fails on a frozen file that is not in the lock.
- **2026-12-25. `last_seen_live_at` is not updated by a refetch.** DATA section 3 asks for that,
  and also says that a removal is the only edit to a frozen file. The second rule wins. A refetch
  is kept as that day's snapshot under `data/raw/`.
- **2026-12-25. A short page** holds fewer postings than it says (Greenhouse gives a total), or
  fewer than half of what the board listed at its last complete poll. Lever is read until an
  empty page. A board that really loses more than half its openings at once therefore closes
  none of them; that errs on the side of not calling a job closed.
- **2026-12-25. Raw text per ATS.** Greenhouse `content`; Lever `description`, each list with its
  heading, `additional` and `salaryDescription`, using the plain version where there is no HTML;
  Ashby `descriptionHtml`. Several places are joined with "; ". Dates are UTC days.
- **2026-12-25. India** means that the location text names an Indian city or the country in
  `data/cities.yaml`, also as one of several places. Six cities were added. About five openings
  that give only a state or "multiple" are not counted. "Outside India" means that a listed
  place is named and none is Indian; "Remote" alone is neither. The 60 openings outside India
  must also have one of the four families, and count towards the company cap.
- **2026-12-25. Left out of the corpus:** openings with no text, and all but one of several with
  the same content hash, since every later record is keyed by that hash.
- **2026-12-25. Title families** are ordered phrases in `data/title_families.yaml`, read by
  `text.TitleFamilies`. The phrases are meant to put solutions and sales engineers, account and
  customer success roles under `gtm`, support engineers and program managers under `other`, and
  forward deployed engineers under `software`. They match exact phrases only, so some titles land
  elsewhere. Known misfiles: "Area Collection Manager ... (Frontend)", a loan-collections job, is
  `software`; "Solution Engineering Manager" is `software`, though a solution engineer is `gtm`;
  "Customer Experience Engineering" is `software`, though "... Engineer" is `other`. The rules
  stay as they are, because the corpus was chosen and the posting reads were made with them. The
  family used for choosing is not stored in `openings.jsonl`.
- **2026-12-25. After a removal** the company cap and the count of 120 invented openings are taken
  on the size before removals, so that an employer's request cannot turn a valid corpus into an
  invalid one. The floors of 400 and 600 use the actual count.
- **2026-12-25. The capture workflow uploads only the manifest** (ids and hashes). Uploading the
  payloads as an artifact would republish posting text.
- **2026-12-25. Refetch tried once in a temporary copy,** a few minutes after the freeze: 700 of 700
  content hashes still matched and the raw text was restored. The repository's files were not used.
- **2026-12-25. `people.jsonl` added to `LOCK.json`** with `mr corpus-lock`, once M5 had frozen it.
- **2026-12-25. Review of M2: `mr remove` was wrong and is rewritten.** It could delete an invented
  person whose only answer was about the removed opening, and it left the posting in raw payloads,
  cached replies, manifests and packs, from which a refetch restored it. Now only hashes of
  `posting_text`, `read_a` and `read_b` are followed, `people.jsonl` is never edited, and
  everything under `data/raw/` and `work/` is cleaned. Packs that hold the posting are deleted
  with their answers. `capture` and `refetch` drop ids listed in `removals.jsonl` before storing
  anything. The command names any file that still holds the opening. Tried on a full copy of the
  repository: nothing was left and `people.jsonl` kept its 320 rows.
- **2026-12-25. What `mr remove` needs from the database.** `mr build-db` must write a new file, not
  delete rows, because deleted rows can stay readable in SQLite. `remove` does not edit
  `data/build/morning.sqlite`; it looks for the opening there and says to run `mr build-db`.
- **2026-12-25. A malformed board no longer stops a capture,** and the manifest and the log name only
  the kind of an error and its field, never a value.
- **2026-12-25. `mr corpus-verify` also checks** that `captured_at` and `last_seen_live_at` are the
  day of the capture and that every company is in `boards.yaml`.
- **2026-12-25. Known limits of the frozen corpus, for `/limits`.** The corpus is not frozen again.
  (1) About 32 rows repeat an earlier row of the same company and title with almost the same text,
  so one person could be sent the same job twice. `mr near-duplicates` lists them by a fixed rule
  (at least 94% of words shared) in `data/near_duplicates.jsonl`, ids only: 22 groups, 31 repeats.
  Four are one Rubrik title (8273717, 8273808, 8318044, 8358790); two Zscaler rows (4989978007,
  5043560007) differ only in offices. (2) `greenhouse:mongodb:8237571` has 51 characters of text.
  (3) `greenhouse:coupang:8490825` and `greenhouse:datadog:6703351` are about a third Korean,
  Japanese or Chinese characters. (4) `greenhouse:samsara:8330570` is marked "[Evergreen]", so it
  may not be one open position.
- **2026-12-25. `canonical_text` unescapes once.** Input that was escaped twice keeps a literal
  `&amp;` or `&#39;`, as nine frozen texts do, and a second pass would change it. It is not
  changed, because every offset and hash rests on it.
- **2026-12-25. Names that only contain a place,** such as "New England", "Latin America" or
  "Dublin, OH", are listed under `not_places` in `data/cities.yaml` and read as no place. A test
  shows that the list changes no frozen location, no conversation and no rules reading of the 700
  postings. The list is not complete: a city that shares its name with an unlisted one abroad is
  still taken for the listed one.
- **2026-12-25. Mornings use UTC days.** Two rows of morning 1 (21 December) were posted on 22
  December in India. `mornings.KNOWN_BIAS` holds this with the three biases of DATA section 4,
  for the page to print.
- **2026-12-25. The order of Greenhouse `offices` is part of the content hash,** so a refetch can
  call a posting changed when nothing a reader sees has changed. The hash stays; `mr refetch`
  marks such rows as "changed in listed offices only" if the old raw text is on the disk.

## M4

- **2026-12-25. What a reader of a posting gets.** The canonical text, then a `Title:` and a
  `Location:` line at the end, so offsets into the text stay as they are. A quote from one of the
  two last lines is stored as `ats_field: title` or `location`, without offsets.
- **2026-12-25. Finding a recorded answer without posting text.** `content_hash` covers title and
  place as well, so it is not the hash of the text block. `fixtures/posting_refs.jsonl` holds, per
  opening, the hashes of its blocks (`posting_text`, and `read_a`, `read_b` where a third read was
  needed). `test_the_same_keys_with_and_without_raw_text` proves that they give the same keys. The
  file sits under `fixtures/`, so `mr remove` cleans it and `LOCK.json` need not list it.
- **2026-12-25. `field_guide`** is `prompts/field_guide.md`. Its hash is in every key, so after the
  first import an edit would orphan every answer.
- **2026-12-25. When two reference reads differ.** Everything but skills must be equal; conditions
  on an alternative count as present or absent, since they are free words. Two skill lists agree if
  they share at least half of all names in them, and the reference then keeps the names in both.
  Exact equality would have sent nearly every posting to a third read. Accuracy on skills uses the
  same rule, and the mean overlap is printed beside it. A field nobody settled is `ambiguous`.
- **2026-12-25. Merge.** Structured data wins if it states a value. For years and pay, a value the
  rules state and the model does not share gives `ambiguous`; where the rules state nothing, the
  model stands. A skill minimum and "not stated" do not contradict each other. For other fields the
  rules fill in only what the model left as not stated.
- **2026-12-25. Quotes that overlap** keep offsets and hash; the text is dropped from the less
  important field, as it is past 100 words per posting. So no long passage is ever stored.
- **2026-12-25. Missing answers** stop `mr fields build`. `--allow-missing` is for answers given up
  after three rejected tries; it prints each one, and the report counts postings without two reads.
- **2026-12-25. `data/skills.yaml`** is a general list of tools and skills. Its writer had seen
  `evals/truth/tables.yaml`, which people are drawn from, but no posting text.
- **2026-12-25. Sentence scores, every run.** Gate: 40 of 40 open-ended sentences without a
  ceiling. Target: 152 of the other 160 exact. The first number in the text, as a baseline, gets
  23 and 10.
  1. The reader as committed in 1b28545, before anyone had looked at a result: gate 33 (failed),
     others 117 (MISSED). This is the only held-out score.
  2. Gate 39, others 132. Between: bugs seen in the misses of run 1. "five-plus" and "two and a
     half" not read; "growth marketing" and "data engineering" taken for company growth and data;
     "programming" matching "program"; text about the company hiding a later requirement; a split
     at the dot in ".NET"; "Google Analytics" taken for a line of work; an optional clause
     reaching past its semicolon.
  3. Gate 40 (PASS), others 133 (MISSED). Between: "under their belt" counts as experience, and
     "years of experience in ... operations" is no longer dropped as a company fact.

  The remaining misses are wordings the rules do not cover. They were left, because adding them
  would be tuning to the 160. **The held-out figures are those of run 1: 33 of 40 and 117 of 160.
  The later 40 of 40 and 133 of 160 are not held out, because the fixes were made on this set,
  and 133 is MISSED against 152.** `evals/sentence_runs.jsonl` logs the runs; a test scores each
  again with the reader of its commit, and `reports/fields.json` states both.
- **2026-12-25. Accuracy is split by source.** Rules alone beat the merged fields on `work_mode`
  and `employment_type`, and the model reads alone beat them on more fields. Checked for a merge
  bug: none. The merge takes the listing's structured field first (ARCHITECTURE section 4), and the
  reference readers saw only the text, which often does not say it. (Location is different: they
  had that line, so its 44 differences are real ones.) The merge order stays. The
  report names the winners first, then gives each field's counts for values from a listing field
  and from the text. No rule was changed after seeing the reference.
- **2026-12-25. Hand check.** `mr refcheck export` draws 50 fields by seed. No row has been filled:
  0 of 50.
- **2026-12-25. Rules reader corrected after a review, and the fields frozen again.** The review had
  compared the first frozen files with the reference, so the new scores of the rules and of the
  merged fields are not held out. While fixing, the rules' own quotes were read beside the system
  read's values, and no single reference value was looked up. The changes are general: a work
  mode or employment type counts only in words about this job, not about a benefit, a product or
  staff in general; a length of time counts only if it is asked of the candidate; scope follows what
  the years are of; a currency code after an amount wins over its sign; an amount on its own line
  takes its meaning from the line above; a whole country listed beside one of its cities is kept.
  `data/cities.yaml` gained Croatia and the spelling "Hyderbad". Merged values changed: 42 years, 25
  employment types, 10 work modes, 7 locations, 3 pay. `ambiguous` years went from 61 to 27. The 35
  values that only the rules had read into a silent text are gone. Nothing had been scored on the
  fields. The two files were taken out of `LOCK.json` by hand and locked again with
  `mr corpus-lock`, which by itself refuses a changed file.
- **2026-12-25. Sentence run 4** (c95b407), after those changes: gate 40 (PASS), others 134 (MISSED).
  Not held out, like runs 2 and 3.
- **2026-12-25. `/limits`: listing fields that contradict the text.** In 15 jobs `workplaceType` says
  one work mode and the text states another; in 12 the field says onsite and the text hybrid. The
  merge keeps the listing field, as specified, so these jobs can be wrongly rejected for people who
  accept only hybrid or remote. In some more the text itself is unclear.
- **2026-12-25. `/limits`: agreement is not correctness.** The system read agrees with one reference
  read on 4,829 of 4,900 fields, and the two reference reads agree on 4,851. The readers are alike
  and can share a mistake. Of the skill lists of the two reference reads, only 128 of 700 hold
  the same names (42 also in the same order); the rest count as agreeing if half of the names are shared.
- **2026-12-25. What a clone without posting text can check.** Model and reference rows are made
  again from the fixtures, offsets, hashes and listing fields included (`posting_refs.jsonl` now
  holds each text's length). Merged rows are made again from the readings. Rows of the rules reader
  need the text, so there only the lock shows a change.
- **2026-12-25. Hand-check draw.** About 7 fields of each kind, mostly stated values, so the share that
  agrees is no rate over all fields. `/limits`: the import refuses synthetic rows and agent names,
  but it cannot prove that a person filled in the sheet.
- **2026-12-25. Quotes that cut a word or a number** (audit finding 4). The quote check was a plain
  search, and its second pass removed all spaces, so "5+ years" was found in "15+ years". Now a quote
  may not start or end between two letters or digits, at a decimal point or at a thousands comma, and
  a run of spaces counts as one space. **Departure from the audit's wording:** letters of scripts
  written without spaces (Japanese, Chinese, Thai, Lao, Khmer, Burmese) are not held to it, because
  there a letter always touches the next one. Digits are, in every script. Measured before the
  change, on every quote as its agent wrote it: 10,440 quotes. The literal rule would have rejected
  two, both on one Japanese posting and both with the right value; none started inside a number, and
  no value was wrong. With the rule as built all 10,440 keep their place, and all 3,981 stored
  offsets and hashes hold. In 6 `read_person` quotes `multiple` would now be false, because the other
  match was inside a longer word. No code reads that flag, so the stored answers stay as they are.
- **2026-12-25. Sources of stored fields** (audit finding 43). A stated merged or reader field needs a
  quote or a listing field, and one that is not stated has neither. No committed row broke this.

## M6

### Check rulebook: what the spec left open, fixed before either implementation was written

`checks.py` and `evals/reference_checks.py` are written by different agents that do not read
each other's code. Both implement this rulebook, written on 2026-12-25 before either existed
and before any posting field or result was seen. `evals/score.py` uses the same per-field
meanings against the sealed card and the reference fields. A difference between the two
implementations is therefore a bug, not a difference of opinion.

Inputs: one posting's fields (each `stated`, `not_stated` or `ambiguous`), the opening's company
name, and the person's **confirmed** preferences (active events only; pending changes are the
both-ways rule's business). Numbers are compared with a tolerance of 1e-9.

- **General.** A field that is `not_stated` or `ambiguous` gives `unknown`, except where a rule
  below says otherwise. A check whose preference the person never gave is `pass` (SPEC: no pay
  floor means the pay check passes). `unknown` is never `pass`.
- **location.** The person's places are `home_city` plus `cities_ok`, as canonical city names
  from `data/cities.yaml` (aliases resolved). With no places at all: `pass`. Each listed
  posting location `{country, city}` is judged: a city among the person's places is a match;
  a named city not among them is a miss, whether or not its country is known; with no city,
  a known country other than the person's home country is a miss, and anything else is
  unresolved. **Remote rule:** if the posting's `work_mode` is stated `remote`, a location in
  the person's home country is a match whatever its city. Any match gives `pass`; otherwise any
  unresolved location gives `unknown`; otherwise `fail`. An unknown place is never "anywhere".
- **work_mode.** No accepted modes on record: `pass`. Otherwise `pass` if the stated mode is one
  the person accepts, else `fail`.
- **experience.** If the person's years are not known, or the field's `scope` is `skill` (no
  overall requirement is stated): `unknown`. For each alternative, `shortfall = max(0, min -
  years)` and `excess = max(0, years - max)`, a null bound counting as 0. An alternative is
  within limits if `shortfall <= short tolerance` and, when `over_rule` is `stated`, `excess <=
  over_tolerance_years`. The short tolerance is the policy's `short_tolerance_years`, applied to
  everyone when `short_tolerance_who` is `all`, and only to people whose `stretch_ok` is true
  when it is `opted_in` (0 for everyone else). An alternative within limits and without a
  condition is `pass`; within limits with a condition is `unknown` (the condition cannot be
  checked); outside limits is `fail`. Any `pass` gives `pass`; otherwise any `unknown` gives
  `unknown`; otherwise `fail`. **The reference checker** uses a short tolerance of exactly 1.0
  for everyone and ignores every upper limit (EVAL_PLAN 3.1).
- **pay.** No pay floor: `pass`. A stated pay in a currency other than INR, or with a period
  other than year or month: `unknown`. Otherwise convert to INR lakh per year (month times 12)
  and take the top of the stated range (`max`, or `min` when `max` is null): at or above the
  floor is `pass`, below it is `fail`. A posting fails only when even the top of its stated
  range is under the floor.
- **employment_type.** No accepted types on record: `pass`. Otherwise `pass` if the stated type
  is accepted, else `fail`.
- **role_family.** No families on record: `pass`. Otherwise `pass` if the stated family is one
  of the person's, else `fail` (a stated `other` therefore fails for anyone with a family).
- **excluded_company.** `fail` if the opening's company equals an excluded company, compared
  case-insensitively after trimming; `unknown` only if the opening has no company name;
  otherwise `pass`.
- **What `on_unknown` does.** `flag`: the opening stays in play and, if sent, carries one
  "check this" line. `hold`: it is set aside outside the slate with stage `unknown_hold`.
- **ASK.** A slate item held by the gate becomes the morning's question when exactly one of its
  checks is `unknown` and its risk, recomputed with that check as `pass`, is at or below λ. An
  `unknown_hold` item qualifies on the same test and keeps its stage. One question per person
  per morning: the candidate with the lowest recomputed risk, ties broken by the tie hash. A
  question is the triple (person, opening, check) and is not asked again within 7 days.
- **Code labels (`evals/score.py`).** A stated reference field contradicts the card exactly
  when the rule above gives `fail` for that field with the card's values (location, work mode,
  pay floor, employment type, role family, excluded company): the pair is plainly bad. For
  experience, take the alternative most favourable to the person (smallest shortfall, then
  smallest excess), ignoring conditions and ignoring a `skill` scope: shortfall above 1.0 is
  plainly bad; shortfall above 0 and up to 1.0 is bad when the card says `steady`; excess above
  3.0 is bad. Skills: with 3 or more reference skills, fewer than 30% of them on the card is
  bad; names are compared after the alias table in `data/skills.yaml`. A `not_stated` or
  `ambiguous` reference field never makes a pair bad.

**Rulebook amendments, 2026-12-25, made before any posting field, label or result existed.**
The author of the reference checker asked seven questions; these answers replace the text above
where they differ, and both implementations follow them.

1. *Places come from the preference state, not from two raw lists.* Use
   `prefs.state.cities_allowed(state)`, so that a check can never contradict the "what I know"
   panel. `None`: `pass`. Otherwise a posting city that resolves in `data/cities.yaml` is a
   match if it is in `.cities`, and a miss if it is not, unless `.any_in_country` is true (the
   person would move and named no city), when any location in the home country is a match
   except a city in `.ruled_out`. A city name that does **not** resolve in the table is a miss
   only when the location's country is known and is not the home country; otherwise it is
   unresolved, because an unlisted suburb may be the person's own city. The home country is the
   country of `home_city` in the table, and is unknown when that city is absent or unlisted.
2. *Ruled-out values.* For `work_modes_ok`, `employment_types_ok` and `role_families`: with an
   accepted list (`Fact.value`), `pass` exactly when the stated value is in it; with only
   ruled-out values on record, `fail` when the stated value is one of them and `pass` otherwise;
   with neither, `pass`.
3. *Pay with an open top.* The top of a stated range is `max`. When `max` is null ("from 20
   lakh"), `pass` if `min` is at or above the floor and `unknown` otherwise: the top is not
   stated, so nothing contradicts the floor. When `min` is null ("up to 30 lakh"), use `max`.
   In code labels an open top below the floor never makes a pair bad.
4. *Skill-scope experience in code labels.* A field whose `scope` is `skill` gives no
   experience label at all, neither shortfall nor excess: a minimum for one skill never becomes
   the minimum for the job (ARCHITECTURE section 4). The phrase "ignoring a skill scope" above
   meant this.
5. *Unknown years of experience stay `unknown`.* Years are a fact about the person, not a limit
   they set, so the "never gave it: pass" rule does not apply.
6. *A stated city elsewhere with no stated work mode is a miss.* The remote rule needs a work
   mode that is stated `remote`; a posting that might be remote is not treated as remote.
7. *The remote rule and ruled-out cities.* A stated remote job in the home country is a match
   whatever its city, including a city the person ruled out for working on site.
8. *Names are compared after resolving aliases on both sides.* The person's cities
   (`.cities`, `.ruled_out`) and the posting's city are each resolved through
   `data/cities.yaml` before comparing; a name that does not resolve is compared as trimmed,
   case-folded text. A posting city equal to one of the person's allowed cities is a match even
   when neither is in the table. After resolving, a ruled-out city is never allowed, whatever
   spelling `.cities` holds.
9. *Only ruled-out cities on record.* When `cities_allowed` is `None` but the `cities_ok` fact
   has ruled-out values: `fail` when every listed location is a city the person ruled out (and
   the remote rule does not apply), `pass` otherwise.
   This applies to a *stated* location: with no stated location the result is `unknown`, as
   for every check. With no home country on record the remote rule cannot apply, so a remote
   job listed only in a ruled-out city fails.
10. *An empty accepted list accepts nothing.* For `work_modes_ok`, `employment_types_ok`,
   `role_families` and cities, an accepted list that is present but empty fails every stated
   value. This is how impossible preferences give an empty morning with a named blocking rule.
11. *Which reference skills count towards the 30% (code labels only).* Decided 2026-12-25 from
   the 40 dev people alone, before a label, risk model, threshold or result existed for anyone
   else. EVAL_PLAN 2.1 makes a pair bad under code labels when fewer than 30% of the reference
   skills are on the card, skipped below 3 skills. Cards hold 6 to 10 names drawn from a table
   of 117 (`evals/truth/tables.yaml`). The reference fields of the 700 real postings hold 1,620
   distinct names in 7,162 mentions, about 10 a posting, and 62% of those mentions are names no
   card can hold. With every name counted, the rule fires on 2,252 of the 2,370 dev pairs in
   the person's own kind of role that break no other rule (95%), leaves 120 good pairs among
   28,000, and leaves 18 of the 40 people without one good job. Such labels would measure the
   gap between two vocabularies and not a person, and the risk model, the threshold and
   "good jobs lost" would have nothing to work with.
   **Reading adopted:** a reference skill counts when, after the alias table, it is a name in
   the table that cards are drawn from. A name outside that table is something a card cannot
   speak to; like a field that is not stated, it never makes a pair bad. The minimum of 3 and
   the 30% apply to the counted names, and both numbers are unchanged. On the dev people this
   fires on 1,033 of the 1,759 such pairs with 3 or more counted names (59%), leaves 1,339
   good pairs and one person without any. Two other readings were measured on the same people
   and not adopted because nothing but convenience argues for them: names in
   `data/skills.yaml` only (71%, 1,044 good pairs), and names in either table (71%, 960).
   `evals/score.py` prints both counts, as written and as adopted, for the dev people; they go
   on `/limits` with this reason. This is the one place where the build reads EVAL_PLAN 2.1
   more narrowly than its words. The owner can overrule it: that is a new freeze with its
   reason (`docs/HANDOVER.md`).
12. *A ruled-out city that is not in `data/cities.yaml`.* A name outside the table is compared
   as written, after case-folding and collapsing spaces. A posting location with the same name
   is a location the person ruled out, exactly as for a listed city: a miss for that location,
   and one of the "ruled-out" locations of amendment 9. (Asked by the engine's author; the
   rulebook was silent and the engine already did this.)

### Reference checker and code labels

- **2026-12-25. A minimum for one skill makes no code label.** The rulebook says to ignore a
  `skill` scope for labels, which can be read two ways. ARCHITECTURE section 4 outranks it and
  says that a skill minimum never becomes the job's minimum, so such a field adds no shortfall
  and no excess, just as it gives `unknown` in a check.
- **2026-12-25. Skills are counted as distinct names** after the alias table: "LLM" and "large
  language models" are one skill, for both the minimum of 3 and the 30%.
- **2026-12-25. When the person's home city is not in `data/cities.yaml`,** their home country is
  not known. A posting that names only a country is then `unknown`, and the remote rule cannot apply.
- **2026-12-25. Only ruled-out cities on record and no stated location** gives `unknown`, as for the
  other lists in amendment 2: the job could be in the city that was ruled out.
- **2026-12-25. An empty accepted list is a list,** so nothing is in it and a stated value fails
  (amendment 10). This replaces an earlier choice to let it pass. A person who excluded no
  company passes that check even when the opening has no company name.
- **2026-12-25. `score.py` reuses the rules of `reference_checks.py` on purpose,** so that a field
  has one meaning. The test that compares the two checks the wiring, not a second reading; the
  independent implementation is the matcher's. A card's limits go through `evals/card_prefs.py`
  and `prefs.state`, so its places are those `cities_allowed` gives.
- **2026-12-25. An opening with no reference rows at all is an error** in `score.postings`, since
  it would otherwise be labelled good for everyone.

### Engine, replay, reasons and database

- **2026-12-25. Extra modules.** `hashing`, `policies`, `world` (corpus, panel and the facts of a pair),
  `build_db` and `cli_db`. `db` only stores and loads; `build_db` alone reads recorded answers, so
  the web app can use `db` without reaching a model client. `checks` imports `prefs.state`, which
  the table in ARCHITECTURE section 2 does not list, because amendment 1 requires `cities_allowed`.
- **2026-12-25. Repeat window.** An opening is a repeat if it was slated within the last
  `repeat_days` days, that day included. A window of 1 blocks the next day only. A place that the
  gate held counts as slated. A new content hash or changed preferences make it new again.
- **2026-12-25. Unknowns.** The control for unknowns on `/changes` switches experience, pay, way of
  working and kind of employment. Location, kind of role and company keep the setting of `base`.
  A check that depends on an unconfirmed change is stored as `unknown` and is always held.
- **2026-12-25. ASK.** Only a slated job or a set-aside one can be asked about. The recomputed risk
  sets the count of unknowns and the flag of that check to 0 and passes through the `risk` hook.
- **2026-12-25. The stage for the week** is the furthest one a pair reached on any morning, not the
  last. Otherwise a job held on Monday would be counted as a repeat from Tuesday on.
- **2026-12-25. Risk features.** Age stops at 90 days. Skill overlap is 0.5 when a posting lists no
  skill. Equal BM25 scores share the middle percentile, taken within the morning's pool. The first
  kind of role is the first one named. Experience features ignore conditions, and a minimum for
  one skill. `readers_disagree` compares fields that the rules and the model both state, skills left
  out. Features are standardised before the penalty, and risks are rounded to 12 decimals.
- **2026-12-25. Training rows** are the same for every policy: openings live on the last morning that
  pass the checks under the most permissive settings (one year short for all, no upper limit,
  unknowns flagged), at most 100 per person, drawn by seed.
- **2026-12-25. Preferences of recorded people** are read at the capture date on all five mornings,
  because their one conversation comes before the reconstructed week.
- **2026-12-25. Comparisons.** An opening counts once per person and week, on the first morning it was
  sent, so a job sent on another day is no change. An unlabelled job that both versions sent
  counts as bad in both. The recalibrated comparison counts `cannot_tell` and unlabelled as bad.
- **2026-12-25. Database.** Two tables are added: `meta` (capture date, mornings, postings read two
  ways) and `stage_count` (openings with no event of their own). The build writes a new file and
  swaps it in, which also drops labels and decisions. The 80 cue variants are left out, since they
  repeat other people. `slates_14d` counts earlier slates of the same opening for the same person.
  The features behind each risk are returned with the ledger and not stored.
- **2026-12-25. Run id.** It covers corpus, people, risk model, policy, threshold, label source, seed
  and the name of the transforms. A planted change needs a name of its own.

### Evaluation pipeline

- **2026-12-25. One shared layer.** `evals/pipeline.py` turns committed files into runs and
  comparisons, with `build_labels.py`, `invented.py` and `variances.py` beside it. It builds its
  database in a temporary folder each time (about 1 second), so an old `data/build` cannot matter.
- **2026-12-25. Evaluation people cannot be loaded before the freeze.** `load_world` refuses them
  until `evals/GATE_FROZEN.json` exists. The caller of a scored run adds the line to
  `evals/panel_use.jsonl`; the pipeline does not.
- **2026-12-25. A run always covers the whole loaded panel,** because a panel cap acts on everyone.
  Comparisons and thresholds take the people they are about.
- **2026-12-25. Labels of the wide panel stay in memory.** The `label` table holds recorded people
  only. `python -m evals.build_labels` prints how many rows it wrote and not how they fall.
- **2026-12-25. The threshold for the wide panel** is that of `base` on the recorded calibration
  people. The wide panel has none of its own, and a comparison there without one is an error.
- **2026-12-25. The risk model file is rounded to 10 decimals,** so that the last bits of a matrix
  library do not change it. Until the file is committed, the model is fitted on each load.
- **2026-12-25. Invented world.** 72 people, 160 postings and 24 employers, drawn from the tables that
  cards come from. Its people are other people, but a card allows only the ids `p0001` to `p0240`.
  The default seed was picked from four so that `stretch-1y` changes some jobs. Merged fields
  miss about 4% of the values that are stated and may misread another 4%.
- **2026-12-25. Variances for the simulation** come from the slates of `base` for dev and calibration
  people under code labels, by covariance between pairs of jobs. Eight settings are measured.
  `touch_shape` and `quality_shift` need a policy change, and code labels never say `cannot_tell`,
  so these keep their assumed values. Tested on the simulation's own model, the measures are right
  on average. From 46 employers the spread between employers is imprecise: standard error about
  0.17 for a true value of 0.5.
- **2026-12-25. `stretch-1y` was compared with `base` before the freeze** on dev people and once on the
  wide panel, both with code labels, while the pipeline was being timed. The verdicts were seen. No
  rule, margin, policy or label was changed because of them, and no evaluation person was loaded.

### Planted changes, freeze and self-test

- **2026-12-25. `invented-ceiling` uses two hooks.** The plan names `fields` and says "with no
  tolerance", but `base` allows two years over a stated maximum and a field cannot say otherwise.
  `fields` writes the ceiling (minimum plus one year), which the risk score sees. A `checks` hook
  then holds people to that ceiling. Stated maximums keep the two years. With `fields` alone the
  change would be weaker than its row. Decided before any verdict was computed on real people.
- **2026-12-25. Two harmful changes alter decisions on dev people but no sent job there.**
  `pay-floor-ignored` turns 10 holds into questions, and `unknown-is-anywhere` moves jobs that were
  set aside. The M6a test asks for a changed decision (SEND, ASK or HOLD), and both pass it. The
  verdict counts sent jobs, so on dev people both would be NO CHANGE. They were not altered.
- **2026-12-25. Meanings the tables leave open.** `near-tie-newer`: from the lowest risk up, a group
  is every job of one person within 0.01 of the group's lowest, and its risks are handed out again,
  lowest to newest. `newest-wins`: the share of the other openings in the pool that are newer.
  `unknown-is-anywhere`: a location that hangs on an unconfirmed change stays held.
- **2026-12-25. Later changes** go in `evals/faults/later/`; the folder decides `after_freeze`. Their
  author works from `evals/planted_changes.md` and may also read five modules of the package for
  exact types. The contract does not mention sealed labels, which later changes may not use.
- **2026-12-25. Power by change is in `reports/power_by_change.json`,** in the shape of
  `reports/power.json`. MILESTONES gives that name to the simulation with measured variances, and
  one record holds one number of panels. The threshold is the same in every panel. The share of
  NO CHANGE is under `assumptions`.
- **2026-12-25. "Wide-panel effect" in `reports/selftest.json` is `small_effect`,** the only place its
  schema has. The numbers are in `reports/wide.json`. Small means that both point estimates are
  inside the margins.
- **2026-12-25. `make m6b` fails while one of its tests skips** (`tests/morning_read/m6b/conftest.py`),
  so a missing file cannot look like a pass. `make check` only shows the skips.
- **2026-12-25. The self-test refuses to run** if an input of the wide panel, a planted change
  included, was committed after `reports/wide.json`.

## R1

## M7

### Planted pairs, judge prompt and judge quality

- **2026-12-25. A planted answer follows from facts drawn by code, before any word is written.**
  `evals/planted.py` draws 16 new people and ten postings for each. Clear bad pairs have one fault
  and no other: location, work mode, pay and experience 9 each; employment type, role family and
  excluded company 8 each. Close calls: good are 10 short by 0.2 to 0.9 years for people who want a
  stretch, 4 against a mere preference, 3 where only the top of the pay range reaches the floor,
  3 with no pay stated for people who said they want to see those. Bad are 10 short for people who
  want a steady fit, 4 with the top of the pay range just under the floor, 3 junior roles, 3 with
  more office days than the person accepts. A test runs `evals/score.py` over the facts and gets
  the known answer on every clear pair.
- **2026-12-25. The writer of a posting never sees the person.** A posting brief holds only the
  facts of the job, so the text cannot hint at the answer. The person's words come from 16 more
  items of the same task and role, one chat each, used for all ten pairs of that person. That makes
  176 items in 9 packs (16 chats; 8 packs of 20 postings) where DATA section 7 counts 160 in 8.
- **2026-12-25. `write_planted` answers have a new shape, schema version 2.** `person_text` or
  `posting_text`, and null for the other. `why_known` is gone from the answer: code knows why, and
  a writer who was asked for it would learn what is tested. Nothing had been recorded in the old
  shape. `evals/planted.jsonl` keeps the shape of SCHEMAS section 3.
- **2026-12-25. Limits in planted chats are said more firmly than in the 240 conversations**
  ("only that kind of work", "not even slightly more"), so that the words settle every answer.
  Planted pairs may therefore be easier than real ones, and the judge's measured error a little
  low. `/limits` should say so.
- **2026-12-25. Planted postings are 420 to 900 words.** The median of the corpus is 856. Longer
  ones would make a pack of 20 very long to write.
- **2026-12-25. A planted posting ends with the lines "Title:" and "Location:",** as the
  `posting_text` of `read_posting` does. Judge items for real openings should use the same block
  (`fields.read.Posting.block`), or planted ones would stand out.
- **2026-12-25. The freeze check** (`evals/freeze_planted.py`) wants every fact in the exact words of
  the brief, whatever the case and dashes. It refuses other cities, countries, years, pay, ways of
  working and real companies, words that hint at an answer, and a length outside 0.6 to 1.7 times
  what was asked. Run `check` before `mr packs import`, while a pack can still be answered again.
- **2026-12-25. Repeats are drawn as 20 people with 5 pairs each,** not 100 single pairs, which
  would need nearly 100 packs of one posting. They come from the pairs of groups 5 and 6 that are
  within the cap. The kappa therefore rests on 20 people.
- **2026-12-25. The cap.** Within a group, pairs are kept in a seeded order that depends on the pair
  alone, so the cut falls at random and does not move when later groups are added. A pair is asked
  once, in its lowest group. A pair whose text is no longer on the disk is counted and left out.
- **2026-12-25. `cannot_tell` or no answer on a planted pair counts as wrong,** for good and bad pairs
  alike. That is the cautious reading: it can only lower specificity and sensitivity. Pairs
  without two grades are left out of the kappa and counted.
- **2026-12-25. Wording.** EVAL_PLAN section 4 adds the suffix with a "+" to four of the six rows and
  also says "always". For "Not a meaningful test" and "dominated by judge error" the words of the
  table stay as they are and the suffix follows as its own sentence. If the judge fails the clear
  set (section 2.3, last row), that comes before every row and no rate is shown. A gate that kept
  as many good sends as the similarity cut-off is not "fewer". Intervals print as "[5.2% to 11.3%]".

## M8

## M9

- **2026-12-25. `mr jth` was built without the JTH files, and tested on invented rows only.** The
  shape is assumed: one CSV, one row per process. So are these column names: `candidate_id`,
  `job_id`, `resume_sent_date`, `interview_date`, `candidate_skills`, `job_skills`, and `;`
  between skills. Only `last_stage_reached` and `end_of_process_date` come from the spec. The
  owner must check the map in `src/morning_read/adapters/jth/columns.py` against the real header
  before any run. A missing column stops the run and is named.
- **2026-12-25. JTH rows.** The file is taken to end on its latest sent or interview date;
  `--as-of` overrides it. An interview dated before the sent date is a recording error and the row
  is left out. Rows of one day are never split over two blocks. A pair counts as seen even if its
  earlier row was then left out. Left-out rows still count in a job's past rate.
- **2026-12-25. JTH choices fixed before any real data.** Past rate: weight 5 towards the rate of
  all jobs. Stop rule: the past rate wins if no policy has a higher interview rate at 30% sent on
  the calibration block; a tie counts as a win. No-interview limit: 0.25, as the share of a job's
  processes sent with no interview recorded, averaged over jobs, with the cut-off chosen as in
  EVAL_PLAN section 4. The detectable difference is for 30% sent, 80% power and a 5% level, and
  reads no outcome of the test block.
- **2026-12-25. JTH leak check.** It runs every time inputs are built: no forbidden or protected
  column, no cell dated after the sent date, and no change when later processes are removed and
  unsettled outcomes are reversed. Skills carry no date, so it cannot tell whether they were
  edited later; the report says so.

### Labelling kit

- **2026-12-25. What a rater's file holds.** SCHEMAS section 5 gives a grade its sample, morning and
  chance of being drawn. On a rater's page they would say that a job was sent (H1) or changed (H2),
  which EVAL_PLAN 2.4 forbids. So the page saves one line per pair with the fields the rater fills
  (`rater`, `grade`, `cannot_tell`, `saw_full_text`, `consent`, `consent_date`, `synthetic`) and an
  opaque `item_id`. `mr labels import` adds the rest from the owner's key and stores exactly the
  SCHEMAS row. No field was added to it. A pair in both samples becomes two rows, one per slot.
- **2026-12-25. Where the draw lives.** `evals/labels_sample.py` draws and writes
  `work/labels/sample.json`; `mr labels export` reads it, since the package may not run `evals`.
  The sample names both runs. The draw is a pure function of the runs and the seed, so the report
  can repeat it to know which rows were drawn, also those never graded.
- **2026-12-25. Raters.** Mornings and single pairs go in random order to the rater with the fewest
  pairs. Each rater then shares 20 of their own, in whole mornings where they fit, with the other
  two. That gives 60 pairs graded three times and about 120 each. Codes are `r1` to `r3`.
- **2026-12-25. Reading to the end.** A pair can be graded only once the end of the posting was on
  screen. Early grades would mostly be obvious bad ones, and leaving them out (`saw_full_text`
  false) would tilt the comparison with the judge. So the page saves `true`; the import also takes `false`.
- **2026-12-25. Missing text.** Export stops if the full text of a drawn posting is gone.
  `--allow-missing` leaves those slots without a label. They still count among the 240.
- **2026-12-25. The consent sheet makes one promise for the owner:** raters are told before their
  grades are published. The sheet also says that the date of consent is published, as it is in the
  row. The payment line is the owner's own (`--payment`). Hours are counted from the real texts, at
  450 words a minute for skimming and 230 for careful reading.
- **2026-12-25. Extra command `mr labels withdraw r2`** deletes one rater's rows. A second file from
  the same rater replaces the first. After `mr remove`, a page that still holds the posting is
  listed as left over, and the import skips its grades.
- **2026-12-25. Invented packets mark themselves.** A sample drawn from an invented world gives pages
  whose rows say `synthetic: true`, and a key that the import refuses. Reading stored grades stops
  on any synthetic or agent row, so a report cannot count one.
- **2026-12-25. No `/label` page in the web app.** The offline page does that work, and the web app
  may not hold raw posting text.
