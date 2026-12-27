# ARCHITECTURE

## 1. Data flow

```
boards.yaml -> capture -> data/raw (ignored) -> freeze -> data/frozen/*.jsonl (committed)
                                                   |
                     packs export -> subagent or API -> packs import -> fixtures/ (committed)
                                                   |
data/frozen + fixtures -> build-db -> data/build/morning.sqlite (ignored)
                                                   |
people + openings -> CHECKS -> RISK SCORE -> SLATE (3 slots, limits) -> GATE (lambda) -> SEND / ASK / HOLD
                                                   |                                         |
                                             decision ledger  <------------------------------+
                                                   |
             replay(old policy, new policy) -> effects, intervals, verdict, gains and losses
                                                   |
                                  reports/report.json -> web pages
```

Everything right of `data/frozen` and `fixtures` is a pure function of committed files, the policy file and a seed. Two runs must produce byte-identical output.

## 2. Modules

Package `src/morning_read`, CLI `mr`, Python 3.12.

| Module | Responsibility | May import |
|---|---|---|
| `schemas` | Pydantic v2 models for every record in SCHEMAS.md. No logic | none |
| `text` | `canonical_text`, `find_quote`, `redact` | `schemas` |
| `config` | Paths, seeds, environment | `schemas` |
| `sources/{greenhouse,lever,ashby}.py` | Read one board, return `RawPosting` list | `schemas` |
| `capture` | Polling, content hash, snapshot manifest, freeze | `sources`, `text` |
| `model_client` | The only path to a model | `schemas`, `config` |
| `packs` | Plan and export work packs, import and validate answers | `model_client`, `text` |
| `fields.rules` | ATS fields, rules reader, merge, span check | `schemas`, `text` |
| `fields.read` | Model reads of postings. Build time only | `model_client` |
| `prefs.state` | Preference events, `current_state`, both-ways rule | `schemas` |
| `prefs.rules` | Rules parser for typed messages | `schemas`, `text` |
| `prefs.read` | Model reads of people and messages. Build time only | `model_client` |
| `search` | `SearchIndex` protocol and in-memory BM25 | `schemas` |
| `checks` | Three-state checks for a policy | `schemas` |
| `risk` | Feature allowlist, logistic model, training | `schemas`, `search` |
| `exposure` | Repeat, company and panel limits; slate allocation | `schemas` |
| `gate` | Threshold choice and SEND / ASK / HOLD | `schemas` |
| `engine` | Runs one policy over a panel and writes the ledger | `prefs.state`, `search`, `checks`, `risk`, `exposure`, `gate`, `schemas` |
| `replay` | Compares two runs | `engine`, `stats` |
| `stats` | Bootstrap, risk control, Wilson, prediction-powered estimates | `numpy` only |
| `reasons` | Templates filled from decision rows and spans | `schemas` |
| `web` | FastAPI app and Jinja2 templates | read-only use of `engine`, `replay`, `reasons`, `fields.rules`, `prefs.state`, `prefs.rules` |
| `adapters/jth` | Opt-in hiring-outcome experiment | `stats` |

`evals/` sits outside the package: `truth/` (sealed cards), `score.py` (code labels), `reference_checks.py`, `faults/` (all planted changes, harmful and harmless), `fit_policy.md`, `verdict_rule.yaml`, `GATE_FROZEN.json`, `simulate.py`, `run.py`.

**Boundary tests (CI):**

- Nothing in `src/morning_read` imports from `evals`, or contains the path `evals/truth`.
- Only `model_client` imports `anthropic`.
- `web` never imports `model_client`, `packs`, `capture`, `fields.read` or `prefs.read`, **directly or through another module**. The test walks the import graph.
- `stats` imports only `numpy` and the standard library.

**How sealed truth reaches the numbers without reaching the matcher.** `python -m evals.build_labels` runs after `mr build-db`. It scores every person-opening pair and writes rows to `label` with `source = code`. `evals/run.py` then passes dev labels to `risk.fit(features, labels)` and calibration labels to `gate.choose_lambda(risks, labels)`. The package receives label arrays, never cards. `make demo` runs both steps.

**Transforms.** `engine.run` takes an optional `transforms` argument, used only by `evals/faults/` and never exposed by `web`. It has four named hooks, applied in this order:

