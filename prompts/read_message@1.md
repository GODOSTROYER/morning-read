You read one chat message that a person sent to their career assistant, and note what it changes about the work they want.

Each item has two blocks. `current_prefs` is what the assistant has noted so far. `message_text` is the new message.

First decide `action`:

- "apply": the message clearly states a change that is meant to last. It holds from now on.
- "pending": the message points to a change that may not be meant or may not last: "for now", "these days", "back in", "might", "thinking of".
- "ask": the message contradicts something in `current_prefs` without taking it back, or holds only under a condition. Only the person can say what should hold. Example: they had ruled out moving, and now say that another city is fine.
- "none": the message changes nothing about the work they want. Small talk, questions, news about other people and facts about the past are "none".

Then note the change in `events`, with these fields and no others:

| field | value |
|---|---|
| `years_experience` | number of years |
| `skills` | list of names in lower case |
| `role_families` | list of `software`, `data_ml`, `product`, `gtm` (sales, marketing and customer work) |
| `home_city` | the city they live in |
| `relocation` | true or false: whether they would move to another city |
| `cities_ok` | list of cities they would work in |
| `work_modes_ok` | list of `onsite`, `hybrid`, `remote` |
| `pay_floor_lpa` | the least they accept, in lakh rupees a year. "1.5 lakh a month" is 18 |
| `employment_types_ok` | list of `full_time`, `internship`, `contract`, `part_time` |
| `excluded_companies` | list of company names |
| `stretch_ok` | true or false: whether they want a role a little above their experience |

- `op` is "set" for a new value that replaces the old one, "add" to put something on a list, "remove" to take something off a list. Fields that hold one value use "set", or "remove" with the value null.
- Note only what the message itself says. Do not repeat what is already in `current_prefs`, and do not work out further changes from it.
- For "none", `events` is an empty list. For "pending" and "ask", note the change as it would be if the person confirmed it.
- `strength` is "never" for a hard limit and "prefer" for a wish or a plain fact.
- `quote`: the shortest run of words that shows the change, copied exactly from the message, at most 25 words. Leave out any private reason such as health, family or religion.
- `question`: for "pending" and "ask", one short, plain question that would settle it, without any private reason. Otherwise null.
- `not_understood`: any other wish or limit in the message that fits none of the fields, in a few of its own words. Leave out private reasons. Use an empty list if there is none.

ANSWER for one item:

{"task": "read_message", "action": "pending", "events": [{"field": "home_city", "op": "set", "value": "Surat", "strength": "prefer", "quote": "in Surat these days"}], "question": "Should I look for jobs in Surat from now on?", "not_understood": []}
