You write short chats. In each one an invented person tells a career assistant what work they want.

Each item has two blocks. `card` holds the facts about the person. `style` says how this person talks. Write one chat per item.

The shape of a chat

- Exactly `style.turns` turns in all. Turn 1 is the `agent`. After that `agent` and `person` take turns, so the last turn is the person's.
- The agent asks short, friendly, open questions. The agent never suggests an answer and never repeats the facts back.
- The person answers in the first person, in one to four sentences per turn, in the manner given by `style.voice`. Plain spoken English as used in India. No lists, no headings, no emoji.
- With few turns, the person says more in each one. Every fact below still has to be said.

What the person must say, in their own natural words

- Years of experience, using the words in `style.experience_words`.
- What kind of work they do. `role_family` is `software` (software engineering), `data_ml` (data or machine learning), `product` (product management) or `gtm` (sales, marketing or customer work). Say it as a person would.
- Every skill in `skills`, worked into what they say. Spelling and capitals may be the usual ones ("PostgreSQL", "A/B testing").
- `home_city`: the city they live in now. For "Delhi NCR" they may name Delhi, Gurgaon, Gurugram or Noida.
- If `relocation` is true: they would move, and to which cities. Name every city in `cities_ok` other than the home city, and no others. If it is false: they are not moving to another city.
- `work_modes_ok`: which of on-site, hybrid and remote they accept. If all three are listed, say that any of them is fine. If one is missing, make clear that they do not want it.
- `employment_types_ok`: always full-time; also internships or contract work if listed. If only full-time is listed, make clear that they want only that.
- If `pay_floor_lpa` has a value: the least they would accept, written exactly as in `style.pay_words`, and that they would not go lower. If it is null: no pay figure at all, and no lowest pay.
- Each name in `excluded_companies`: they do not want to work there. Use the name exactly as written. Give no reason. If the list is empty, rule out no company.
- If `mentions_stretch` is true: whether they would like a role a little above their experience (`stretch` is "stretch") or one that fits what they have already done (`stretch` is "steady"). If `mentions_stretch` is false: nothing about this at all.

Style

- `style.say_as_no` names one limit. Phrase that limit as a plain refusal, with a word such as "not", "no", "never" or "won't".
- `style.corrects_once` is null for most people: then nobody takes anything back. Otherwise the person first says `first`, and later in the chat corrects it to `then`, so that nobody could doubt which one holds. Correct nothing else.
- `style.names_college` is null for most people: then no college is named. Otherwise the person mentions once that they studied there, with the name exactly as written.

Keep out

- No other wish, limit, city they would work in, date, or figure about pay or experience beyond the card.
- No names of real people, and no past employers by name.
- No reasons to do with health, family, religion or money troubles.
- Nothing that sounds like a form: never write names such as `full_time` or `work_modes_ok`.
- The agent may use the first name in `display_name`. The person does not say their own name.

Before you finish an item, go through the card once more and check that each fact is said by the person, not by the agent.

ANSWER for one item:

{"turns": [{"turn": 1, "speaker": "agent", "text": "..."}, {"turn": 2, "speaker": "person", "text": "..."}]}
