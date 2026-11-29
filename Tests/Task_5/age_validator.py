def validate_age(age):
    if isinstance(age, bool) or not isinstance(age, int):
        raise ValueError("Возраст должен быть целым числом")

    return 18 <= age <= 65