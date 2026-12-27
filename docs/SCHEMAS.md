# SCHEMAS

One filled example per record. M1 turns each into a Pydantic v2 model with `extra="forbid"`, one valid and one invalid example. After M1, a schema change needs a version bump and a line in `docs/BUILD_LOG.md`.

**Conventions.** Files are JSONL, sorted by key, UTF-8, keys sorted. Hashes are `sha256:` plus 64 hex digits, shortened here. Dates are ISO 8601. `null` is written, never omitted. Person ids are `p0001`–`p0240`; wide-panel ids are `w0001`–`w2000`. Typed-field values are in ARCHITECTURE section 4.

## 1. Corpus

**Opening**, `data/frozen/openings.jsonl`

```json
{"opening_id": "lever:meesho:ab12", "ats": "lever", "board": "meesho", "company": "Meesho",
 "title": "Backend Engineer", "location_text": "Bengaluru", "url": "https://...",
 "published_at": "2026-12-18", "published_is_last": false, "captured_at": "2026-12-26",
 "last_seen_live_at": "2026-12-26", "content_hash": "sha256:...", "synthetic": false}
```

**Merged field**, `data/frozen/fields.jsonl`: the example in ARCHITECTURE section 4.

**Reader field**, `data/frozen/reader_fields.jsonl`. `reader` is `ats`, `rules`, `model` or `reference`. No text.

```json
{"content_hash": "sha256:...", "name": "pay", "reader": "model", "value": null,
 "state": "not_stated", "quote_ref": null, "ats_field": null}
```

**Quote reference**, used wherever a quote was checked and removed

```json
{"start": 1412, "end": 1442, "span_hash": "sha256:...", "multiple": false}
```

**Lock**, `data/frozen/LOCK.json`

```json
{"version": 1, "corpus_kind": "public", "target_met": true, "capture_date": "2026-12-26",
 "n_openings": 700, "files": {"openings.jsonl": "sha256:..."}}
```

**Removal**, `data/removals.jsonl`: `{"opening_id": "...", "removed_at": "2027-01-10"}`

## 2. People

**Sealed card**, `evals/truth/cards.jsonl` and `wide.jsonl`

```json
{"person_id": "p0001", "split": "evaluate", "display_name": "Invented Name",
 "role_family": "software", "years_experience": 6.5, "home_city": "Bengaluru",
 "relocation": false, "cities_ok": ["Bengaluru"], "work_modes_ok": ["hybrid", "remote"],
 "pay_floor_lpa": 28.0, "employment_types_ok": ["full_time"], "stretch": "steady",
 "excluded_companies": ["Paytm"], "skills": ["python", "postgresql"],
 "mentions_stretch": true, "canary": "MRCANARY-CARD-7f3a", "synthetic": true}
```

`split` is null for the wide panel. The pack for `write_person` leaves out `canary`, `split` and `person_id`.

**Person**, `data/frozen/people.jsonl`

```json
{"person_id": "p0001", "split": "evaluate", "display_name": "Invented Name",
 "turns": [{"turn": 1, "speaker": "agent", "text": "..."}, {"turn": 2, "speaker": "person", "text": "..."}],
 "text_hash": "sha256:...", "redacted_hash": "sha256:...", "variant_of": null, "cue": null, "synthetic": true}
```

A cue variant has `variant_of` = the original id and `cue` = `career_gap`, `womens_college_society`, `regional_language` or `parental_leave`; its id is `p0001-career_gap`.

**Preference event**, `pref_event`

```json
{"event_id": "e001", "person_id": "p0001", "field": "home_city", "op": "set", "value": "Jaipur",
 "strength": "prefer", "status": "pending", "valid_until": null,
 "source_quote": "back in Jaipur for now", "reason_dropped": true, "turn": 9,
 "supersedes": null, "at": "2026-12-26"}
```

`op` is `set`, `add` or `remove`.

**Change message**, `evals/messages.jsonl`

```json
{"message_id": "m01", "kind": "possible_change", "current_prefs": {"home_city": "Bengaluru"},
 "text": "...", "expected": {"action": "pending", "field": "home_city", "value": "Jaipur"}, "synthetic": true}
```

`kind` is `clear_change`, `possible_change`, `not_a_change` or `scoped_or_conflicting`. `action` is `apply`, `pending`, `ask` or `none`.

## 3. Model answers

These are what an agent or API returns, before import replaces `quote` with a quote reference. `write_person` returns `{"turns": [...]}`; `write_message` returns `{"text": "..."}`.

```json
{"task": "read_person", "events": [{"field": "pay_floor_lpa", "op": "set", "value": 28.0,
   "strength": "never", "quote": "...", "turn": 4}], "not_understood": []}
{"task": "read_message", "action": "pending", "events": [{"field": "home_city", "op": "set",
   "value": "Jaipur", "strength": "prefer", "quote": "back in Jaipur for now"}],
   "question": "...", "not_understood": []}
{"task": "read_posting", "fields": [{"name": "experience_years",
   "value": {"alternatives": [{"min": 7, "max": null, "condition": null}], "scope": "overall"},
   "state": "stated", "quote": "7+ years of experience in risk"}]}
{"task": "adjudicate", "fields": [{"name": "pay", "value": null, "state": "not_stated",
   "quote": null, "chosen": "b"}]}
{"task": "judge_fit", "items": [{"item_id": "i03", "grade": 2, "cannot_tell": false,
   "quote": "...", "why": "..."}]}
```

`reference_read` has the shape of `read_posting`. `chosen` is `a`, `b` or `neither`. When `cannot_tell` is true, `grade` is null.

