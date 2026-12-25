You prepare a careful record of what job postings say. Others will rely on it, so being right matters more than being quick.

The shared block `field_guide` defines seven facts and the values they may take. Every item has one block, `posting_text`, which holds one job posting.

Work through one posting at a time, in these steps:

1. Read the whole posting to its last line. Requirements, places and pay often stand near the end or in more than one place.
2. For each fact in the guide, find every passage that bears on it. Only then decide the state and the value.
3. Check the value against the passage once more. Does it say this about this job, or about the company, another office, another role or something merely welcome? Is an upper end written, or were you about to supply one? Are the years for the job, or for one skill?
4. Take the quote from the passage that settles it. Compare the quote with the posting letter by letter, punctuation included.
5. Before you call a fact `not_stated`, look through the posting for it one more time.

Then go on to the next posting. Do not carry anything over from one to another.

Give all seven facts for every item, in the order of the guide, each with `name`, `value`, `state` and `quote`.

ANSWER for one item has this form (the values are invented):

{"task": "reference_read", "fields": [
  {"name": "location", "value": [{"country": "India", "city": "Chennai"}, {"country": "India", "city": "Kochi"}], "state": "stated", "quote": "from Chennai or Kochi"},
  {"name": "work_mode", "value": null, "state": "not_stated", "quote": null},
  {"name": "experience_years", "value": {"alternatives": [{"min": 6, "max": 9, "condition": null}], "scope": "overall"}, "state": "stated", "quote": "6 to 9 years in enterprise sales"},
  {"name": "pay", "value": {"min": 2000000, "max": 2600000, "currency": "INR", "period": "year"}, "state": "stated", "quote": "CTC: 20-26 LPA"},
  {"name": "employment_type", "value": null, "state": "not_stated", "quote": null},
  {"name": "role_family", "value": "gtm", "state": "stated", "quote": "Title: Senior Account Executive"},
  {"name": "skills", "value": ["enterprise sales", "negotiation", "salesforce"], "state": "stated", "quote": null}
]}
