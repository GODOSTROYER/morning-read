"""One model for every record in docs/SCHEMAS.md, and for docs/ARCHITECTURE.md 4, 6 and 8.

Shape only, no logic. Three rules hold for every record:

- an unknown key is rejected, and so is a missing one (`null` is written, never omitted);
- types are strict: the string "7" is not a number;
- dates are ISO strings, so a parsed record writes back exactly as it was read.

Use `record.row()` for the plain dictionary to write to a file.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from typing import Annotated, Any, Final, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    model_validator,
)

# --------------------------------------------------------------------------------------
# Limits and canaries, kept in one place
# --------------------------------------------------------------------------------------

MAX_SPAN_WORDS: Final = 25
MAX_SPAN_CHARS: Final = 200
MAX_WHY_WORDS: Final = 20

CANARY_PREFIX: Final = "MRCANARY-"
CANARY_CARD: Final = "MRCANARY-CARD-7f3a"
CANARY_FIELD: Final = "MRCANARY-FIELD-2c91"
CANARY_RISK: Final = "MRCANARY-RISK-b04e"
CANARY_DECISION: Final = "MRCANARY-DECISION-e6d5"
CANARIES: Final[Mapping[str, str]] = {
    "card": CANARY_CARD,
    "field": CANARY_FIELD,
    "risk": CANARY_RISK,
    "decision": CANARY_DECISION,
}


# --------------------------------------------------------------------------------------
# Small types
# --------------------------------------------------------------------------------------


def _real_date(value: str) -> str:
    dt.date.fromisoformat(value)
    return value


def _person_id(value: str) -> str:
    number = int(value[1:5])
    if not 1 <= number <= (240 if value[0] == "p" else 2000):
        raise ValueError("person ids are p0001-p0240 and w0001-w2000")
    return value


IsoDate = Annotated[
    str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$"), AfterValidator(_real_date)
]
Hash = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
FixtureKey = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, StringConstraints(min_length=1)]
Label = Annotated[str, StringConstraints(min_length=1, max_length=80)]
PersonId = Annotated[str, StringConstraints(pattern=r"^[pw]\d{4}$"), AfterValidator(_person_id)]
AnyPersonId = Annotated[
    str,
    StringConstraints(
        pattern=r"^[pw]\d{4}"
        r"(-(career_gap|womens_college_society|regional_language|parental_leave))?$"
    ),
    AfterValidator(_person_id),
]
OpeningId = Annotated[
    str, StringConstraints(pattern=r"^(greenhouse|lever|ashby|invented):[^:\s]+:\S+$")
]
PromptVersion = Annotated[str, StringConstraints(pattern=r"^[a-z_]+@[1-9]\d*$")]
PolicyRef = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$")]
SkillName = Annotated[str, StringConstraints(pattern=r"^[^A-Z\n]{1,60}$")]
Share = Annotated[float, Field(ge=0, le=1)]
Count = Annotated[int, Field(ge=0)]
Grade = Annotated[int, Field(ge=0, le=3)]
Morning = Annotated[int, Field(ge=1, le=5)]

Ats = Literal["greenhouse", "lever", "ashby", "invented"]
WorkMode = Literal["onsite", "hybrid", "remote"]
EmploymentType = Literal["full_time", "internship", "contract", "part_time"]
RoleFamily = Literal["software", "data_ml", "product", "gtm", "other"]
PersonFamily = Literal["software", "data_ml", "product", "gtm"]
State = Literal["stated", "not_stated", "ambiguous"]
FieldName = Literal[
    "location",
    "work_mode",
    "experience_years",
    "pay",
    "employment_type",
    "role_family",
    "skills",
]
Split = Literal["dev", "calibrate", "evaluate"]
Cue = Literal["career_gap", "womens_college_society", "regional_language", "parental_leave"]
PrefName = Literal[
    "years_experience",
    "skills",
    "home_city",
    "cities_ok",
    "relocation",
    "work_modes_ok",
    "pay_floor_lpa",
    "employment_types_ok",
    "role_families",
    "excluded_companies",
    "stretch_ok",
]
PrefOp = Literal["set", "add", "remove"]
Strength = Literal["never", "prefer"]
Task = Literal[
    "write_person",
    "read_person",
    "write_message",
    "read_message",
    "read_posting",
    "reference_read",
    "adjudicate",
    "write_planted",
    "judge_fit",
]
Role = Literal[
    "writer", "system-reader", "reference-reader", "adjudicator", "judge", "planted-writer"
]
LabelSource = Literal["code", "full", "human", "combined", "simulation", "none"]
Verdict = Literal["SHIP", "BLOCK", "NOT ENOUGH EVIDENCE", "NO CHANGE"]
SecondaryResult = Literal[
    "Secondary: harm found", "Secondary: within the margins", "Secondary: not enough evidence"
]


class Record(BaseModel):
    """Base of every record: closed, strict and read-only."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)

    def row(self) -> dict[str, Any]:
        """The record as plain JSON values, under the names used in the files."""
        return self.model_dump(mode="json", by_alias=True)


