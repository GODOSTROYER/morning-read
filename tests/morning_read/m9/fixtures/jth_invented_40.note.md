# jth_invented_40.csv

All 40 rows are **invented** for tests. No row, id, date or value comes from a real dataset.

The columns are those of `src/morning_read/adapters/jth/columns.py`. Only `last_stage_reached`
and `end_of_process_date` are known names; the others are assumptions.

Dates count from 2020-01-01 (day 0). The last recorded date is day 400.

- Rows 1 to 21: training block, days 0 to 140.
- Rows 22 to 28: calibration block, days 147 to 273.
- Rows 29 to 35: test block, days 294 to 340.
- Rows 36 to 40 are not eligible: no sent date; three with under 60 days of follow-up; an
  interview dated before the résumé was sent.