| Hook | Receives and returns | Applied |
|---|---|---|
| `fields` | Merged fields of one posting | Before checks |
| `checks` | Check results for one person and opening | After checks, before removal |
| `risk` | Risk in [0, 1], with person, opening and that morning's pool | After scoring, before the slate |
| `lambda_override` | λ | **Last**, after λ is chosen, in both the fixed and the recalibrated run |

`reference_checks.py` always reads the stored, untransformed fields and the person's confirmed preferences.

## 3. Storage

SQLite, one file, built by `mr build-db` from committed JSONL. SQL goes through SQLAlchemy Core with no SQLite-only features, so moving to Postgres is a connection string and a migration. Version 1 does not test Postgres and must not claim to.

| Table | Key | Main fields |
|---|---|---|
| `opening` | `opening_id` | `ats`, `board`, `company`, `title`, `url`, `published_at`, `published_is_last` (true for Ashby), `last_seen_live_at` |
| `posting_version` | `content_hash` | `opening_id`, `captured_at`, `closed_at` null |
| `field` | `content_hash`, `name`, `reader` | `value` (JSON), `state`, `span` (text for `merged` only, else null), `start`, `end`, `span_hash`, `ats_field`. `reader` is `ats`, `rules`, `model`, `merged` or `reference` |
| `pool_day` | `morning`, `opening_id` | `source` = `reconstructed` or `captured` |
| `person` | `person_id` | `split` = `dev` / `calibrate` / `evaluate`, `display_name`, `text_hash` |
| `pref_event` | `event_id` | `person_id`, `field`, `op`, `value`, `strength`, `status`, `valid_until`, `source_quote`, `turn`, `supersedes`, `at` |
| `message_answer` | `text_key` (SHA-256 of the normalised message) | Recorded `read_message` answer, written by `mr build-db`. This is all the web app reads |
| `decision_event` | `event_id` | Section 8 |
| `label` | `person_id`, `opening_id`, `source`, `rater`, `replicate` | `grade`, `cannot_tell`, `quote_ref`, `pack_id`, `inclusion_prob`. `source` = `code`, `judge` or `human` |
| `run` | `run_id` | `policy_id`, `policy_hash`, `label_source`, `lambda`, `seed`, `input_hash` |

## 4. Typed fields

```json
{"name": "experience_years",
 "value": {"alternatives": [{"min": 7, "max": null, "condition": null}], "scope": "overall"},
 "state": "stated",
 "span": "7+ years of experience in risk", "start": 1412, "end": 1442,
 "span_hash": "sha256:...", "ats_field": null, "reader": "merged", "content_hash": "sha256:..."}
```

`state` is `stated`, `not_stated` or `ambiguous`. The last two both give `unknown` in a check.

| Field | Value |
|---|---|
| `location` | List of `{country, city}`. A known city resolves its country from `data/cities.yaml` |
| `work_mode` | `onsite`, `hybrid` or `remote`. For Ashby use `workplaceType`; `isRemote` is also true for hybrid jobs |
| `experience_years` | Alternatives with `min`, `max` (null = no stated ceiling) and `condition`. `scope` is `overall` or `skill` |
| `pay` | `{min, max, currency, period}`, compared as INR lakh per year. Other currencies give `unknown` against a rupee floor |
| `employment_type` | `full_time`, `internship`, `contract` or `part_time` |
| `role_family` | `software`, `data_ml`, `product`, `gtm` or `other` |
| `skills` | Up to 12 lowercase names; no span |

Rules:

- "N+", "at least N" and "minimum N" give `max: null`. Never invent a ceiling.
- A `skill` minimum ("3+ years of Java") never becomes the job's minimum.
- "8+ years, or 5+ with a Master's" passes if either alternative passes. An alternative with a condition that cannot be checked gives `unknown`, not `pass`.
- **One text.** `canonical_text(raw)` is the only text the system reads: unescape HTML, strip tags with block tags as line breaks, normalise to NFC, collapse whitespace. The content hash, prompts, offsets and readers all use it. It has golden tests for each ATS.
- **Quotes, not offsets.** A model returns only a verbatim `quote`. `find_quote` locates it in the canonical text and computes `start`, `end` and `span_hash`: exact match first, then a match that ignores whitespace and quote-mark style. If it occurs more than once, take the first and record `multiple: true`.
- **What is stored.** Import checks the quote against the raw text, then keeps only offsets and hash. Only the `merged` row keeps span text, one span per field. If a posting would exceed 100 words, drop text (keep offsets and hash) in this order: `role_family`, `employment_type`, `work_mode`, `location`, `pay`. The page then says "quote not stored; see the posting". A value from a structured ATS field stores the field name in `ats_field` instead of a span.
- **Merge order:** ATS structured field; then the model read if its quote is found; then the rules reader. If rules and model disagree on `experience_years` or `pay`, the state is `ambiguous`.
- In `/try`, only the rules reader runs, and the page says so.