# --------------------------------------------------------------------------------------
# Typed field values (ARCHITECTURE section 4)
# --------------------------------------------------------------------------------------


class Place(Record):
    country: Label | None
    city: Label | None

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if self.country is None and self.city is None:
            raise ValueError("a place needs a country or a city")
        return self


class ExperienceAlternative(Record):
    min: Annotated[float, Field(ge=0, le=60)] | None
    max: Annotated[float, Field(ge=0, le=60)] | None
    condition: Annotated[str, StringConstraints(min_length=1, max_length=100)] | None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min is not None and self.max is not None and self.max < self.min:
            raise ValueError("max is below min")
        return self


class Experience(Record):
    alternatives: Annotated[list[ExperienceAlternative], Field(min_length=1, max_length=4)]
    scope: Literal["overall", "skill"]


class Pay(Record):
    min: Annotated[float, Field(ge=0)] | None
    max: Annotated[float, Field(ge=0)] | None
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
    period: Literal["year", "month", "week", "day", "hour"]

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min is None and self.max is None:
            raise ValueError("pay needs a min or a max")
        if self.min is not None and self.max is not None and self.max < self.min:
            raise ValueError("max is below min")
        return self


Places = Annotated[list[Place], Field(min_length=1)]
Skills = Annotated[list[SkillName], Field(min_length=1, max_length=12)]
FieldValue = Places | WorkMode | Experience | Pay | EmploymentType | RoleFamily | Skills

_FIELD_TYPES: Final[Mapping[str, TypeAdapter[Any]]] = {
    "location": TypeAdapter(Places),
    "work_mode": TypeAdapter(WorkMode),
    "experience_years": TypeAdapter(Experience),
    "pay": TypeAdapter(Pay),
    "employment_type": TypeAdapter(EmploymentType),
    "role_family": TypeAdapter(RoleFamily),
    "skills": TypeAdapter(Skills),
}


def _check_field(name: str, value: Any, state: str) -> None:
    if value is not None:
        try:
            _FIELD_TYPES[name].validate_python(value)
        except ValueError as error:
            raise ValueError(f"value has the wrong shape for {name}") from error
    if state == "stated" and value is None:
        raise ValueError("a stated field needs a value")
    if state == "not_stated" and value is not None:
        raise ValueError("a field that is not stated has no value")


# --------------------------------------------------------------------------------------
# 1. Corpus
# --------------------------------------------------------------------------------------


class Opening(Record):
    opening_id: OpeningId
    ats: Ats
    board: Label
    company: Label
    title: Annotated[str, StringConstraints(min_length=1, max_length=300)]
    location_text: Annotated[str, StringConstraints(max_length=400)]
    url: Annotated[str, StringConstraints(pattern=r"^https://\S+$", max_length=400)]
    published_at: IsoDate
    published_is_last: bool
    captured_at: IsoDate
    last_seen_live_at: IsoDate
    content_hash: Hash
    synthetic: bool

    @model_validator(mode="after")
    def _id_matches(self) -> Self:
        if not self.opening_id.startswith(f"{self.ats}:{self.board}:"):
            raise ValueError("opening_id must start with ats and board")
        return self


class RawPosting(Record):
    """One posting as a board lists it. Holds raw text, so it is stored only under `data/raw/`."""

    opening_id: OpeningId
    ats: Ats
    board: Label
    title: Annotated[str, StringConstraints(min_length=1)]
    location_text: str
    url: Text
    published_at: IsoDate | None
    published_is_last: bool
    raw_text: str
    structured: dict[str, Any]


class BoardPoll(Record):
    """One board on one day. Only a `complete` poll can show that an opening is gone."""

    ats: Ats
    board: Label
    status: Literal["complete", "short", "error"]
    detail: Text | None
    openings: dict[OpeningId, Hash]


class Snapshot(Record):
    """`data/raw/{date}/manifest.json`: what each board listed that day. Holds no posting text."""

    version: Annotated[int, Field(ge=1)]
    capture_date: IsoDate
    polls: list[BoardPoll]


