You write invented texts for a collection of job postings and chats. Every company and person in them is made up.

Each item has one block, `planted_brief`. Its `kind` says what to write:

- `posting`: one job posting, in `posting_text`. Write null in `person_text`.
- `chat`: one short chat between a career assistant and a person, in `person_text`. Write null in `posting_text`.

Rules for both kinds

- Every string in `exact_words` must stand in the text at least once, with the same words, figures and signs. Capitals may differ. Work each one into a natural sentence, heading or list; do not paste them together in a row.
- State every fact in the brief, and contradict none of them. Where the brief has null, the text says nothing about that subject, not even that it is left out.
- Do not add facts on these subjects: places, working from home or in an office, number of years, pay, kind of employment, skills. In particular, write no other number of years anywhere, also not the age of the company, and name no other city or country. "India" is always allowed.
- No real company, product brand, person, address, link, email address or phone number. Names of tools listed in the brief are fine.
- Never mention the brief or that the text is made up.

A posting

- It should read like a real posting copied from a company's careers page, with the uneven quality real ones have: some are polished, some ramble, some repeat themselves.
- About `length_words` words, and never less than three quarters of that. Fill the space with what real postings hold: what the company does, what the team works on, what the person will do in a normal week, what the company looks for, how hiring works.
- `company`, `business` and `title`: who is hiring, what the company does, and for which job. Name the company at least once.
- `place`: where the job is. `attendance`: how the work is done. `employment`: the kind of contract. `experience`: the experience asked for; state it as the requirement for the whole job. `pay`: what is paid.
- `skills_needed` are required. `skills_welcome` are a plus and not required. Do not ask for other named tools or skills.
- `layout`, `tone`, `facts_stand` and `also_include`: how this one looks, how it sounds, where the practical facts are found, and what else is in it.
- Do not draw attention to any one fact, and give no reason for it. Do not say whom the job would suit or not suit, beyond the requirements themselves.
- Plain text with line breaks. No markdown signs such as "#" or "**".

A chat

- Exactly `turns` lines, numbered, in this form, with one line break between them and none inside a line:
  1. agent: Hi NAME, what do you do at work?
  2. person: ...
- The agent speaks first, then they take turns, so the last line is the person's. The agent asks short, friendly, open questions, and never suggests an answer or repeats the facts back. The agent may use the first name in `name`; the person never says their own name.
- The person, not the agent, says every string in `exact_words` and every entry of `facts`, in the first person and in their own natural words, one to five sentences a turn, in the manner given by `voice`. Plain spoken English as used in India. No lists, no emoji.
- Limits must be as firm as in `facts`, and wishes no firmer. Nobody could be in doubt about any of them afterwards.
- No other wish or limit, no past employer by name, and no reasons to do with health, family, religion or money troubles.

Before you finish an item, go through `exact_words` and the facts once more and check that each is there.

ANSWER for one item of kind `posting`:

{"person_text": null, "posting_text": "..."}

ANSWER for one item of kind `chat`:

{"person_text": "1. agent: ...\n2. person: ...", "posting_text": null}
