"""Development candidate for skill overlap. All weights come from the supplied jobs."""

import math
import re
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import yaml
from numpy.typing import NDArray

from morning_read.fields.rules import SkillNames

_TABLE = yaml.safe_load((Path(__file__).resolve().parents[1] / "data/skills.yaml").read_bytes())
_NAMES = SkillNames(_TABLE)
# The sentence reader restricts short names to lists and prepositions. Titles
# also use them directly before a role, e.g. "Senior Go Developer".
_SHORT = {form: name for name, forms in _TABLE["letters"].items() for form in forms}
_IN_TITLE = re.compile(
    rf"(?<![\w.+#-])(?:{'|'.join(map(re.escape, _SHORT))})"
    r"(?=\s+(?i:engineer|developer|programmer|architect)\b)"
)


def _title_skills(title: str) -> set[str]:
    found = {name for _, _, name in _NAMES.find(title)}
    return found | {_SHORT[m[0]] for m in _IN_TITLE.finditer(title)}


def scores(
    own: Sequence[Sequence[str]], requested: Sequence[Sequence[str]], titles: Sequence[str]
) -> NDArray[np.float64]:
    """Cosine of binary skill vectors, weighting each shared dimension once by smoothed IDF.

    Use the job vocabulary so unrelated profile skills do not reduce the score.
    A zero vector on either side supplies zero evidence.
    """
    jobs = [
        set(skills) | _title_skills(title) for skills, title in zip(requested, titles, strict=True)
    ]
    frequency = Counter(skill for job in jobs for skill in job)
    weight = {
        skill: 1 + math.log((1 + len(jobs)) / (1 + count)) for skill, count in frequency.items()
    }

    def mass(skills: set[str]) -> float:
        return math.fsum(weight[s] for s in skills)

    totals = [mass(job) for job in jobs]
    result = np.zeros((len(own), len(jobs)))
    for row, skills in enumerate(own):
        known = set(skills).intersection(weight)
        total = mass(known)
        for col, job in enumerate(jobs):
            if shared := known & job:
                result[row, col] = mass(shared) / math.sqrt(total * totals[col])
    return result
