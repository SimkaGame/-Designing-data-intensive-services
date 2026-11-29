import pytest

from Task_5.age_validator import validate_age


@pytest.mark.parametrize(
    "age, expected",
    [
        (17, False),
        (18, True),
        (40, True),
        (65, True),
        (66, False),
    ]
)
def test_validate_age(age, expected):
    assert validate_age(age) is expected


@pytest.mark.parametrize(
    "age",
    [
        "18",
        "abc",
        None,
        18.5,
        True,
    ]
)
def test_invalid_age(age):
    with pytest.raises(ValueError):
        validate_age(age)