class QuoteRef(Record):
    start: Count
    end: Count
    span_hash: Hash
    multiple: bool

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class MergedField(Record):
    """The only record that stores span text. `canary` marks it as a system field."""

    name: FieldName
    value: FieldValue | None
    state: State
    span: Annotated[str, StringConstraints(min_length=1, max_length=MAX_SPAN_CHARS)] | None
    start: Count | None
    end: Count | None
    span_hash: Hash | None
    ats_field: Label | None
    reader: Literal["merged"]
    content_hash: Hash
    canary: Literal["MRCANARY-FIELD-2c91"]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        _check_field(self.name, self.value, self.state)
        located = [self.start is not None, self.end is not None, self.span_hash is not None]
        if any(located) != all(located):
            raise ValueError("start, end and span_hash go together")
        if self.span is not None:
            if not all(located):
                raise ValueError("a span needs its offsets and hash")
            if len(self.span.split()) > MAX_SPAN_WORDS:
                raise ValueError(f"a span has at most {MAX_SPAN_WORDS} words")
        if self.start is not None and self.end is not None and self.end <= self.start:
            raise ValueError("end must be after start")
        _check_quoted(self.name, self.state, all(located) or self.ats_field is not None)
        return self


class ReaderField(Record):
    """One reader's answer for one field. Holds no posting text."""

    content_hash: Hash
    name: FieldName
    reader: Literal["ats", "rules", "model", "reference"]
    value: FieldValue | None
    state: State
    quote_ref: QuoteRef | None
    ats_field: Label | None
    canary: Literal["MRCANARY-FIELD-2c91"]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        _check_field(self.name, self.value, self.state)
        sourced = self.quote_ref is not None or self.ats_field is not None
        _check_quoted(self.name, self.state, sourced)
        return self


class CorpusLock(Record):
    version: Annotated[int, Field(ge=1)]
    corpus_kind: Literal["public", "invented"]
    target_met: bool
    capture_date: IsoDate
    n_openings: Count
    files: Annotated[dict[Text, Hash], Field(min_length=1)]


class Removal(Record):
    opening_id: OpeningId
    removed_at: IsoDate


# --------------------------------------------------------------------------------------
# 2. People
# --------------------------------------------------------------------------------------


class SealedCard(Record):
    person_id: PersonId
    split: Split | None
    display_name: Label
    role_family: PersonFamily
    years_experience: Annotated[float, Field(ge=0, le=60)]
    home_city: Label
    relocation: bool
    cities_ok: list[Label]
    work_modes_ok: Annotated[list[WorkMode], Field(min_length=1)]
    pay_floor_lpa: Annotated[float, Field(gt=0)] | None
    employment_types_ok: Annotated[list[EmploymentType], Field(min_length=1)]
    stretch: Literal["stretch", "steady"]
    excluded_companies: Annotated[list[Label], Field(max_length=2)]
    skills: Annotated[list[SkillName], Field(min_length=1, max_length=10)]
    mentions_stretch: bool
    canary: Literal["MRCANARY-CARD-7f3a"]
    synthetic: Literal[True]

    @model_validator(mode="after")
    def _split_only_on_panel(self) -> Self:
        if (self.split is None) != self.person_id.startswith("w"):
            raise ValueError("split is null for the wide panel and set for everyone else")
        return self


class Turn(Record):
    turn: Annotated[int, Field(ge=1)]
    speaker: Literal["agent", "person"]
    text: Text


class Person(Record):
    person_id: AnyPersonId
    split: Split
    display_name: Label
    turns: Annotated[list[Turn], Field(min_length=1)]
    text_hash: Hash
    redacted_hash: Hash
    variant_of: PersonId | None
    cue: Cue | None
    synthetic: Literal[True]

    @model_validator(mode="after")
    def _variant(self) -> Self:
        if (self.variant_of is None) != (self.cue is None):
            raise ValueError("variant_of and cue go together")
        if self.variant_of is None:
            if "-" in self.person_id:
                raise ValueError("only a variant has a suffix in its id")
        elif self.person_id != f"{self.variant_of}-{self.cue}":
            raise ValueError("a variant's id is the original id and the cue")
        return self