**Planted postings and pairs**, `evals/planted.jsonl`. Invented, so the full text may be committed.

```json
{"pair_id": "k001", "set": "clear", "answer": "bad", "person_text": "...", "posting_text": "...",
 "why_known": "The person ruled out onsite work; the posting is onsite only.", "synthetic": true}
```

`set` is `clear` or `borderline`. `answer` is `good` or `bad`.

## 4. Packs and fixtures

**Pack**, `work/packs/{pack_id}.json`

```json
{"pack_id": "judge-0142", "task": "judge_fit", "prompt_version": "judge_fit@1", "schema_version": 1,
 "instructions": "...", "shared_blocks": {"person_text": "...", "fit_policy": "..."},
 "items": [{"item_id": "i03", "blocks": {"posting_text": "..."}}], "answer_schema": {}}
```

**Answer file**, `work/answers/{pack_id}.json`

```json
{"pack_id": "judge-0142", "agent_run_id": "judge-run-0142", "answers": {"i03": {}}}
```

The mapping from `item_id` to key stays in `work/packs/{pack_id}.map.json`, which the agent is not given.

**Manifest**, `fixtures/packs_manifest.jsonl`

```json
{"pack_id": "judge-0142", "task": "judge_fit", "role": "judge", "agent_run_id": "judge-run-0142",
 "prompt_version": "judge_fit@1", "blocks": ["fit_policy", "person_text", "posting_text"],
 "input_hashes": ["sha256:..."], "request_hash": "sha256:...", "canary_clean": true, "group": 5}
```

**Fixture:** the example in DATA section 7. **Prompt lock**, `prompts/LOCK.json`: `{"judge_fit@1": "sha256:..."}`

## 5. Labels

**Human grade**, `evals/human/grades.jsonl`

```json
{"slot_id": "h1-017-2", "sample": "H1", "morning": 3, "person_id": "p0131", "opening_id": "...",
 "rater": "r2", "is_primary": true, "grade": 1, "cannot_tell": false, "saw_full_text": true,
 "inclusion_prob": 0.33, "consent": true, "consent_date": "2027-01-08", "synthetic": false}
```

`morning` is null for H2. For H1, `inclusion_prob` is that of the whole morning.

**Reference hand check**, `evals/human/refcheck.jsonl`

```json
{"content_hash": "sha256:...", "name": "pay", "checked_by": "owner", "agrees": true, "note": null}
```

A drawn field whose posting text was gone at the export is not redrawn. It is listed in
`evals/human/refcheck_unavailable.jsonl` as `{"content_hash": "sha256:...", "name": "pay"}`.

## 6. Decisions and controls

**Decision event**: fields in ARCHITECTURE section 8, plus `canary`.

**Freeze**, `evals/GATE_FROZEN.json`

```json
[{"freeze": 1, "at": "2026-12-28", "reason": "M6a passed", "files": {"evals/score.py": "sha256:..."}}]
```

**Panel use**, `evals/panel_use.jsonl`

```json
{"date": "2026-12-28", "commit": "abc1234", "policy": "stretch-1y", "label_source": "code", "reason": "R1"}
```

## 7. Reports

**Metric row**, in `reports/report.json` under `metrics`

```json
{"id": "bad_morning_rate", "value": null, "low": null, "high": null, "n": 120,
 "unit": "share of mornings", "label_source": "full", "interval_method": "bootstrap_person",
 "baseline_id": "similarity_cutoff", "status": "not_run", "reason": "judging not finished"}
```

`status` is `ok`, `missed`, `withheld` or `not_run`. `reason` is required unless `ok`. `label_source` is `code`, `full`, `human`, `combined`, `simulation` or `none`.

**Comparison**, under `comparisons`

```json
{"new": "stretch-1y", "old": "base", "role": "primary", "label_source": "code",
 "result": "NOT ENOUGH EVIDENCE", "result_reason": "codings disagree", "rule_fired": null,
 "label_coverage": 1.0, "versions": [{"cannot_tell": "bad", "unlabelled": "worst", "result": "BLOCK"}],
 "fixed": {"d_bad": {}, "d_good": {}, "d_empty3": {}, "bad_morning_new": {}, "bad_morning_old": {}},
 "recalibrated": {"d_bad": {}, "d_good": {}},
 "margin_share_of_base": {"bad": null, "good": null},
 "people": [{"person_id": "p0131", "d_bad": 1, "d_good": 0, "changed": ["..."]}]}
```

Each `{}` is a metric row. `role` is `primary` or `secondary`; a secondary `result` is one of the three "Secondary:" texts. Exploratory combinations are never written here.

**Self-test**, `reports/selftest.json`

```json
{"freeze": 1, "changes": [{"id": "gate-off", "kind": "harmful", "after_freeze": false,
   "result": "BLOCK", "rule_fired": "B2", "breaks_rule": false, "small_effect": false}],
 "caught_by_rule": 0, "caught_by_statistics": 0, "harmful_shipped": 0, "harmless_blocked": 0,
 "n_harmful": 12, "n_harmless": 6}
```

**Wide panel**, `reports/wide.json`: `{"changes": [{"id": "gate-off", "d_bad": {}, "d_good": {}}]}`

**Simulation**, `reports/sim.json` and `reports/power.json`

```json
{"input_hash": "sha256:...", "assumptions": {}, "panels": 1000,
 "cases": [{"id": "harmless", "changed_per_week": 2.0, "ship": 0.0, "not_enough": 0.0, "block": 0.0}]}
```