## 5. Model client

```python
class ModelClient(Protocol):
    def complete(self, task: str, prompt_version: str, input_refs: Mapping[str, str],
                 schema: type[BaseModel], render: Callable[[], str],
                 replicate: int = 0) -> ModelResult: ...
```

`render` builds the prompt text and is called only in `record` and `live` modes.

**Key**

```
sha256(canonical_json({task, prompt_version, schema_version, model_role, input_refs, replicate}))
```

`input_refs` holds content hashes and person text hashes, never raw text. A clean clone has no posting text, so a key based on the rendered prompt could not be recomputed. `canonical_json` sorts keys, uses no spaces, and encodes UTF-8.

- **`replicate`** separates deliberate repeats of the same request: 0 and 1 for the two reference reads, 1 for judge repeats, otherwise 0. Import rejects a duplicate key with a different response.
- **`prompts/LOCK.json`** maps each `prompt_version` to the SHA-256 of its template. A test fails when a template changes without a new version, so an edited prompt can never replay old answers.

**Request blocks.** The exporter builds each request only from its task's allowlist of named blocks.

| Task | Blocks |
|---|---|
| `write_person` | `card`, `style` |
| `read_person` | `person_text` (redacted) |
| `write_message`, `read_message` | `message_brief`; `message_text`, `current_prefs` |
| `read_posting`, `reference_read` | `posting_text`, `field_guide` |
| `adjudicate` | `posting_text`, `field_guide`, `read_a`, `read_b` |
| `write_planted` | `planted_brief` |
| `judge_fit` | `person_text` (redacted), `posting_text`, `fit_policy` |

Tests assert the block list. They do **not** search requests for card values, because a conversation properly repeats its card's city and pay. Instead, every sealed card and every system-field, risk and decision record carries a canary token fixed per record kind. The card given to `write_person` has its canary removed, so no canary may appear in any request or in `people.jsonl`. `fixtures/packs_manifest.jsonl` (committed) records the blocks, hashes and scan result of every pack, so CI can check them from a clean clone.

| `MR_MODEL_MODE` | Behaviour |
|---|---|
| `replay` (default) | Read the fixture. If missing, raise `FixtureMissing(task, key)` |
| `record` | Used only by `mr packs`. Writes request packs; imports answers |
| `live` | Needs `ANTHROPIC_API_KEY`. In a cloud session, calls with another organisation's key can be refused, so run live mode on the owner's machine. Checks that raw text matches its hash, calls the API, and writes to `work/live/`, never over committed fixtures |