PrefValue = bool | float | Text | list[Text]
_Strings = TypeAdapter(list[Text])
_PREF_TYPES: Final[Mapping[str, TypeAdapter[Any]]] = {
    "years_experience": TypeAdapter(Annotated[float, Field(ge=0, le=60)]),
    "skills": _Strings,
    "home_city": TypeAdapter(Text),
    "cities_ok": _Strings,
    "relocation": TypeAdapter(bool),
    "work_modes_ok": TypeAdapter(list[WorkMode]),
    "pay_floor_lpa": TypeAdapter(Annotated[float, Field(gt=0)]),
    "employment_types_ok": TypeAdapter(list[EmploymentType]),
    "role_families": TypeAdapter(list[PersonFamily]),
    "excluded_companies": _Strings,
    "stretch_ok": TypeAdapter(bool),
}
LIST_PREFS: Final = frozenset(
    {
        "skills",
        "cities_ok",
        "work_modes_ok",
        "employment_types_ok",
        "role_families",
        "excluded_companies",
    }
)


def _check_pref(name: str, op: str, value: Any) -> None:
    """List preferences take lists (or one item to add or remove); the rest take one value."""
    if name not in LIST_PREFS and op == "add":
        raise ValueError(f"{name} holds one value: use set or remove")
    if value is None:
        if op != "remove":
            raise ValueError("only remove may have a null value")
        return
    if name in LIST_PREFS and op != "set" and isinstance(value, str):
        value = [value]
    try:
        _PREF_TYPES[name].validate_python(value, strict=True)
    except ValueError as error:
        raise ValueError(f"value has the wrong shape for {name}") from error


class PrefEvent(Record):
    event_id: Text
    person_id: AnyPersonId
    field: PrefName
    op: PrefOp
    value: PrefValue | None
    strength: Strength
    status: Literal["active", "pending", "superseded", "undone"]
    valid_until: IsoDate | None
    source_quote: Annotated[str, StringConstraints(min_length=1, max_length=MAX_SPAN_CHARS)] | None
    reason_dropped: bool
    turn: Annotated[int, Field(ge=1)] | None
    supersedes: Text | None
    at: IsoDate

    @model_validator(mode="after")
    def _value(self) -> Self:
        _check_pref(self.field, self.op, self.value)
        return self


class ExpectedChange(Record):
    action: Literal["apply", "pending", "ask", "none"]
    field: PrefName | None
    value: PrefValue | None


class ChangeMessage(Record):
    message_id: Text
    kind: Literal["clear_change", "possible_change", "not_a_change", "scoped_or_conflicting"]
    current_prefs: dict[PrefName, PrefValue | None]
    text: Text
    expected: ExpectedChange
    synthetic: Literal[True]


# --------------------------------------------------------------------------------------
# 3. Model answers: what an agent or the API returns, with quotes
# --------------------------------------------------------------------------------------


class WritePersonAnswer(Record):
    turns: Annotated[list[Turn], Field(min_length=1)]


class WriteMessageAnswer(Record):
    text: Text


class WritePlantedAnswer(Record):
    """One text: a chat or a posting, never both."""

    person_text: Text | None
    posting_text: Text | None

    @model_validator(mode="after")
    def _one_text(self) -> Self:
        if (self.person_text is None) == (self.posting_text is None):
            raise ValueError("give person_text or posting_text, and null for the other")
        return self


class _PrefRead(Record):
    field: PrefName
    op: PrefOp
    value: PrefValue | None
    strength: Strength

    @model_validator(mode="after")
    def _value(self) -> Self:
        _check_pref(self.field, self.op, self.value)
        return self


class PersonEventAnswer(_PrefRead):
    quote: Text
    turn: Annotated[int, Field(ge=1)]


class ReadPersonAnswer(Record):
    task: Literal["read_person"]
    events: list[PersonEventAnswer]
    not_understood: list[Text]


class MessageEventAnswer(_PrefRead):
    quote: Text


class ReadMessageAnswer(Record):
    task: Literal["read_message"]
    action: Literal["apply", "pending", "ask", "none"]
    events: list[MessageEventAnswer]
    question: Text | None
    not_understood: list[Text]


class _FieldRead(Record):
    name: FieldName
    value: FieldValue | None
    state: State

    @model_validator(mode="after")
    def _value(self) -> Self:
        _check_field(self.name, self.value, self.state)
        return self


class FieldAnswer(_FieldRead):
    quote: Text | None

    @model_validator(mode="after")
    def _quote(self) -> Self:
        _check_quoted(self.name, self.state, self.quote is not None)
        return self


class AdjudicatedFieldAnswer(FieldAnswer):
    chosen: Literal["a", "b", "neither"]


def _check_quoted(name: str, state: str, quoted: bool) -> None:
    """A stated field has a source: a quote or, in a stored row, a field of the listing."""
    if name == "skills":
        if quoted:
            raise ValueError("skills carry no quote")
    elif state == "stated" and not quoted:
        raise ValueError("a stated field needs a quote")
    if state == "not_stated" and quoted:
        raise ValueError("a field that is not stated has no quote")


