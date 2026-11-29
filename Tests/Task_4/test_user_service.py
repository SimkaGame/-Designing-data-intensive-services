from unittest.mock import patch

from Task_4.user_service import is_adult


@patch("Task_4.user_service.get_user_age")
def test_user_under_18(mock_get_age):
    mock_get_age.return_value = 17

    assert is_adult(1) is False


@patch("Task_4.user_service.get_user_age")
def test_user_18_or_older(mock_get_age):
    mock_get_age.return_value = 18

    assert is_adult(2) is True