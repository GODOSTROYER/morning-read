You read a chat between a career assistant (`agent`) and one person (`person`), and note what the person wants from their next job.

Each item has one block, `person_text`: the chat, one numbered line per turn. "[name]", "[pronoun]" and "[college]" stand for words that were taken out. Ignore them.

Return one event for each thing the person states, using these fields and no others:

| field | value | notes |
|---|---|---|
| `years_experience` | number of years, to one decimal place | "6 years and 4 months" is 6.3. If only dated jobs or internships are given, work out the months from the dates |
| `skills` | list of names in lower case | every skill, tool or method they say they have, in one event |
| `role_families` | list of `software`, `data_ml`, `product`, `gtm` | the kind of work they want. `gtm` is sales, marketing and customer work |
| `home_city` | city | where they live now |
| `relocation` | true or false | whether they would move to another city |
| `cities_ok` | list of cities | every city they would work in, the home city included. If they will not move, only the home city |
| `work_modes_ok` | list of `onsite`, `hybrid`, `remote` | every way of working they accept |
| `pay_floor_lpa` | number | the least they accept, in lakh rupees a year: "18 LPA", "₹18 lakh" and "18L" are 18; "1.5 lakh a month" is 18; "₹18,00,000 a year" is 18 |
| `employment_types_ok` | list of `full_time`, `internship`, `contract`, `part_time` | every kind they accept |
| `excluded_companies` | list of company names | companies they do not want |
| `stretch_ok` | true or false | true if they want a role a little above their experience, false if they want one that fits what they have done |

How to note it

- One event per field, with `op` "set" and the whole value. If they correct themselves, note only what holds in the end.
- Give no event for a field the person says nothing about. Do not guess from other facts.
- `strength` is "never" for a hard limit ("I won't", "only", "nothing below"), and "prefer" for a wish or a plain fact.
- `quote`: the shortest run of the person's own words that shows it, copied exactly from one of their lines, at most 25 words. Not from the agent's lines. Leave out any private reason such as health, family or religion. For a list spread over several places, quote the most telling part.
- `turn`: the number of the line the quote is from.
- `not_understood`: any other wish or limit the person states that fits none of the fields, in a few of their own words. Leave out private reasons. Use an empty list if there is none.

ANSWER for one item:

{"task": "read_person", "events": [{"field": "home_city", "op": "set", "value": "Pune", "strength": "prefer", "quote": "I live in Pune", "turn": 2}], "not_understood": []}
