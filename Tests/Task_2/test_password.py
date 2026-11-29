import pytest

from Task_2.password_validator import validate_password


@pytest.mark.parametrize(
    "password, expected",
    [
        ("abc", 3),
        ("abcdefgh", 2),
        ("Abcdefgh", 1),
        ("Abcdefg1", 0),
    ]
)
def test_validate_password(password, expected):
    assert len(validate_password(password)) == expected