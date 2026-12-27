# 0006. No model call in the live path

## The usual approach

Call a language model when a person opens a page or types a message. It reads the posting, ranks the
jobs and writes the reason.

## What was chosen

Models read postings and conversations once, at build time. Their answers are committed as fixtures and
become typed fields. After that, checks, risk, slate, gate and the words of each reason are plain code
over stored fields.

`web` may not import `model_client`, `packs`, `capture`, `fields.read` or `prefs.read`, directly or
through another module. `tests/morning_read/m1/test_boundaries.py` walks the import graph to enforce
this. The pages were still being built when this was written, but the test already covers the package.

Typed messages are looked up among recorded answers in the database. If a message is not there,
`prefs.rules` reads it. Pasted postings are to be read by the rules reader alone.

## Why

The check compares two runs of the same week. If a model answered differently the second time, the
difference would look like an effect of the rule. Stored answers and seeded code give the same bytes
each time, and a policy against itself gives exactly zero.

It also means no key, no model cost per visitor and no text sent to an outside service. An instruction hidden
in a pasted posting has no model to act on.

## Where it still fails

- **The rules reader is weaker than the recorded one.** It does not read excluded companies, skills, kind
  of work or appetite from a conversation, and it can lose a hard limit without saying so. The target
  of no silent loss was missed: see `reports/prefs.json`. For postings, compare `accuracy_rules_only`
  with `accuracy_model_only` in `reports/fields.json`.
- **So a pasted posting gets a worse reading than a stored one.** A visitor's own text tests the simple
  reader, not the one behind the corpus.
- **Stored fields go stale.** An employer who edits a posting is not noticed until the next capture and
  read.
- **Build-time mistakes are frozen in.** A misread minimum is wrong the same way every time. Repeatable
  does not mean correct.
- **No claim about live use follows from this.** How a model would do on each request, how fast, and at what
  cost was not measured. The recorded answers came from build subagents.
