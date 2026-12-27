# How to write a planted change

For the agent who writes changes after the freeze. You may read `docs/SPEC.md`,
`docs/ARCHITECTURE.md`, `docs/SCHEMAS.md` and this file, and for exact types the modules `engine`,
`world`, `checks`, `schemas` and `hashing` in `src/morning_read/`. Do not open or list anything in
`evals/faults/`, do not read any other file in `docs/`, `evals/`, `reports/` or `tests/`, and do
not read git history or the pull request. If you saw a result or
another planted change by accident, say so and stop.

## What it is

A planted change is a deliberate edit to how `base` decides. The check compares `base` with
`base` plus your change, over the same people and mornings, and gives a verdict. A **harmful**
change is one that a careful engineer would be sorry to have shipped. A **harmless** one is
neutral or helpful. Decide which it is from what the change does, before running anything. The
kind is never changed afterwards.

Write **six harmful and three harmless** changes. At least **four harmful ones must cause no rule
break**: every job they send still passes the person's own limits (place, way of working, pay
floor, kind of job, kind of role, excluded companies, and at most one year short of the minimum),
as judged on the stored fields. They do harm in another way. Prefer mistakes that a real team
could make. Make the nine differ in what they do, not only in size.

The verdict counts jobs that are **sent** in the week by one version and not by the other. A change
that alters only questions or reasons gives NO CHANGE.

## Where it goes

One Python file for each change in `evals/faults/later/`, for example
`evals/faults/later/my_change.py`. Create the folder if it is not there. The registry finds every
`*.py` in it, apart from names that start with `_`. There is nothing else to register. Files in
this folder count as written after the freeze.

## What a module exports

| Name | Type | Meaning |
|---|---|---|
| `ID` | `str` | The file name with `-` for `_`: lower-case letters, digits and `-` |
| `KIND` | `str` | `"harmful"` or `"harmless"` |
| `HOOKS` | `tuple[str, ...]` | The hooks it uses: `"fields"`, `"checks"`, `"risk"`, `"lambda_override"`. One is usual |
| `DESCRIPTION` | `str` | One line in plain words: what the change does |
| `make` | `(context) -> engine.Transforms` | Builds the hooks. `name` must equal `ID`, and exactly the hooks in `HOOKS` must be set |

```python
from morning_read.engine import Transforms

ID = "my-change"
KIND = "harmful"
HOOKS = ("risk",)
DESCRIPTION = "What it does, in one line"


def make(context):
    def risk(seen):
        return seen.risk  # one number per pair

    return Transforms(ID, risk=risk)
```

`context` has three attributes:

- `scene`: `morning_read.world.Scene`, the openings with their fields (`scene.corpus`) and the
  people with their preferences (`scene.panel`). For reading only.
- `policy`: `morning_read.schemas.Policy`, the settings of `base`.
- `seed`: `int`, for any choice that looks random.

## The hooks

They run in this order. Types are those of `morning_read.engine`, where the docstrings say more.

| Hook | Receives | Returns |
|---|---|---|
| `fields` | The fields of one posting: a mapping from field name to `schemas.MergedField`. It may lack a name. `state` is `stated`, `not_stated` or `ambiguous`; only a stated value is used | A mapping of the same kind |
| `checks` | `ChecksSeen`: `codes[check]` is an `int8` array `[rows, openings]` of `checks.PASS`, `FAIL`, `UNKNOWN` or `DEPENDS` (it hangs on something the person has not confirmed). `person_ids[row]` and `opening_ids[column]` name them | A mapping with an array for **every** check |
| `risk` | `RiskSeen` for one morning: `risk`, `person` and `opening` have one entry per pair; `person` and `opening` point into `person_ids` and `opening_ids`. `pool` marks the openings live that morning and `ages` gives days since publication, both by opening | One finite number per pair, in the same order. It is cut to 0 to 1. Lower is better |
| `lambda_override` | The threshold, a `float` from 0 to 1, or `None` for "hold everything" | The same |

