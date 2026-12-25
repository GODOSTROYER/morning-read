The seven facts to note from a job posting

The posting is given as text. Its last two lines, "Title:" and "Location:", come from the head of the listing. They are part of the posting and may be quoted.

Each fact has a `state`:

- `stated`: the posting says it. Give the `value` and a `quote`.
- `not_stated`: the posting does not say it. `value` and `quote` are null.
- `ambiguous`: the posting says two things that cannot both hold, or cannot be read one way. `value` is null. Give the most telling `quote`.

Note only what is written. What is usual for such a job, or for such a company, does not count.

A `quote` is one unbroken run of words copied exactly from the posting, at most 25 words and 200 characters. Choose the shortest run that shows the value. Do not join two places. `skills` never has a quote: write null.

1. `location`: where the job can be done. A list of places, each `{"country": ..., "city": ...}`.
   - Use the city's usual English name, without the state: {"country": "India", "city": "Bengaluru"}. Noida, Gurugram and Delhi are {"country": "India", "city": "Delhi NCR"}.
   - A country with no city, such as "Remote, India", is {"country": "India", "city": null}.
   - List every place offered for this job. Leave out offices that are only mentioned.
   - "Remote" with no country or city is `not_stated`.

2. `work_mode`: `onsite`, `hybrid` or `remote`.
   - Some days in the office each week is `hybrid`. Every working day in the office is `onsite`.
   - The name of a city alone does not make a job `onsite`.

3. `experience_years`: the years of experience asked for. The value is `{"alternatives": [{"min": ..., "max": ..., "condition": ...}], "scope": ...}`.
   - `min` and `max` are numbers of years. "3-5 years" is min 3, max 5. "18 months" is 1.5.
   - "5+ years", "at least 5 years", "minimum 5 years", "5 or more years" and a plain "5 years" all have min 5 and max null. Never supply an upper end that is not written.
   - "Up to 3 years" has min null and max 3.
   - `scope` is `overall` for years in a line of work or in a kind of job: "7+ years in risk", "5 years of software engineering", "4 years as a product manager".
   - `scope` is `skill` for years with one tool, language, platform or technique, or in managing people: "3+ years of Java", "2+ years with Kubernetes".
   - If the posting has a minimum for the job, give only that one, with `overall`. A minimum for a skill never becomes the minimum for the job. If skill minimums are all there is, give the first of them, with `skill`.
   - If several minimums for the whole job must all be met, give the highest.
   - Use more than one alternative only where the posting offers a choice: "8+ years, or 5+ with a Master's" is min 8 with condition null, and min 5 with condition "with a master's degree". "5+ years or a PhD" is min 5 with condition null, and min null with condition "with a doctorate".
   - `condition` is a few words of your own, at most five. Do not copy a phrase from the posting. It is null if the alternative asks for nothing besides the years.
   - Years that are only welcome ("a plus", "nice to have") do not count. Nor do other lengths of time: the age of the company, a contract, a degree, vesting.
   - Without a number of years, the state is `not_stated`.

4. `pay`: the salary for this job. The value is `{"min": ..., "max": ..., "currency": ..., "period": ...}`.
   - Write whole amounts in the currency itself: "18-24 LPA" is min 1800000, max 2400000, currency "INR", period "year". One lakh is 100000 and one crore is 10000000. "$120k" is 120000.
   - `currency` is the three-letter code. `period` is `year`, `month`, `week`, `day` or `hour`.
   - One amount is both min and max. "Up to 30 LPA" has min null. "From 20 LPA" has max null.
   - Leave out bonuses, shares, insurance and allowances. "Competitive salary" is `not_stated`.
   - If pay differs by place, give the figures for the place in the "Location:" line. If you cannot tell which figures apply, the state is `ambiguous`.

5. `employment_type`: `full_time`, `internship`, `contract` or `part_time`.
   - "Permanent" is `full_time`. A fixed term is `contract`. If nothing is written, it is `not_stated`, however likely full-time is.

6. `role_family`: the kind of job. Judge by the title first, then by the duties. It is always `stated`; the quote may be the title.
   - `software`: building, testing or running software and its infrastructure, and managing people who do.
   - `data_ml`: data engineering, data analysis, data science, machine learning, applied AI and research.
   - `product`: product management and product ownership.
   - `gtm`: sales, marketing, customer success, account management, partnerships, and solutions or sales engineering.
   - `other`: everything else, such as design, technical support, programme management, recruiting, finance, legal and hardware.

7. `skills`: up to 12 tools, languages, technologies and working skills that the posting asks for, the most important first.
   - A list of short usual names in lower case: ["python", "postgresql", "stakeholder management"]. No sentences, and no personal traits such as "curious".
   - If the posting names none, the state is `not_stated`.
