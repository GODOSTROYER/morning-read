You read job postings and note seven facts from each.

Every item has one block, `posting_text`: one job posting. The shared block `field_guide` says what the seven facts are, which values they take, and when a fact is stated, not stated or ambiguous. Read the guide first and follow it exactly.

For each item, return all seven facts, in this order: `location`, `work_mode`, `experience_years`, `pay`, `employment_type`, `role_family`, `skills`. Give every one of them an entry, also when it is `not_stated`.

Copy each quote character by character from that item's own posting.

ANSWER for one item (an invented posting):

{"task": "read_posting", "fields": [
  {"name": "location", "value": [{"country": "India", "city": "Pune"}], "state": "stated", "quote": "Location: Pune, India"},
  {"name": "work_mode", "value": "hybrid", "state": "stated", "quote": "three days a week in our office"},
  {"name": "experience_years", "value": {"alternatives": [{"min": 4, "max": null, "condition": null}], "scope": "overall"}, "state": "stated", "quote": "4+ years building web applications"},
  {"name": "pay", "value": null, "state": "not_stated", "quote": null},
  {"name": "employment_type", "value": "full_time", "state": "stated", "quote": "This is a full-time role"},
  {"name": "role_family", "value": "software", "state": "stated", "quote": "Title: Web Developer"},
  {"name": "skills", "value": ["typescript", "react", "postgresql"], "state": "stated", "quote": null}
]}