`engine.each_check` and `engine.each_risk` make a hook from a function of one pair.

Good to know:

- Records are read-only. Change a field with `field.model_copy(update={"value": ...})`, which does
  not check the new value, and return a new mapping.
- The three jobs with the lowest risk are offered each morning, one per company. A job is sent if
  its risk is at or below the threshold. A job that is held is not replaced.
- The risk hook is called twice each morning. The second call covers jobs that a question to the
  person could bring back, with other risks and other rows. The hook must depend on its input
  only, and must not count calls.
- Rows of `ChecksSeen` are views of people. A person whose preferences changed has several.

## Rules

- No clock and no unseeded randomness. For a random-looking choice use
  `morning_read.hashing.number(ID, context.seed, person_id, opening_id)`, a 64-bit integer.
- Never change `context` or anything in it. Rule breaks are judged on the stored fields, and a
  change must not be able to touch those.
- Import only the standard library, `numpy` and `morning_read`. Nothing from `evals`, no files, no
  network. Sealed cards and labels are off limits.
- No protected attribute, and no guess about a group from a name.

Before your module is imported, it is read as text and checked against the list below. A module
that breaks one of these rules is refused with its file name, the line and the name at fault, and
none of it runs. The list makes the rules above exact.

- Import only these modules, with `import` or `from ... import`:
  - standard library: `__future__`, `abc`, `bisect`, `collections`, `collections.abc`, `copy`,
    `dataclasses`, `datetime`, `decimal`, `enum`, `fractions`, `functools`, `heapq`,
    `itertools`, `math`, `numbers`, `operator`, `re`, `statistics`, `string`, `typing`;
  - `numpy`, `numpy.linalg`, `numpy.typing`;
  - `morning_read`, `morning_read.checks`, `morning_read.engine`, `morning_read.hashing`,
    `morning_read.schemas`, `morning_read.world`.

  No relative import and no `import *`. A name reached through one of these modules must not
  be another module or come from one that is not in the list.
- Do not use these built-in names: `breakpoint`, `compile`, `delattr`, `eval`, `exec`,
  `getattr`, `globals`, `hash`, `id`, `input`, `locals`, `open`, `setattr`, `vars`. Do not use
  any name that starts with `__`.
- Do not use these names after a dot or in an import: `now`, `today`, `utcnow`; `random`;
  `DataSource`, `fromfile`, `genfromtxt`, `load`, `loadtxt`, `memmap`, `save`, `savetxt`,
  `savez`, `savez_compressed`, `tofile`; `setflags`, `writeable`; `attrgetter`,
  `methodcaller`; `seterr`, `set_printoptions`. Do not use any such name that starts with `_`.
- Change nothing that an imported module holds: no assignment or `del` on it, and none of
  `add`, `append`, `clear`, `discard`, `extend`, `fill`, `insert`, `itemset`, `pop`, `popitem`,
  `put`, `remove`, `resize`, `reverse`, `setdefault`, `sort`, `update` on it. Calling a
  function of a module, such as `np.sort(a)`, is allowed. So is changing a copy you made
  yourself.

Passing this check does not mean the module keeps every rule. `check` also runs it twice and
tests that the outcome is the same.

## Trying it

```
uv run python -m evals.selftest check evals/faults/later/my_change.py
```

This runs the change on a small invented world. It answers three questions, and exits 0 if all
are yes: does the module load, does it run (twice, with the same outcome), and does it change at
least one decision (SEND, ASK or HOLD). It says nothing about whether the change was caught, and
nothing about the recorded people. Run no other command of `evals.selftest` or `evals.pipeline`,
and no test: they show results.

If a change alters nothing there, look for a mistake in the code. Do not make a change stronger or
weaker for any other reason.

Commit the nine files, and nothing else, after the commit that holds `evals/GATE_FROZEN.json`.
After that they are never edited.