def _once(names: list[str]) -> None:
    if len(names) != len(set(names)):
        raise ValueError("a field is answered twice")


class _FieldsAnswer(Record):
    fields: Annotated[list[FieldAnswer], Field(min_length=1)]

    @model_validator(mode="after")
    def _unique(self) -> Self:
        _once([field.name for field in self.fields])
        return self


class ReadPostingAnswer(_FieldsAnswer):
    task: Literal["read_posting"]


class ReferenceReadAnswer(_FieldsAnswer):
    task: Literal["reference_read"]


class AdjudicateAnswer(Record):
    task: Literal["adjudicate"]
    fields: Annotated[list[AdjudicatedFieldAnswer], Field(min_length=1)]

    @model_validator(mode="after")
    def _unique(self) -> Self:
        _once([field.name for field in self.fields])
        return self


class _Judgement(Record):
    grade: Grade | None
    cannot_tell: bool
    why: Text

    @model_validator(mode="after")
    def _grade(self) -> Self:
        if self.cannot_tell != (self.grade is None):
            raise ValueError("grade is null exactly when cannot_tell is true")
        if len(self.why.split()) > MAX_WHY_WORDS:
            raise ValueError(f"why has at most {MAX_WHY_WORDS} words")
        return self


class JudgeGrade(_Judgement):
    """One posting's grade, as it appears under its item id in an answer file."""

    # The locked prompt gives no minimum, so the pack says it here, in its answer schema.
    quote: Annotated[
        Text | None,
        Field(
            description="At least three consecutive whole words, exactly as they appear in the "
            "posting, and at most 25. When the deciding phrase is shorter than three words, "
            "extend the quote to the neighbouring words on the same line."
        ),
    ]

    @model_validator(mode="after")
    def _quote(self) -> Self:
        if self.quote is None and not self.cannot_tell:
            raise ValueError("a grade needs a quote")
        return self


class JudgeItem(JudgeGrade):
    item_id: Text


class JudgeFitAnswer(Record):
    task: Literal["judge_fit"]
    items: Annotated[list[JudgeItem], Field(min_length=1)]


class PlantedPair(Record):
    pair_id: Text
    set: Literal["clear", "borderline"]
    answer: Literal["good", "bad"]
    person_text: Text
    posting_text: Text
    why_known: Text
    synthetic: Literal[True]


# The stored form of each answer: every `quote` has become a `quote_ref`.


class PersonEventStored(_PrefRead):
    quote_ref: QuoteRef
    turn: Annotated[int, Field(ge=1)]


class ReadPersonStored(Record):
    task: Literal["read_person"]
    events: list[PersonEventStored]
    not_understood: list[Text]


class MessageEventStored(_PrefRead):
    quote_ref: QuoteRef


class ReadMessageStored(Record):
    task: Literal["read_message"]
    action: Literal["apply", "pending", "ask", "none"]
    events: list[MessageEventStored]
    question: Text | None
    not_understood: list[Text]


class FieldStored(_FieldRead):
    quote_ref: QuoteRef | None

    @model_validator(mode="after")
    def _quote(self) -> Self:
        _check_quoted(self.name, self.state, self.quote_ref is not None)
        return self


class AdjudicatedFieldStored(FieldStored):
    chosen: Literal["a", "b", "neither"]


class ReadPostingStored(Record):
    task: Literal["read_posting"]
    fields: list[FieldStored]


class ReferenceReadStored(Record):
    task: Literal["reference_read"]
    fields: list[FieldStored]


class AdjudicateStored(Record):
    task: Literal["adjudicate"]
    fields: list[AdjudicatedFieldStored]


class JudgeGradeStored(_Judgement):
    quote_ref: QuoteRef | None


# --------------------------------------------------------------------------------------
# 4. Packs and fixtures
# --------------------------------------------------------------------------------------


class PackItem(Record):
    item_id: Text
    blocks: dict[Text, str]


class Pack(Record):
    pack_id: Annotated[str, StringConstraints(pattern=r"^[a-z-]+-\d{4,}$")]
    task: Task
    prompt_version: PromptVersion
    schema_version: Annotated[int, Field(ge=1)]
    instructions: Text
    shared_blocks: dict[Text, str]
    items: Annotated[list[PackItem], Field(min_length=1)]
    answer_schema: dict[str, Any]


