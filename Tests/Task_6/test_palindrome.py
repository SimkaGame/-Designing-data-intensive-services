from Task_6.step_3_refactor import is_palindrome


def test_simple_palindrome():
    assert is_palindrome("топот") is True


def test_palindrome_with_spaces():
    assert is_palindrome("А роза упала на лапу Азора") is True


def test_palindrome_with_different_case():
    assert is_palindrome("А роза упала на лапу Азора") is True


def test_not_palindrome():
    assert is_palindrome("привет") is False