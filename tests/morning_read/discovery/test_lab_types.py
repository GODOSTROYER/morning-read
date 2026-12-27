"""Examples share an immutable vocabulary for ordinary server-rendered forms."""

from dataclasses import FrozenInstanceError

import pytest

from morning_read.web.labs import Field, Output


def test_field_and_output_are_plain_data():
    field = Field("choice", "Your choice", "something")
    assert field.options == () and field.limit == 200
    result = Output("Answer", "Why", ("Day",), (("Monday",),), "Limits")
    with pytest.raises(FrozenInstanceError):
        setattr(result, "note", "changed")  # noqa: B010
