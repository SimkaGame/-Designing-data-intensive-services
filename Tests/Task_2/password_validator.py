def validate_password(password):
    errors = []

    if len(password) < 8:
        errors.append("Пароль должен содержать минимум 8 символов")

    if not any(char.isdigit() for char in password):
        errors.append("Пароль должен содержать хотя бы одну цифру")

    if not any(char.isupper() for char in password):
        errors.append("Пароль должен содержать хотя бы одну заглавную букву")

    return errors