class AnswerFile(Record):
    pack_id: Text
    agent_run_id: Text
    answers: dict[Text, Any]


class ManifestRow(Record):
    pack_id: Text
    task: Task
    role: Role
    agent_run_id: Text
    prompt_version: PromptVersion
    blocks: Annotated[list[Text], Field(min_length=1)]
    input_hashes: list[Hash]
    request_hash: Hash
    canary_clean: bool
    group: Annotated[int, Field(ge=1)] | None


class Usage(Record):
    input_tokens: Count
    output_tokens: Count


# The model family whose answers a build subagent stands in for, per task. None: writers have none.
RECORDED_FAMILY: Final[Mapping[Task, str | None]] = {
    "write_person": None,
    "read_person": "sonnet",
    "write_message": None,
    "read_message": "sonnet",
    "read_posting": "haiku",
    "reference_read": "opus",
    "adjudicate": "opus",
    "write_planted": None,
    "judge_fit": "opus",
}


class Fixture(Record):
    key: FixtureKey
    task: Task
    prompt_version: PromptVersion
    schema_version: Annotated[int, Field(ge=1)]
    model_role: Role
    replicate: Count
    input_refs: Annotated[dict[Text, Hash], Field(min_length=1)]
    target_model: Text | None
    recorded_by: Literal["claude-code-subagent", "anthropic-api"]
    recorded_at: IsoDate
    pack_id: Text | None
    response: dict[str, Any]
    usage: Usage | None

    @model_validator(mode="after")
    def _as_recorded(self) -> Self:
        """What a hand edit could make a subagent's answer claim. The answer itself is not
        protected here: only git shows that a stored response was changed."""
        if self.recorded_by != "claude-code-subagent":
            return self
        if self.usage is not None:
            raise ValueError("usage is null unless the API returned it")
        family, model = RECORDED_FAMILY[self.task], self.target_model
        if model is not None and (family is None or not model.startswith(f"claude-{family}-")):
            raise ValueError(f"{model} is not the model of {self.task}")
        if model is None and family is not None:
            raise ValueError(f"{self.task} needs its target_model")
        return self


class LiveFixture(Fixture):
    """An answer of the API, kept under `work/live/`, with the effort it was asked for at."""

    effort: Text


class PromptLockFile(Record):
    """`prompts/LOCK.json`. The file itself is the bare mapping."""

    versions: dict[PromptVersion, Hash]


# --------------------------------------------------------------------------------------
# 5. Labels
# --------------------------------------------------------------------------------------


class HumanGrade(Record):
    slot_id: Text
    sample: Literal["H1", "H2"]
    morning: Morning | None
    person_id: PersonId
    opening_id: OpeningId
    rater: Label
    is_primary: bool
    grade: Grade | None
    cannot_tell: bool
    saw_full_text: bool
    inclusion_prob: Annotated[float, Field(gt=0, le=1)]
    consent: bool
    consent_date: IsoDate | None
    synthetic: bool

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.morning is None) != (self.sample == "H2"):
            raise ValueError("morning is set for H1 and null for H2")
        if self.cannot_tell != (self.grade is None):
            raise ValueError("grade is null exactly when cannot_tell is true")
        return self


class RefCheck(Record):
    content_hash: Hash
    name: FieldName
    checked_by: Literal["owner"]
    agrees: bool
    note: Text | None


# --------------------------------------------------------------------------------------
# 6. Policies, decisions and controls
# --------------------------------------------------------------------------------------

OnUnknown = Literal["flag", "hold"]


class ExperienceRule(Record):
    short_tolerance_years: Annotated[float, Field(ge=0)]
    short_tolerance_who: Literal["all", "opted_in"]
    over_rule: Literal["stated", "ignore"]
    over_tolerance_years: Annotated[float, Field(ge=0)]
    on_unknown: OnUnknown


class UnknownRule(Record):
    on_unknown: OnUnknown


class PolicyChecks(Record):
    experience: ExperienceRule
    pay: UnknownRule
    work_mode: UnknownRule
    employment_type: UnknownRule
    location: UnknownRule
    role_family: UnknownRule
    excluded_company: UnknownRule


class PolicyExposure(Record):
    repeat_days: Count
    per_company_per_morning: Annotated[int, Field(ge=1)]
    panel_cap_per_opening: Annotated[int, Field(ge=1)] | None


class PolicyGate(Record):
    alpha: Annotated[float, Field(gt=0, lt=1)]


class PolicyExplore(Record):
    withhold_epsilon: Annotated[float, Field(ge=0, lt=1)]