**Live models.** Read from the official docs on **25 December 2026** ([models](https://platform.claude.com/docs/en/models/overview), [pricing](https://platform.claude.com/docs/en/about-claude/pricing)). Recheck before any live run and update `prices.yaml` with the new date.

| Task | Model id | Effort | USD per million tokens, in / out | Batch, in / out |
|---|---|---|---|---|
| `read_posting` | `claude-haiku-5-5` | `low` | 0.10 / 0.50 (prompts up to 100K tokens) | 0.05 / 0.25 |
| `read_person`, `read_message` | `claude-sonnet-5-6` | `low` | 2.00 / 10.00 | 1.00 / 5.00 |
| `judge_fit`, `reference_read`, `adjudicate` | `claude-opus-5-6` | `medium` | 4.00 / 20.00 | 2.00 / 10.00 |

The `write_*` tasks run only when fixtures are recorded; live mode refuses them.

Live-mode requirements from the same docs:

- Use `client.messages.parse(..., output_format=PydanticModel)` and read `parsed_output`.
- Omit `temperature`, `top_p` and `top_k`. Do not prefill the assistant turn.
- Do not disable thinking on Opus 5.6. Set `output_config.effort` instead.
- Check `stop_reason` before parsing. `refusal` and `max_tokens` become a recorded failure, not a retry loop.
- String lengths are not enforced by the API, so code checks span limits.

Rough list cost of judging 4,000 pairs in batch, assuming 3,400 tokens in and 400 out: 13.6M × $2 + 1.6M × $10 = about **$43**, before thinking tokens. The 700 system reads at 2,900 in and 500 out cost about $0.38. Both are estimates, not measurements.

**Provenance.** Every fixture stores `target_model` and `recorded_by`. Fixtures written by build subagents say `claude-code-subagent`. They must never be reported as Haiku or Sonnet quality, latency or cost.

## 6. Policies

A policy is one YAML file in `policies/`. Its hash is the SHA-256 of its canonical JSON. A published file is never edited; a change is a new file with `parent` set.

```yaml
id: base
version: 1
parent: null
summary: "Strict minimums, unknowns flagged, repeats limited"
checks:
  experience:
    short_tolerance_years: 0.0      # stretch-1y sets 1.0
    short_tolerance_who: all        # all | opted_in
    over_rule: stated               # stated | ignore
    over_tolerance_years: 2.0
    on_unknown: flag                # flag = may be sent, with a "check this" line
  pay:             {on_unknown: flag}   # pay-unstated-holds sets hold
  work_mode:       {on_unknown: flag}
  employment_type: {on_unknown: flag}
  location:        {on_unknown: hold}
  role_family:     {on_unknown: hold}
  excluded_company: {on_unknown: hold}
exposure:
  repeat_days: 14
  per_company_per_morning: 1
  panel_cap_per_opening: null       # panel-cap-12 sets 12
slate_size: 3
gate:
  alpha: 0.10
explore:
  withhold_epsilon: 0.0
risk_model: risk@1
tie_seed: 20261225
```

`stretch-1y-opt-in`, `pay-unstated-holds` and `panel-cap-12` arrive after the first release. Every shipped change differs from `base` in exactly one setting, and a test enforces this.

## 7. One morning, step by step

For each person and morning *t*:

1. **Pool.** Openings live on *t* and published on or before *t*.
2. **Repeat.** Drop openings slated for this person in the last 14 days, unless the posting content or the person's preference state changed. History counts *slate places*, not sends.
3. **Checks.** Any `fail` removes the opening. An `unknown` under `on_unknown: hold` sets it aside, outside the slate. It may still become the morning's ASK if it is the only unknown, the risk, recomputed with that answer as `pass`, is at or below λ, and the opening would then get one of that morning's places under the limits of steps 5 and 6; its stage stays `unknown_hold`. A check with no matching preference (for example, no pay floor) is `pass`.
4. **Risk.** Score every survivor. At this corpus size there is no retrieval cut; "filter, then score all survivors" is the design, and BM25 is one feature.
5. **Company limit.** Keep each person's lowest-risk opening per company.
6. **Slate.** Take the three lowest-risk openings. Ties break on `sha256(tie_seed, person_id, opening_id)`. If a panel cap is set, run person-proposing deferred acceptance: people propose in their own order and each opening keeps the lowest-risk proposals up to the cap. The result must not depend on person order.
7. **Gate.** Risk ≤ λ gives SEND; otherwise ASK or HOLD per SPEC section 4. No backfill.
8. **Order.** Shuffle the sent items with a seeded permutation.

Steps 1–6 never see λ. This makes send sets nested as λ falls, which conformal risk control needs. A property test enforces it.

**Risk model.** L2-regularised logistic regression (strength 1.0, fitted by Newton's method in numpy) that estimates P(bad). It trains only on the 40 dev people, using code labels on up to 100 surviving openings each. Allowed features:

`exp_shortfall_years`, `exp_over_years`, `n_unknown`, `unknown_pay`, `unknown_work_mode`, `unknown_experience`, `skill_overlap`, `bm25_percentile`, `family_is_first_choice`, `posting_age_days`, `readers_disagree`.

`risk.FEATURES` is the allowlist. A test fails if a feature is added without a decision record.

**SearchIndex.** `search(query: dict, size: int) -> list[Hit]`, accepting this subset of OpenSearch query DSL: `bool.must.match`, `bool.filter.term`, `bool.filter.terms`, `bool.filter.range`. Version 1 ships the in-memory version over title, role family and skills. No OpenSearch adapter ships, and none may be claimed.

## 8. Decision ledger

`decision_event` is append-only. One row per person, opening and morning for every slate item, every ASK, and the next 20 survivors. Counts by stage cover the rest.

| Field | Notes |
|---|---|
| `event_id` | SHA-256 of run, morning, person and opening. Re-running inserts nothing |
| `run_id`, `policy_id`, `policy_hash`, `label_source`, `lambda` | Which rules decided |
| `morning`, `person_id`, `opening_id`, `content_hash`, `pref_state_hash` | What was decided on |
| `checks` | Per check: result, field reference, preference reference |
| `risk` | Estimated P(bad) |
| `stage` | Terminal stage, one of the values below |
| `action`, `reason_code`, `slate_position`, `shown_position` | What happened and why |
| `p_send` | Probability that this policy sends this item: 1 − ε for a gate pass, else 0 |
| `p_position` | 1 / n for a uniform shuffle of n sent items |
| `shown_hash` | Hash of the exact text the person would see |
| `slates_14d`, `panel_count_today` | Exposure at that moment |
| `actor` | Always `system` in version 1 |
| `p_company_yes`, `p_company_yes_status` | Always null and `not_estimated` |

`stage` values, in order: `not_live`, `repeat`, `check_fail`, `unknown_hold`, `company_limit`, `below_slate`, `panel_cap`, `gate_hold`, `gate_ask`, `sent`.

`withhold_epsilon` withholds a gate-passed item at random. It can only remove sends. The default is 0, so version 1 logs are deterministic and **cannot** support off-policy estimates of untried rules. The limits page says this.

## 9. Preferences

- `prefs.state.current_state(person_id, at)` is the only way to read preferences. The card, the "what I know" panel, the engine and the API all call it.
- Fields: `years_experience`, `skills`, `home_city`, `cities_ok`, `relocation`, `work_modes_ok`, `pay_floor_lpa`, `employment_types_ok`, `role_families`, `excluded_companies`, `stretch_ok`.
- `strength` is `never` or `prefer`. `status` is `active`, `pending`, `superseded` or `undone`.
- A clear change applies at once and supersedes the old row. A possible change is `pending` and never overwrites a stated wish. Two conflicting stated wishes produce one question; the older rule holds until answered. A temporary change carries `valid_until`.
- **Both-ways rule:** while anything is `pending`, evaluate checks under both states. SEND only if both allow it. Ask only if the answer changes today's list.
- **`source_quote` is the shortest span that supports the work limit.** For "My father is unwell, so I'm back in Jaipur for now" it is "back in Jaipur for now". Any clause giving a health, family, religious or similar reason is dropped before storage, and the panel shows "reason not kept". This applies to recorded answers and to the rules parser.
- **Typed messages.** The web app looks up `message_answer` by normalised text (NFC, lower case, single spaces, punctuation and quote marks stripped). If there is no answer, `prefs.rules` handles city, work mode, relocation, pay and employment type. It returns the phrases it did not understand and never drops them silently. A city with "for now", "back in" or "these days" is a *possible* change, so it is `pending`.
- Each reply is labelled "Read by a model earlier (recorded)" or "Read by simple rules just now".

## 10. Web

Server-rendered Jinja2 with small vanilla JavaScript. No build step and no external fonts, scripts or analytics.

| Route | Method | Notes |
|---|---|---|
| `/`, `/morning/{person_id}`, `/changes`, `/try`, `/limits` | GET | Pages |
| `/api/changes/{policy_id}` | GET | Cached result from `reports/report.json` |
| `/api/replay` | POST | Five controls; stored scores; under 5 seconds; labelled exploratory. The response has no verdict field |
| `/api/morning/{person_id}/edit`, `/undo` | POST | Session state in memory, 1-hour expiry, never written to disk or logged |
| `/api/try` | POST | Up to 20,000 characters, held in memory, not logged |
| `/healthz` | GET | Returns the build hash |

There is no labelling page in the web app and no setting for one. `mr labels export` writes the pages that raters open offline.

Access and error logs never contain request bodies. Pasted text is escaped on output and is only ever data. Rate limit: 30 POST requests a minute per client.

## 11. Decision records

One page each in `docs/decisions/`, at most eight:

1. Slate before gate
2. Fixture keys from content hashes
3. SQLite now
4. One risk unit, by morning
5. The fixed comparison sets the verdict
6. No model call in the live path
7. Rejected alternatives: LLM reranking, embeddings, company side
8. Margins and power

Each answers: the usual approach, what was chosen, why, and where it still fails.
