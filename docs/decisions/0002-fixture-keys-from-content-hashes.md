# 0002. Fixture keys from content hashes

## The usual approach

Record each model answer under a hash of the full prompt. To replay it, build the prompt again, hash
it, and look it up.

## What was chosen

The key is the SHA-256 of a small JSON object: task, prompt version, schema version, role, repeat
number, and one hash for each block of input. No raw text goes in. `model_client.fixture_key` refuses
anything that is not a hash.

One detail differs from the short title. A posting's `content_hash` also covers its title, place and
structured fields, so it is not the hash of the text block that a reader saw. The key uses the hash of
the exact block. `fixtures/posting_refs.jsonl` maps each `content_hash` to those block hashes.

## Why

Posting text belongs to employers and is not in git. A fresh clone cannot rebuild the prompt, so it
could not compute a prompt-based key. With hashes, the same key comes out with and without the text on
disk, and a test proves it.

Three guards keep an old answer from serving a new question:

- `prompts/LOCK.json` holds the hash of every template. An edited template without a new version fails.
- `packs` checks that the exact text of every block matches one of the hashes in the key.
- Import rejects a second, different answer under a key that already has one.

A missing fixture raises `FixtureMissing`. It never turns into a live call.

## Where it still fails

- **A clone can replay an answer but not check it against the posting.** Offsets and hashes are there;
  the text is not. `mr refetch` brings back only postings that are still online and unchanged.
- **The model is not in the key.** Each fixture stores `target_model` and `recorded_by` beside the answer.
  These answers were recorded by build subagents. They say nothing about the quality, speed or cost of
  the model named as the target.
- **The words around the prompt are not in the key either.** Every pack shares the same answering
  instructions. A test pins their hash, so a change is noticed, but the keys would stay the same.
- **One changed character orphans answers.** An edit to `prompts/field_guide.md` would change the key of
  every posting read, even if the meaning stayed the same.
- **A key proves which question was asked, not that the answer is right,** nor that it was made by
  reading. That rests on the recording procedure.
- **Live mode has never been run.** Its request was checked once by hand, with a stand-in for the network.