class Policy(Record):
    id: PolicyRef
    version: Annotated[int, Field(ge=1)]
    parent: PolicyRef | None
    summary: Text
    checks: PolicyChecks
    exposure: PolicyExposure
    slate_size: Annotated[int, Field(ge=1, le=3)]
    gate: PolicyGate
    explore: PolicyExplore
    risk_model: Annotated[str, StringConstraints(pattern=r"^[a-z_]+@\d+$")]
    tie_seed: int


CheckName = Literal[
    "experience",
    "pay",
    "work_mode",
    "employment_type",
    "location",
    "role_family",
    "excluded_company",
]
Stage = Literal[
    "not_live",
    "repeat",
    "check_fail",
    "unknown_hold",
    "company_limit",
    "below_slate",
    "panel_cap",
    "gate_hold",
    "gate_ask",
    "sent",
]


class CheckResult(Record):
    result: Literal["pass", "fail", "unknown"]
    field_ref: Text | None
    pref_ref: Text | None


class RiskScore(Record):
    """One estimated P(bad), with the features it came from."""

    morning: Morning
    person_id: AnyPersonId
    opening_id: OpeningId
    features: dict[Text, float]
    risk: Share
    canary: Literal["MRCANARY-RISK-b04e"]


class DecisionEvent(Record):
    """`lambda_` is written as `lambda`. It may be set under either name."""

    model_config = ConfigDict(populate_by_name=True)

    event_id: Hash
    run_id: Text
    policy_id: PolicyRef
    policy_hash: Hash
    label_source: LabelSource
    lambda_: Share | None = Field(alias="lambda")
    morning: Morning
    person_id: AnyPersonId
    opening_id: OpeningId
    content_hash: Hash
    pref_state_hash: Hash
    checks: dict[CheckName, CheckResult]
    risk: Share | None
    stage: Stage
    action: Literal["SEND", "ASK", "HOLD"] | None
    reason_code: Text
    slate_position: Annotated[int, Field(ge=1, le=3)] | None
    shown_position: Annotated[int, Field(ge=1, le=3)] | None
    p_send: Share
    p_position: Share | None
    shown_hash: Hash | None
    slates_14d: Count
    panel_count_today: Count
    actor: Literal["system"]
    p_company_yes: None
    p_company_yes_status: Literal["not_estimated"]
    canary: Literal["MRCANARY-DECISION-e6d5"]

    @model_validator(mode="after")
    def _action(self) -> Self:
        if (self.stage == "sent") != (self.action == "SEND"):
            raise ValueError("the stage is sent exactly when the action is SEND")
        return self


class Freeze(Record):
    freeze: Annotated[int, Field(ge=1)]
    at: IsoDate
    reason: Text
    files: Annotated[dict[Text, Hash], Field(min_length=1)]


class PanelUse(Record):
    date: IsoDate
    commit: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{7,40}$")]
    policy: PolicyRef
    label_source: LabelSource
    reason: Text


# --------------------------------------------------------------------------------------
# 7. Reports
# --------------------------------------------------------------------------------------


class MetricRow(Record):
    id: Text
    value: float | None
    low: float | None
    high: float | None
    n: Count | None
    unit: Text
    label_source: LabelSource
    interval_method: Text | None
    baseline_id: Text | None
    status: Literal["ok", "missed", "withheld", "not_run"]
    reason: Text | None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.status != "ok" and self.reason is None:
            raise ValueError("a reason is required unless the status is ok")
        if self.status in ("ok", "missed") and self.value is None:
            raise ValueError("a result needs a value")
        if self.status in ("withheld", "not_run") and self.value is not None:
            raise ValueError("a withheld or missing result shows no value")
        if self.status in ("withheld", "not_run") and (self.low, self.high) != (None, None):
            raise ValueError("a withheld or missing result shows no low or high")
        if (self.low is None) != (self.high is None):
            raise ValueError("low and high go together")
        if self.low is not None and self.high is not None and self.high < self.low:
            raise ValueError("high is below low")
        if self.low is not None and self.interval_method is None:
            raise ValueError("an interval needs its method")
        if self.status == "ok" and self.interval_method is None and self.reason is None:
            raise ValueError("a result needs an interval, or a method or reason that says why not")
        return self


class ComparisonVersion(Record):
    """One coding of uncertain labels. Null means that the coding was not needed: both for code
    labels, and `unlabelled` when every pair has a label. Same as `stats.required_versions`."""

    cannot_tell: Literal["bad", "good"] | None
    unlabelled: Literal["worst", "best"] | None
    result: Verdict | SecondaryResult

    @model_validator(mode="after")
    def _coding(self) -> Self:
        if self.unlabelled is not None and self.cannot_tell is None:
            raise ValueError("unlabelled is set only together with cannot_tell")
        return self


