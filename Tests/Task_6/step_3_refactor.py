def is_palindrome(text):
    normalized = "".join(text.casefold().split())

    return normalized == normalized[::-1]