# 0003. SQLite now

## The usual approach

Run a database server, such as Postgres, from the first day, because a real service will need one.

## What was chosen

One SQLite file, `data/build/morning.sqlite`, made by `mr build-db` from committed JSONL files. It is
git-ignored and can always be made again. The build writes a new file and swaps it in when complete.

All SQL goes through SQLAlchemy Core. JSON values are stored as text in one fixed form. `db.connect`
accepts any database URL. A decision row's id comes from its run, morning, person and opening, so writing
the same run twice adds nothing, and `db.add_rows` refuses to change a stored row.

## Why

The database is not the source of truth here. The committed files are. The whole input is 700
postings and 240 people, one process writes, and a visitor's edits are not meant to be stored at all.
A server would add a service to install, start and secure, and would answer no question that this
project asks. One file also keeps the start to a single command and lets every test build its own copy.

Writing a new file has another use. When an employer asks for a posting to be removed, deleted rows
could remain readable inside an old SQLite file. A new file never held them.

## Where it still fails

- **Moving to Postgres is untested.** `test_no_table_uses_what_only_sqlite_has` only turns the table
  definitions into Postgres syntax. No server has ever run a query or loaded a row.
- **The ledger is append-only within one build.** Each `mr build-db` starts empty and drops earlier
  decisions and labels. They can be worked out again from committed files, but this is not a lasting
  record of what was once sent. A team with real users would need one.
- **Append-only is guarded, not guaranteed.** SQLite triggers refuse to change or delete a row of `run`,
  `decision_event` and `stage_count`. Anyone with the file can still drop them or replace it: there is no
  signature or access control. Another database would need triggers of its own. Labels are replaced by
  design, one source at a time.
- **The features behind each risk are not stored.** The ledger keeps the risk itself. To see the inputs,
  the run must be repeated.
- **JSON kept as text cannot be searched well.** "Every decision where the pay check was unknown" is
  a job for Python, not for a plain query.
- **Many writers at once are not handled or measured,** and nothing here says how the design behaves
  with more people or postings.