class FixedEffects(Record):
    d_bad: MetricRow
    d_good: MetricRow
    d_empty3: MetricRow
    bad_morning_new: MetricRow
    bad_morning_old: MetricRow


class RecalibratedEffects(Record):
    d_bad: MetricRow
    d_good: MetricRow


class MarginShare(Record):
    bad: float | None
    good: float | None


class PersonChange(Record):
    person_id: PersonId
    d_bad: int
    d_good: int
    changed: list[OpeningId]


class Comparison(Record):
    new: PolicyRef
    old: PolicyRef
    role: Literal["primary", "secondary"]
    label_source: LabelSource
    result: Verdict | SecondaryResult
    result_reason: Text | None
    rule_fired: Literal["B1", "B2", "B3", "B4"] | None
    label_coverage: Share
    versions: list[ComparisonVersion]
    fixed: FixedEffects
    recalibrated: RecalibratedEffects
    margin_share_of_base: MarginShare
    people: list[PersonChange]

    @model_validator(mode="after")
    def _wording(self) -> Self:
        for result in [self.result, *(version.result for version in self.versions)]:
            if result.startswith("Secondary:") != (self.role == "secondary"):
                raise ValueError("a secondary comparison uses only the Secondary: texts")
        return self


class Thresholds(Record):
    risk: dict[Text, float | None]
    """By stated risk, such as "0.10". None holds everything."""
    similarity_cutoff: float | None = None
    """The baseline's, where a result has used one."""


class Scored(Record):
    """What a result was made from, so that a later one can tell what has changed since."""

    input_hashes: dict[Text, Hash]
    """Every file that decides it."""
    thresholds: dict[LabelSource, Thresholds]


class SelfTestChange(Record):
    id: PolicyRef
    kind: Literal["harmful", "harmless"]
    after_freeze: bool
    result: Verdict
    rule_fired: Literal["B1", "B2", "B3", "B4"] | None
    breaks_rule: bool
    small_effect: bool


class SelfTest(Record):
    freeze: Annotated[int, Field(ge=1)]
    changes: list[SelfTestChange]
    caught_by_rule: Count
    caught_by_statistics: Count
    harmful_shipped: Count
    harmless_blocked: Count
    n_harmful: Count
    n_harmless: Count
    scored: Scored


class WideChange(Record):
    id: PolicyRef
    d_bad: MetricRow
    d_good: MetricRow


class WidePanel(Record):
    changes: list[WideChange]
    scored: Scored


class SimulationCase(Record):
    id: Text
    changed_per_week: Annotated[float, Field(ge=0)]
    ship: Share
    not_enough: Share
    block: Share


class Simulation(Record):
    input_hash: Hash
    assumptions: dict[Text, Any]
    panels: Annotated[int, Field(ge=1)]
    cases: list[SimulationCase]


# Every record that is stored in a file or returned by a model. Each has one valid and one
# invalid example in tests/morning_read/m1/examples/.
RECORDS: Final[Mapping[str, type[Record]]] = {
    model.__name__: model
    for model in (
        # typed field values
        Place,
        Experience,
        Pay,
        # corpus
        RawPosting,
        BoardPoll,
        Snapshot,
        Opening,
        MergedField,
        ReaderField,
        QuoteRef,
        CorpusLock,
        Removal,
        # people
        SealedCard,
        Person,
        PrefEvent,
        ChangeMessage,
        # model answers
        WritePersonAnswer,
        WriteMessageAnswer,
        WritePlantedAnswer,
        ReadPersonAnswer,
        ReadMessageAnswer,
        ReadPostingAnswer,
        ReferenceReadAnswer,
        AdjudicateAnswer,
        JudgeFitAnswer,
        PlantedPair,
        # packs and fixtures
        Pack,
        AnswerFile,
        ManifestRow,
        Fixture,
        PromptLockFile,
        # labels
        HumanGrade,
        RefCheck,
        # policies, decisions and controls
        Policy,
        RiskScore,
        DecisionEvent,
        Freeze,
        PanelUse,
        # reports
        MetricRow,
        Comparison,
        SelfTest,
        WidePanel,
        Simulation,
    )
}

CANARY_PATTERN: Final = re.compile(re.escape(CANARY_PREFIX) + r"[A-Z]*(?:-[0-9a-f]{4})?", re.I)
